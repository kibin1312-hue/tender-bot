"""
Notifications: Telegram (aiogram) + optional Email (SMTP).

All actions are logged.
No blind auto-sending.

# ДОПУЩЕНИЕ: TG_CHAT_ID — это ID личного чата или группы (не username).
# Для email используем стандартный smtplib.
"""

import asyncio
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
from pathlib import Path
from typing import Optional

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from loguru import logger

from app.config import get_settings
from app.database import get_db
from app.models import ActionLog, TenderModel
from app.sources.base import Tender

settings = get_settings()

_bot: Optional[Bot] = None


def get_bot() -> Bot:
    global _bot
    if _bot is None:
        if not settings.TG_BOT_TOKEN:
            raise RuntimeError("TG_BOT_TOKEN is required for Telegram notifications")
        _bot = Bot(token=settings.TG_BOT_TOKEN)
    return _bot


async def send_telegram_notification(tender: Tender | TenderModel, tender_db_id: int) -> bool:
    """Send rich notification with inline buttons [Подготовить КП] [Скрыть]."""
    bot = get_bot()
    chat_id = settings.TG_CHAT_ID
    if not chat_id:
        logger.warning("TG_CHAT_ID not set. Cannot send Telegram notification.")
        return False

    price = f"{tender.price:,.0f} ₽".replace(",", " ") if getattr(tender, "price", None) else "не указана"
    deadline = getattr(tender, "deadline", None)
    dl = deadline.strftime("%d.%m.%Y") if deadline else "не указан"
    customer = getattr(tender, "customer", "Не указан") or "Не указан"

    text = (
        f"🆕 <b>Новый подходящий тендер</b>\n\n"
        f"<b>{tender.title}</b>\n\n"
        f"Заказчик: {customer}\n"
        f"Цена: {price}\n"
        f"Срок подачи: {dl}\n"
        f"Регион: {getattr(tender, 'region', '—') or '—'}\n\n"
        f"🔗 <a href=\"{tender.url}\">Карточка на zakupki.gov.ru</a>\n"
        f"№ {getattr(tender, 'external_id', '')}"
    )

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📝 Подготовить КП", callback_data=f"prepare_kp:{tender_db_id}"),
            InlineKeyboardButton(text="🚫 Скрыть", callback_data=f"ignore:{tender_db_id}"),
        ]
    ])

    try:
        await bot.send_message(chat_id=chat_id, text=text, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)
        _log_action(tender_db_id, "notify", "success", {"channel": "telegram"})
        logger.info(f"Telegram notification sent for tender {tender_db_id}")
        return True
    except Exception as exc:
        logger.error(f"Failed to send TG notification: {exc}")
        _log_action(tender_db_id, "notify", "failed", {"error": str(exc)[:200]})
        return False


async def send_kp_for_approval(tender_db: TenderModel, kp_path: Path):
    """Send generated KP file + [Отправить] / [Отменить] buttons."""
    bot = get_bot()
    chat_id = settings.TG_CHAT_ID
    if not chat_id:
        return False

    caption = (
        f"📄 Черновик КП готов.\n\n"
        f"<b>{tender_db.title}</b>\n"
        f"Заказчик: {tender_db.customer or '—'}\n\n"
        "Проверьте файл. Нажмите «Отправить», чтобы отправить заказчику по email (если найден), или «Отменить»."
    )

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Отправить", callback_data=f"approve_send:{tender_db.id}"),
            InlineKeyboardButton(text="❌ Отменить", callback_data=f"cancel_kp:{tender_db.id}"),
        ]
    ])

    try:
        await bot.send_document(
            chat_id=chat_id,
            document=kp_path.open("rb"),
            caption=caption,
            parse_mode="HTML",
            reply_markup=kb,
        )
        _log_action(tender_db.id, "generate_kp", "success", {"file": str(kp_path)})
        return True
    except Exception as exc:
        logger.exception("Failed to send KP document")
        _log_action(tender_db.id, "generate_kp", "failed", {"error": str(exc)})
        return False


def send_email_notification(tender: Tender | TenderModel, kp_path: Optional[Path] = None) -> bool:
    """Send HTML email. If SMTP not configured — log warning and return False (never crash)."""
    if not settings.is_email_configured():
        logger.warning("SMTP not fully configured. Skipping email notification.")
        return False

    to_addr = getattr(tender, "contact_email", None) or settings.SMTP_TO
    if not to_addr:
        logger.warning("No recipient email (contact_email or SMTP_TO). Skipping.")
        return False

    price = f"{tender.price:,.0f}".replace(",", " ") if getattr(tender, "price", None) else "не указана"
    subject = f"Тендер: {tender.title[:80]}"

    html = f"""
    <html><body>
    <h2>Новый подходящий тендер</h2>
    <p><b>{tender.title}</b></p>
    <p>Заказчик: {getattr(tender, 'customer', '—')}</p>
    <p>Цена: {price} ₽</p>
    <p>Срок: {getattr(tender, 'deadline', '—')}</p>
    <p><a href="{tender.url}">Открыть на zakupki.gov.ru</a></p>
    <p>№ {getattr(tender, 'external_id', '')}</p>
    </body></html>
    """

    msg = MIMEMultipart()
    msg["Subject"] = subject
    msg["From"] = settings.SMTP_FROM or settings.SMTP_USER
    msg["To"] = to_addr
    msg.attach(MIMEText(html, "html", "utf-8"))

    if kp_path and kp_path.exists():
        with kp_path.open("rb") as f:
            part = MIMEApplication(f.read(), Name=kp_path.name)
        part["Content-Disposition"] = f'attachment; filename="{kp_path.name}"'
        msg.attach(part)

    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT) as server:
            if settings.SMTP_PORT in (587, 25):
                server.starttls()
            if settings.SMTP_USER and settings.SMTP_PASSWORD:
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.sendmail(msg["From"], [to_addr], msg.as_string())
        logger.info(f"Email sent to {to_addr} for tender {getattr(tender, 'external_id', '')}")
        return True
    except Exception as exc:
        logger.error(f"SMTP send failed: {exc}")
        return False


def _log_action(tender_id: Optional[int], action: str, status: str, details: dict | None = None):
    try:
        with get_db() as db:
            log = ActionLog(
                tender_id=tender_id,
                action_type=action,
                status=status,
                details=details or {},
            )
            db.add(log)
    except Exception as e:
        logger.error(f"Failed to write action log: {e}")
