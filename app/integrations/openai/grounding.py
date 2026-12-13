"""확정 가능한 오류를 잡는 보조 검증. 문장 의미 전체를 사실 판정하는 모델은 아니다."""
import json
import re

NUMBER = re.compile(r'(?<![\d.])\d+(?:\.\d+)?')
PRIVATE_KEYS = {'id', 'memberId', 'sessionId', 'matchId', 'importance', 'rating', 'confidence', 'expectedWinRate'}


def facts_only(value):
    if isinstance(value, dict):
        return {k: facts_only(v) for k, v in value.items() if k not in PRIVATE_KEYS}
    if isinstance(value, list):
        return [facts_only(v) for v in value]
    return value


def grounding_errors(raw, payload):
    source = {k: payload.get(k) for k in ('insights', 'teams', 'sessionSummary', 'monthlyMvp', 'newsContext',
                                        'sessionDate', 'sessionTitle', 'clubName', 'monthLabel', 'away')}
    evidence = json.dumps(facts_only(source), ensure_ascii=False)
    text = '\n'.join(raw.get(k, '') for k in ('title', 'summary', 'body'))
    # 정수/소수 표기 및 보통 기사에서 반올림하는 소수 첫째 자리까지 허용.
    values = {float(n) for n in NUMBER.findall(evidence)}
    values |= {round(n, 1) for n in values} | {0.0}
    teams = payload.get('teams') or []
    if teams:
        values.add(float(sum(len(t.get('members', [])) + t.get('guestCount', 0) for t in teams)))
        values.update(float(len(t.get('members', [])) + t.get('guestCount', 0)) for t in teams)
    # 이름을 묶어 쓸 때 인원수는 입력 리스트에서 계산할 수 있다.
    subjects = {i.get('subject', {}).get('name') for i in payload.get('insights', []) if i.get('subject')}
    values.add(float(len(subjects)))
    unknown = {n for n in NUMBER.findall(text) if float(n) not in values}
    errors = []
    season_pattern = r'시즌\s*(?:총\s*|통산\s*)?(\d+)\s*(골|도움|경기|승|무|패)'
    # 외부 뉴스가 실제 제공한 시즌 수치까지 금지하지 않는다.
    season_evidence = json.dumps({'news': payload.get('newsContext'),
                                  'season': payload.get('seasonSummary')}, ensure_ascii=False)
    if not payload.get('seasonSummary') and set(re.findall(season_pattern, text)) - set(re.findall(season_pattern, season_evidence)):
        errors.append('시즌 집계가 제공되지 않았습니다. 이번 일정 기록과 통산 누적 기록의 범위를 정확히 쓰세요.')
    if unknown:
        errors.append(f'입력에 없는 수치: {sorted(unknown)}')
    for quote in re.findall(r'[“"]([^”"\n]+)[”"]\s*(?:라고|고|라며|며)?\s*(?:말했|밝혔|전했|설명했|웃었)', text):
        if quote not in evidence:
            errors.append('입력에 없는 실제 발언 인용')
    if any(term in text for term in ('합작', '패스를 받아', '골로 배송 완료', '골로 연결')):
        linked = any(i.get('type') == 'ASSIST_COMBO' for i in payload.get('insights', []))
        if not linked:
            errors.append('확인된 ASSIST_COMBO 없이 도움·득점 합작 관계 서술')
    return errors
