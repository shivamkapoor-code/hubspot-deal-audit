"""
detect_claim: walks a scoped activity timeline and emits an AuditResult.

Ownership model
---------------
- A qualifying event establishes an advisor's claim and resets the 11-day window (O1/O2).
- At anchor date, the advisor with the most recent qualifying event whose O1 window still
  covers the anchor wins. Ties broken by latest event timestamp.
- Hybrid channels (OutboundCall with O6∧O7 / SMS with O9) need S1/S2 respectively.
  Phase 1 LLMJudgeStub returns DEFERRED → verdict becomes Possible–NeedsSubjectiveReview.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from audit.core.anchor_date import select_anchor
from audit.core.rules_objective import (
    o1_within_window,
    o4_first_inbound_qualifies,
    o6_duration_gate,
    o7_no_prior_advisor_contact,
    o8_outbound_email,
    o9_sms_count_gate,
)
from audit.models import Activity, ActivityChannel, AuditResult, Deal, SubjectiveJudgment, Verdict
from audit.ports import LLMJudge


@dataclass
class _AdvisorState:
    advisor_id: str
    advisor_name: str | None
    last_qualifying_ts: datetime | None = None
    last_qualifying_is_hybrid: bool = False
    sms_activities: list[Activity] = field(default_factory=list)
    all_qualifying_ts: list[datetime] = field(default_factory=list)


def _all_contact_timestamps(states: dict[str, _AdvisorState]) -> list[datetime]:
    """All qualifying timestamps across every advisor, for O7 cross-advisor check."""
    result: list[datetime] = []
    for s in states.values():
        result.extend(s.all_qualifying_ts)
    return result


async def detect_claim(
    deal: Deal,
    scoped_activities: list[Activity],
    llm_judge: LLMJudge,
) -> AuditResult:
    anchor_dt, anchor_event = select_anchor(deal)

    if anchor_dt is None:
        return AuditResult(
            deal=deal,
            verdict=Verdict.NEEDS_DATA_REVIEW,
            reason="No anchor date (deal missing Delivery, Sale Pending, and Close dates).",
        )

    timeline = sorted(
        (a for a in scoped_activities if a.timestamp <= anchor_dt),
        key=lambda a: a.timestamp,
    )

    states: dict[str, _AdvisorState] = {}
    had_any_prior_advisor_contact = False
    evidence: list[str] = []
    # SMS messages from the customer (advisor_id=None) are collected globally so O9 can count them.
    inbound_sms: list[Activity] = []

    for act in timeline:
        # Inbound SMS (customer → advisor) have no advisor_id; collect them for O9 counting.
        if act.channel == ActivityChannel.SMS and act.direction == "inbound":
            inbound_sms.append(act)
            continue

        if act.advisor_id is None:
            continue

        aid = act.advisor_id
        if aid not in states:
            states[aid] = _AdvisorState(advisor_id=aid, advisor_name=act.advisor_name)
        st = states[aid]

        ts_label = act.timestamp.strftime("%Y-%m-%d %H:%M")

        if act.channel == ActivityChannel.EMAIL:
            if o8_outbound_email(act):
                st.last_qualifying_ts = act.timestamp
                st.last_qualifying_is_hybrid = False
                st.all_qualifying_ts.append(act.timestamp)
                had_any_prior_advisor_contact = True
                evidence.append(
                    f"[{ts_label}] Email — {act.advisor_name or aid} — outbound — O8 ✓"
                )

        elif act.channel == ActivityChannel.INBOUND_CALL:
            if o4_first_inbound_qualifies(had_prior_advisor_contact=had_any_prior_advisor_contact):
                label = "O4 (first contact)"
            else:
                label = "O5 (subsequent)"
            st.last_qualifying_ts = act.timestamp
            st.last_qualifying_is_hybrid = False
            st.all_qualifying_ts.append(act.timestamp)
            had_any_prior_advisor_contact = True
            evidence.append(
                f"[{ts_label}] InboundCall — {act.advisor_name or aid} — {label} ✓"
            )

        elif act.channel == ActivityChannel.OUTBOUND_CALL:
            dur = act.duration_seconds or 0
            # O7 checks all advisor contacts that happened strictly before this call
            prior_contacts = [t for t in _all_contact_timestamps(states) if t < act.timestamp]
            o6_ok = o6_duration_gate(dur)
            o7_ok = o7_no_prior_advisor_contact(act.timestamp, prior_contacts)

            if o6_ok and o7_ok:
                st.last_qualifying_ts = act.timestamp
                st.last_qualifying_is_hybrid = True
                st.all_qualifying_ts.append(act.timestamp)
                had_any_prior_advisor_contact = True
                evidence.append(
                    f"[{ts_label}] OutboundCall — {act.advisor_name or aid} — "
                    f"{dur}s — O6 ✓ O7 ✓ (S1 pending)"
                )
            else:
                gates = f"O6={'✓' if o6_ok else '✗'} O7={'✓' if o7_ok else '✗'}"
                evidence.append(
                    f"[{ts_label}] OutboundCall — {act.advisor_name or aid} — {dur}s — {gates} ✗"
                )

        elif act.channel == ActivityChannel.SMS:
            # Outbound SMS (advisor → customer): attributed to this advisor's thread.
            st.sms_activities.append(act)
            had_any_prior_advisor_contact = True

        # NOTE: ActivityChannel.NOTE is not a qualifying channel under any rule.

    # Evaluate SMS O9 after collecting all messages per advisor.
    # Each advisor's thread = their outbound SMS + all inbound SMS (customer messages).
    for st in states.values():
        thread = st.sms_activities + inbound_sms
        if thread and o9_sms_count_gate(thread, st.advisor_id):
            last_sms_ts = max(a.timestamp for a in st.sms_activities)
            if st.last_qualifying_ts is None or last_sms_ts > st.last_qualifying_ts:
                st.last_qualifying_ts = last_sms_ts
                st.last_qualifying_is_hybrid = True
            ts_label = last_sms_ts.strftime("%Y-%m-%d %H:%M")
            evidence.append(
                f"[{ts_label}] SMS — {st.advisor_name or st.advisor_id} — "
                f"{len(st.sms_activities)} msgs — O9 ✓ (S2 pending)"
            )

    # Pick the advisor with the most recent qualifying event whose O1 window covers anchor
    best: _AdvisorState | None = None
    for st in states.values():
        if st.last_qualifying_ts is None:
            continue
        if not o1_within_window(anchor_dt, st.last_qualifying_ts):
            continue
        if best is None or st.last_qualifying_ts > best.last_qualifying_ts:  # type: ignore[operator]
            best = st

    if best is None:
        return AuditResult(
            deal=deal,
            verdict=Verdict.CORRECTLY_UNASSIGNED,
            anchor_event=anchor_event,
            anchor_date=anchor_dt,
            reason="No advisor's qualifying contact falls within the 11-day window before anchor.",
            evidence=evidence,
        )

    if best.last_qualifying_is_hybrid:
        rule = "S2"
        if any(
            a.channel == ActivityChannel.OUTBOUND_CALL
            and a.advisor_id == best.advisor_id
            and a.timestamp == best.last_qualifying_ts
            for a in timeline
        ):
            rule = "S1"

        judgment = await llm_judge.judge(
            rule=rule,
            context={"advisor_id": best.advisor_id, "deal_id": deal.reference_id},
        )

        if judgment == SubjectiveJudgment.DEFERRED:
            return AuditResult(
                deal=deal,
                verdict=Verdict.POSSIBLE_NEEDS_SUBJECTIVE_REVIEW,
                suggested_advisor=best.advisor_name,
                suggested_hubspot_id=best.advisor_id,
                anchor_event=anchor_event,
                anchor_date=anchor_dt,
                reason=(
                    f"Objective gates pass for {best.advisor_name or best.advisor_id}; "
                    f"Subjective review required ({rule})."
                ),
                evidence=evidence,
            )
        if judgment == SubjectiveJudgment.QUALIFIES:
            pass  # falls through to SHOULD_BE_ASSIGNED below
        elif judgment == SubjectiveJudgment.DOES_NOT_QUALIFY:
            return AuditResult(
                deal=deal,
                verdict=Verdict.CORRECTLY_UNASSIGNED,
                anchor_event=anchor_event,
                anchor_date=anchor_dt,
                reason=(
                    f"LLM judge: {best.advisor_name or best.advisor_id} "
                    f"does not qualify ({rule})."
                ),
                evidence=evidence,
            )
        else:  # AMBIGUOUS
            return AuditResult(
                deal=deal,
                verdict=Verdict.NEEDS_DATA_REVIEW,
                suggested_advisor=best.advisor_name,
                suggested_hubspot_id=best.advisor_id,
                anchor_event=anchor_event,
                anchor_date=anchor_dt,
                reason=f"LLM judge returned ambiguous verdict for {rule}.",
                evidence=evidence,
            )

    return AuditResult(
        deal=deal,
        verdict=Verdict.SHOULD_BE_ASSIGNED,
        suggested_advisor=best.advisor_name,
        suggested_hubspot_id=best.advisor_id,
        anchor_event=anchor_event,
        anchor_date=anchor_dt,
        reason=(
            f"{best.advisor_name or best.advisor_id} qualifies via "
            f"last contact on {best.last_qualifying_ts.strftime('%Y-%m-%d')}; "
            f"window covers anchor {anchor_dt.strftime('%Y-%m-%d')}."
        ),
        evidence=evidence,
    )
