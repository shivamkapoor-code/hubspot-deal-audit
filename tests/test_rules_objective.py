from datetime import UTC, datetime, timedelta

from audit.core.rules_objective import (
    o1_within_window,
    o4_first_inbound_qualifies,
    o6_duration_gate,
    o7_no_prior_advisor_contact,
    o8_outbound_email,
    o9_sms_count_gate,
)
from audit.models import Activity, ActivityChannel

ANCHOR = datetime.fromisoformat("2026-04-20").replace(tzinfo=UTC)


def D(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


# ── O1 ──────────────────────────────────────────────────────────────────────

class TestO1WithinWindow:
    def test_same_day_qualifies(self) -> None:
        assert o1_within_window(ANCHOR, ANCHOR) is True

    def test_exactly_11_days_before_qualifies(self) -> None:
        assert o1_within_window(ANCHOR, ANCHOR - timedelta(days=11)) is True

    def test_12_days_before_does_not_qualify(self) -> None:
        assert o1_within_window(ANCHOR, ANCHOR - timedelta(days=12)) is False

    def test_1_day_before_qualifies(self) -> None:
        assert o1_within_window(ANCHOR, ANCHOR - timedelta(days=1)) is True

    def test_contact_after_anchor_does_not_qualify(self) -> None:
        assert o1_within_window(ANCHOR, ANCHOR + timedelta(days=1)) is False


# ── O4 ──────────────────────────────────────────────────────────────────────

class TestO4FirstInbound:
    def test_no_prior_contact_qualifies(self) -> None:
        assert o4_first_inbound_qualifies(had_prior_advisor_contact=False) is True

    def test_prior_contact_does_not_qualify_for_first_contact_rule(self) -> None:
        assert o4_first_inbound_qualifies(had_prior_advisor_contact=True) is False


# ── O6 ──────────────────────────────────────────────────────────────────────

class TestO6DurationGate:
    def test_exactly_120_seconds_passes(self) -> None:
        assert o6_duration_gate(120) is True

    def test_above_120_passes(self) -> None:
        assert o6_duration_gate(300) is True

    def test_119_seconds_fails(self) -> None:
        assert o6_duration_gate(119) is False

    def test_0_seconds_fails(self) -> None:
        assert o6_duration_gate(0) is False


# ── O7 ──────────────────────────────────────────────────────────────────────

class TestO7NoPriorAdvisorContact:
    def test_no_prior_contacts_passes(self) -> None:
        assert o7_no_prior_advisor_contact(D("2026-04-20"), []) is True

    def test_contact_exactly_11_days_before_fails(self) -> None:
        call_ts = D("2026-04-20")
        prior = [call_ts - timedelta(days=11)]
        assert o7_no_prior_advisor_contact(call_ts, prior) is False

    def test_contact_12_days_before_passes(self) -> None:
        call_ts = D("2026-04-20")
        prior = [call_ts - timedelta(days=12)]
        assert o7_no_prior_advisor_contact(call_ts, prior) is True

    def test_contact_1_day_before_fails(self) -> None:
        call_ts = D("2026-04-20")
        prior = [call_ts - timedelta(days=1)]
        assert o7_no_prior_advisor_contact(call_ts, prior) is False

    def test_contact_same_day_fails(self) -> None:
        call_ts = D("2026-04-20")
        prior = [call_ts]
        assert o7_no_prior_advisor_contact(call_ts, prior) is False

    def test_mix_old_and_recent_fails(self) -> None:
        call_ts = D("2026-04-20")
        prior = [call_ts - timedelta(days=30), call_ts - timedelta(days=5)]
        assert o7_no_prior_advisor_contact(call_ts, prior) is False


# ── O8 ──────────────────────────────────────────────────────────────────────

class TestO8OutboundEmail:
    def test_outbound_email_passes(self) -> None:
        act = Activity(
            id="e1",
            timestamp=D("2026-04-10"),
            channel=ActivityChannel.EMAIL,
            direction="outbound",
        )
        assert o8_outbound_email(act) is True

    def test_inbound_email_fails(self) -> None:
        act = Activity(
            id="e2",
            timestamp=D("2026-04-10"),
            channel=ActivityChannel.EMAIL,
            direction="inbound",
        )
        assert o8_outbound_email(act) is False

    def test_outbound_call_not_email(self) -> None:
        act = Activity(
            id="c1",
            timestamp=D("2026-04-10"),
            channel=ActivityChannel.OUTBOUND_CALL,
            direction="outbound",
        )
        assert o8_outbound_email(act) is False

    def test_sms_outbound_not_email(self) -> None:
        act = Activity(
            id="s1",
            timestamp=D("2026-04-10"),
            channel=ActivityChannel.SMS,
            direction="outbound",
        )
        assert o8_outbound_email(act) is False


# ── O9 ──────────────────────────────────────────────────────────────────────

def _sms(direction: str, advisor_id: str | None = "ADV_001") -> Activity:
    return Activity(
        id="s",
        timestamp=D("2026-04-10"),
        channel=ActivityChannel.SMS,
        direction=direction,  # type: ignore[arg-type]
        advisor_id=advisor_id,
    )


class TestO9SmsCountGate:
    def test_exactly_meets_threshold_passes(self) -> None:
        sms = [
            _sms("outbound"),
            _sms("outbound"),
            _sms("inbound", None),
            _sms("inbound", None),
        ]
        assert o9_sms_count_gate(sms, "ADV_001") is True

    def test_fewer_than_4_total_fails(self) -> None:
        sms = [_sms("outbound"), _sms("inbound", None), _sms("outbound")]
        assert o9_sms_count_gate(sms, "ADV_001") is False

    def test_fewer_than_2_from_customer_fails(self) -> None:
        sms = [
            _sms("outbound"),
            _sms("outbound"),
            _sms("outbound"),
            _sms("inbound", None),
        ]
        assert o9_sms_count_gate(sms, "ADV_001") is False

    def test_fewer_than_2_from_advisor_fails(self) -> None:
        sms = [
            _sms("outbound"),
            _sms("inbound", None),
            _sms("inbound", None),
            _sms("inbound", None),
        ]
        assert o9_sms_count_gate(sms, "ADV_001") is False

    def test_empty_fails(self) -> None:
        assert o9_sms_count_gate([], "ADV_001") is False

    def test_outbound_from_different_advisor_not_counted(self) -> None:
        sms = [
            _sms("outbound", "ADV_002"),
            _sms("outbound", "ADV_002"),
            _sms("inbound", None),
            _sms("inbound", None),
        ]
        assert o9_sms_count_gate(sms, "ADV_001") is False

    def test_large_thread_passes(self) -> None:
        sms = [_sms("outbound")] * 5 + [_sms("inbound", None)] * 5
        assert o9_sms_count_gate(sms, "ADV_001") is True
