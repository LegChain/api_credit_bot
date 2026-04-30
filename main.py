"""
API Credit Discord 알림 봇 (credit_bot)

ElevenLabs, OpenAI의 API 사용량/비용을 주기적으로 조회하여
Discord Webhook을 통해 알림을 전송하는 스크립트.

사용법:
    python main.py          # 스케줄러 모드 + API 서버 동시 실행
    python main.py --now    # 즉시 1회 실행 후 종료
"""

import argparse
import json
import logging
import logging.handlers
import os
import smtplib
import ssl
import threading
from datetime import datetime, timezone, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import requests
import setproctitle
from apscheduler.schedulers.blocking import BlockingScheduler
from flask import Flask, jsonify, request

from config import (
    ELEVEN_API_KEY, OPENAI_ADMIN_KEY, DISCORD_WEBHOOK_URL,
    SCHEDULE_TIMES_WEEKDAY, SCHEDULE_TIMES_WEEKEND, SCHEDULE_INTERVAL_MINUTES, API_SERVER_PORT,
    SMTP_HOST, SMTP_PORT, SMTP_SSL, SMTP_USER, SMTP_PASSWORD,
    ALERT_EMAILS, CREDIT_ALERT_THRESHOLD,
)

# ============================================================
# 로그 설정
# ============================================================
LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
os.makedirs(LOG_DIR, exist_ok=True)

LOG_FILE = os.path.join(LOG_DIR, "credit_bot.log")

file_handler = logging.handlers.TimedRotatingFileHandler(
    LOG_FILE, when="midnight", backupCount=0, encoding="utf-8",
)
file_handler.namer = lambda name: name

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[file_handler, logging.StreamHandler()],
)

# Flask 내부 로그 레벨 낮춤 (access log 억제)
logging.getLogger("werkzeug").setLevel(logging.WARNING)

# 한국 표준시 (UTC+9)
KST = timezone(timedelta(hours=9))

# ============================================================
# 충전 기록 저장소
# data/openai_topup.json 구조:
# {
#   "records": [
#     {
#       "at": "2026-04-21T09:46:00+09:00",  # 충전 일시 (ISO 8601)
#       "amount": 50.0,                       # 충전 금액 ($)
#       "remaining_before": 0.0,              # 충전 직전 잔액 ($)
#       "total_balance": 50.0                 # 충전 후 총잔액 ($)
#     }
#   ]
# }
# ============================================================
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
TOPUP_FILE = os.path.join(DATA_DIR, "openai_topup.json")


def load_topup_records():
    """충전 기록 파일 로드"""
    if not os.path.exists(TOPUP_FILE):
        return []
    with open(TOPUP_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("records", [])


def save_topup_records(records):
    """충전 기록 파일 저장"""
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(TOPUP_FILE, "w", encoding="utf-8") as f:
        json.dump({"records": records}, f, ensure_ascii=False, indent=2)


# ============================================================
# ElevenLabs API 조회
# ============================================================

def get_elevenlabs_info():
    """ElevenLabs 구독 정보 조회"""
    url = "https://api.elevenlabs.io/v1/user/subscription"
    headers = {"xi-api-key": ELEVEN_API_KEY}
    resp = requests.get(url, headers=headers, timeout=10)
    resp.raise_for_status()
    data = resp.json()

    character_count = data["character_count"]
    character_limit = data["character_limit"]
    remaining = character_limit - character_count
    usage_pct = (character_count / character_limit * 100) if character_limit > 0 else 0

    next_reset = data.get("next_character_count_reset_unix")
    reset_str = (
        datetime.fromtimestamp(next_reset, tz=KST).strftime("%Y-%m-%d %H:%M:%S")
        if next_reset else "N/A"
    )
    tier = data.get("tier", "unknown")

    next_invoice = data.get("next_invoice", {})
    amount_due = next_invoice.get("amount_due_cents", 0) / 100

    return {
        "tier": tier,
        "used": character_count,
        "limit": character_limit,
        "remaining": remaining,
        "usage_pct": usage_pct,
        "reset": reset_str,
        "amount_due": amount_due,
    }


# ============================================================
# OpenAI 모델별 가격표 (USD per 1M tokens)
# ============================================================

OPENAI_COMPLETION_PRICING = {
    "gpt-4o": (2.50, 10.00, 1.25),
    "gpt-4o-2024-05-13": (5.00, 15.00, 2.50),
    "gpt-4o-2024-08-06": (2.50, 10.00, 1.25),
    "gpt-4o-2024-11-20": (2.50, 10.00, 1.25),
    "chatgpt-4o-latest": (5.00, 15.00, 2.50),
    "gpt-4o-mini": (0.15, 0.60, 0.075),
    "gpt-4o-mini-2024-07-18": (0.15, 0.60, 0.075),
    "gpt-4-turbo": (10.00, 30.00, 5.00),
    "gpt-4-turbo-2024-04-09": (10.00, 30.00, 5.00),
    "gpt-4": (30.00, 60.00, 15.00),
    "gpt-4-0613": (30.00, 60.00, 15.00),
    "gpt-3.5-turbo": (0.50, 1.50, 0.25),
    "gpt-3.5-turbo-0125": (0.50, 1.50, 0.25),
    "o1": (15.00, 60.00, 7.50),
    "o1-2024-12-17": (15.00, 60.00, 7.50),
    "o1-mini": (3.00, 12.00, 1.50),
    "o1-mini-2024-09-12": (3.00, 12.00, 1.50),
    "o1-preview": (15.00, 60.00, 7.50),
    "o1-preview-2024-09-12": (15.00, 60.00, 7.50),
    "o3-mini": (1.10, 4.40, 0.55),
    "o3-mini-2025-01-31": (1.10, 4.40, 0.55),
}
DEFAULT_COMPLETION_PRICING = (2.50, 10.00, 1.25)

OPENAI_EMBEDDING_PRICING = {
    "text-embedding-3-small": 0.02,
    "text-embedding-3-large": 0.13,
    "text-embedding-ada-002": 0.10,
}
DEFAULT_EMBEDDING_PRICING = 0.13


def _get_completion_pricing(model):
    if model in OPENAI_COMPLETION_PRICING:
        return OPENAI_COMPLETION_PRICING[model]
    base = model.rsplit("-202", 1)[0] if "-202" in model else model
    if base in OPENAI_COMPLETION_PRICING:
        return OPENAI_COMPLETION_PRICING[base]
    logging.warning(f"가격표에 없는 모델 '{model}', 기본 가격(gpt-4o) 적용")
    return DEFAULT_COMPLETION_PRICING


def _get_embedding_pricing(model):
    if model in OPENAI_EMBEDDING_PRICING:
        return OPENAI_EMBEDDING_PRICING[model]
    logging.warning(f"가격표에 없는 임베딩 모델 '{model}', 기본 가격 적용")
    return DEFAULT_EMBEDDING_PRICING


def _openai_api_get(url, params):
    """OpenAI API GET 요청 (타임아웃 재시도 포함)"""
    headers = {"Authorization": f"Bearer {OPENAI_ADMIN_KEY}"}
    for attempt in range(3):
        try:
            resp = requests.get(url, headers=headers, params=params, timeout=60)
            resp.raise_for_status()
            return resp.json()
        except requests.exceptions.Timeout:
            if attempt < 2:
                logging.warning(f"OpenAI API 타임아웃, 재시도 ({attempt + 1}/2)")
            else:
                raise


def _fetch_usage_buckets(endpoint, start_ts, end_ts):
    """OpenAI Usage API에서 모든 페이지의 버킷 조회 (모델별 그룹)"""
    url = f"https://api.openai.com/v1/organization/usage/{endpoint}"
    all_buckets = []
    page = None

    while True:
        params = [
            ("start_time", start_ts),
            ("end_time", end_ts),
            ("bucket_width", "1d"),
            ("group_by[]", "model"),
            ("limit", 31),
        ]
        if page:
            params.append(("page", page))

        data = _openai_api_get(url, params)
        all_buckets.extend(data.get("data", []))

        if data.get("has_more"):
            page = data.get("next_page")
        else:
            break

    return all_buckets


def _get_costs_api(start_ts, end_ts):
    """Costs API로 확정된 비용 조회 (OpenAI 홈페이지 수치와 동일)"""
    url = "https://api.openai.com/v1/organization/costs"
    params = {
        "start_time": start_ts,
        "end_time": end_ts,
        "bucket_width": "1d",
        "limit": 31,
    }
    data = _openai_api_get(url, params)
    total = 0.0
    for bucket in data.get("data", []):
        for result in bucket.get("results", []):
            amount = result.get("amount", {})
            total += float(amount.get("value", 0))
    return total


def _calculate_usage_cost(start_ts, end_ts):
    """Usage API로 지정 구간의 토큰 사용량 → 비용 계산 (Completions + Embeddings)"""
    total_cost = 0.0

    # Completions
    buckets = _fetch_usage_buckets("completions", start_ts, end_ts)
    for bucket in buckets:
        for result in bucket.get("results", []):
            model = result.get("model", "")
            input_tokens = result.get("input_tokens", 0)
            output_tokens = result.get("output_tokens", 0)
            cached_tokens = result.get("input_cached_tokens", 0)
            non_cached = input_tokens - cached_tokens

            input_price, output_price, cached_price = _get_completion_pricing(model)
            total_cost += (
                non_cached * input_price
                + cached_tokens * cached_price
                + output_tokens * output_price
            ) / 1_000_000

    # Embeddings
    buckets = _fetch_usage_buckets("embeddings", start_ts, end_ts)
    for bucket in buckets:
        for result in bucket.get("results", []):
            model = result.get("model", "")
            input_tokens = result.get("input_tokens", 0)
            price = _get_embedding_pricing(model)
            total_cost += input_tokens * price / 1_000_000

    return total_cost


def get_openai_remaining():
    """
    OpenAI 잔여 크레딧 조회 (하이브리드)

    - top_up_at ~ 어제: Costs API (OpenAI 확정 금액, 홈페이지와 동일)
    - 오늘 0시 ~ 현재:  Usage API (실시간 토큰 추정)

    Returns:
        dict: remaining, total_balance, used, topup_at, topup_amount
        None: 충전 기록이 없는 경우
    """
    records = load_topup_records()
    if not records:
        return None

    last = records[-1]
    topup_dt = datetime.fromisoformat(last["at"])
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    topup_ts = int(topup_dt.timestamp())
    today_ts = int(today_start.timestamp())
    now_ts = int(now.timestamp())

    used = 0.0

    # 1) top_up_at ~ 어제: Costs API (확정 금액)
    if today_ts > topup_ts:
        try:
            used += _get_costs_api(topup_ts, today_ts)
        except Exception as e:
            logging.error(f"Costs API 조회 실패, Usage API로 대체: {e}")
            used += _calculate_usage_cost(topup_ts, today_ts)

    # 2) 오늘 0시 ~ 현재: Usage API (실시간)
    try:
        used += _calculate_usage_cost(today_ts, now_ts)
    except Exception as e:
        logging.error(f"Usage API(오늘) 조회 실패: {e}")

    remaining = last["total_balance"] - used

    return {
        "remaining": remaining,
        "total_balance": last["total_balance"],
        "used": used,
        "topup_at": last["at"],
        "topup_amount": last["amount"],
    }


# ============================================================
# Flask API 서버
# ============================================================

flask_app = Flask(__name__)


@flask_app.route("/topup", methods=["POST"])
def register_topup():
    """
    충전 기록 등록

    Request Body (JSON):
        at (str):               충전 일시 (ISO 8601, 예: "2026-04-21T09:46:00+09:00")
        amount (float):         충전 금액 ($)
        remaining_before (float, optional): 충전 직전 잔액 — 최초 등록 시에만 필요

    Response:
        at, amount, remaining_before, total_balance
    """
    body = request.get_json(silent=True)
    if not body:
        return jsonify({"error": "JSON body required"}), 400

    at_str = body.get("at")
    amount = body.get("amount")

    if not at_str or amount is None:
        return jsonify({"error": "'at'과 'amount' 필드가 필요합니다"}), 400

    try:
        topup_dt = datetime.fromisoformat(at_str)
        amount = float(amount)
    except (ValueError, TypeError) as e:
        return jsonify({"error": f"잘못된 형식: {e}"}), 400

    if amount <= 0:
        return jsonify({"error": "amount는 0보다 커야 합니다"}), 400

    records = load_topup_records()

    if records:
        # 이전 기록 기반으로 충전 직전 잔액 자동 계산
        last = records[-1]
        last_dt = datetime.fromisoformat(last["at"])
        start_ts = int(last_dt.timestamp())
        end_ts = int(topup_dt.timestamp())
        try:
            used_since_last = _calculate_usage_cost(start_ts, end_ts)
            remaining_before = last["total_balance"] - used_since_last
        except Exception as e:
            logging.error(f"Usage API 조회 실패: {e}")
            return jsonify({"error": f"이전 충전 이후 사용량 조회 실패: {e}"}), 500
    else:
        # 최초 등록: remaining_before 직접 입력 (기본값 0)
        remaining_before = float(body.get("remaining_before", 0.0))

    total_balance = remaining_before + amount
    new_record = {
        "at": at_str,
        "amount": round(amount, 6),
        "remaining_before": round(remaining_before, 6),
        "total_balance": round(total_balance, 6),
    }
    records.append(new_record)
    save_topup_records(records)

    logging.info(
        f"충전 등록: {at_str}, +${amount:.2f}, "
        f"직전잔액=${remaining_before:.4f}, 총잔액=${total_balance:.4f}"
    )

    return jsonify({
        "success": True,
        "at": at_str,
        "amount": round(amount, 4),
        "remaining_before": round(remaining_before, 4),
        "total_balance": round(total_balance, 4),
    })


@flask_app.route("/status", methods=["GET"])
def get_status():
    """
    현재 잔여 크레딧 조회

    Response:
        remaining, total_balance, used, topup_at, topup_amount
    """
    try:
        info = get_openai_remaining()
        if info is None:
            return jsonify({"error": "충전 기록 없음. POST /topup 으로 먼저 등록하세요"}), 404
        return jsonify({
            "remaining": round(info["remaining"], 4),
            "total_balance": round(info["total_balance"], 4),
            "used": round(info["used"], 4),
            "topup_at": info["topup_at"],
            "topup_amount": round(info["topup_amount"], 4),
        })
    except Exception as e:
        logging.error(f"/status 조회 실패: {e}")
        return jsonify({"error": str(e)}), 500


@flask_app.route("/topup/history", methods=["GET"])
def get_topup_history():
    """충전 기록 전체 조회"""
    records = load_topup_records()
    return jsonify({"records": records, "count": len(records)})


def run_api_server():
    """Flask API 서버 실행 (별도 스레드에서 호출)"""
    flask_app.run(host="0.0.0.0", port=API_SERVER_PORT, debug=False, use_reloader=False)


# ============================================================
# 이메일 알림
# ============================================================

def send_email_alert(openai_info):
    """잔여 크레딧 부족 시 이메일 알림 전송 (ALERT_EMAILS 전체)"""
    if not all([SMTP_HOST, SMTP_USER, SMTP_PASSWORD]) or not ALERT_EMAILS:
        logging.warning("이메일 설정 미완료 (.env 확인), 알림 건너뜀")
        return False

    remaining = openai_info["remaining"]
    total_balance = openai_info["total_balance"]
    used = openai_info["used"]
    topup_at = openai_info["topup_at"]
    topup_amount = openai_info["topup_amount"]
    topup_kst = datetime.fromisoformat(topup_at).astimezone(KST).strftime("%Y-%m-%d %H:%M")

    body = (
        f"⚠️ OpenAI API 크레딧이 임계값 이하로 떨어졌습니다.\n"
        f"서비스 중단 전에 충전을 완료해주세요.\n\n"
        f"잔여 크레딧:  ${remaining:.2f}\n"
        f"마지막 충전:  {topup_kst}  (+${topup_amount:.2f})\n"
        f"사용 금액:    ${used:.2f}\n\n"
        f"▶ 충전하기: https://platform.openai.com/settings/organization/billing"
    )

    success_list = []
    fail_list = []

    for email in ALERT_EMAILS:
        msg = MIMEMultipart("alternative")
        msg["From"] = SMTP_USER
        msg["To"] = email
        msg["Subject"] = f"[긴급] OpenAI 크레딧 ${remaining:.2f} 남음 — 지금 충전하세요"
        msg.attach(MIMEText(body, "plain", "utf-8"))

        try:
            if SMTP_SSL:
                ctx = ssl.create_default_context()
                with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=ctx) as server:
                    server.login(SMTP_USER, SMTP_PASSWORD)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
                    server.starttls()
                    server.login(SMTP_USER, SMTP_PASSWORD)
                    server.send_message(msg)
            success_list.append(email)
        except Exception as e:
            logging.error(f"이메일 전송 실패 ({email}): {e}")
            fail_list.append(email)

    if success_list:
        logging.info(f"이메일 알림 전송 완료 → {', '.join(success_list)}")
    return len(fail_list) == 0


# ============================================================
# Discord 전송 함수
# ============================================================

def build_embed(eleven_info, openai_info):
    """Discord Embed 메시지 생성"""
    today = datetime.now(KST).strftime("%Y-%m-%d")
    is_low = openai_info and openai_info["remaining"] <= CREDIT_ALERT_THRESHOLD

    if openai_info:
        topup_dt = datetime.fromisoformat(openai_info["topup_at"]).astimezone(KST)
        topup_str = topup_dt.strftime("%m-%d %H:%M")
        warning = f"⚠️ 크레딧 부족! 충전이 필요합니다.\n" if is_low else ""
        openai_value = (
            f"```\n"
            f"{warning}"
            f"잔여 크레딧: ${openai_info['remaining']:.2f}\n"
            f"총 크레딧:   ${openai_info['total_balance']:.2f}  "
            f"(마지막 충전: {topup_str}, +${openai_info['topup_amount']:.2f})\n"
            f"사용 금액:   ${openai_info['used']:.2f}\n"
            f"```"
        )
    else:
        openai_value = "```\n충전 기록 없음\nPOST /topup 으로 등록하세요\n```"

    embed = {
        "title": f"[API Credit Report] {today}",
        "color": 0xFF0000 if is_low else 0x5865F2,  # 부족 시 빨간색
        "fields": [
            {
                "name": "ElevenLabs",
                "value": (
                    f"```\n"
                    f"플랜: {eleven_info['tier']}\n"
                    f"사용량: {eleven_info['used']:,} / {eleven_info['limit']:,} ({eleven_info['usage_pct']:.1f}%)\n"
                    f"잔여: {eleven_info['remaining']:,} characters\n"
                    f"청구 예정: ${eleven_info['amount_due']:.2f}\n"
                    f"리셋: {eleven_info['reset']}\n"
                    f"```"
                ),
                "inline": False,
            },
            {
                "name": "OpenAI",
                "value": openai_value,
                "inline": False,
            },
        ],
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    return embed


def send_discord(embed):
    """Discord Webhook으로 Embed 메시지 전송"""
    if not DISCORD_WEBHOOK_URL:
        logging.error("DISCORD_WEBHOOK_URL이 설정되지 않았습니다. config.py를 확인하세요.")
        return False

    payload = {"embeds": [embed]}
    resp = requests.post(DISCORD_WEBHOOK_URL, json=payload, timeout=10)
    resp.raise_for_status()
    logging.info(f"Discord 전송 완료 (status={resp.status_code})")
    return True


# ============================================================
# 스케줄 작업
# ============================================================

def job():
    """메인 작업: API 정보 조회 → Discord 전송"""
    logging.info("작업 시작")

    try:
        eleven_info = get_elevenlabs_info()
        logging.info(f"ElevenLabs: {eleven_info['used']:,} / {eleven_info['limit']:,}")
    except Exception as e:
        logging.error(f"ElevenLabs 조회 실패: {e}")
        eleven_info = None

    try:
        openai_info = get_openai_remaining()
        if openai_info:
            logging.info(f"OpenAI: 잔여=${openai_info['remaining']:.2f}, 사용=${openai_info['used']:.2f}")
        else:
            logging.warning("OpenAI 충전 기록 없음")
    except Exception as e:
        logging.error(f"OpenAI 조회 실패: {e}")
        openai_info = None

    if eleven_info is None and openai_info is None:
        logging.warning("모든 API 조회 실패, Discord 전송 건너뜀")
        return

    if eleven_info is None:
        eleven_info = {
            "tier": "error", "used": 0, "limit": 0,
            "remaining": 0, "usage_pct": 0, "reset": "N/A", "amount_due": 0,
        }

    # 잔액 부족 알림 (이메일 + Discord 동시)
    if openai_info and openai_info["remaining"] <= CREDIT_ALERT_THRESHOLD:
        logging.warning(
            f"크레딧 부족: ${openai_info['remaining']:.2f} ≤ 임계값 ${CREDIT_ALERT_THRESHOLD:.2f}"
        )
        send_email_alert(openai_info)

    embed = build_embed(eleven_info, openai_info)
    send_discord(embed)


# ============================================================
# 엔트리포인트
# ============================================================

def main():
    setproctitle.setproctitle("credit_bot")

    parser = argparse.ArgumentParser(description="API Credit Discord 알림")
    parser.add_argument("--now", action="store_true", help="즉시 1회 실행 후 종료")
    parser.add_argument("--test-alert", action="store_true", help="이메일+Discord 알림 강제 발송 테스트")
    args = parser.parse_args()

    if args.test_alert:
        openai_info = get_openai_remaining()
        if openai_info is None:
            print("충전 기록 없음. 먼저 POST /topup 으로 등록하세요.")
            return
        print(f"현재 잔액: ${openai_info['remaining']:.2f} — 테스트 알림 발송 중...")
        send_email_alert(openai_info)
        embed = build_embed(
            {"tier": "test", "used": 0, "limit": 0, "remaining": 0, "usage_pct": 0, "reset": "N/A", "amount_due": 0},
            openai_info,
        )
        send_discord(embed)
        print("완료")
        return

    if args.now:
        job()
        return

    # API 서버 별도 스레드로 실행
    api_thread = threading.Thread(target=run_api_server, daemon=True)
    api_thread.start()
    logging.info(f"API 서버 시작: http://0.0.0.0:{API_SERVER_PORT}")

    # 스케줄러 실행
    scheduler = BlockingScheduler(timezone="Asia/Seoul")

    if SCHEDULE_INTERVAL_MINUTES > 0:
        scheduler.add_job(job, "interval", minutes=SCHEDULE_INTERVAL_MINUTES)
        logging.info(f"스케줄러 시작: {SCHEDULE_INTERVAL_MINUTES}분 간격 실행")
    else:
        for h, m in SCHEDULE_TIMES_WEEKDAY:
            scheduler.add_job(job, "cron", day_of_week="mon-fri", hour=h, minute=m)
        for h, m in SCHEDULE_TIMES_WEEKEND:
            scheduler.add_job(job, "cron", day_of_week="sat,sun", hour=h, minute=m)
        wd_str = f"00:00, 07:00~23:00 매시"
        we_str = "00:00, 12:00"
        logging.info(f"스케줄러 시작: 평일 [{wd_str}] / 주말 [{we_str}] KST 실행")

    logging.info("종료하려면 Ctrl+C를 누르세요.")
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logging.info("스케줄러 종료")


if __name__ == "__main__":
    main()
