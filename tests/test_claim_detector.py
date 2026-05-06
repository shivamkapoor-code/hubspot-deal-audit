"""
20 handcrafted full-deal timelines covering every verdict type and channel combination.
Uses LLMJudgeStub (always DEFERRED) for Phase 1.
"""
from datetime import UTC, datetime

import pytest

from audit.adapters.llm_judge_stub import LLMJudgeStub
from audit.core.claim_detector import detect_claim
from audit.models import Activity, ActivityChannel, Deal, Verdict

STUB = LLMJudgeStub()


def D(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


def _deal(
    delivery: str | None = None,
    sale_pending: str | None = None,
    close: str | None = None,
) -> Deal:
    return Deal(
        reference_id="REF-001",
        customer_name="Test Customer",
        delivery_date=D(delivery) if delivery else None,
        sale_pending_date=D(sale_pending) if sale_pending else None,
        close_date=D(close) if close else None,
    )


def _email(ts: str, advisor_id: str = "ADV_001", advisor_name: str = "Alice") -> Activity:
    return Activity(
        id=f"e-{ts}",
        timestamp=D(ts),
        channel=ActivityChannel.EMAIL,
        direction="outbound",
        advisor_id=advisor_id,
        advisor_name=advisor_name,
    )


def _inbound_call(ts: str, advisor_id: str = "ADV_001", advisor_name: str = "Alice") -> Activity:
    return Activity(
        id=f"ic-{ts}",
        timestamp=D(ts),
        channel=ActivityChannel.INBOUND_CALL,
        advisor_id=advisor_id,
        advisor_name=advisor_name,
    )


def _outbound_call(
    ts: str,
    duration_seconds: int = 300,
    advisor_id: str = "ADV_001",
    advisor_name: str = "Alice",
) -> Activity:
    return Activity(
        id=f"oc-{ts}",
        timestamp=D(ts),
        channel=ActivityChannel.OUTBOUND_CALL,
        duration_seconds=duration_seconds,
        advisor_id=advisor_id,
        advisor_name=advisor_name,
    )


def _sms(
    ts: str,
    direction: str = "outbound",
    advisor_id: str | None = "ADV_001",
    advisor_name: str = "Alice",
) -> Activity:
    return Activity(
        id=f"sms-{ts}-{direction}",
        timestamp=D(ts),
        channel=ActivityChannel.SMS,
        direction=direction,  # type: ignore[arg-type]
        advisor_id=advisor_id if direction == "outbound" else None,
        advisor_name=advisor_name,
    )


# ── 1. Simple email within window → Should Be Assigned ──────────────────────

@pytest.mark.asyncio
async def test_01_outbound_email_within_window_should_be_assigned() -> None:
    deal = _deal(delivery="2026-04-20")
    result = await detect_claim(deal, [_email("2026-04-15")], STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED
    assert result.suggested_advisor == "Alice"
    assert result.anchor_event == "delivered"


# ── 2. Email outside 11-day window → Correctly Unassigned ───────────────────

@pytest.mark.asyncio
async def test_02_email_outside_window_correctly_unassigned() -> None:
    deal = _deal(delivery="2026-04-20")
    result = await detect_claim(deal, [_email("2026-04-08")], STUB)  # 12 days before
    assert result.verdict == Verdict.CORRECTLY_UNASSIGNED


# ── 3. Inbound call, first contact → Should Be Assigned ─────────────────────

@pytest.mark.asyncio
async def test_03_first_inbound_call_should_be_assigned() -> None:
    deal = _deal(delivery="2026-04-20")
    result = await detect_claim(deal, [_inbound_call("2026-04-15")], STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED
    assert result.suggested_advisor == "Alice"


# ── 4. Subsequent inbound call by different advisor within window ─────────────

@pytest.mark.asyncio
async def test_04_subsequent_inbound_call_within_window() -> None:
    deal = _deal(delivery="2026-04-20")
    activities = [
        _email("2026-04-01", "ADV_001", "Alice"),         # sets prior contact
        _inbound_call("2026-04-15", "ADV_002", "Bob"),    # subsequent inbound
    ]
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED
    assert result.suggested_advisor == "Bob"  # most recent qualifying contact


# ── 5. Outbound call O6+O7 pass → Possible (stub DEFERRED) ──────────────────

@pytest.mark.asyncio
async def test_05_outbound_call_objective_gates_pass_possible() -> None:
    deal = _deal(delivery="2026-04-20")
    result = await detect_claim(deal, [_outbound_call("2026-04-15", 300)], STUB)
    assert result.verdict == Verdict.POSSIBLE_NEEDS_SUBJECTIVE_REVIEW
    assert result.suggested_advisor == "Alice"


# ── 6. Outbound call, duration too short (O6 fails) → Correctly Unassigned ──

@pytest.mark.asyncio
async def test_06_outbound_call_too_short_correctly_unassigned() -> None:
    deal = _deal(delivery="2026-04-20")
    result = await detect_claim(deal, [_outbound_call("2026-04-15", 60)], STUB)
    assert result.verdict == Verdict.CORRECTLY_UNASSIGNED


# ── 7. Outbound call O7 fails (prior advisor contact within 11 days) ─────────

@pytest.mark.asyncio
async def test_07_outbound_call_o7_fails_correctly_unassigned() -> None:
    deal = _deal(delivery="2026-04-20")
    activities = [
        _email("2026-04-05", "ADV_001", "Alice"),           # Alice contacts — 15 days before anchor
        _outbound_call("2026-04-10", 300, "ADV_002", "Bob"),  # Bob calls 5 days later → O7 fails
    ]
    result = await detect_claim(deal, activities, STUB)
    # Bob's outbound call fails O7 (Alice contacted within prior 11 days of Bob's call).
    # Alice's email is 15 days before anchor → outside O1 window.
    assert result.verdict == Verdict.CORRECTLY_UNASSIGNED


# ── 8. SMS O9 passes → Possible (stub DEFERRED) ─────────────────────────────

@pytest.mark.asyncio
async def test_08_sms_o9_passes_possible() -> None:
    deal = _deal(delivery="2026-04-20")
    activities = [
        _sms("2026-04-12", "outbound"),
        _sms("2026-04-13", "outbound"),
        _sms("2026-04-14", "inbound"),
        _sms("2026-04-15", "inbound"),
    ]
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.POSSIBLE_NEEDS_SUBJECTIVE_REVIEW
    assert result.suggested_advisor == "Alice"


# ── 9. SMS O9 fails (not enough messages) → Correctly Unassigned ────────────

@pytest.mark.asyncio
async def test_09_sms_o9_fails_correctly_unassigned() -> None:
    deal = _deal(delivery="2026-04-20")
    activities = [
        _sms("2026-04-15", "outbound"),
        _sms("2026-04-16", "inbound"),
    ]
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.CORRECTLY_UNASSIGNED


# ── 10. No activities → Correctly Unassigned ────────────────────────────────

@pytest.mark.asyncio
async def test_10_no_activities_correctly_unassigned() -> None:
    deal = _deal(delivery="2026-04-20")
    result = await detect_claim(deal, [], STUB)
    assert result.verdict == Verdict.CORRECTLY_UNASSIGNED


# ── 11. Missing anchor date → Needs Data Review ──────────────────────────────

@pytest.mark.asyncio
async def test_11_no_anchor_date_needs_data_review() -> None:
    deal = Deal(reference_id="REF-001", customer_name="No Dates")
    result = await detect_claim(deal, [_email("2026-04-15")], STUB)
    assert result.verdict == Verdict.NEEDS_DATA_REVIEW


# ── 12. Anchor from sale_pending (delivery absent) ───────────────────────────

@pytest.mark.asyncio
async def test_12_anchor_from_sale_pending() -> None:
    deal = _deal(sale_pending="2026-04-18")
    result = await detect_claim(deal, [_email("2026-04-10")], STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED
    assert result.anchor_event == "sale-pending"


# ── 13. Anchor from close_date (delivery and sale_pending absent) ─────────────

@pytest.mark.asyncio
async def test_13_anchor_from_close_date() -> None:
    deal = _deal(close="2026-04-18")
    result = await detect_claim(deal, [_email("2026-04-10")], STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED
    assert result.anchor_event == "closed"


# ── 14. Two advisors — most recent qualifying contact wins ───────────────────

@pytest.mark.asyncio
async def test_14_multiple_advisors_most_recent_wins() -> None:
    deal = _deal(delivery="2026-04-20")
    activities = [
        _email("2026-04-05", "ADV_001", "Alice"),   # 15 days before anchor → OUTSIDE window
        _email("2026-04-15", "ADV_002", "Bob"),     # 5 days before anchor → inside window
    ]
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED
    assert result.suggested_advisor == "Bob"


# ── 15. Email on anchor date (boundary O1) → qualifies ──────────────────────

@pytest.mark.asyncio
async def test_15_email_on_anchor_date_qualifies() -> None:
    deal = _deal(delivery="2026-04-20")
    result = await detect_claim(deal, [_email("2026-04-20")], STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED


# ── 16. Email exactly 11 days before anchor (boundary O1) → qualifies ────────

@pytest.mark.asyncio
async def test_16_email_exactly_11_days_before_qualifies() -> None:
    deal = _deal(delivery="2026-04-20")
    result = await detect_claim(deal, [_email("2026-04-09")], STUB)  # exactly 11 days
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED


# ── 17. Activity after anchor excluded ──────────────────────────────────────

@pytest.mark.asyncio
async def test_17_activities_after_anchor_excluded() -> None:
    deal = _deal(delivery="2026-04-20")
    result = await detect_claim(deal, [_email("2026-04-21")], STUB)  # 1 day AFTER anchor
    assert result.verdict == Verdict.CORRECTLY_UNASSIGNED


# ── 18. Mixed channels — email within window overrides expired outbound call ──

@pytest.mark.asyncio
async def test_18_mixed_channels_email_wins() -> None:
    deal = _deal(delivery="2026-04-20")
    activities = [
        _outbound_call("2026-04-01", 300, "ADV_001", "Alice"),  # >11 days before anchor, misses O1
        _email("2026-04-15", "ADV_001", "Alice"),  # within window → determines verdict
    ]
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED
    assert result.suggested_advisor == "Alice"


# ── 19. O2 window reset: second email resets the 11-day clock ───────────────

@pytest.mark.asyncio
async def test_19_o2_window_reset_extends_ownership() -> None:
    deal = _deal(delivery="2026-04-20")
    activities = [
        _email("2026-04-01", "ADV_001", "Alice"),   # 19 days before anchor — alone would miss O1
        _email("2026-04-12", "ADV_001", "Alice"),   # 8 days before — resets window → qualifies
    ]
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED


# ── 20. Inbound call after anchor date is excluded from consideration ─────────

@pytest.mark.asyncio
async def test_20_inbound_call_after_anchor_ignored() -> None:
    deal = _deal(delivery="2026-04-20")
    result = await detect_claim(deal, [_inbound_call("2026-04-21")], STUB)
    assert result.verdict == Verdict.CORRECTLY_UNASSIGNED
