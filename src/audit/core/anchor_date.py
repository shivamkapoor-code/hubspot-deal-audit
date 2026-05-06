from __future__ import annotations

from datetime import datetime
from typing import Literal

from audit.models import Deal

AnchorEvent = Literal["delivered", "sale-pending", "closed"]


def select_anchor(deal: Deal) -> tuple[datetime, AnchorEvent] | tuple[None, None]:
    """O3: Delivery Date → Sale Pending Date → Close Date."""
    if deal.delivery_date is not None:
        return deal.delivery_date, "delivered"
    if deal.sale_pending_date is not None:
        return deal.sale_pending_date, "sale-pending"
    if deal.close_date is not None:
        return deal.close_date, "closed"
    return None, None
