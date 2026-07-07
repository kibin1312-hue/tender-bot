"""
Commercial Proposal (КП) generator.

- Uses docxtpl (Jinja2 in .docx)
- LLM call to generate our_proposal_text
- Template placeholders: {{tender_name}}, {{customer}}, {{price}}, {{deadline}}, {{our_proposal_text}}, {{url}}, etc.

# ДОПУЩЕНИЕ: Шаблон templates/kp_template.docx будет заменён реальным от компании.
# Плейсхолдеры нужно сохранить как есть.
"""

import os
from datetime import datetime
from pathlib import Path
from typing import Optional

from docxtpl import DocxTemplate
from loguru import logger
from openai import AsyncOpenAI

from app.config import get_settings
from app.sources.base import Tender

settings = get_settings()

TEMPLATES_DIR = Path(__file__).parent.parent / "templates"
DEFAULT_TEMPLATE = TEMPLATES_DIR / "kp_template.docx"


async def generate_proposal_text(tender: Tender) -> str:
    """Generate short proposal text via LLM (OpenAI compatible)."""
    if not settings.LLM_API_KEY:
        # ДОПУЩЕНИЕ: Без ключа возвращаем типовой текст-заглушку.
        logger.warning("LLM_API_KEY not set. Using fallback proposal text.")
        return (
            "Уважаемые коллеги! "
            "Наша компания специализируется на создании VR/AR и мультимедийных интерактивных решений "
            "для музеев, выставок и корпоративных мероприятий. "
            f"Готовы предложить качественную реализацию по тендеру «{tender.title}» в установленные сроки."
        )

    client = AsyncOpenAI(
        api_key=settings.LLM_API_KEY,
        base_url=settings.LLM_API_BASE_URL or None,
    )

    prompt = f"""Ты — менеджер по коммерческим предложениям компании, специализирующейся на VR, интерактивных инсталляциях, мультимедийных экспозициях и цифровых решениях для музеев/выставок/ивентов.

Составь короткий (120-180 слов), профессиональный и убедительный текст предложения услуг для тендера.

Тендер:
Название: {tender.title}
Заказчик: {tender.customer or 'Не указан'}
Цена: {tender.price or 'не указана'} руб.
Срок подачи: {tender.deadline or 'не указан'}
Описание: {(tender.description or tender.title)[:800]}

Текст должен начинаться с обращения, содержать 2-3 ключевых преимущества компании и заканчиваться готовностью к диалогу.
Пиши на русском языке, формально-деловым стилем. Не придумывай конкретные цены и сроки.
"""

    try:
        resp = await client.chat.completions.create(
            model=settings.LLM_MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=350,
            temperature=0.6,
        )
        text = resp.choices[0].message.content.strip()
        return text
    except Exception as exc:
        logger.error(f"LLM proposal generation failed: {exc}")
        return "Компания готова выполнить работы по созданию иммерсивных VR/мультимедийных решений в соответствии с требованиями документации закупки."


def load_template(path: Optional[Path] = None) -> DocxTemplate:
    tpl_path = path or DEFAULT_TEMPLATE
    if not tpl_path.exists():
        raise FileNotFoundError(f"KP template not found: {tpl_path}. Run create_template.py or replace manually.")
    return DocxTemplate(str(tpl_path))


async def generate_kp(tender: Tender, output_dir: Path = Path("/tmp/kp")) -> Path:
    """Generate filled .docx KP. Returns path to generated file."""
    output_dir.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(c if c.isalnum() or c in "._-" else "_" for c in tender.external_id)[:40]
    out_path = output_dir / f"KP_{safe_name}_{datetime.utcnow().strftime('%Y%m%d')}.docx"

    tpl = load_template()

    proposal_text = await generate_proposal_text(tender)

    price_str = f"{tender.price:,.0f} ₽".replace(",", " ") if tender.price else "не указана"
    deadline_str = tender.deadline.strftime("%d.%m.%Y") if tender.deadline else "не указан"

    context = {
        "tender_name": tender.title,
        "customer": tender.customer or "Заказчик",
        "price": price_str,
        "deadline": deadline_str,
        "our_proposal_text": proposal_text,
        "url": tender.url,
        "external_id": tender.external_id,
        "region": tender.region or "",
        "okpd": tender.okpd_code or "",
        "generated_at": datetime.utcnow().strftime("%d.%m.%Y %H:%M"),
        "company_name": "ООО «Ваша VR Компания»",  # ДОПУЩЕНИЕ: заменить на реальное название компании
    }

    tpl.render(context)
    tpl.save(str(out_path))
    logger.info(f"Generated KP: {out_path}")
    return out_path
