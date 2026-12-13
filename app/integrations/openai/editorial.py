"""뉴스와 원본 기록의 연결 ID/집계 범위를 명시한다. 추가 모델 호출은 하지 않는다."""
from copy import deepcopy


def prepare_editorial(payload):
    result = deepcopy(payload)
    result.pop('writingGuide', None)
    if result.get('articleType') not in ('PRE_MATCH', 'SESSION_RECAP'):
        return result
    insights = {i['id']: i for i in result.get('insights', [])}
    news = result.get('newsContext', [])
    candidates = [n for n in news if any(i in insights for i in n.get('matchedInsightIds', []))]
    if not candidates:
        return result
    lead = candidates[0]
    ids = [i for i in lead['matchedInsightIds'] if i in insights][:2]
    names = []
    for i in ids:
        f = insights[i].get('facts') or {}
        name = (insights[i].get('subject') or {}).get('name') or (f.get('member') or {}).get('name')
        if name:
            names.append(name)
        elif f.get('teamCode'):
            names.extend([f"팀 {f['teamCode']}", f"{f['teamCode']}팀"])
    names = list(dict.fromkeys(names))
    if not names:
        if result.get('clubName'):
            names = [result['clubName']]
        else:
            return result
    scope_facts = []
    for scorer in (result.get('sessionSummary') or {}).get('topScorers', []):
        scope_facts.append({'member': scorer.get('name'), 'scope': '이번 일정 전체',
                            'metric': '골', 'value': scorer.get('goals')})
    for i in insights.values():
        f = i.get('facts', {})
        name = (f.get('member') or {}).get('name') or (i.get('subject') or {}).get('name')
        if i.get('type') == 'MILESTONE_ACHIEVED':
            scope_facts.append({'insightId': i['id'], 'member': name, 'scope': '통산 누적',
                                'metric': f.get('metricLabel', f.get('metric')), 'value': f.get('total'),
                                'milestonePassed': f.get('milestone')})
        elif i.get('type') == 'PERSONAL_BEST_GOALS':
            scope_facts.append({'insightId': i['id'], 'member': name, 'scope': '한 일정 전체 개인 최다 골',
                                'value': f.get('goalsToday'), 'previousBest': f.get('previousBest')})
    result['writingGuide'] = {
        'leadNewsId': lead['id'], 'leadInsightIds': ids, 'leadNames': [n for n in names if n],
        'connection': lead['connection'], 'scopeFacts': scope_facts,
        'sessionSummaryScope': '이번 일정의 팀 성적과 득점이다. 시즌 성적이 아니다.',
        'structure': '첫 두 문단 안에서 선택 뉴스의 사실·출처와 연결 선수의 기록을 함께 전개한다. '
                     '두 사건의 공통점과 차이를 구체적으로 짚고, 이어지는 문단에서 경기 기록을 확장한다. '
                     '뉴스를 마지막 문단에 붙이지 않는다. 결말은 핵심 기록에 대한 짧은 논평으로 끝낸다.',
    }
    return result
