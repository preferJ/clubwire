# 선수 목록 정렬

선수단, 일정 생성/참석자 수정, 일정 참석 예정 명단, 멤버 관리(삭제 목록 포함), 카카오 계정 선수 선택, 늦게 온 선수 추가, 골/도움 선수 선택, 경기 출전 명단 수정에 공통 정렬을 적용합니다.

- 기본: 이름 가나다순. 등번호순/나이순 버튼과 방향 전환 버튼 제공.
- 등번호는 숫자순(0번 포함), 나이는 출생연도 기준으로 많은 순/어린 순.
- 등번호·출생연도 미입력은 양방향 모두 마지막. 동률은 이름, 같은 이름은 선수 ID로 정렬.
- 정렬은 표시 순서만 변경. 참석 체크, 득점자 선택, 실제 팀 배정 및 경기 기록은 유지.
- 성적/MVP 순위와 확정 팀 배치 화면은 기존 의미 있는 순서를 유지.
- DB 변경 없음. 통계 API에 기존 선수 프로필의 birthYear를 추가해 선수단에서 나이순 정렬 지원.

검증:
```sh
frontend/node_modules/.bin/tsc frontend/tests/memberSort.test.ts --outDir /tmp/clubwire-sort-tests --module commonjs --target ES2020 --skipLibCheck
node /tmp/clubwire-sort-tests/tests/memberSort.test.js
npm --prefix frontend run build
```
