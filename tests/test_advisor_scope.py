from datetime import UTC, date, datetime

from audit.core.advisor_scope import filter_to_advisors
from audit.models import Activity, ActivityChannel, Advisor


def D(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


ALICE = Advisor(name="Alice", hubspot_user_id="ADV_001", active_from=date(2025, 1, 1))
BOB = Advisor(
    name="Bob",
    hubspot_user_id="ADV_002",
    active_from=date(2025, 6, 1),
    active_to=date(2025, 12, 31),
)
CAROL = Advisor(name="Carol", hubspot_user_id="ADV_003", active_from=date(2026, 1, 1))
ALL_ADVISORS = [ALICE, BOB, CAROL]


def _act(advisor_id: str, ts: str, channel: ActivityChannel = ActivityChannel.EMAIL) -> Activity:
    return Activity(id="a1", timestamp=D(ts), channel=channel, advisor_id=advisor_id)


def test_activity_by_listed_active_advisor_is_kept() -> None:
    acts = [_act("ADV_001", "2026-04-10")]
    result = filter_to_advisors(acts, ALL_ADVISORS)
    assert len(result) == 1


def test_activity_by_unknown_advisor_is_excluded() -> None:
    acts = [_act("UNKNOWN_99", "2026-04-10")]
    result = filter_to_advisors(acts, ALL_ADVISORS)
    assert result == []


def test_activity_before_advisor_active_from_is_excluded() -> None:
    acts = [_act("ADV_001", "2024-12-31")]  # Alice starts 2025-01-01
    result = filter_to_advisors(acts, ALL_ADVISORS)
    assert result == []


def test_activity_after_advisor_active_to_is_excluded() -> None:
    acts = [_act("ADV_002", "2026-01-15")]  # Bob ended 2025-12-31
    result = filter_to_advisors(acts, ALL_ADVISORS)
    assert result == []


def test_activity_on_last_day_of_active_range_is_kept() -> None:
    acts = [_act("ADV_002", "2025-12-31")]
    result = filter_to_advisors(acts, ALL_ADVISORS)
    assert len(result) == 1


def test_activity_with_no_advisor_id_is_excluded() -> None:
    act = Activity(id="a1", timestamp=D("2026-04-10"), channel=ActivityChannel.EMAIL)
    result = filter_to_advisors([act], ALL_ADVISORS)
    assert result == []


def test_mixed_list_returns_only_valid() -> None:
    acts = [
        _act("ADV_001", "2026-04-10"),  # valid: Alice active
        _act("UNKNOWN", "2026-04-10"),  # invalid: not in list
        _act("ADV_002", "2026-04-10"),  # invalid: Bob ended 2025-12-31
        _act("ADV_003", "2026-03-01"),  # valid: Carol active from 2026-01-01
    ]
    result = filter_to_advisors(acts, ALL_ADVISORS)
    assert len(result) == 2
    assert {r.advisor_id for r in result} == {"ADV_001", "ADV_003"}
