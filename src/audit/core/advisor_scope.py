from __future__ import annotations

from audit.models import Activity, Advisor


def filter_to_advisors(
    activities: list[Activity],
    advisors: list[Advisor],
) -> list[Activity]:
    """Return only activities by allow-listed advisors active at the event timestamp."""
    advisor_map = {a.hubspot_user_id: a for a in advisors}
    result: list[Activity] = []
    for act in activities:
        if act.advisor_id is None:
            continue
        advisor = advisor_map.get(act.advisor_id)
        if advisor is None:
            continue
        event_date = act.timestamp.date()
        if event_date < advisor.active_from:
            continue
        if advisor.active_to is not None and event_date > advisor.active_to:
            continue
        result.append(act)
    return result
