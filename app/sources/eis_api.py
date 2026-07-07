"""
EIS API source implementation (official open data / integration services).

Uses httpx for async HTTP + XML/REST-ish access to EIS.
Supports EIS_API_TOKEN (placed in header for individualPerson_token or auth).
Handles pagination via search results.
Retry logic with exponential backoff.
Falls back gracefully; parses to Tender model.
"""

import asyncio
import os
import re
from datetime import datetime, timedelta
from typing import List, Optional

import httpx

try:
    from bs4 import BeautifulSoup  # type: ignore
except ImportError:
    BeautifulSoup = None  # type: ignore

try:
    from loguru import logger
except ImportError:
    import logging
    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger(__name__)

from .base import Tender, TenderSource

# ДОПУЩЕНИЕ: Официальный "REST/XML" доступ реализован через публичный поиск + заголовок токена.
# Полноценный SOAP getDocsIP (int44) возвращает ZIP-архивы и сложен для инкрементального "since".
# Здесь используем публичный /extendedsearch с токеном в заголовке (если задан) для совместимости.
# Токен передаётся как individualPerson_token (как в официальной документации сервисов отдачи).
# Для реального bulk-XML лучше расширить с использованием getDocs + разбором архива.

EIS_BASE = "https://zakupki.gov.ru"
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:127.0) Gecko/20100101 Firefox/127.0",
]
MAX_PAGES = 25
PAGE_SIZE = 50
RETRY_ATTEMPTS = 3
RETRY_BASE_DELAY = 1.5


def _get_logger():
    return logger


def _rotate_ua() -> str:
    import random
    return random.choice(USER_AGENTS)


def _parse_price(text: str) -> Optional[float]:
    """Parse Russian price text like '1 234 567,89 ₽' -> 1234567.89"""
    if not text:
        return None
    # Prefer price near currency or НМЦ marker
    m = re.search(r'(?:НМЦ|начальн|максимальн|₽|руб)[^\d]*([\d\s.,]+)', text, re.IGNORECASE)
    if not m:
        m = re.search(r'([\d\s.,]{3,})[^\d]*?(?:₽|руб|руб\.|RUB)', text, re.IGNORECASE)
    if not m:
        m = re.search(r'([\d\s.,]{4,})', text)
    if not m:
        return None
    num = m.group(1).replace('\xa0', ' ').replace(' ', '').replace(',', '.').strip()
    num = re.sub(r'\.$', '', num)
    try:
        val = float(num)
        if val > 100:
            return val
    except (ValueError, TypeError):
        pass
    return None


def _parse_datetime(text: str) -> Optional[datetime]:
    """Parse common EIS date formats."""
    if not text:
        return None
    text = text.strip().replace('\xa0', ' ')
    formats = [
        "%d.%m.%Y %H:%M",
        "%d.%m.%Y %H:%M:%S",
        "%d.%m.%Y",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M",
    ]
    for fmt in formats:
        try:
            return datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    # Fallback with dateutil if present
    try:
        from dateutil import parser as date_parser  # type: ignore
        return date_parser.parse(text, dayfirst=True, fuzzy=True)
    except Exception:
        return None


def _extract_text(el) -> str:
    if el is None:
        return ""
    return el.get_text(separator=" ", strip=True)


def _find_by_label(block, labels: List[str]) -> Optional[str]:
    """Find value next to a label containing one of labels (case-insensitive)."""
    text = _extract_text(block).lower()
    for label in labels:
        if label.lower() in text:
            pattern = rf'{re.escape(label)}[:\s]*([^\n\r<]+)'
            m = re.search(pattern, _extract_text(block), re.IGNORECASE)
            if m:
                return m.group(1).strip()[:300]
    return None


def _extract_customer(block) -> Optional[str]:
    txt = _extract_text(block)
    for lbl in ["заказчик", "организация", "размещающая организация"]:
        if lbl in txt.lower():
            m = re.search(rf'{lbl}[:\s]*([A-Za-zА-Яа-яЁё0-9\s\.\-\"]+?)(?:\s*(НМЦ|ОКПД|₽|руб|Оконч|регион|$))', txt, re.IGNORECASE)
            if m:
                return m.group(1).strip()[:250]
    for el in block.find_all(["div", "span", "dd", "p"]):
        et = _extract_text(el).lower()
        if "заказчик" in et or "организация" in et:
            try:
                nxt = el.find_next_sibling()
                if nxt:
                    sib = _extract_text(nxt)
                    if sib and len(sib) > 3 and "заказчик" not in sib.lower():
                        return sib[:250]
            except Exception:
                pass
    return None


def _extract_deadline(block) -> Optional[datetime]:
    txt = _extract_text(block)
    m = re.search(r'(?:окончани|подач|срок подачи|deadline)[:\s]*([0-9]{1,2}\.[0-9]{1,2}\.[0-9]{4}(?:\s+[0-9:]+)?)', txt, re.IGNORECASE)
    if m:
        return _parse_datetime(m.group(1))
    m2 = re.search(r'([0-9]{1,2}\.[0-9]{1,2}\.[0-9]{4})', txt)
    if m2:
        return _parse_datetime(m2.group(1))
    return None


def _parse_tender_block(block, source: str) -> Optional[Tender]:
    """Extract Tender from a search-registry-entry-block div."""
    if block is None:
        return None

    full_text = _extract_text(block)

    # external_id + url (regNumber is canonical)
    external_id = ""
    url = ""
    for a in block.find_all("a", href=True):
        href = a.get("href", "") if hasattr(a, "get") else (getattr(a, "attrs", {}) or {}).get("href", "") or ""
        m = re.search(r"(?:regNumber|purchaseNumber|noticeId)=(\d{10,})", href)
        if m:
            external_id = m.group(1)
            url = href if href.startswith("http") else f"{EIS_BASE}{href}"
            break

    if not external_id:
        # fallback from text "№ 12345678901234567890"
        m = re.search(r"№\s*(\d{10,20})", full_text)
        if m:
            external_id = m.group(1)
        # try construct url if possible
        if external_id:
            url = f"{EIS_BASE}/epz/order/notice/ea44/view/common-info.html?regNumber={external_id}"

    if not external_id or not url:
        return None

    # Title / object info
    title = ""
    title_el = (
        block.find("div", class_=lambda c: c and "title" in str(c).lower())
        or block.find("span", class_=lambda c: c and "title" in str(c).lower())
        or block.find("div", class_="registry-entry__header-mid__title")
    )
    title = _extract_text(title_el)[:500].strip() or full_text[:120].strip()
    if not title or len(title) < 5 or ("№" in title and len(title) > 60):
        mtitle = re.search(r'(?:title|object|закупк|поставк|оказан)[^\n:]*?[:\s]*([А-Яа-яA-Za-zЁё][^\n<]{8,140}?)(?:\s*(?:Заказчик|НМЦ|₽|ОКПД|Оконч|регион|$))', full_text, re.IGNORECASE)
        if mtitle:
            title = mtitle.group(1).strip()
        else:
            mtitle2 = re.search(r'№\s*\d+\s*([А-Яа-яA-Za-zЁё][^\n<]{8,120})', full_text)
            if mtitle2:
                title = mtitle2.group(1).strip()
        if not title or len(title) < 5:
            title = f"Tender {external_id}"
    title = title.strip(" \t\n\r,.:;-")

    # Customer
    customer = _extract_customer(block)
    if not customer:
        customer = _find_by_label(block, ["заказчик", "организация", "customer", "размещающая организация"])
        if not customer:
            cust_el = block.find(class_=lambda c: c and ("customer" in str(c).lower() or "org" in str(c).lower()))
            customer = _extract_text(cust_el)[:250] if cust_el else None

    # Price (НМЦК)
    price = None
    price_el = block.find(string=re.compile(r"НМЦ|начальн|максимальн|price|₽|руб", re.I))
    if price_el:
        price = _parse_price(_extract_text(price_el.parent if hasattr(price_el, "parent") else price_el))
    if price is None:
        price = _parse_price(full_text)

    # Region
    region = _find_by_label(block, ["регион", "местонахождение", "субъект", "location"])
    if not region:
        region = _find_by_label(block, ["заказчик"])

    # OKPD
    okpd_code = None
    m_okpd = re.search(r"ОКПД2?[:\s]*([\d.]{3,})", full_text, re.IGNORECASE)
    if m_okpd:
        okpd_code = m_okpd.group(1).strip()

    # Deadline (окончание подачи)
    deadline = _extract_deadline(block)
    if not deadline:
        dl_text = _find_by_label(block, ["окончани", "подач", "срок", "deadline", "заявк"])
        if dl_text:
            deadline = _parse_datetime(dl_text)

    # Description (short from object)
    description = title  # or extract more if present in block
    # contact
    contact_email = None
    email_m = re.search(r"[\w\.-]+@[\w\.-]+\.\w{2,}", full_text)
    if email_m:
        contact_email = email_m.group(0)

    # Filter bad
    if not title or len(title) < 3:
        title = f"Tender {external_id}"

    try:
        t = Tender(
            source=source,
            external_id=external_id,
            title=title,
            description=description[:1000] if description else None,
            customer=customer,
            price=price,
            region=region,
            okpd_code=okpd_code,
            deadline=deadline,
            url=url,
            contact_email=contact_email,
            fetched_at=datetime.utcnow(),
        )
        return t
    except Exception as exc:
        logger.warning(f"Failed to build Tender for {external_id}: {exc}")
        return None


async def _fetch_page(client: httpx.AsyncClient, url: str, params: dict, headers: dict) -> str:
    """Fetch with basic retry."""
    last_exc = None
    for attempt in range(RETRY_ATTEMPTS):
        try:
            resp = await client.get(url, params=params, headers=headers, timeout=30.0, follow_redirects=True)
            resp.raise_for_status()
            return resp.text
        except Exception as exc:
            last_exc = exc
            delay = RETRY_BASE_DELAY * (2 ** attempt)
            logger.warning(f"API fetch attempt {attempt+1} failed for {url}: {exc}. Retry in {delay}s")
            await asyncio.sleep(delay)
    raise last_exc  # type: ignore


class EISApiSource(TenderSource):
    """EIS source backed by official integration / open data paths using httpx."""

    source_name = "eis_api"

    def __init__(self):
        self.token = os.getenv("EIS_API_TOKEN")
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                headers={"Accept": "text/html,application/xhtml+xml"},
                http2=True,
            )
        return self._client

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    async def fetch_new_tenders(self, since: datetime) -> List[Tender]:
        logger.info(f"[{self.source_name}] fetch_new_tenders since={since}")
        client = await self._get_client()

        headers = {
            "User-Agent": _rotate_ua(),
            "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
        }
        if self.token:
            # ДОПУЩЕНИЕ: Токен из EIS_API_TOKEN используется именно в этом заголовке для сервисов ЕИС.
            headers["individualPerson_token"] = self.token

        tenders: List[Tender] = []
        seen_ids = set()

        date_from = since.strftime("%d.%m.%Y")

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
                html = await _fetch_page(client, url, params, headers)
            except Exception as exc:
                logger.error(f"[{self.source_name}] page {page} fetch failed: {exc}")
                break

            if BeautifulSoup is None:
                # ДОПУЩЕНИЕ: Без bs4 используем упрощённый regex-парсинг (хуже качество).
                logger.warning("BeautifulSoup not available in eis_api; using regex fallback")
                blocks_html = re.findall(r'<div[^>]*search-registry-entry-block[^>]*>.*?</div>\s*</div>', html, re.DOTALL | re.IGNORECASE)
                for bh in blocks_html[:PAGE_SIZE]:
                    # very crude
                    m = re.search(r'regNumber=(\d{10,})', bh)
                    if not m:
                        continue
                    ext_id = m.group(1)
                    if ext_id in seen_ids:
                        continue
                    t = Tender(
                        source=self.source_name,
                        external_id=ext_id,
                        title=re.search(r'<a[^>]*>([^<]{10,200})</a>', bh).group(1) if re.search(r'<a[^>]*>([^<]{10,200})</a>', bh) else f"Tender {ext_id}",
                        url=f"{EIS_BASE}/epz/order/extendedsearch/results.html",
                        fetched_at=datetime.utcnow(),
                    )
                    tenders.append(t)
                    seen_ids.add(ext_id)
            else:
                soup = BeautifulSoup(html, "html.parser")
                blocks = soup.find_all("div", class_="search-registry-entry-block")
                if not blocks:
                    logger.debug(f"[{self.source_name}] No blocks on page {page}, stopping")
                    break

                page_new = 0
                oldest_on_page = None
                for block in blocks:
                    t = _parse_tender_block(block, self.source_name)
                    if not t:
                        continue
                    if t.external_id in seen_ids:
                        continue

                    # Client-side date filter using deadline or fetched (conservative)
                    if t.deadline and t.deadline < since - timedelta(days=1):
                        # results are recent-first; we can break early
                        continue

                    tenders.append(t)
                    seen_ids.add(t.external_id)
                    page_new += 1

                    if t.deadline:
                        if oldest_on_page is None or t.deadline < oldest_on_page:
                            oldest_on_page = t.deadline

                logger.info(f"[{self.source_name}] page={page} got {page_new} new tenders (total={len(tenders)})")

                if page_new == 0 and page > 1:
                    break

            # small polite delay even for API path (EIS can be sensitive)
            await asyncio.sleep(0.8)

        logger.info(f"[{self.source_name}] completed: {len(tenders)} tenders")
        return tenders
