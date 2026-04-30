#!/bin/bash

# ----------------------------------------
# Credit Bot 종료 스크립트
# ----------------------------------------

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PIDFILE="$SCRIPT_DIR/.bot.pid"

RED='\033[1;31m'
GREEN='\033[1;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

# PID 파일 확인
if [ ! -f "$PIDFILE" ]; then
    echo -e "${YELLOW}[INFO]${NC} PID 파일이 없습니다."
    # ps에서 프로세스명으로 직접 찾기
    PIDS=$(pgrep -f "credit_bot" 2>/dev/null)
    if [ -n "$PIDS" ]; then
        echo -e "${YELLOW}[INFO]${NC} 실행 중인 credit_bot 프로세스 발견: $PIDS"
        kill $PIDS 2>/dev/null
        sleep 2
        echo -e "${GREEN}[OK]${NC}   Credit Bot 종료 완료"
    else
        echo -e "${YELLOW}[INFO]${NC} Credit Bot이 실행 중이 아닙니다."
    fi
    exit 0
fi

PID=$(cat "$PIDFILE")

if kill -0 "$PID" 2>/dev/null; then
    echo -e "${YELLOW}[INFO]${NC} Credit Bot 종료 중... (PID: $PID)"
    kill "$PID"
    sleep 2

    # 아직 살아있으면 강제 종료
    if kill -0 "$PID" 2>/dev/null; then
        echo -e "${RED}[WARN]${NC} 강제 종료합니다..."
        kill -9 "$PID"
    fi

    rm -f "$PIDFILE"
    echo -e "${GREEN}[OK]${NC}   Credit Bot 종료 완료"
else
    echo -e "${YELLOW}[INFO]${NC} 프로세스가 이미 종료되어 있습니다."
    rm -f "$PIDFILE"
fi
