"""
Telegram bot (aiogram 3.x).

Flows:
1. Daily scheduler notifies new matching tenders → inline [Подготовить КП] [Скрыть]
2. prepare_kp -> generate KP via LLM + docxtpl -> send file + [Отправить] [Отменить]
3. approve_send -> if contact_email present -> send_email with attachment, mark sent. Else tell user to send manually.
4. No automatic sending without explicit human approval.

All state changes logged to actions_log.

# ДОПУЩЕНИЕ: Используем глобальный bot instance. Для продакшена можно DI через dispatcher.
"""

import asyncio
from pathlib import Path

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from loguru import logger

from app.config import get_settings
from app.database import get_db
from app.kp_generator import generate_kp
from app.models import TenderModel
from app.notifier import get_bot, send_email_notification, send_kp_for_approval
from app.sources import get_tender_source

settings = get_settings()
router = Router()


@router.message(Command("start", "help"))
async def cmd_start(message: Message):
    await message.answer(
        "Бот мониторинга тендеров VR/мультимедиа.\n\n"
        "Команды:\n"
        "/tenders — показать последние подходящие\n"
        "/status — статус системы\n\n"
        "Используйте кнопки под уведомлениями для действий."
    )


@router.message(Command("tenders"))
async def cmd_tenders(message: Message):
    with get_db() as db:
        recent = (
            db.query(TenderModel)
            .filter(TenderModel.status.in_(["new", "notified", "kp_generated"]))
            .order_by(TenderModel.fetched_at.desc())
            .limit(5)
            .all()
        )
    if not recent:
        await message.answer("Нет активных тендеров.")
        return
    lines = []
    for t in recent:
        lines.append(f"• {t.title[:70]}... — {t.url}")
    await message.answer("\n".join(lines)[:3800])


@router.message(Command("status"))
async def cmd_status(message: Message):
    src = settings.TENDER_SOURCE_MODE
    await message.answer(f"Режим источника: {src}\nEmail: {'on' if settings.is_email_configured() else 'off'}\nLLM configured: {'yes' if settings.LLM_API_KEY else 'no (fallback)'}")


@router.callback_query(F.data.startswith("prepare_kp:"))
async def cb_prepare_kp(callback: CallbackQuery):
    tender_id = int(callback.data.split(":", 1)[1])
    await callback.answer("Генерирую КП...")

    with get_db() as db:
        t = db.get(TenderModel, tender_id)
        if not t:
            await callback.message.answer("Тендер не найден.")
            return
        if t.status in ("sent", "ignored"):
            await callback.message.answer("Действие невозможно: тендер уже обработан.")
            return

        # Convert to source Tender for generator (lightweight)
        from app.sources.base import Tender as SourceTender
        src_tender = SourceTender(
            source=t.source,
            external_id=t.external_id,
            title=t.title,
            description=t.description,
            customer=t.customer,
            price=t.price,
            region=t.region,
            okpd_code=t.okpd_code,
            deadline=t.deadline,
            url=t.url,
            contact_email=t.contact_email,
        )

        t.status = "kp_generated"
        db.add(t)
        db.commit()

    try:
        kp_path = await generate_kp(src_tender)
        await send_kp_for_approval(t, kp_path)
        # Update message to remove old buttons
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
    except Exception as exc:
        logger.exception("KP generation failed")
        await callback.message.answer(f"Ошибка генерации КП: {exc}")


@router.callback_query(F.data.startswith("ignore:"))
async def cb_ignore(callback: CallbackQuery):
    tender_id = int(callback.data.split(":", 1)[1])
    with get_db() as db:
        t = db.get(TenderModel, tender_id)
        if t:
            t.status = "ignored"
            db.add(t)
    await callback.answer("Тендер скрыт.")
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass


@router.callback_query(F.data.startswith("approve_send:"))
async def cb_approve_send(callback: CallbackQuery):
    tender_id = int(callback.data.split(":", 1)[1])
    await callback.answer("Проверяю контактный email...")

    with get_db() as db:
        t = db.get(TenderModel, tender_id)
        if not t or t.status == "sent":
            await callback.message.answer("Тендер уже обработан или не найден.")
            return

        contact = t.contact_email
        if not contact:
            await callback.message.answer(
                "❗ Не нашёл контактный email в карточке тендера.\n"
                "Отправьте КП вручную по ссылке: " + t.url
            )
            return

        # Try to send
        from app.sources.base import Tender as SourceTender
        src_t = SourceTender(
            source=t.source, external_id=t.external_id, title=t.title,
            customer=t.customer, price=t.price, deadline=t.deadline, url=t.url,
            contact_email=contact,
        )

        # Find latest KP for this tender (convention: /tmp/kp)
        kp_dir = Path("/tmp/kp")
        kp_files = sorted(kp_dir.glob(f"KP_{t.external_id}*.docx"), reverse=True)
        kp_path = kp_files[0] if kp_files else None

        sent = send_email_notification(src_t, kp_path)
        if sent:
            t.status = "sent"
            db.add(t)
            await callback.message.answer(f"✅ КП отправлено на {contact}")
            try:
                await callback.message.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
        else:
            await callback.message.answer("Не удалось отправить email. Отправьте вручную.")


@router.callback_query(F.data.startswith("cancel_kp:"))
async def cb_cancel(callback: CallbackQuery):
    tender_id = int(callback.data.split(":", 1)[1])
    with get_db() as db:
        t = db.get(TenderModel, tender_id)
        if t:
            t.status = "ignored"  # or keep kp_generated
    await callback.answer("Отменено.")
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass


async def start_bot():
    """Start long-polling bot (used from main entry)."""
    if not settings.TG_BOT_TOKEN or not settings.TG_CHAT_ID:
        logger.warning("TG_BOT_TOKEN or TG_CHAT_ID missing. Bot notifications disabled.")
        return

    bot = get_bot()
    dp = Dispatcher()
    dp.include_router(router)

    logger.info("Starting Telegram bot polling...")
    await dp.start_polling(bot, allowed_updates=["message", "callback_query"])


# For direct run
if __name__ == "__main__":
    asyncio.run(start_bot())
