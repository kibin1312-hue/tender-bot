"""
Tests for filtering logic.
"""

import pytest
from datetime import datetime

from app.filters import filter_tenders, matches_keywords, matches_price, matches_region
from app.sources.base import Tender


def make_tender(title: str, description: str = "", price: float = None, region: str = None, **kw):
    return Tender(
        source="test",
        external_id="1234567890",
        title=title,
        description=description,
        price=price,
        region=region,
        url="https://example.com",
        **kw
    )


def test_keyword_or_match():
    t1 = make_tender("Интерактивная VR инсталляция для музея")
    t2 = make_tender("Обычная закупка канцтоваров")
    kws = ["VR", "интерактивн", "мультимедийн"]
    assert matches_keywords(t1, kws) is True
    assert matches_keywords(t2, kws) is False

    res = filter_tenders([t1, t2], keywords=kws)
    assert len(res) == 1
    assert res[0].title == t1.title


def test_price_range():
    t = make_tender("VR проект", price=2500000)
    assert matches_price(t, 1000000, 5000000) is True
    assert matches_price(t, 3000000, None) is False
    assert matches_price(t, None, 1000000) is False


def test_region():
    t = make_tender("Мультимедиа", region="Москва")
    assert matches_region(t, None) is True
    assert matches_region(t, "москва") is True
    assert matches_region(t, "Санкт") is False


def test_combined():
    t_good = make_tender("VR-стена для выставки", price=1800000, region="Москва")
    t_bad_price = make_tender("VR-стена", price=100000, region="Москва")
    t_bad_kw = make_tender("Поставка мебели", price=1500000, region="Москва")

    res = filter_tenders([t_good, t_bad_price, t_bad_kw], keywords=["VR"], price_min=500000, region="Москва")
    assert len(res) == 1
    assert res[0] == t_good
