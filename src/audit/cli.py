"""CLI entrypoint: --contact-id / --deal-ref"""
from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

from audit.adapters.hubspot import HubSpotClient
from audit.adapters.llm_judge_stub import LLMJudgeStub
from audit.core.advisor_scope import filter_to_advisors
from audit.core.claim_detector import detect_claim
from audit.models import Advisor

_CONFIG = Path(__file__).parent.parent.parent / "config"


def _load_advisors() -> list[Advisor]:
    with open(_CONFIG / "advisors.yaml") as f:
        data = yaml.safe_load(f)
    return [Advisor(**a) for a in data["advisors"]]


def _load_deal_props() -> dict[str, str]:
    with open(_CONFIG / "settings.yaml") as f:
        settings = yaml.safe_load(f)
    return settings.get("hubspot", {}).get("deal_properties", {})  # type: ignore[no-any-return]


async def _run(contact_id: str, deal_ref: str | None) -> None:
    load_dotenv(dotenv_path=_CONFIG.parent / ".env")
    token = os.environ.get("HUBSPOT_PRIVATE_APP_TOKEN", "")
    if not token:
        raise SystemExit("HUBSPOT_PRIVATE_APP_TOKEN not set in .env")

    advisors = _load_advisors()
    deal_props = _load_deal_props()

    print(f"\nFetching data for contact {contact_id} …")
    async with HubSpotClient(token, deal_props) as hs:
        deal, activities = await asyncio.gather(
            hs.get_deal_for_contact(contact_id),
            hs.fetch_activities(contact_id),
        )

    if deal_ref:
        deal = deal.model_copy(update={"reference_id": deal_ref})

    scoped = filter_to_advisors(activities, advisors)

    print(f"Deal      : {deal.customer_name!r}  (id={deal.reference_id})")
    print(f"Activities: {len(activities)} fetched  →  {len(scoped)} after advisor filter")
    if deal.delivery_date:
        print(f"Delivery  : {deal.delivery_date.date()}")
    if deal.sale_pending_date:
        print(f"Sale Pend : {deal.sale_pending_date.date()}")
    if deal.close_date:
        print(f"Close     : {deal.close_date.date()}")
    print()

    result = await detect_claim(deal, scoped, LLMJudgeStub())

    print(f"Verdict   : {result.verdict.value}")
    if result.suggested_advisor:
        print(f"Advisor   : {result.suggested_advisor}  ({result.suggested_hubspot_id})")
    if result.anchor_event and result.anchor_date:
        print(f"Anchor    : {result.anchor_event}  {result.anchor_date.date()}")
    if result.reason:
        print(f"Reason    : {result.reason}")
    if result.evidence:
        print("Evidence  :")
        for line in result.evidence:
            print(f"  {line}")
    print()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="HubSpot Pre-Sale Missed-Claim Detector — single-contact audit"
    )
    parser.add_argument("--contact-id", required=True, help="HubSpot contact ID")
    parser.add_argument("--deal-ref", default=None, help="Reference label override (optional)")
    args = parser.parse_args()
    asyncio.run(_run(args.contact_id, args.deal_ref))


if __name__ == "__main__":
    main()
