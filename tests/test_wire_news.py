from datetime import datetime, timedelta, timezone
import json
import httpx
import pytest
from app.integrations import news
from app.integrations.openai.writer import validate_draft, ArticleWriterError
from app.integrations.openai.prompts import build_prompt
from app.core.config import settings

NOW = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
INSIGHTS = [{'id': 1, 'type': 'REVENGE_RESULT', 'facts': {'winsToday': 1, 'previousLossStreak': 7}},
            {'id': 2, 'type': 'GOAL_STREAK', 'facts': {'goalsToday': 4, 'streakUnit': 'SESSION'}}]

def item(title='축구 대표팀 역전승', **kw):
    return {'id': 'n1', 'title': title, 'facts': title, 'url': 'https://www.yna.co.kr/view/AKR1',
            'publishedAt': (NOW - timedelta(hours=1)).isoformat(), 'occurredAt': None,
            'source': '연합뉴스', **kw}


def test_relevance_dedup_future_and_untrusted_sources():
    data = [item(), item(url='https://www.yna.co.kr/view/duplicate'),
            item('선수 FA 계약 확정', url='https://www.yna.co.kr/view/AKR2'),
            item('새 도서관 개관', url='https://www.yna.co.kr/view/AKR3')]
    selected = news.select_news(data, INSIGHTS, NOW)
    assert len(selected) == 2
    for bad in (item(publishedAt=(NOW + timedelta(seconds=1)).isoformat()),
                item(occurredAt=(NOW + timedelta(days=1)).isoformat()),
                item(publishedAt=(NOW - timedelta(days=8)).isoformat()),
                item(url='https://evil.example/a'), item(url='http://www.yna.co.kr/a'),
                item('내일 역전승 도전'), item('2027년 신기록 전망'), item('12월 5일 FA 계약 예정')):
        assert news.select_news([bad], INSIGHTS, NOW) == []
    assert news.select_news(data, [], NOW) == []
    assert news.select_news(data, INSIGHTS, NOW, 0) == []
    assert len(news.select_news(data, INSIGHTS, NOW, 1)) == 1


def test_feed_parse_limits_and_missing_dates():
    xml = b'<rss><channel><item><title>Test</title><link>https://www.yna.co.kr/a</link><pubDate>Fri, 04 Dec 2026 10:00:00 GMT</pubDate></item><item><title>No date</title></item></channel></rss>'
    rows = news.parse_feed(xml)
    assert len(rows) == 1 and rows[0]['occurredAt'] is None
    with pytest.raises(ValueError): news.parse_feed(b'<!DOCTYPE rss><rss/>')


def test_failure_negative_cache_and_no_network_in_template(monkeypatch):
    monkeypatch.setattr(news, '_CACHE', (0, [], 'empty'))
    calls = []
    def fail(*args, **kwargs):
        calls.append(1)
        raise httpx.ConnectError('offline')
    monkeypatch.setattr(httpx.Client, 'stream', fail)
    assert news.collect() == ([], 'unavailable')
    assert news.collect() == ([], 'unavailable')
    assert len(calls) == len(news.FEEDS)
    monkeypatch.setattr(settings, 'AI_PROVIDER', 'template')
    payload = news.enrich({'articleType': 'SESSION_RECAP', 'insights': INSIGHTS}, NOW)
    assert payload['newsContext'] == [] and len(calls) == len(news.FEEDS)


def test_snapshot_keeps_original_cutoff_and_fallback(monkeypatch):
    monkeypatch.setattr(settings, 'AI_PROVIDER', 'openai')
    monkeypatch.setattr(news, 'collect', lambda: ([item()], 'ok'))
    p = news.enrich({'articleType': 'SESSION_RECAP', 'insights': INSIGHTS}, NOW)
    assert len(p['newsContext']) == 1
    monkeypatch.setattr(news, 'collect', lambda: pytest.fail('regeneration must reuse snapshot'))
    rewritten = news.enrich(p, NOW + timedelta(days=1))
    assert rewritten['newsContext'] == p['newsContext']
    assert rewritten['editorialAsOf'] == p['editorialAsOf']
    monkeypatch.setattr(news, 'collect', lambda: ([item()], 'ok'))
    past = news.enrich({'articleType': 'SESSION_RECAP', 'insights': INSIGHTS,
                       'editorialAsOf': (NOW - timedelta(days=5)).isoformat()}, NOW)
    assert past['newsContext'] == []
    def failure(): raise RuntimeError('broken provider')
    monkeypatch.setattr(news, 'collect', failure)
    assert news.enrich({'insights': INSIGHTS}, NOW)['newsCollection']['status'] == 'unavailable'


def test_prompt_fact_rules_and_numeric_quote_id_validation():
    p = {'articleType': 'SESSION_RECAP', 'insights': INSIGHTS,
         'articleSettings': {'articleStyle': 'TABLOID', 'spiceLevel': 4, 'articleLength': 'MEDIUM'}}
    prompt = build_prompt(p)
    for text in ('매운맛 4/5', '600~1,000자', '도움과 골의 실제 연결', 'streakUnit', 'occurredAt=null'):
        assert text in prompt
    good = {'title': '승점 자동이체 해지', 'summary': '7연패 뒤 1승이다.', 'body': '설욕이 기록됐다.', 'usedInsightIds': [1]}
    assert validate_draft(good, p).usedInsightIds == [1]
    for bad in ({**good, 'body': '99골을 넣었다.'}, {**good, 'usedInsightIds': [999]},
                {**good, 'body': '“우승하겠다”라고 말했다.'}):
        with pytest.raises(ArticleWriterError): validate_draft(bad, p)


def test_combo_needs_confirmed_link_and_team_satire_uses_only_results():
    p = {'articleSettings': {'articleStyle': 'TABLOID'}, 'insights': [
        {'id': 1, 'type': 'ASSIST_COMBO', 'facts': {'assister': {'name': '선수A'}, 'scorer': {'name': '선수B'}, 'countToday': 3}}]}
    draft = {'title': '공격진 배달 영업 중', 'summary': '선수A와 선수B가 3골을 합작했다.',
             'body': '오늘 배송 건수는 3건이다.', 'usedInsightIds': [1]}
    assert validate_draft(draft, p)
    p['insights'][0]['type'] = 'TITLE_AWARDED'
    with pytest.raises(ArticleWriterError, match='합작'): validate_draft(draft, p)
    team = {'articleSettings': {'articleStyle': 'TABLOID'}, 'insights': [],
            'sessionSummary': {'teamRecords': {'B': {'wins': 1, 'draws': 0, 'losses': 4}}}}
    assert validate_draft({'title': 'B팀 승점 적립은 잠시 휴업', 'summary': 'B팀이 1승 4패를 기록했다.',
                           'body': '승리는 챙겼다. 적립 속도가 문제였다.', 'usedInsightIds': []}, team)


def test_three_distinct_topics_and_positive_cache(monkeypatch):
    data = [item('역전승으로 설욕'), item('FA 계약 완료', url='https://www.yna.co.kr/view/AKR2'),
            item('축구 최다 연속 기록 달성', url='https://www.yna.co.kr/view/AKR3'),
            item('아무 관계 없는 공지', url='https://www.yna.co.kr/view/AKR4')]
    assert len(news.select_news(data, INSIGHTS, NOW)) == 3
    monkeypatch.setattr(news, '_CACHE', (news.time.monotonic() + 300, data, 'ok'))
    result, status = news.collect()
    result.clear()
    assert len(news.collect()[0]) == 4 and status == 'ok'


def test_disabled_news_and_article_types(monkeypatch):
    monkeypatch.setattr(settings, 'WIRE_USE_TRENDING_NEWS', False)
    monkeypatch.setattr(news, 'collect', lambda: pytest.fail('disabled collector'))
    for kind in ('PRE_MATCH', 'POST_MATCH', 'SESSION_RECAP', 'MONTHLY_MVP'):
        p = news.enrich({'articleType': kind, 'insights': INSIGHTS}, NOW)
        assert p['newsContext'] == []
        assert kind in build_prompt(p)


def test_gossip_tone_centers_achievement_without_importing_example_news():
    prompt = build_prompt({'articleType': 'SESSION_RECAP', 'articleSettings': {'spiceLevel': 4}})
    for requirement in ('표현의 대담함은 높이고 조롱의 강도는 낮춘다', '성취를 깎아내리지 않는다',
                        '뉴스 제목에 없는 계약 상대', '부정형도 확인되지 않은 사실이면', '평문 한 줄'):
        assert requirement in prompt
    # 사용자 예시는 문체 참고다. 인물/계약액/날씨를 실제 뉴스로 주입하지 않는다.
    for example in ('구자욱', '308억', '김영원', '20.9', 'SSG 랜더스'):
        assert example not in prompt
    assert 'editorialAsOf 이후 뉴스/사건은 금지' in prompt
    assert 'usedInsightIds' in prompt


def test_preview_collects_relevant_news_and_uses_preview_editorial(monkeypatch):
    monkeypatch.setattr(settings, 'AI_PROVIDER', 'openai')
    monkeypatch.setattr(settings, 'WIRE_USE_TRENDING_NEWS', True)
    monkeypatch.setattr(settings, 'WIRE_MAX_TRENDING_TOPICS', 3)
    monkeypatch.setattr(news, 'collect', lambda: ([item('신인 선수 데뷔전 출전')], 'ok'))
    payload = news.enrich({'articleType': 'PRE_MATCH',
                          'insights': [{'id': 7, 'type': 'FIRST_APPEARANCE'}]}, NOW)
    assert len(payload['newsContext']) == 1
    assert payload['newsContext'][0]['connection'] == 'debut'
    prompt = build_prompt(payload)
    assert '[프리뷰 전용 가십 구성]' in prompt
    assert '실제 뉴스 1개를 도입 또는 첫 두 문단' in prompt
    assert '하나의 공동 맞대결 전적으로 합치지 않는다' in prompt
    assert '[프리뷰 전용 가십 구성]' not in build_prompt({'articleType': 'SESSION_RECAP'})


def test_empty_preview_news_retries_without_moving_original_cutoff(monkeypatch):
    monkeypatch.setattr(settings, 'AI_PROVIDER', 'openai')
    monkeypatch.setattr(settings, 'WIRE_USE_TRENDING_NEWS', True)
    monkeypatch.setattr(settings, 'WIRE_MAX_TRENDING_TOPICS', 3)
    monkeypatch.setattr(news, 'collect', lambda: ([], 'unavailable'))
    original = news.enrich({'articleType': 'PRE_MATCH', 'insights': INSIGHTS}, NOW)
    assert original['newsContext'] == []
    monkeypatch.setattr(news, 'collect', lambda: ([item(), item('FA 계약 체결',
                        publishedAt=(NOW + timedelta(hours=1)).isoformat(),
                        url='https://www.yna.co.kr/view/later')], 'ok'))
    rewritten = news.enrich(original, NOW + timedelta(hours=2))
    assert [n['id'] for n in rewritten['newsContext']] == ['n1']
    assert rewritten['editorialAsOf'] == original['editorialAsOf']
    assert original['newsContext'] == []  # original audit snapshot is not mutated
    monkeypatch.setattr(news, 'collect', lambda: pytest.fail('reuse nonempty snapshot'))
    assert news.enrich(rewritten, NOW + timedelta(hours=3))['newsContext'] == rewritten['newsContext']


def test_empty_preview_respects_news_disabled_and_template(monkeypatch):
    monkeypatch.setattr(news, 'collect', lambda: pytest.fail('must not fetch'))
    monkeypatch.setattr(settings, 'WIRE_USE_TRENDING_NEWS', False)
    p = {'articleType': 'PRE_MATCH', 'newsContext': [], 'insights': INSIGHTS}
    assert news.enrich(p, NOW)['newsCollection']['status'] == 'disabled'
    monkeypatch.setattr(settings, 'WIRE_USE_TRENDING_NEWS', True)
    monkeypatch.setattr(settings, 'AI_PROVIDER', 'template')
    assert news.enrich(p, NOW)['newsCollection']['status'] == 'template_mode'


def test_forced_collection_bypasses_both_success_and_failure_cache(monkeypatch):
    calls = []
    def fail(*args, **kwargs):
        calls.append(1)
        raise httpx.ConnectError('offline')
    monkeypatch.setattr(httpx.Client, 'stream', fail)
    for status in ('ok', 'unavailable'):
        monkeypatch.setattr(news, '_CACHE', (float('inf'), [item()], status))
        news.collect()
        before = len(calls)
        assert news.collect(force_refresh=True) == ([], 'unavailable')
        assert len(calls) == before + len(news.FEEDS)
        news.collect()
        assert len(calls) == before + len(news.FEEDS)


def test_latest_rewrite_news_failure_is_recorded_without_reusing_old_news(monkeypatch):
    monkeypatch.setattr(settings, 'AI_PROVIDER', 'openai')
    monkeypatch.setattr(settings, 'WIRE_USE_TRENDING_NEWS', True)
    monkeypatch.setattr(settings, 'WIRE_MAX_TRENDING_TOPICS', 3)
    monkeypatch.setattr(news, 'collect', lambda **kw: ([], 'unavailable'))
    for kind in ('PRE_MATCH', 'SESSION_RECAP'):
        p = news.enrich({'articleType': kind, 'refreshLatestNews': True, 'insights': INSIGHTS}, NOW)
        assert p['newsContext'] == []
        assert p['newsCollection']['status'] == 'unavailable'
        prompt = build_prompt(p)
        assert '경기 당시의 뉴스·원인·선수 반응으로 쓰지 않는다' in prompt
