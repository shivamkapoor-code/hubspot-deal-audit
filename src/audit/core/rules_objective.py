"""
Pure functions implementing Objective rules O1, O2, O4–O9.
No I/O. Each function returns bool (gate passes or fails).
"""
from __future__ import annotations

from datetime import datetime, timedelta

from audit.models import Activity, ActivityChannel

OWNERSHIP_WINDOW_DAYS = 11
OUTBOUND_CALL_MIN_SECONDS = 120  # 2 minutes (O6)
SMS_MIN_TOTAL = 4
SMS_MIN_FROM_CUSTOMER = 2
SMS_MIN_FROM_ADVISOR = 2


def o1_within_window(anchor_date: datetime, last_qualifying_contact: datetime) -> bool:
    """O1: True if last qualifying contact is within the 11-day ownership window before anchor."""
    delta = anchor_date - last_qualifying_contact
    return timedelta(0) <= delta <= timedelta(days=OWNERSHIP_WINDOW_DAYS)


# O2: window reset — not a separate function; callers replace last_qualifying_contact with the
# new event timestamp. Documented here as a reminder that any new qualifying event resets O1.


def o4_first_inbound_qualifies(*, had_prior_advisor_contact: bool) -> bool:
    """O4: True if no pre-sale advisor has previously contacted this customer (first inbound)."""
    return not had_prior_advisor_contact


# O5: Inbound Calls — subsequent. Delegates to O1 at anchor-check time; no separate function.


def o6_duration_gate(duration_seconds: int) -> bool:
    """O6: True if the outbound call lasted at least 2 minutes."""
    return duration_seconds >= OUTBOUND_CALL_MIN_SECONDS


def o7_no_prior_advisor_contact(
    call_timestamp: datetime,
    prior_advisor_contacts: list[datetime],
) -> bool:
    """O7: True if no advisor contacted the customer in the 11 days before this outbound call."""
    cutoff = call_timestamp - timedelta(days=OWNERSHIP_WINDOW_DAYS)
    return not any(cutoff <= ts <= call_timestamp for ts in prior_advisor_contacts)


def o8_outbound_email(activity: Activity) -> bool:
    """O8: True if this activity is an outbound email from an advisor to the customer."""
    return activity.channel == ActivityChannel.EMAIL and activity.direction == "outbound"


def o9_sms_count_gate(sms_activities: list[Activity], advisor_id: str) -> bool:
    """O9: ≥4 total msgs, ≥2 from customer (inbound), ≥2 from this advisor (outbound)."""
    total = len(sms_activities)
    from_customer = sum(1 for a in sms_activities if a.direction == "inbound")
    from_advisor = sum(
        1
        for a in sms_activities
        if a.advisor_id == advisor_id and a.direction == "outbound"
    )
    return (
        total >= SMS_MIN_TOTAL
        and from_customer >= SMS_MIN_FROM_CUSTOMER
        and from_advisor >= SMS_MIN_FROM_ADVISOR
    )
