# 프리뷰 가십 기사 (wire_prompt_v14)

> v14 당시 동작 설명입니다. 재작성 시각/뉴스 보존 정책은 v15에서 변경되었습니다. 현재 동작은 [최신 뉴스 재작성](WIRE_LATEST_NEWS_REWRITE.md)을 참고하세요.

## 변경
- 기존 가십 문체(v13)를 포함하며, PRE_MATCH에만 전용 편집 규칙을 추가한다.
- 관련 뉴스가 있으면 1건의 확인 사실·출처를 도입/첫 두 문단에 넣고, 맞대결·기록 도전·데뷔와 연결하도록 지시한다.
- 아직 치르지 않은 일정의 결과는 단정하지 않는다. 서로 다른 상대 전적을 하나로 합치지 않는다.
- 첫 출전 Insight에 데뷔 뉴스를 매칭한다. 출처·시점·관련성 필터는 유지한다.
- 뉴스 목록이 비어 있던 프리뷰의 다시 쓰기는 수집을 재시도한다. 최초 기사 생성 시각 이전 보도만 허용한다.
- 기존 뉴스가 있으면 그대로 재사용한다. 기존 articleSettings도 보존하므로 해당 기사의 useTrendingNews=false는 다시 쓰기로 변경되지 않는다.
- 뉴스 장애/무관한 뉴스/뉴스 비활성/기본형 작성기에서는 실제 뉴스를 만들어내지 않는다. 프롬프트는 확률적 지시이므로 뉴스 사용을 강제 검증하지 않는다.

## 기본 설정 (서버 .env가 우선)
```
WIRE_ARTICLE_STYLE=TABLOID
WIRE_SPICE_LEVEL=4
WIRE_USE_TRENDING_NEWS=true
WIRE_MAX_TRENDING_TOPICS=3
WIRE_ARTICLE_LENGTH=MEDIUM
WIRE_NEWS_TIMEOUT_SEC=2
WIRE_NEWS_CACHE_SEC=900
WIRE_NEWS_MAX_AGE_HOURS=72
```
뉴스 출처: 연합뉴스 스포츠·연예·문화·경제 RSS. 제목 기반 사실을 제공하며 전문 검색은 하지 않는다.
프리뷰 모델은 AI_ARTICLE_MODEL, 마감/MVP 모델은 AI_RECAP_MODEL. 코드 기본값은 둘 다 gpt-4.1-mini이며 배포 서버 설정은 별도다.
본문 기본 분량 600~1,000자. WIRE_MAX_INSIGHTS 기본값 15, AI_TEMPERATURE 0.7, AI_MAX_OUTPUT_TOKENS 2000은 팀별 SYSTEM_CONFIG 설정이다.

## 실제 기사 진단 (조회 전용)
```sql
SELECT a.ARTICLE_ID, a.TITLE, a.MODEL_NAME, a.PROMPT_VERSION, a.STATUS,
       JSON_EXTRACT(a.REQUEST_JSON, '$.articleSettings') AS ARTICLE_SETTINGS,
       JSON_EXTRACT(a.REQUEST_JSON, '$.newsCollection') AS NEWS_COLLECTION,
       JSON_LENGTH(JSON_EXTRACT(a.REQUEST_JSON, '$.newsContext')) AS NEWS_COUNT,
       JSON_EXTRACT(a.REQUEST_JSON, '$.newsContext') AS NEWS_CONTEXT,
       a.ERROR_MESSAGE
FROM AI_ARTICLE a JOIN CLUB c ON c.CLUB_ID = a.CLUB_ID
WHERE c.CLUB_SLUG = 'ypr' AND a.ARTICLE_TYPE = 'PRE_MATCH'
ORDER BY a.ARTICLE_ID DESC LIMIT 3;
```
- unavailable: 뉴스 요청 실패. no_relevant_news: 수집했지만 필터 통과 뉴스 없음.
- disabled: 뉴스 비활성 또는 최대 건수 0. template_mode: 기본형 작성기.
- MODEL_NAME=template 및 ERROR_MESSAGE: AI 실패/비활성으로 기본형 대체.
- 예전 프롬프트 버전이면 배포 여부와 기사 생성 시점을 확인한다.

## 적용
백엔드를 새 코드로 교체하고 재시작한 뒤 관리자에서 다시 쓰기를 요청한다. DB 마이그레이션/프론트 빌드는 필요 없다.
이미 저장된 본문은 자동 변경하지 않는다. 원래 시각 이전 뉴스를 현재 RSS에서 찾지 못하면 다시 쓰기에도 뉴스가 없을 수 있다.
배포 서버의 실제 RSS/OpenAI 응답과 문체 품질은 실기사로 확인해야 한다.
