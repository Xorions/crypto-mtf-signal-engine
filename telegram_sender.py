"""Mengirim pesan & foto ke Telegram via Bot API (HTTP langsung, tanpa library besar)."""

import logging
from typing import List

import requests

from config import (
    REQUEST_TIMEOUT,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
)

log = logging.getLogger("signal-bot.telegram")

TELEGRAM_API = "https://api.telegram.org"
# Batas caption foto di Telegram Bot API (karakter).
PHOTO_CAPTION_MAX = 1024
# Batas foto per album sendMediaGroup (batas Telegram Bot API).
MEDIA_GROUP_MAX = 10


class TelegramSendError(Exception):
    """Gagal mengirim pesan ke Telegram."""


def _api_url(token: str, method: str) -> str:
    return f"{TELEGRAM_API}/bot{token}/{method}"


def _post(payload: dict, method: str) -> None:
    token = TELEGRAM_BOT_TOKEN.strip()
    if not token:
        raise TelegramSendError("TELEGRAM_BOT_TOKEN belum diisi di .env")
    resp = requests.post(_api_url(token, method), json=payload, timeout=REQUEST_TIMEOUT)
    if resp.status_code != 200:
        raise TelegramSendError(f"Telegram API error {resp.status_code}: {resp.text[:200]}")


def _truncate_caption(text: str) -> str:
    """Potong caption ke maksimum Telegram tanpa menyisakan tag HTML terputus."""
    if len(text) <= PHOTO_CAPTION_MAX:
        return text
    cut = text[:PHOTO_CAPTION_MAX]
    last_tag = cut.rfind("<")
    last_gt = cut.rfind(">")
    if last_tag > last_gt:
        cut = cut[:last_tag]
    return cut


def _send_message(text: str, chat: str) -> None:
    payload = {
        "chat_id": chat,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    _post(payload, "sendMessage")


def _send_photo(image_url: str, caption: str, chat: str) -> None:
    payload = {
        "chat_id": chat,
        "photo": image_url,
        "caption": _truncate_caption(caption),
        "parse_mode": "HTML",
    }
    _post(payload, "sendPhoto")


def send_telegram_photo(image_url: str, caption: str, chat_id: str = "") -> None:
    """Kirim foto via endpoint sendPhoto (caption dibatasi 1024 karakter)."""
    chat = (chat_id or TELEGRAM_CHAT_ID).strip()
    if not chat:
        raise TelegramSendError("TELEGRAM_CHAT_ID belum diisi di .env")
    _send_photo(image_url, caption, chat)


def send_media_group(items: List[dict], chat_id: str = "") -> None:
    """Kirim album foto chart via sendMediaGroup (maks 10 foto per grup).

    Setiap item berupa {"image_url": str, "caption": str}. Bila pengiriman
    album gagal (mis. satu URL ditolak Telegram), fallback ke sendPhoto satu
    per satu agar foto lain tetap terkirim; kegagalan per-foto hanya di-log —
    gambar bersifat pelengkap dan tidak boleh menggagalkan sinyal.
    """
    chat = (chat_id or TELEGRAM_CHAT_ID).strip()
    if not chat:
        raise TelegramSendError("TELEGRAM_CHAT_ID belum diisi di .env")

    valid = [item for item in items if item.get("image_url")]
    for start in range(0, len(valid), MEDIA_GROUP_MAX):
        chunk = valid[start : start + MEDIA_GROUP_MAX]
        media = [
            {
                "type": "photo",
                "media": item["image_url"],
                "caption": _truncate_caption(item.get("caption", "")),
                "parse_mode": "HTML",
            }
            for item in chunk
        ]
        try:
            _post({"chat_id": chat, "media": media}, "sendMediaGroup")
        except TelegramSendError as exc:
            log.warning("sendMediaGroup gagal (%s) — kirim foto satu per satu.", exc)
            for item in chunk:
                try:
                    _send_photo(item["image_url"], item.get("caption", ""), chat)
                except TelegramSendError as exc2:
                    log.warning("sendPhoto %s gagal: %s", item["image_url"], exc2)


def send_telegram(text: str, chat_id: str = "", image_url: str = "") -> None:
    """Kirim notifikasi ke Telegram.

    Bila `image_url` diisi, kirim via endpoint sendPhoto dengan teks sinyal
    sebagai caption (maks 1024 karakter; bila teks lebih panjang, caption
    dipotong rapi dan teks lengkap tetap dikirim via sendMessage setelahnya).
    Bila pengiriman foto gagal, fallback ke sendMessage teks penuh agar
    sinyal tidak pernah hilang. Tanpa `image_url`, perilaku lama: sendMessage.
    """
    chat = (chat_id or TELEGRAM_CHAT_ID).strip()
    if not chat:
        raise TelegramSendError("TELEGRAM_CHAT_ID belum diisi di .env")

    if not image_url:
        _send_message(text, chat)
        return

    try:
        send_telegram_photo(image_url, text, chat_id=chat)
    except TelegramSendError as exc:
        log.warning("sendPhoto gagal (%s) — fallback ke sendMessage teks penuh.", exc)
        _send_message(text, chat)
        return

    if len(text) > PHOTO_CAPTION_MAX:
        _send_message(text, chat)


