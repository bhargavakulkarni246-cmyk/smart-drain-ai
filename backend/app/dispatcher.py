import os
import urllib.parse
import httpx

# Runtime dispatch configuration (supports env vars or live configuration via API)
dispatch_config = {
    "webhook_url": os.getenv("SMARTDRAIN_WEBHOOK_URL", ""),
    "telegram_bot_token": os.getenv("TELEGRAM_BOT_TOKEN", ""),
    "telegram_chat_id": os.getenv("TELEGRAM_CHAT_ID", ""),
}


def build_handoff_links(
    bbmp_nearest: dict,
    drain: dict,
    risk_pct: int,
    message: str,
    engineer_solution: dict | None = None,
) -> dict:
    maps_url = f"https://maps.google.com/?q={drain['latitude']},{drain['longitude']}"
    sol_block = ""
    if engineer_solution:
        steps_txt = " | ".join(engineer_solution.get("steps", [])[:2])
        equip_txt = ", ".join(engineer_solution.get("equipment", [])[:3])
        sol_block = (
            f"\nEngineer Solution: {engineer_solution.get('title')}\n"
            f"Steps: {steps_txt}\n"
            f"Equipment: {equip_txt}"
        )
    text = (
        f"[BBMP SMARTDRAIN ENGINEER DISPATCH]\n"
        f"Drain: {drain['code']} ({drain['zone']})\n"
        f"Risk: {risk_pct}% | Est. Crew ETA: ~{bbmp_nearest.get('estimated_arrival_min', 9)} min\n"
        f"Details: {message}"
        f"{sol_block}\n"
        f"Location: {maps_url}\n"
        f"Assigned Authority: {bbmp_nearest.get('authority_to_reach', 'BBMP SWD Engineer')} · {bbmp_nearest.get('office_name', 'BBMP Control')}"
    )
    wa_digits = "".join(ch for ch in bbmp_nearest.get("whatsapp", "+919480685700") if ch.isdigit())
    sms_digits = wa_digits if len(wa_digits) >= 10 else "".join(ch for ch in bbmp_nearest.get("phone", "08022660000") if ch.isdigit())
    encoded = urllib.parse.quote(text)
    return {
        "whatsapp_url": f"https://wa.me/{wa_digits}?text={encoded}",
        "sms_url": f"sms:+{sms_digits}?body={encoded}" if not sms_digits.startswith("0") else f"sms:{sms_digits}?body={encoded}",
        "maps_url": maps_url,
        "conveyed_brief": text,
    }


def dispatch_external_alert(channel: str, payload: dict) -> dict:
    """
    Execute real HTTP Webhook or Telegram Bot API dispatch when configured,
    or return verified handoff URLs for WhatsApp / SMS.
    """
    if channel == "WEBHOOK":
        url = dispatch_config.get("webhook_url", "").strip()
        if not url:
            return {"status": "NOT_CONFIGURED", "detail": "Set Webhook URL in Dispatch Settings to send live HTTP POST."}
        try:
            with httpx.Client(timeout=5.0) as client:
                r = client.post(url, json=payload)
                return {
                    "status": "SENT" if r.is_success else f"HTTP_{r.status_code}",
                    "detail": f"Webhook POST -> {r.status_code}",
                }
        except Exception as exc:
            return {"status": "FAILED", "detail": str(exc)}

    if channel == "TELEGRAM":
        token = dispatch_config.get("telegram_bot_token", "").strip()
        chat_id = dispatch_config.get("telegram_chat_id", "").strip()
        if not token or not chat_id:
            return {"status": "NOT_CONFIGURED", "detail": "Set Telegram Bot Token & Chat ID to send live Telegram alerts."}
        try:
            api_url = f"https://api.telegram.org/bot{token}/sendMessage"
            msg = (
                f"🚨 *SmartDrain AI BBMP Alert*\n"
                f"Drain: `{payload.get('drain_code')}` ({payload.get('zone')})\n"
                f"Risk: *{payload.get('risk_pct')}%*\n"
                f"{payload.get('message')}\n"
                f"📍 {payload.get('maps_url')}"
            )
            with httpx.Client(timeout=5.0) as client:
                r = client.post(api_url, json={"chat_id": chat_id, "text": msg, "parse_mode": "Markdown"})
                return {
                    "status": "SENT" if r.is_success else f"HTTP_{r.status_code}",
                    "detail": f"Telegram API -> {r.status_code}",
                }
        except Exception as exc:
            return {"status": "FAILED", "detail": str(exc)}

    return {"status": "READY_HANDOFF", "detail": f"{channel} handoff link generated."}
