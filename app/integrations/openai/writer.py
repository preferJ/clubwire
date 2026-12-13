"""AI 기사 작성기.

- OpenAI API Key는 서버 환경변수(OPENAI_API_KEY)로만 사용한다.
- 모델명은 코드에 박지 않고 설정(AI_ARTICLE_MODEL / AI_RECAP_MODEL)으로 받는다.
- 응답은 자유 텍스트가 아닌 JSON Schema(Structured Output)로 받고, Pydantic으로 다시 검증한다.
- 키가 없으면(개발/테스트) 기본형 기사 작성기(template_writer.TemplateArticleWriter)가 템플릿으로 쓴다.
- 창의성(temperature) · 답변 최대 길이(max_completion_tokens)는 클럽 설정(AI_TEMPERATURE / AI_MAX_OUTPUT_TOKENS)에서 받는다.
"""
import json
import re
from copy import deepcopy
from typing import Any, Protocol

from pydantic import BaseModel, Field

from app.core.config import settings

PROMPT_VERSION = "wire_prompt_v17"  # v17: 뉴스·기록 연결 구성과 도입 검증, 집계 범위 명시

from app.integrations.openai.prompts import build_prompt

SYSTEM_PROMPT = build_prompt({})

ARTICLE_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "summary": {"type": "string"},
        "body": {"type": "string"},
        "usedInsightIds": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["title", "summary", "body", "usedInsightIds"],
    "additionalProperties": False,
}

FORBIDDEN_TERMS = ("rating", "레이팅", "confidence", "컨피던스", "importance", "중요도 점수", "기대승률")


# 원정 경기 기사에만 덧붙인다(평소 기사 요청의 토큰은 그대로)
AWAY_PROMPT = """[원정 경기: 입력에 away가 있을 때]
- 이 일정은 우리 클럽(clubName)이 다른 팀(away.opponentName)과 치르는 원정 경기다.
  클럽 안에서 팀을 나눈 자체 경기가 아니다. 우리 팀은 clubName, 상대는 away.opponentName으로 부르고 TEAM A처럼 쓰지 않는다.
- insights의 기록(통산 · 연속 출전 · 연승 · 연속 득점 · 같은 팀 전적 · 이정표 · 득점 경쟁)은
  모두 원정 경기만 따로 집계한 기록이다(facts.away = true).
  '원정 통산 10골', '원정 3개 일정 연속 출전'처럼 원정 기록임을 드러내고, 클럽 전체 기록처럼 쓰지 않는다.
- 상대 팀 선수 개인 기록은 없다. 상대의 골은 점수로만 다루고 상대 선수 이름 · 장면을 만들어내지 않는다.
- OPPONENT_RECORD는 이 상대와의 전적(우리 기준 승 · 무 · 패, 득점 · 실점)이다. firstMeeting이면 첫 맞대결이다.
  마감 기사에서 today로 시작하는 값은 오늘 결과, 나머지는 오늘을 포함한 통산이다.
- PRE_MATCH는 참가 선수(teams)와 상대 전적을, SESSION_RECAP은 sessionSummary(ourResult · matches)의
  우리 기준 결과와 득점 · 도움 선수를 중심으로 쓴다.
"""

REQUIRED_FACTS_PROMPT = """[관리자가 선택한 필수 사실]
- 입력의 requiredInsightIds는 반드시 기사에 포함할 insight의 id 목록이다. 선택 개수 제한은 없다.
- 선택된 각 insight의 선수·조합과 핵심 기록·수치·단위를 제목·요약·본문 중 적절한 곳에 실제 문장으로 빠짐없이 쓴다.
  usedInsightIds에 id만 넣고 기사에서 해당 사실을 생략해서는 안 된다.
- 이 필수 선택은 일반적인 소재 수, 선수별 소재 수, 다양성, 문단 수·분량 제한보다 우선한다.
  필요한 만큼 본문을 늘려도 되지만 사실의 정확성과 프리뷰·마감 기사 구분은 지킨다.
- requiredInsightIds의 모든 id를 usedInsightIds에도 넣는다. 선택되지 않은 사실도 필요하면 함께 쓸 수 있다.
- id나 내부 중요도 숫자를 기사 문장에 노출하지 않는다.
"""


class ArticleDraft(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=500)
    body: str = Field(min_length=1)
    usedInsightIds: list[int] = Field(default_factory=list)


class ArticleWriterError(Exception):
    pass


class NewsRequirementError(ArticleWriterError):
    """뉴스 없이 성공 처리하거나 기본형으로 숨기지 않을 실패."""
    pass


class ArticleWriter(Protocol):
    provider: str

    def write(self, payload: dict[str, Any], model: str,
              options: dict[str, Any] | None = None) -> tuple[ArticleDraft, dict[str, Any]]: ...


def required_insight_ids(payload: dict[str, Any]) -> list[int]:
    """필수 소재는 기사 생성 당시의 사실 안에서만 지정할 수 있다."""
    required = payload.get("requiredInsightIds", [])
    if not isinstance(required, list) or any(type(i) is not int or i <= 0 for i in required):
        raise ArticleWriterError("필수 사실 ID는 양의 정수 목록이어야 합니다.")
    required = list(dict.fromkeys(required))
    valid_ids = {i["id"] for i in payload.get("insights", [])}
    unknown = set(required) - valid_ids
    if unknown:
        raise ArticleWriterError(f"기사 원본에 없는 필수 사실 ID: {sorted(unknown)}")
    return required


def validate_draft(raw: dict[str, Any], payload: dict[str, Any], *, check_grounding: bool = True) -> ArticleDraft:
    required = required_insight_ids(payload)
    draft = ArticleDraft.model_validate(raw)
    text = f"{draft.title}\n{draft.summary}\n{draft.body}".lower()
    hit = [t for t in FORBIDDEN_TERMS if t in text]
    if hit:
        raise ArticleWriterError(f"기사에 내부 점수 용어가 포함됨: {hit}")
    valid_ids = {i["id"] for i in payload.get("insights", [])}
    if payload.get("articleSettings"):
        from app.integrations.openai.grounding import grounding_errors
        unknown = set(draft.usedInsightIds) - valid_ids
        if unknown:
            raise ArticleWriterError(f"원본에 없는 Insight ID: {sorted(unknown)}")
        errors = grounding_errors(raw, payload) if check_grounding else []
        if errors:
            raise ArticleWriterError(" / ".join(errors))
    draft.usedInsightIds = [i for i in dict.fromkeys(draft.usedInsightIds) if i in valid_ids]
    missing = set(required) - set(draft.usedInsightIds)
    if missing:
        raise ArticleWriterError(f"관리자가 선택한 필수 사실이 누락되었습니다: {sorted(missing)}")
    return draft


def validate_news_usage(raw, payload):
    news = {n['id']: n for n in payload.get('newsContext', [])}
    if not news:
        return
    ids = raw.get('usedNewsIds')
    if not isinstance(ids, list) or not ids or any(not isinstance(i, str) or i not in news for i in ids):
        raise NewsRequirementError('제공된 뉴스 1건 이상을 실제 본문에 연결하고 usedNewsIds에 해당 ID를 넣으세요.')
    body = re.sub(r'\s+', ' ', raw.get('body', ''))
    for nid in ids:
        n = news[nid]
        # ID/출처만 붙인 응답을 거부한다. 의미의 정확성을 완전히 판정하는 검사는 아니다.
        anchors = set(re.findall(r'[가-힣A-Za-z0-9]{2,}', n.get('title', '')))
        anchors -= {'뉴스', '오늘', '최근', '기자', '연합뉴스', 'SBS'}
        if n['source'] not in body or sum(token in body for token in anchors) < min(2, len(anchors)) or not anchors:
            raise NewsRequirementError(f'뉴스 {nid}의 출처와 구체적인 제목 속 인물·사건·기록을 본문에 실제로 사용하세요.')
    guide = payload.get('writingGuide') or {}
    if guide.get('leadNewsId'):
        lead_id = guide['leadNewsId']
        if lead_id not in ids or not set(guide['leadInsightIds']) & set(raw.get('usedInsightIds', [])):
            raise NewsRequirementError('writingGuide의 중심 뉴스와 연결된 선수 기록을 실제 사용하고 각 ID에 포함하세요.')
        paragraphs = [p.strip() for p in re.split(r'\n\s*\n', raw.get('body', '')) if p.strip()]
        if len(paragraphs) < 3:
            raise NewsRequirementError('본문을 빈 줄로 구분한 최소 3문단으로 구성하세요. 뉴스는 도입부에서 연결하세요.')
        n = news[lead_id]
        anchors = set(re.findall(r'[가-힣A-Za-z0-9]{2,}', n['title'])) - {'뉴스', '오늘', '최근', '기자', '연합뉴스', 'SBS'}
        if not any(n['source'] in p and sum(t in p for t in anchors) >= min(2, len(anchors))
                   and any(name in p for name in guide.get('leadNames', [])) for p in paragraphs[:2]):
            raise NewsRequirementError('뉴스를 끝에 덧붙이지 마세요. 첫 두 문단 중 한 문단 안에서 뉴스 출처·구체적인 사건과 연결 선수의 기록을 함께 전개하세요.')


class OpenAIArticleWriter:
    provider = "openai"

    def __init__(self) -> None:
        from openai import OpenAI

        if not settings.OPENAI_API_KEY:
            raise ArticleWriterError("OPENAI_API_KEY가 설정되지 않았습니다.")
        self.client = OpenAI(api_key=settings.OPENAI_API_KEY, timeout=settings.AI_TIMEOUT_SEC, max_retries=0)
        self.audit = None

    def write(self, payload: dict[str, Any], model: str,
              options: dict[str, Any] | None = None) -> tuple[ArticleDraft, dict[str, Any]]:
        """options: {"temperature": 0~2, "maxOutputTokens": 답변 최대 토큰}. 없으면 OpenAI 기본값."""
        required_insight_ids(payload)
        opts = options or {}
        params: dict[str, Any] = {}
        if opts.get("temperature") is not None:
            params["temperature"] = float(opts["temperature"])
        if opts.get("maxOutputTokens"):
            params["max_completion_tokens"] = int(opts["maxOutputTokens"])
        last_error: Exception | None = None
        for _ in range(settings.AI_MAX_RETRY + 1):
            try:
                resp = self._create(model, payload, params, last_error)
            except Exception as e:  # noqa: BLE001  일부 모델(추론형)은 temperature를 받지 않음 → 빼고 한 번 더
                if "temperature" in params and "temperature" in str(e).lower():
                    params.pop("temperature")
                    resp = self._create(model, payload, params, last_error)
                else:
                    raise
            try:
                choice = resp.choices[0]
                content = choice.message.content or ""
                if getattr(choice, "finish_reason", None) == "length":
                    raise ArticleWriterError("답변이 최대 길이에서 잘림(답변 최대 길이 설정을 늘리세요)")
                raw = json.loads(content)
                draft = validate_draft(raw, payload)
                validate_news_usage(raw, payload)
                if getattr(self, 'audit', None):
                    self.audit.finish(self._attempt_id, 'SUCCEEDED')
                return draft, raw
            except Exception as e:  # 잘림/스키마/금칙어 위반 → 재시도
                if getattr(self, 'audit', None):
                    self.audit.finish(self._attempt_id, 'INVALID', error=e)
                last_error = e
        if isinstance(last_error, NewsRequirementError):
            raise last_error
        raise ArticleWriterError(f"AI 응답 검증 실패: {last_error}")

    def _create(self, model: str, payload: dict[str, Any], params: dict[str, Any],
                last_error: Exception | None = None):
        # 전체 이정표는 서버 표시용 스냅샷이다. AI에는 기존 한도 안에서 고른 insights만 보내고,
        # 원본 payload는 유지해 기사 상세의 표가 이 스냅샷을 그대로 사용할 수 있게 한다.
        ai_payload = {key: value for key, value in payload.items() if key not in ("milestoneInsights", "newsCollection")}
        messages = [{"role": "system", "content": build_prompt(payload)}]
        if payload.get("away"):
            messages.append({"role": "system", "content": AWAY_PROMPT})
        if required_insight_ids(payload):
            messages.append({"role": "system", "content": REQUIRED_FACTS_PROMPT})
        if last_error is not None:
            messages.append({"role": "system", "content": f"이전 응답이 검증에 실패했습니다: {last_error}\n"
                             "오류를 수정해 기사를 다시 작성하세요. 필수 사실은 실제 기사 문장과 usedInsightIds 모두에 포함하세요."})
        messages.append({"role": "user", "content": json.dumps(ai_payload, ensure_ascii=False, default=str)})
        schema = deepcopy(ARTICLE_JSON_SCHEMA)
        if payload.get('newsContext'):
            schema['properties']['usedNewsIds'] = {'type': 'array', 'items': {'type': 'string'}}
            schema['required'].append('usedNewsIds')
            messages.insert(-1, {'role': 'system', 'content':
                '추가 출력 필드 usedNewsIds에 본문에 실제 사용한 뉴스 ID를 넣으세요. '
                '뉴스 최소 1건의 출처와 제목 속 구체적인 인물·사건·기록을 본문에 연결하세요. ID만 기입하면 검증 실패입니다.'})
        request = dict(model=model, messages=messages, response_format={
                "type": "json_schema",
                "json_schema": {"name": "clubwire_article", "strict": True, "schema": schema},
            }, **params)
        audit = getattr(self, 'audit', None)
        if audit:
            self._attempt_id = audit.start('OPENAI', request)
        try:
            resp = self.client.chat.completions.create(**request)
        except Exception as e:
            if audit:
                audit.finish(self._attempt_id, 'FAILED', response={
                    'errorType': type(e).__name__, 'httpStatus': getattr(e, 'status_code', None)}, error=e)
            raise
        if audit:
            usage = getattr(resp, 'usage', None)
            audit.finish(self._attempt_id, 'RECEIVED', response={
                'id': getattr(resp, 'id', None), 'model': getattr(resp, 'model', model),
                'usage': usage.model_dump() if usage is not None else None,
                'choices': [{'content': c.message.content, 'finishReason': getattr(c, 'finish_reason', None)}
                            for c in resp.choices]})
        return resp


def get_writer() -> ArticleWriter:
    if settings.ai_provider_resolved == "openai":
        return OpenAIArticleWriter()
    return template_writer()


def template_writer() -> ArticleWriter:
    """기본형 기사 작성기(키 없음 · AI 실패 시)."""
    from app.integrations.openai.template_writer import TemplateArticleWriter  # 순환 import 방지

    return TemplateArticleWriter()


def failure_reason(e: Exception) -> str:
    """AI 작성 실패 원인(관리자 화면 표시용 한 줄)."""
    name = type(e).__name__
    text = str(e)
    if name == "AuthenticationError" or "OPENAI_API_KEY" in text:
        return "AI 키 오류(키가 없거나 잘못됨)"
    if name == "RateLimitError" or "429" in text:
        if any(k in text for k in ("insufficient_quota", "credit_balance", "spend_limit", "usage_limit")):
            return "AI 크레딧 · 지출 한도 초과"
        return "AI 요청 한도 초과(잠시 후 다시 쓰기)"
    if name in ("APIConnectionError", "APITimeoutError") or "timed out" in text.lower():
        return "AI 연결 실패(네트워크 · 시간 초과)"
    if isinstance(e, ArticleWriterError):
        return text[:200]
    return f"AI 오류({name}): {text[:150]}"
