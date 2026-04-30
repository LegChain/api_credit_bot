# API Credit Discord Bot

ElevenLabs & OpenAI의 API 사용량/크레딧을 주기적으로 조회하여
**Discord 채널 알림 + 크레딧 부족 시 이메일 알림**을 자동으로 보내주는 봇입니다.

---

## 알림 예시

### Discord

```
[API Credit Report] 2026-04-23
──────────────────────────
ElevenLabs
  플랜: pro
  사용량: 349,892 / 500,000 (70.0%)
  잔여: 150,108 characters
  청구 예정: $108.90
  리셋: 2026-04-23 09:00:00

OpenAI
  잔여 크레딧: $46.46
  총 크레딧:   $50.00  (마지막 충전: 04-21 09:46, +$50.00)
  사용 금액:   $3.54
```

> 크레딧이 임계값 이하이면 embed 색상이 빨간색으로 변경됩니다.

### 이메일 (크레딧 부족 시)

```
제목: [긴급] OpenAI 크레딧 $8.50 남음 — 지금 충전하세요

⚠️ OpenAI API 크레딧이 임계값 이하로 떨어졌습니다.
서비스 중단 전에 충전을 완료해주세요.

잔여 크레딧:  $8.50
마지막 충전:  04-21 09:46  (+$50.00)
사용 금액:    $41.50

▶ 충전하기: https://platform.openai.com/settings/organization/billing
```

---

## 프로젝트 구조

```
API_CREDIT_DISCORD/
├── main.py              # 메인 봇 스크립트 (스케줄러 + API 서버)
├── config.py            # 스케줄 설정 & 환경 변수 로드
├── requirements.txt     # Python 패키지 목록
├── .env.example         # 환경 변수 템플릿 (가이드용)
├── .env                 # 실제 API 키 (git 무시)
├── start.sh             # 봇 시작 스크립트
├── stop.sh              # 봇 종료 스크립트
├── data/
│   └── openai_topup.json  # OpenAI 충전 기록 (자동 생성)
└── logs/
    └── credit_bot.log   # 로그 파일 (자동 생성, 매일 초기화)
```

---

## 설치

### 1. 소스코드 받기
```bash
git clone http://cloud.ai-connect.kr:3000/chlwodud0327/API_CREDIT_BOT.git
cd API_CREDIT_BOT
```

### 2. 환경 변수 설정
```bash
cp .env.example .env
vi .env
```

```env
# API Keys
ELEVEN_API_KEY=sk_여기에_ElevenLabs_API키_입력
OPENAI_ADMIN_KEY=sk-admin-여기에_OpenAI_Admin키_입력
DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/여기에_웹훅URL_입력

# Gmail SMTP (이메일 알림용)
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_SSL=false
SMTP_USER=보내는Gmail주소@gmail.com
SMTP_PASSWORD=Gmail_App_Password_16자리

# 수신자 추가는 쉼표로 구분
ALERT_EMAIL=받는사람1@example.com,받는사람2@example.com

# 크레딧이 이 값($) 이하이면 이메일 알림 발송
CREDIT_ALERT_THRESHOLD=10.0
```

> - OpenAI Admin Key: https://platform.openai.com → Settings → Admin Keys
> - Gmail App Password: https://myaccount.google.com/apppasswords (2단계 인증 필요)

### 3. 패키지 설치
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 4. 첫 실행 전 — OpenAI 충전 기록 등록 (최초 1회)
```bash
# 봇 실행 (스케줄러 + API 서버 포트 5050 동시 시작)
./start.sh

# 첫 충전 기록 등록 (잔액 0에서 충전한 경우 remaining_before 생략)
curl -X POST http://localhost:5050/topup \
  -H "Content-Type: application/json" \
  -d '{"at": "2026-04-21T09:46:00+09:00", "amount": 50.00}'
```

---

## 실행

```bash
./start.sh        # 백그라운드 시작
./stop.sh         # 종료
```

```bash
# 즉시 1회 실행 (테스트)
python main.py --now

# 이메일 + Discord 알림 강제 발송 테스트
python main.py --test-alert

# 로그 확인
tail -f logs/credit_bot.log
```

---

## 충전 기록 API (포트 5050)

봇 실행 시 자동으로 HTTP 서버가 함께 뜹니다.

### 충전 등록
```bash
# 최초 등록 (잔액 0에서 충전)
curl -X POST http://localhost:5050/topup \
  -H "Content-Type: application/json" \
  -d '{"at": "2026-04-21T09:46:00+09:00", "amount": 50.00}'

# 이후 충전 (직전 잔액은 서버가 자동 계산 — 늦게 등록해도 OK)
curl -X POST http://localhost:5050/topup \
  -H "Content-Type: application/json" \
  -d '{"at": "2026-05-20T09:00:00+09:00", "amount": 50.00}'
```

> 충전 시각보다 늦게 등록해도 서버가 Usage API로 해당 구간 사용량을 소급 계산합니다.

### 현재 잔액 조회
```bash
curl http://localhost:5050/status
```

### 충전 이력 조회
```bash
curl http://localhost:5050/topup/history
```

---

## 스케줄

| 구분 | 시각 (KST) |
|------|-----------|
| 평일 (월~금) | 자정(00:00) + 07:00 ~ 23:00 매시 정각 |
| 주말 (토~일) | 00:00, 12:00 |

`config.py`의 `SCHEDULE_INTERVAL_MINUTES`를 1 이상으로 설정하면 N분 간격 테스트 모드로 실행됩니다.

---

## 의존성

| 패키지 | 용도 |
|--------|------|
| `requests` | API 호출 (ElevenLabs, OpenAI, Discord) |
| `apscheduler` | 주기적 작업 스케줄링 |
| `flask` | 충전 기록 등록 HTTP API 서버 |
| `setproctitle` | 프로세스 이름 설정 (`credit_bot`) |
| `python-dotenv` | `.env` 파일 환경 변수 로드 |
