"""감사 로그와 뉴스 필수 작성의 HTTP/API 통합 검증."""
from datetime import datetime, timedelta, timezone
from copy import deepcopy
import json

import pytest
import httpx
import openai
from app.core.config import settings
from app.integrations import news
from app.wire import article_service
from app.core.database import SessionLocal
from app.models import AiGenerationLog
from sqlalchemy import select
from tests.test_article_writer import ai, _preview, GOOD, REQ



def _logs(article_id):
    with SessionLocal() as db:
        return [{'stage': r.stage, 'status': r.status, 'request': r.request_json,
                 'response': r.response_json, 'errorMessage': r.error_message}
                for r in db.scalars(select(AiGenerationLog).where(AiGenerationLog.article_id == article_id)
                                    .order_by(AiGenerationLog.log_id))]

def enable_news(monkeypatch):
    monkeypatch.setattr(settings, 'WIRE_USE_TRENDING_NEWS', True)
    monkeypatch.setattr(settings, 'WIRE_MAX_TRENDING_TOPICS', 3)
    monkeypatch.setattr(article_service, 'enrich', news.enrich)
    n = {'id': 'fresh-news', 'title': '신인 공격수 데뷔전 출전', 'facts': '신인 공격수 데뷔전 출전',
         'source': 'SBS', 'url': 'https://news.sbs.co.kr/news/endPage.do?news_id=1',
         'publishedAt': (datetime.now(timezone.utc)-timedelta(hours=1)).isoformat(), 'occurredAt': None}
    monkeypatch.setattr(news, 'collect', lambda **kw: ([n], 'ok'))
    return n


def test_logs_exact_request_each_retry_response_in_db_only(make_club, ai, monkeypatch):
    enable_news(monkeypatch)
    def behaviour(kw, n):
        if n == 1:
            return dict(GOOD)
        payload = json.loads(next(m['content'] for m in kw['messages'] if m['role'] == 'user'))
        guide = payload['writingGuide']
        return {**GOOD, 'body': f"SBS가 전한 신인 공격수의 데뷔전 소식이다. {guide['leadNames'][0]}도 첫 출전을 앞두고 있다.\n\n새 기록을 남길 차례다.\n\n이름 옆의 첫 기록은 아직 빈칸이다.",
                'usedNewsIds': ['fresh-news'], 'usedInsightIds': guide['leadInsightIds']}
    ai.behaviour = behaviour
    api = make_club('audit-retry')
    a = _preview(api)
    assert a['status'] == 'GENERATED' and not a['basic']
    path = f"/articles/{a['articleId']}/generation-logs"
    logs = _logs(a['articleId'])
    assert logs[0]['stage'] == 'NEWS' and logs[0]['response']['newsContext']
    attempts = logs[1:]
    assert [r['status'] for r in attempts] == ['INVALID', 'SUCCEEDED']
    for i, log in enumerate(attempts):
        assert log['request'] == ai.calls[i]
        assert log['response']['choices'][0]['content']
        assert log['response']['usage']['total_tokens'] == 150
        assert settings.OPENAI_API_KEY not in json.dumps(log, ensure_ascii=False)
    assert 'usedNewsIds' in attempts[0]['errorMessage']
    assert any('이전 응답이 검증에 실패' in m['content'] for m in attempts[1]['request']['messages'])
    assert api.get(path, admin=False).status_code == 404
    assert api.get(path).status_code == 404
    other = make_club('audit-other')
    assert other.get(path).status_code == 404
    assert 'generationLogs' not in a  # detailed log must be explicitly loaded


def test_no_news_fails_before_ai_request(make_club, ai, monkeypatch):
    enable_news(monkeypatch)
    monkeypatch.setattr(news, 'collect', lambda **kw: ([], 'unavailable'))
    api = make_club('audit-offline')
    a = _preview(api)
    assert a['status'] == 'FAILED' and 'unavailable' in a['errorMessage']
    assert not ai.calls
    logs = _logs(a['articleId'])
    assert len(logs) == 1 and logs[0]['status'] == 'EMPTY'
    assert logs[0]['response']['newsCollection']['status'] == 'unavailable'


def test_news_ignored_after_retry_does_not_become_template(make_club, ai, monkeypatch):
    enable_news(monkeypatch)
    ai.behaviour = lambda kw, n: {**GOOD, 'usedNewsIds': ['fresh-news']}
    api = make_club('audit-ignored')
    a = _preview(api)
    assert a['status'] == 'FAILED' and not a['basic']
    assert a['publishedAt'] is None
    assert len(ai.calls) == settings.AI_MAX_RETRY + 1
    assert '출처' in a['errorMessage']


def test_http_error_audited_and_key_redacted(make_club, ai):
    def behavior(kw, n):
        if n == 1:
            raise openai.BadRequestError('temperature unsupported sk-test',
                response=httpx.Response(400, request=REQ), body=None)
        return dict(GOOD)
    ai.behaviour = behavior
    api = make_club('audit-http')
    a = _preview(api)
    logs = _logs(a['articleId'])[1:]
    assert [r['status'] for r in logs] == ['FAILED', 'SUCCEEDED']
    assert logs[0]['response']['httpStatus'] == 400
    assert '[REDACTED]' in logs[0]['errorMessage']
    assert 'sk-test' not in json.dumps(logs)
    assert 'temperature' in logs[0]['request'] and 'temperature' not in logs[1]['request']


def test_feed_diagnostics_sbs_fallback_and_safe_redirect(monkeypatch):
    original_client = httpx.Client
    xml = b'<rss><channel><item><title>Test debut</title><link>https://news.sbs.co.kr/news/test</link><pubDate>Sun, 13 Dec 2026 00:00:00 GMT</pubDate></item></channel></rss>'
    def handler(request):
        if request.url.host == 'news.sbs.co.kr':
            return httpx.Response(200, content=xml)
        return httpx.Response(403)
    monkeypatch.setattr(httpx, 'Client', lambda **kw: original_client(transport=httpx.MockTransport(handler), **kw))
    items, status = news.collect(force_refresh=True)
    assert status == 'ok' and items[0]['source'] == 'SBS'
    assert len(status.details['feeds']) == len(news.FEEDS)
    assert status.details['feeds'][0]['httpStatus'] == 403
    assert status.details['feeds'][-1]['itemCount'] == 1
    assert news.collect()[1].details['cached'] is True
    called = []
    def redirect(request):
        called.append(str(request.url))
        return httpx.Response(302, headers={'location': 'http://127.0.0.1/private'})
    monkeypatch.setattr(httpx, 'Client', lambda **kw: original_client(transport=httpx.MockTransport(redirect), **kw))
    items, status = news.collect(force_refresh=True)
    assert items == [] and status == 'unavailable'
    assert all('127.0.0.1' not in url for url in called)
    assert all(d['errorType'] == 'ValueError' for d in status.details['feeds'])
