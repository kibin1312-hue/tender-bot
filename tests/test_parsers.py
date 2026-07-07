"""
Tests for tender parsing from HTML (scraper / api fallback).

Uses realistic fragment of zakupki.gov.ru search results.
"""

import pytest
from bs4 import BeautifulSoup
from datetime import datetime

from app.sources.eis_scraper import _parse_tender_block as scraper_parse
from app.sources.eis_api import _parse_tender_block as api_parse  # shares similar logic


SAMPLE_HTML_BLOCK = """
<div class="search-registry-entry-block">
  <div class="registry-entry__header">
    <div class="registry-entry__header-mid__title">
      <a href="/epz/order/notice/ea44/view/common-info.html?regNumber=0322200000124000123">Создание VR-экспозиции и мультимедийного контента для музея</a>
    </div>
  </div>
  <div class="registry-entry__body">
    <div>Заказчик: ГБУК "Музей истории Москвы"</div>
    <div>НМЦК: 4 850 000,00 ₽</div>
    <div>ОКПД2: 62.01</div>
    <div>Окончание подачи заявок: 25.07.2026 15:00</div>
    <div>Регион: г. Москва</div>
    <div>Контакт: zakupki@mosmuseum.ru</div>
  </div>
</div>
"""


def test_parse_block_extracts_fields():
    soup = BeautifulSoup(SAMPLE_HTML_BLOCK, "html.parser")
    block = soup.find("div", class_="search-registry-entry-block")

    t = scraper_parse(block, "eis_scraper")
    assert t is not None
    assert t.external_id == "0322200000124000123"
    assert "VR-экспозиции" in t.title
    assert t.customer and "Музей" in t.customer
    assert t.price and t.price > 4800000
    assert t.okpd_code == "62.01"
    assert t.region and "Москва" in t.region
    assert t.contact_email == "zakupki@mosmuseum.ru"
    assert t.deadline is not None
    assert t.deadline.month == 7
    assert "zakupki.gov.ru" in t.url or t.url.startswith("http")


def test_parse_handles_missing_price():
    html = SAMPLE_HTML_BLOCK.replace("4 850 000,00 ₽", "")
    soup = BeautifulSoup(html, "html.parser")
    block = soup.find("div", class_="search-registry-entry-block")
    t = scraper_parse(block, "test")
    # Still parses, price may be None or extracted from other
    assert t is not None
    assert t.external_id == "0322200000124000123"
