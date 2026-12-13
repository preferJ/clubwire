from datetime import datetime, timedelta, timezone
from copy import deepcopy
import pytest
from app.integrations import news
from app.integrations.openai.editorial import prepare_editorial
from app.integrations.openai.writer import validate_news_usage, NewsRequirementError
from app.integrations.openai.grounding import grounding_errors

NOW = datetime(2026, 12, 13, 10, tzinfo=timezone.utc)


def item(nid, title):
    return {'id': nid, 'title': title, 'facts': title, 'url': f'https://www.yna.co.kr/view/{nid}',
            'source': '연합뉴스', 'publishedAt': (NOW-timedelta(hours=1)).isoformat(), 'occurredAt': None}


def payload():
    insights = [
        {'id': 1, 'type': 'REVENGE_RESULT', 'subject': {'name': '가선수'},
         'facts': {'member': {'name': '가선수'}, 'lossStreakBefore': 7, 'memberWinsToday': 4}},
        {'id': 2, 'type': 'MILESTONE_ACHIEVED', 'subject': {'name': '나선수'},
         'facts': {'member': {'name': '나선수'}, 'metric': 'goals', 'metricLabel': '골', 'milestone': 10, 'total': 10}},
        {'id': 3, 'type': 'PERSONAL_BEST_GOALS', 'subject': {'name': '다선수'},
         'facts': {'member': {'name': '다선수'}, 'goalsToday': 4, 'previousBest': 3}},
    ]
    # Synthetic regression fixtures: business keywords must not become sport records/contracts.
    selected = news.select_news([item('sport', '남자배구 구단 역전승'),
        item('business', '플랫폼 업체 숏드라마 배급 계약 체결'),
        item('cert', '면세점 소비자중심경영 연속 인증')], insights, NOW)
    return {'articleType': 'SESSION_RECAP', 'insights': insights, 'newsContext': selected,
            'sessionSummary': {'topScorers': [{'name': '나선수', 'goals': 9}]}}


def test_selects_connected_sports_news_instead_of_business_keyword_collisions():
    p = payload()
    assert [n['id'] for n in p['newsContext']] == ['sport']
    assert p['newsContext'][0]['matchedInsightIds'] == [1]


def test_editorial_guide_keeps_session_and_career_totals_separate():
    p = payload()
    original = deepcopy(p)
    enriched = prepare_editorial(p)
    assert p == original
    guide = enriched['writingGuide']
    assert guide['leadNewsId'] == 'sport' and guide['leadInsightIds'] == [1]
    assert guide['leadNames'] == ['가선수']
    assert any(n['scope'] == '이번 일정 전체' and n['value'] == 9 for n in guide['scopeFacts'])
    assert any(n['scope'] == '통산 누적' and n['value'] == 10 for n in guide['scopeFacts'])
    assert any(n['scope'] == '한 일정 전체 개인 최다 골' for n in guide['scopeFacts'])


def test_rejects_news_tacked_onto_last_paragraph_and_accepts_opening_connection():
    p = prepare_editorial(payload())
    raw = {'title': '맞대결 반전', 'summary': '기록이 달라졌다.', 'usedInsightIds': [1], 'usedNewsIds': ['sport'],
           'body': '가선수는 7연패 뒤 반전에 성공했다.\n\n나선수는 골을 넣었다.\n\n연합뉴스의 남자배구 구단 역전승 소식과 가선수의 기록은 비슷하다.'}
    with pytest.raises(NewsRequirementError, match='첫 두 문단'):
        validate_news_usage(raw, p)
    raw['body'] = '연합뉴스가 전한 남자배구 구단 역전승 소식이다. 가선수가 바꾼 것은 맞대결 전적이다.\n\n앞서 7연패였던 상대에게 승리를 챙겼다.\n\n다음 결과표는 다시 빈칸이다.'
    validate_news_usage(raw, p)
    raw['usedInsightIds'] = [2]
    with pytest.raises(NewsRequirementError, match='중심 뉴스'):
        validate_news_usage(raw, p)


def test_rejects_invented_season_scope_even_when_number_exists():
    p = payload()
    assert any('시즌 집계' in e for e in grounding_errors({'body': '나선수는 이번 시즌 총 9골을 기록했다.'}, p))
    assert grounding_errors({'body': '나선수는 이번 일정 9골을 기록했고 통산 10골에 도달했다.'}, p) == []


def test_non_news_and_mvp_do_not_get_story_guide():
    p = payload()
    p['newsContext'] = []
    assert 'writingGuide' not in prepare_editorial(p)
    p = payload()
    p['articleType'] = 'MONTHLY_MVP'
    assert 'writingGuide' not in prepare_editorial(p)


def test_team_insight_with_null_subject_does_not_invent_representative_player():
    p = {'articleType': 'SESSION_RECAP', 'insights': [
        {'id': 8, 'type': 'UNBEATEN_TEAM', 'subject': None,
         'facts': {'teamCode': 'A', 'wins': 3, 'draws': 1}}]}
    p['newsContext'] = news.select_news([item('team', '축구 대표팀 연속 우승')], p['insights'], NOW)
    guide = prepare_editorial(p)['writingGuide']
    assert guide['leadInsightIds'] == [8]
    assert set(guide['leadNames']) == {'팀 A', 'A팀'}


def test_real_season_stat_in_external_news_is_allowed():
    p = payload()
    p['newsContext'] = [item('season', '축구 선수 시즌 10골 달성')]
    assert grounding_errors({'body': '연합뉴스가 전한 축구 선수의 시즌 10골 달성 소식이다.'}, p) == []
