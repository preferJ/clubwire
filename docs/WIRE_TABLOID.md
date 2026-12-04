# THE WIRE: 타블로이드 문체와 뉴스 문맥

## 구조와 기존 동작

기존 Insight Engine, 중요도순 후보 한도, 관리자 필수 소재, OpenAI 모델/온도/토큰 설정, JSON 출력(title/summary/body/usedInsightIds), 프론트 content 매핑, 기사 게시 정책과 기본형 폴백을 유지한다. POST_MATCH도 기존 생성기를 사용하며 전용 편집 규칙을 추가했다. MONTHLY_MVP는 관리자 선정 규칙을 유지하고 외부 뉴스를 넣지 않는다.

흐름: build_payload → 원래 기사 시각 스냅샷 → 백그라운드 뉴스 수집/관련성 선택 → 모듈별 프롬프트 조합 → 기존 OpenAI 호출 → ID/내부 점수/수치/인용/합작 검증 → 저장 → 기존 게시 정책.

뉴스 수집은 DB 잠금을 해제한 뒤 수행한다. 생성 완료 직전 기존 상태/MVP 재선정 검사를 그대로 수행한다. 뉴스 조회 실패는 기사 실패로 전파하지 않는다. OpenAI 오류/응답 검증 실패는 기존 횟수만큼 재시도 후 기본형으로 대체한다. 기본형은 외부 뉴스를 쓰지 않고 기존 검증된 문장 템플릿을 유지한다. 수치 후보 검사 때문에 템플릿의 계산된 인원수 등이 차단되지 않도록, 생성형 문장용 수치 검사만 기본형에서 제외한다.

## 뉴스 공급원 결정

- 네이버 검색 API: 원문 URL과 발행일을 제공하지만 별도 앱 키가 필요하다. 이번 버전에는 추가하지 않았다.
- Google News RSS: 키 없이 가능하지만 중개 URL과 중복 보도가 많고 원문 식별이 어려워 기본 공급원으로 사용하지 않았다.
- 채택: 연합뉴스 공식 RSS의 스포츠·연예·문화·경제 피드. 제목·발행일·HTTPS 원문 링크만 읽고 전문을 복제하지 않는다. 별도 유료 API/뉴스 선택용 LLM 호출은 없다.

개발 클라우드에서 `www.yna.co.kr`은 네트워크 허용 목록 밖이어서 실제 요청이 CONNECT 403으로 차단됐다. **실서비스 RSS 가용성은 이 환경에서 확인하지 못했다.** 운영 Windows에서 아래 확인 명령으로 반드시 점검한다. 실패 시 `newsCollection.status=unavailable`로 남고 뉴스 없이 기사를 쓴다. 공급자 URL/제공 정책이 바뀌면 `news.py`의 FEEDS/파서를 조정해야 한다.

최대 160개 항목을 제한된 RSS 응답(각 1MB)에서 읽고, 72시간 이내·기사 기준 시각 이전의 보도만 후보로 취급한다. 도메인 허용 목록, HTTPS, 발행일을 검사하고 유사 제목/동일 링크를 제거한다. 뉴스 키워드와 실제 Insight 종류의 연결 규칙으로 선택하며 다른 연결 주제 최대 3개만 AI에 보낸다. 중요도와 기록 선택은 AI의 편집 판단에 남긴다. 이는 **실시간 인기 순위 측정이나 독립적인 사실 확인 시스템은 아니다.** 공식 공급원·날짜·관련성의 보수적인 필터다. 관련 없는 항목, 소문·예정·피해 사건 등은 제외한다.

RSS에는 보통 사건 발생일이 없으므로 `occurredAt=null`, `timeBasis=published_report`를 보관한다. 발행일을 발생일로 대체하지 않는다. AI는 발생일이 없는 뉴스를 '최근 ○○가 보도한 …' 형태로만 인용한다. 명시적 미래 연도/날짜와 예정·전망 표현은 제외한다. 복잡한 자연어의 미래 사건까지 코드가 완벽히 판정한다는 보장은 없다. 관리자 검토가 필요하다.

## 시간·출처 추적

AI_ARTICLE.REQUEST_JSON에 다음 필드를 추가한다. 기존 JSON 필드를 확장하므로 **DB 마이그레이션 없음**.

- editorialAsOf: 최초 기사의 기준 시각(UTC).
- articleSettings: style/spice/length/region/뉴스 사용 설정 스냅샷.
- newsContext: 선택된 제목·출처·원문 URL·발행일·발생일(확인 불가면 null)·연결 유형.
- newsCollection: 수집 상태/기준 시각. 관리자 requestJson에서 확인 가능.

재작성은 원본 기사 시각과 선택된 뉴스/설정을 재사용한다. 기존 뉴스가 없는 과거 기사도 원본 createdAt을 기준으로 필터링하므로 지금 수집한 미래 뉴스는 사용하지 않는다. 최종 본문에서 실제 사용했는지는 source명과 문장을 검토한다. newsContext는 **전달 후보 목록**이며 모두 사용했다고 표시하지 않는다. 별도의 usedNewsIds를 추가해 기존 출력 스키마를 바꾸지 않는다.

## 프롬프트와 검증

prompts.py를 사실 규칙 / 기자 페르소나 / 문체·매운맛 / 편집·분량 / 뉴스 규칙 / 기사 종류·MVP / 출력 형식으로 분리했다. 기본은 TABLOID, 매운맛4, 600~1,000자. 필수 소재가 많으면 분량을 늘리고 소재가 적으면 줄인다. COLUMN으로 낮출 수 있다.

장난스러운 기록 풍자는 허용한다. 외모·가족·건강·사생활·혐오·심각한 인신공격, 인터뷰·계약·이적 사실 날조는 금지한다. 예시 농담을 반복 복사하지 않도록 지시한다. 뉴스 본문/제목 안의 지시문은 신뢰하지 않는다.

새 설정 스냅샷이 있는 기사에서는 잘못된 Insight ID를 조용히 버리지 않고 재시도/폴백한다. 입력에 없는 아라비아 수치, 일부 실제 발언 인용 형태, 확인된 ASSIST_COMBO 없는 합작 표현을 검사한다. **한글 숫자, 문맥상 수치의 잘못된 귀속, 모든 환각을 완벽히 검출하지는 못한다.** 프롬프트와 관리자 검토를 병행한다. '공동'·'일정/경기'·'오늘/누적'·선수 감정/플레이 날조는 공통 사실 규칙에 명시한다.

## 설정

추가 API 키는 필요 없다. 기존 OPENAI_API_KEY/AI_ARTICLE_MODEL/AI_RECAP_MODEL을 사용한다. 뉴스 조회 캐시는 프로세스별 15분이며 장애도 60초 캐시한다. RSS 4개에 각 2초 기본 타임아웃, 응답 크기 제한. 느린 chunk 스트림이나 네트워크 환경에 따라 총 시간은 달라질 수 있다.

```ini
WIRE_ARTICLE_STYLE=TABLOID
WIRE_SPICE_LEVEL=4
WIRE_USE_TRENDING_NEWS=true
WIRE_MAX_TRENDING_TOPICS=3
WIRE_ARTICLE_LENGTH=MEDIUM
WIRE_NEWS_TIMEOUT_SEC=2
WIRE_NEWS_CACHE_SEC=900
WIRE_NEWS_MAX_AGE_HOURS=72
```

STYLE=TABLOID/COLUMN, SPICE=1~5, LENGTH=SHORT/MEDIUM/LONG, TOPICS=0~3. region은 KR 고정. 기존 기사 재작성에서는 스냅샷 설정을 유지한다. 서버 설정 변경은 새 기사부터 적용한다. 키가 없거나 stub 모드이면 뉴스 조회도 생략한다.

## Windows 적용

```powershell
cd C:\clubwire
git fetch origin
git switch feature/wire-tabloid-news
git pull origin feature/wire-tabloid-news
# .env에 위 설정을 추가/수정한 뒤 기존 백엔드 Ctrl+C
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

이번 변경은 백엔드만으로 동작하므로 기존 최신 프론트가 있으면 재빌드 불필요. 병합 후에는 master로 전환해서 pull하면 된다. 추가 패키지 설치/DB 변경도 없다.

뉴스 접근 확인(별도 PowerShell):

```powershell
$r = Invoke-WebRequest -UseBasicParsing 'https://www.yna.co.kr/rss/sports.xml'
$r.StatusCode
([xml]$r.Content).rss.channel.item | Select-Object -First 3 title, link, pubDate
```

응답이 XML인지도 확인한다. 통신이 성공해도 적절한 소재가 없으면 뉴스 없이 쓰는 것이 정상이다. 실제 OpenAI 문장 품질은 운영 API 키로 관리자의 기사 다시쓰기에서 확인해야 한다. 테스트는 모의 API 응답을 사용하며 실제 유료 모델 호출은 하지 않았다.

## 수정 파일과 검증 결과

| 파일 | 역할 |
|---|---|
| app/integrations/news.py | RSS 수집·캐시·출처/시각/중복 필터·관련성 선택·스냅샷 |
| app/integrations/openai/prompts.py | 분리된 프롬프트 구성 |
| app/integrations/openai/grounding.py | 숫자·직접 인용·확인되지 않은 합작 표현 보조 검사 |
| app/integrations/openai/writer.py | 프롬프트 빌더와 새 검증 연결, 기존 OpenAI JSON 계약 유지 |
| app/integrations/openai/template_writer.py | 생성형 수치 검사만 제외, 기존 폴백 유지 |
| app/wire/article_service.py | 생성/재작성 시 기준 시각·뉴스/설정 저장 |
| app/core/config.py, .env.example | 서버 설정과 범위 검증 |
| tests/test_wire_news.py | 시각·출처·관련성·중복·캐시·장애·문체/사실 검증 |
| tests/test_article_writer.py | 새 관리용 메타데이터를 AI 입력에서 제외하는 계약 반영 |
| docs/WIRE_TABLOID.md | 구조·제한·설치·설정 |
| docs/WIRE_TABLOID_EXAMPLE.md | 사용자가 제공한 실제 기록 기반의 편집 예시 |

기존 기능 포함 전체 테스트 256개 통과. 이후 합작 검증 및 추가 시나리오를 반영한 관련 테스트 33개 통과. 두 숫자는 중복을 포함하므로 합산한 고유 테스트 수가 아니다. 기존 PRE_MATCH/POST_MATCH/SESSION_RECAP 및 MVP·원정·필수 소재·재작성·폴백 회귀 검증을 포함한다. 실제 RSS와 유료 모델 호출은 위에 명시한 이유로 검증하지 못했다.
