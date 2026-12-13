# 기사 요청 로그와 뉴스 사용 검증 (wire_prompt_v16)

## DB / 조회
`alembic upgrade head`로 `0017`의 `AI_GENERATION_LOG`를 생성한다.

- NEWS: 수집 요청 옵션, 출처별 URL/HTTP 상태/오류 유형/소요 시간/수집 수, 캐시 여부, 시점 필터 통과 수, 최종 선택 뉴스.
- OPENAI: 호출 직전에 실제 SDK에 넘기는 model/messages(시스템 프롬프트와 사용자 입력 전문)/response_format/temperature/max_completion_tokens를 저장한다.
- 호출 후 응답 본문, 종료 이유, 모델/응답 ID, 제공되는 토큰 사용량을 저장한다. 검증 실패와 temperature 제거 재시도도 별도 행으로 남긴다.
- 상태: REQUESTED → RECEIVED → SUCCEEDED 또는 INVALID. HTTP 실패는 FAILED. 뉴스가 없으면 NEWS 행은 EMPTY다.
- 키·인증 헤더·숨겨진 추론 내용은 기록하지 않는다. 오류 문자열의 설정된 API 키와 sk- 토큰은 마스킹한다.
- SDK의 내부 자동 재시도는 끄고 기존 애플리케이션의 검증/temperature 재시도를 기록한다. 따라서 로그 한 건은 SDK 호출 한 건이다.
- 응답 도착 전 프로세스가 중단되면 REQUESTED 행이 남아 시도 여부를 확인할 수 있다. 기사 삭제 시 로그도 FK CASCADE로 삭제된다.
- 기능 적용 전 기사의 과거 요청 전문은 소급 복원할 수 없다. 다시 쓰기로 새 기사 버전을 만들어야 한다.

관리자 기사 상세에서 **AI 요청·뉴스 수집 로그 보기**를 누르면 요청/응답 전문을 열 수 있다.
`GET /api/clubs/{slug}/articles/{articleId}/generation-logs`는 해당 팀 관리자만 접근 가능하다. 공개 기사 응답에 로그를 포함하지 않는다.

```sql
SELECT l.LOG_ID, l.ARTICLE_ID, l.STAGE, l.STATUS,
       l.REQUEST_JSON, l.RESPONSE_JSON, l.ERROR_MESSAGE,
       l.CREATED_AT, l.UPDATED_AT
FROM AI_GENERATION_LOG l
JOIN AI_ARTICLE a ON a.ARTICLE_ID = l.ARTICLE_ID
JOIN CLUB c ON c.CLUB_ID = a.CLUB_ID
WHERE c.CLUB_SLUG = 'ypr'
ORDER BY l.LOG_ID DESC
LIMIT 20;
```

## 뉴스 수집 / 실패 정책
- 연합뉴스 스포츠·연예·문화·경제에 SBS 스포츠 RSS를 보완한다. 정해진 HTTPS 출처만 허용한다.
- 같은 언론사의 허용 호스트로 가는 HTTPS 리다이렉트만 최대 2번 따라간다. 임의 호스트/로컬 주소 리다이렉트는 거부한다.
- 반전·반등·통산·기록 돌파·영입 등의 연결 키워드를 확장한다. 관련 없는 뉴스를 무조건 끼워 넣지는 않는다.
- 프리뷰·마감기사 다시 쓰기는 v15처럼 캐시를 우회하고 요청 시점의 최근 뉴스를 다시 수집한다.
- 뉴스 사용이 켜진 OpenAI 프리뷰·마감기사에서 뉴스가 없으면 AI 호출 전에 FAILED로 표시한다. 기본형 기사를 조용히 대신 생성하지 않는다.
- 뉴스를 전달하면 응답에 usedNewsIds를 요구한다. 유효 ID, 본문의 출처명, 해당 뉴스 제목의 구체 단어 최소 2개(단어가 1개면 1개) 포함 여부를 검사한다.
- 뉴스 사용 검증 실패는 오류를 다음 요청에 전달해 재시도한다. 재시도 후 실패해도 FAILED이며 게시할 수 없다. 해당 모드의 다른 AI 오류도 FAILED로 표시한다.
- 이것은 뉴스 생략을 잡는 기계적 검사이며, 문장 의미 전체의 사실성·뉴스와 경기의 자연스러운 연결을 완벽하게 판정하지는 않는다. 관리자 검토가 여전히 필요하다.
- 명시적으로 뉴스를 끈 신규 생성 / 기본형 작성 모드 / 다른 기사 유형의 기존 동작은 유지한다.

## 적용
1. master 업데이트
2. 백엔드 중지 후 `alembic upgrade head`
3. `npm --prefix frontend run build`
4. 백엔드 재시작 후 관리자에서 다시 쓰기

이 개발 환경의 실제 RSS 요청은 ProxyError로 차단됐다. 실제 뉴스 수집 성공이나 라이브 OpenAI 문체 품질을 확인했다고 주장하지 않는다. 배포 서버의 개별 출처 응답은 새 NEWS 로그로 확인한다. 테스트는 모의 HTTP 응답과 별도 MySQL DB를 사용한다.
