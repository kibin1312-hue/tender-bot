"""
EIS Scraper fallback implementation.

Uses requests + BeautifulSoup4 to parse public HTML search on zakupki.gov.ru.
Respects 2-5s delays, single concurrent request, rotates User-Agents.
Same Tender fields as api source.
"""

import asyncio
import os
import random
import re
import time
from datetime import datetime, timedelta
from typing import List, Optional

import requests
from bs4 import BeautifulSoup

try:
    from loguru import logger
except ImportError:
    import logging
    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger(__name__)

from .base import Tender, TenderSource

EIS_BASE = "https://zakupki.gov.ru"

# ДОПУЩЕНИЕ: Используем только публичный поиск (нет токена). Для продакшена рекомендуется соблюдать robots + ToS.
# Задержки 2-5 сек между запросами, один поток (никаких параллельных сессий).
# User-Agent ротация для снижения риска блокировки.

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
    "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:127.0) Gecko/20100101 Firefox/127.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36 Edg/125.0.0.0",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
]

MIN_DELAY = 2.0
MAX_DELAY = 5.0
MAX_PAGES = 20
PAGE_SIZE = 50


def _rotate_ua() -> str:
    return random.choice(USER_AGENTS)


def _respect_delay():
    """Single concurrent + random delay as required."""
    delay = random.uniform(MIN_DELAY, MAX_DELAY)
    logger.debug(f"scraper delay: {delay:.2f}s")
    time.sleep(delay)


def _parse_price(text: str) -> Optional[float]:
    if not text:
        return None
    # Prefer price near currency or НМЦ marker
    m = re.search(r'(?:НМЦ|начальн|максимальн|₽|руб)[^\d]*([\d\s.,]+)', text, re.IGNORECASE)
    if not m:
        m = re.search(r'([\d\s.,]{3,})[^\d]*?(?:₽|руб|руб\.|RUB)', text, re.IGNORECASE)
    if not m:
        # last resort any plausible number > 100
        m = re.search(r'([\d\s.,]{4,})', text)
    if not m:
        return None
    num = m.group(1).replace('\xa0', ' ').replace(' ', '').replace(',', '.').strip()
    num = re.sub(r'\.$', '', num)
    try:
        val = float(num)
        return val if val > 100 else None  # ignore ids etc
    except (ValueError, TypeError):
        return None


def _parse_datetime(text: str) -> Optional[datetime]:
    if not text:
        return None
    text = text.strip().replace('\xa0', ' ')
    for fmt in ("%d.%m.%Y %H:%M", "%d.%m.%Y %H:%M:%S", "%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    try:
        from dateutil import parser as date_parser
        return date_parser.parse(text, dayfirst=True, fuzzy=True)
    except Exception:
        return None


def _extract_text(el) -> str:
    if el is None:
        return ""
    if isinstance(el, str):
        return el.strip()
    return el.get_text(separator=" ", strip=True)


def _find_value_after_label(soup_block, label_texts: List[str]) -> Optional[str]:
    txt = _extract_text(soup_block)
    for lbl in label_texts:
        if lbl.lower() in txt.lower():
            m = re.search(rf'{re.escape(lbl)}[:\s]*([^\n<]+)', txt, re.IGNORECASE)
            if m:
                v = m.group(1).strip()
                if len(v) > 2:
                    return v[:300]
    return None


def _extract_customer(block) -> Optional[str]:
    # Look for label then value in siblings or nearby
    txt = _extract_text(block)
    for lbl in ["заказчик", "организация", "размещающая организация"]:
        if lbl in txt.lower():
            m = re.search(rf'{lbl}[:\s]*([A-Za-zА-Яа-яЁё0-9\s\.\-\"]+?)(?:\s*(НМЦ|ОКПД|₽|руб|Оконч|регион|$))', txt, re.IGNORECASE)
            if m:
                return m.group(1).strip()[:250]
    # fallback scan
    for el in block.find_all(["div", "span", "dd", "p"]):
        et = _extract_text(el).lower()
        if "заказчик" in et or "организация" in et:
            sib_txt = ""
            try:
                nxt = el.find_next_sibling()
                if nxt:
                    sib_txt = _extract_text(nxt)
            except Exception:
                pass
            if sib_txt and len(sib_txt) > 3 and "заказчик" not in sib_txt.lower():
                return sib_txt[:250]
    return None


def _extract_deadline(block) -> Optional[datetime]:
    txt = _extract_text(block)
    m = re.search(r'(?:окончани|подач|срок подачи|deadline)[:\s]*([0-9]{1,2}\.[0-9]{1,2}\.[0-9]{4}(?:\s+[0-9:]+)?)', txt, re.IGNORECASE)
    if m:
        return _parse_datetime(m.group(1))
    # fallback any date like
    m2 = re.search(r'([0-9]{1,2}\.[0-9]{1,2}\.[0-9]{4})', txt)
    if m2:
        return _parse_datetime(m2.group(1))
    return None


def _parse_tender_block(block: BeautifulSoup, source: str) -> Optional[Tender]:
    """Parse one search result block into Tender. Same logic as api for consistency."""
    full_text = _extract_text(block)

    # external_id + url
    external_id = ""
    url = ""
    for a_tag in block.find_all("a", href=True):
        href = a_tag.get("href", "") if hasattr(a_tag, "get") else (getattr(a_tag, "attrs", {}) or {}).get("href", "") or ""
        m = re.search(r"(?:regNumber|purchaseNumber|noticeId)=(\d{10,})", href)
        if m:
            external_id = m.group(1)
            url = href if href.startswith("http") else f"{EIS_BASE}{href}"
            break

    if not external_id:
        m = re.search(r"№\s*(\d{10,20})", full_text)
        if m:
            external_id = m.group(1)
            url = f"{EIS_BASE}/epz/order/notice/ea44/view/common-info.html?regNumber={external_id}"

    if not external_id or not url:
        return None

    # Title
    title_el = (
        block.find("div", class_=lambda c: c and any(x in str(c).lower() for x in ("title", "object")) )
        or block.find(class_="registry-entry__header-mid__title")
    )
    title = _extract_text(title_el)[:500].strip()
    if not title or len(title) < 5 or ("№" in title and len(title) > 50):
        mtitle = re.search(r'(?:title|object|закупк|поставк|оказан)[^\n:]*?[:\s]*([А-Яа-яA-Za-zЁё][^\n<]{8,140}?)(?:\s*(?:Заказчик|НМЦ|₽|ОКПД|Оконч|регион|$))', full_text, re.IGNORECASE)
        if mtitle:
            title = mtitle.group(1).strip()
        else:
            mtitle2 = re.search(r'№\s*\d+\s*([А-Яа-яA-Za-zЁё][^\n<]{8,120})', full_text)
            if mtitle2:
                title = mtitle2.group(1).strip()
        if not title or len(title) < 5:
            title = full_text[:110].strip()
    title = title.strip(" \t\n\r,.:;-")
    if not title or len(title) < 5:
        title = f"Закупка №{external_id}"

    # Customer
    customer = _extract_customer(block)
    if not customer:
        customer = _find_value_after_label(block, ["заказчик", "организация", "размещающая организация"])

    # Price
    price = None
    for cand in block.find_all(string=re.compile(r"НМЦ|₽|руб|начальн", re.I)):
        p = _parse_price(_extract_text(cand))
        if p:
            price = p
            break
    if price is None:
        price = _parse_price(full_text)

    # Region
    region = _find_value_after_label(block, ["регион", "местонахождение", "субъект РФ"])

    # OKPD
    okpd_code = None
    mok = re.search(r"ОКПД2?[:\s]*([0-9.]{3,12})", full_text, re.IGNORECASE)
    if mok:
        okpd_code = mok.group(1)

    # Deadline
    deadline = _extract_deadline(block)
    if not deadline:
        dlt = _find_value_after_label(block, ["окончани", "подач заяв", "срок подачи", "deadline"])
        if dlt:
            deadline = _parse_datetime(dlt)

    # Contact email (rare on list page)
    contact_email = None
    em = re.search(r"[\w\.-]+@[\w\.-]+\.\w+", full_text)
    if em:
        contact_email = em.group(0)

    description = title  # list page has limited desc; detail fetch possible extension

    try:
        return Tender(
            source=source,
            external_id=external_id,
            title=title,
            description=description,
            customer=customer,
            price=price,
            region=region,
            okpd_code=okpd_code,
            deadline=deadline,
            url=url,
            contact_email=contact_email,
            fetched_at=datetime.utcnow(),
        )
    except Exception as e:
        logger.warning(f"[{source}] parse error for block: {e}")
        return None


class EISScraperSource(TenderSource):
    """Public HTML scraper fallback for zakupki.gov.ru."""

    source_name = "eis_scraper"

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
        })

    def _get_headers(self) -> dict:
        return {"User-Agent": _rotate_ua()}

    def _fetch_html(self, url: str, params: dict) -> str:
        """Sync fetch with one request at a time + delay."""
        _respect_delay()
        resp = self.session.get(url, params=params, headers=self._get_headers(), timeout=45)
        resp.raise_for_status()
        # ДОПУЩЕНИЕ: сайт отдаёт HTML (не JSON/XML). Парсим HTML.
        return resp.text

    async def fetch_new_tenders(self, since: datetime) -> List[Tender]:
        logger.info(f"[{self.source_name}] fetch_new_tenders since={since} (scraper, single concurrent)")

        tenders: List[Tender] = []
        seen = set()

        date_from = since.strftime("%d.%m.%Y")

        def _sync_work() -> List[Tender]:
            local_tenders: List[Tender] = []
            for page in range(1, MAX_PAGES + 1):
                params = {
                    "fz44": "on",
                    "fz223": "on",
                    "af": "on",
                    "ca": "on",
                    "pc": "on",
                    "pa": "on",
                    "search-filter": "Дате размещения",
                    "publishDateFrom": date_from,
                    "sortBy": "UPDATE_DATE",
                    "sortDirection": "false",
                    "recordsPerPage": str(PAGE_SIZE),
                    "pageNumber": str(page),
                }
                url = f"{EIS_BASE}/epz/order/extendedsearch/results.html"

                try:
                    html = self._fetch_html(url, params)
                except requests.RequestException as exc:
                    logger.error(f"[{self.source_name}] page {page} error: {exc}")
                    break

                soup = BeautifulSoup(html, "html.parser")
                blocks = soup.find_all("div", class_="search-registry-entry-block")

                if not blocks:
                    logger.debug(f"[{self.source_name}] empty page {page}")
                    break

                page_added = 0
                for block in blocks:
                    t = _parse_tender_block(block, self.source_name)
                    if not t or t.external_id in seen:
                        continue

                    # Stop early if dates old (results newest first)
                    if t.deadline and t.deadline < since - timedelta(days=2):
                        continue

                    local_tenders.append(t)
                    seen.add(t.external_id)
                    page_added += 1

                logger.info(f"[{self.source_name}] page={page} +{page_added} (total {len(local_tenders)})")

                if page_added == 0:
                    break

            return local_tenders

        # Run the blocking scraper in thread to keep async contract
        loop = asyncio.get_running_loop()
        try:
            result = await loop.run_in_executor(None, _sync_work)
            tenders.extend(result)
        except Exception as exc:
            logger.exception(f"[{self.source_name}] sync scraper failed: {exc}")

        logger.info(f"[{self.source_name}] finished with {len(tenders)} tenders")
        return tenders
