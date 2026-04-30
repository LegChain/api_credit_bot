# ============================================================
# 환경 변수 로드 (.env 파일에서 읽어옴)
# ============================================================
import os
from dotenv import load_dotenv

load_dotenv()

# ============================================================
# API Keys
# ============================================================

# ElevenLabs API Key (https://elevenlabs.io → Profile → API Key)
ELEVEN_API_KEY = os.getenv("ELEVEN_API_KEY", "")

# OpenAI Admin Key (https://platform.openai.com → Settings → Admin Keys)
OPENAI_ADMIN_KEY = os.getenv("OPENAI_ADMIN_KEY", "")

# ============================================================
# Discord Webhook
# ============================================================

# Discord Webhook URL (채널 설정 → 연동 → 웹후크 → URL 복사)
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "")

# ============================================================
# 스케줄 설정 (KST 기준)
# ============================================================

# 평일(월~금): 오전 7시 ~ 오후 11시 매시 정각 + 자정(0시)
SCHEDULE_TIMES_WEEKDAY = [(h, 0) for h in [0] + list(range(7, 24))]

# 주말(토~일): 낮 12시, 자정(0시)
SCHEDULE_TIMES_WEEKEND = [(0, 0), (12, 0)]

# 테스트용 반복 주기 (분 단위)
# - 0 이면 위 스케줄 기반 cron 모드
# - 1 이상이면 N분마다 반복 실행 (테스트용)
SCHEDULE_INTERVAL_MINUTES = 0

# ============================================================
# API 서버 설정
# ============================================================

# 충전 등록 API 서버 포트
API_SERVER_PORT = int(os.getenv("API_SERVER_PORT", "5050"))

# ============================================================
# 이메일 알림 설정 (크레딧 부족 시)
# ============================================================

SMTP_HOST     = os.getenv("SMTP_HOST", "")
SMTP_PORT     = int(os.getenv("SMTP_PORT", "587"))
SMTP_SSL      = os.getenv("SMTP_SSL", "false").lower() == "true"  # True=SSL(465), False=STARTTLS(587)
SMTP_USER     = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
# 쉼표로 여러 주소 지정 가능 (예: "a@example.com,b@example.com")
ALERT_EMAILS  = [e.strip() for e in os.getenv("ALERT_EMAIL", "chlwodud0327@ai-connect.kr").split(",") if e.strip()]

# 이메일 알림 임계값 ($) — 잔여 크레딧이 이 값 이하이면 알림 발송
CREDIT_ALERT_THRESHOLD = float(os.getenv("CREDIT_ALERT_THRESHOLD", "5.0"))
