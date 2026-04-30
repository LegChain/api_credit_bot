#!/bin/bash

# ----------------------------------------
# 인사 메시지 함수
# ----------------------------------------
message() {
    clear
    CYAN='\033[1;36m'
    YELLOW='\033[1;33m'
    GREEN='\033[1;32m'
    NC='\033[0m'

    echo -e "${CYAN}"
    cat <<'EOF'
   ██████╗██████╗ ███████╗██████╗ ██╗████████╗
  ██╔════╝██╔══██╗██╔════╝██╔══██╗██║╚══██╔══╝
  ██║     ██████╔╝█████╗  ██║  ██║██║   ██║
  ██║     ██╔══██╗██╔══╝  ██║  ██║██║   ██║
  ╚██████╗██║  ██║███████╗██████╔╝██║   ██║
   ╚═════╝╚═╝  ╚═╝╚══════╝╚═════╝ ╚═╝   ╚═╝
EOF
    echo -e "${NC}"

    echo -e "${YELLOW}"
    cat <<EOF
  |￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣|
  |   💰 API Credit Discord 알림 봇            |
  |   🔔 매시간 ElevenLabs & OpenAI 비용 체크! |
  |＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿|
                     \ (•◡•) /
                      \ 💸 /
                        ——
                       |   |
                       |_  |_
EOF
    echo -e "${NC}"
}

# ----------------------------------------
# 메인
# ----------------------------------------
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PIDFILE="$SCRIPT_DIR/.bot.pid"
LOGFILE="$SCRIPT_DIR/logs/credit_bot.log"

RED='\033[1;31m'
GREEN='\033[1;32m'
YELLOW='\033[1;33m'
CYAN='\033[1;36m'
NC='\033[0m'

message

# 이미 실행 중인지 확인
if [ -f "$PIDFILE" ]; then
    OLD_PID=$(cat "$PIDFILE")
    if kill -0 "$OLD_PID" 2>/dev/null; then
        echo -e "${RED}[WARNING]${NC} 이미 실행 중입니다 (PID: $OLD_PID)"
        echo -e "${YELLOW}[INFO]${NC}    종료하려면: ./stop.sh"
        exit 1
    else
        echo -e "${YELLOW}[INFO]${NC}    이전 PID 파일 정리"
        rm -f "$PIDFILE"
    fi
fi

# logs 디렉토리 생성 및 로그 초기화
mkdir -p "$SCRIPT_DIR/logs"
> "$LOGFILE"

# 가상환경 활성화
source "$SCRIPT_DIR/.venv/bin/activate"

# 백그라운드 실행 (프로세스명: credit_bot)
cd "$SCRIPT_DIR"
nohup python3 main.py >> "$LOGFILE" 2>&1 &
BOT_PID=$!
echo "$BOT_PID" > "$PIDFILE"

echo ""
echo -e "${GREEN}[OK]${NC}      Credit Bot 시작됨 (PID: $BOT_PID)"
echo -e "${CYAN}[INFO]${NC}    로그: tail -f $LOGFILE"
echo -e "${CYAN}[INFO]${NC}    종료: ./stop.sh"
echo ""
