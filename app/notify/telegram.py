"""Telegram Bot API istemcisi (ek kütüphane gerektirmez).

Hesap bağlama: kullanıcı panelde https://t.me/<bot>?start=<kod> linkine tıklar,
bot `/start <kod>` mesajını alır ve chat_id'yi kullanıcıya bağlar.
"""
from __future__ import annotations

import logging

import httpx

from app.config import settings

log = logging.getLogger(__name__)
API = "https://api.telegram.org/bot{token}/{method}"


def _call(method: str, **params):
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN tanımlı değil")
    r = httpx.post(API.format(token=settings.telegram_bot_token, method=method), json=params, timeout=35)
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram hatası: {data}")
    return data["result"]


def send_message(chat_id: str, text: str, url: str | None = None) -> bool:
    params = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
    if url:
        params["reply_markup"] = {"inline_keyboard": [[{"text": "Ürüne git", "url": url}]]}
    try:
        _call("sendMessage", **params)
        return True
    except Exception as e:  # ağ hatası, bot engellenmiş vb.
        log.warning("Telegram gönderilemedi: %s", e)
        return False


def link_url(code: str) -> str | None:
    if not settings.telegram_bot_username:
        return None
    return f"https://t.me/{settings.telegram_bot_username}?start={code}"


def poll_link_requests(session_factory, offset: int) -> int:
    """`/start <kod>` mesajlarını işler; yeni offset döndürür."""
    from app.models import User

    updates = _call("getUpdates", offset=offset, timeout=0, allowed_updates=["message"])
    for u in updates:
        offset = max(offset, u["update_id"] + 1)
        msg = u.get("message") or {}
        text = (msg.get("text") or "").strip()
        chat_id = str((msg.get("chat") or {}).get("id", ""))
        if not chat_id or not text.startswith("/start"):
            continue
        parts = text.split(maxsplit=1)
        code = parts[1].strip() if len(parts) > 1 else ""
        with session_factory() as db:
            user = db.query(User).filter_by(telegram_link_code=code).first() if code else None
            if user:
                user.telegram_chat_id = chat_id
                db.commit()
                send_message(chat_id, "✅ Hesabın bağlandı! Fiyat alarmların buraya gelecek.")
            else:
                send_message(chat_id, "Merhaba! Hesabını bağlamak için paneldeki 'Telegram'ı bağla' butonunu kullan.")
    return offset
