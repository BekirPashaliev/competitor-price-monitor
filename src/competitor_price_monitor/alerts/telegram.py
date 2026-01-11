from __future__ import annotations

import logging

import requests

log = logging.getLogger(__name__)


def send_telegram_message(
    *, token: str, chat_id: str, text: str, timeout_sec: float = 15.0
) -> None:
    if not token or not chat_id:
        raise ValueError(
            "Telegram token/chat_id not configured. Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID env vars."
        )

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
    r = requests.post(url, json=payload, timeout=timeout_sec)
    if r.status_code >= 400:
        raise RuntimeError(f"Telegram API error {r.status_code}: {r.text[:300]}")
    log.info("Telegram alert sent")
