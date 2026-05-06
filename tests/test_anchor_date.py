from datetime import UTC, datetime

from audit.core.anchor_date import select_anchor
from audit.models import Deal


def D(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


def _deal(**kwargs: object) -> Deal:
    return Deal(reference_id="REF-001", customer_name="Test Customer", **kwargs)  # type: ignore[arg-type]


def test_delivery_date_takes_priority() -> None:
    deal = _deal(
        delivery_date=D("2026-04-20"),
        sale_pending_date=D("2026-04-15"),
        close_date=D("2026-04-10"),
    )
    dt, event = select_anchor(deal)
    assert dt == D("2026-04-20")
    assert event == "delivered"


def test_sale_pending_when_no_delivery() -> None:
    deal = _deal(sale_pending_date=D("2026-04-15"), close_date=D("2026-04-10"))
    dt, event = select_anchor(deal)
    assert dt == D("2026-04-15")
    assert event == "sale-pending"


def test_close_date_when_no_delivery_or_sale_pending() -> None:
    deal = _deal(close_date=D("2026-04-10"))
    dt, event = select_anchor(deal)
    assert dt == D("2026-04-10")
    assert event == "closed"


def test_no_dates_returns_none_pair() -> None:
    deal = _deal()
    dt, event = select_anchor(deal)
    assert dt is None
    assert event is None
