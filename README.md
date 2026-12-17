# COXNEWS Global News Bot

콕스뉴스 외신 뉴스 전용 텔레그램 봇입니다. RSS를 수집하고, 중복을 줄인 뒤 한국어 번역과 원문 링크를 전송합니다.

## 기능
- 매일 08:00 / 20:00 KST 자동 수집
- `/now` 명령을 통한 수동 수집 (GitHub Actions 폴링 주기에 따라 지연될 수 있음)
- `/start`, `/help`
- RSS 소스별 수집 및 URL 중복 제거
- 최근 14일 발송 이력 관리
- 한국어 번역은 Google의 공개 웹 번역 엔드포인트를 best-effort로 사용합니다. 공식 API가 아니므로 속도 제한 또는 동작 변경이 발생할 수 있으며, 실패하면 원문이 표시됩니다.

## GitHub 설정

Repository > Settings > Secrets and variables > Actions > New repository secret 에 아래 두 항목을 등록합니다.

- `TELEGRAM_BOT_TOKEN`: BotFather에서 발급한 토큰
- `TELEGRAM_CHAT_ID`: 봇이 메시지를 보낼 개인 또는 그룹 채팅 ID

토큰을 코드, README, 이슈, 커밋에 절대 입력하지 마세요.

## 텔레그램 연결
1. 텔레그램에서 `@coxnews_global_news_bot`을 열고 Start를 누릅니다.
2. 봇에게 `/start`를 보냅니다.
3. 봇을 개인 대화로 사용할 경우 chat ID를 확인해 `TELEGRAM_CHAT_ID`에 등록합니다.
4. 그룹에서 사용하려면 봇을 그룹에 추가하고 해당 그룹 chat ID를 등록합니다.

## 실행
Actions 탭에서 `COXNEWS Global News` 워크플로를 선택하고 `Run workflow`를 누릅니다.
`task`를 선택할 수 있습니다: `now`, `morning`, `evening`, `poll`.

## 운영상 유의사항
- GitHub Actions의 예약 실행은 정확히 정각에 시작된다고 보장되지 않습니다.
- `/now`는 5분 간격으로 명령을 확인하므로 즉시 응답하지 않을 수 있습니다.
- 공개 저장소는 일정 기간 활동이 없으면 예약 워크플로가 비활성화될 수 있습니다. Actions 탭에서 주기적으로 상태를 확인하세요.
- 무료 사용량 및 GitHub 정책은 변경될 수 있습니다.
- RSS 주소 및 제공 범위는 언론사 정책에 따라 변경될 수 있습니다.
- 기사의 전체 본문을 복제하지 않고 RSS 제목·요약 및 원문 링크를 사용합니다.
