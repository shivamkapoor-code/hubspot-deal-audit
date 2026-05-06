"""HubSpot CRM adapter — fetches deal dates and engagement timeline for a contact."""
from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import httpx

from audit.models import Activity, ActivityChannel, Deal

_BASE = "https://api.hubapi.com"
_OWNER_CACHE: dict[str, str] = {}


def _parse_dt(val: str | None) -> datetime | None:
    if not val:
        return None
    try:
        return datetime.fromisoformat(val.replace("Z", "+00:00"))
    except ValueError:
        pass
    try:
        return datetime.fromtimestamp(int(val) / 1000, tz=UTC)
    except Exception:
        return None


class HubSpotClient:
    def __init__(self, token: str, deal_props: dict[str, str] | None = None) -> None:
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        self._deal_props = deal_props or {
            "delivery_date": "delivery_date",
            "sale_pending_date": "sale_pending_date",
            "close_date": "closedate",
        }
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> HubSpotClient:
        self._client = httpx.AsyncClient(
            headers=self._headers, timeout=30, base_url=_BASE
        )
        return self

    async def __aexit__(self, *_: Any) -> None:
        if self._client:
            await self._client.aclose()

    async def _get(self, path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
        assert self._client, "Use as async context manager"
        for attempt in range(4):
            r = await self._client.get(path, params=params)
            if r.status_code == 429:
                wait = float(r.headers.get("Retry-After", "2")) * (attempt + 1)
                await asyncio.sleep(wait)
                continue
            r.raise_for_status()
            return r.json()  # type: ignore[no-any-return]
        raise RuntimeError(f"Rate-limited after retries: {path}")

    async def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        assert self._client
        r = await self._client.post(path, json=body)
        r.raise_for_status()
        return r.json()  # type: ignore[no-any-return]

    async def _owner_name(self, owner_id: str) -> str:
        if owner_id in _OWNER_CACHE:
            return _OWNER_CACHE[owner_id]
        try:
            data = await self._get(f"/crm/v3/owners/{owner_id}")
            name = f"{data.get('firstName', '')} {data.get('lastName', '')}".strip()
        except Exception:
            name = owner_id
        _OWNER_CACHE[owner_id] = name
        return name

    async def get_deal_for_contact(self, contact_id: str) -> Deal:
        assoc = await self._get(f"/crm/v3/objects/contacts/{contact_id}/associations/deals")
        results = assoc.get("results", [])
        if not results:
            return Deal(
                reference_id="NO-DEAL",
                customer_name="Unknown",
                hubspot_contact_id=contact_id,
            )

        deal_id = results[0]["id"]
        dp = self._deal_props
        prop_names = ",".join([
            dp.get("delivery_date", "delivery_date"),
            dp.get("sale_pending_date", "sale_pending_date"),
            dp.get("close_date", "closedate"),
            "dealname",
        ])

        deal_data = await self._get(
            f"/crm/v3/objects/deals/{deal_id}",
            params={"properties": prop_names},
        )
        props = deal_data.get("properties", {})

        return Deal(
            reference_id=deal_id,
            customer_name=props.get("dealname") or "Unknown",
            hubspot_contact_id=contact_id,
            delivery_date=_parse_dt(props.get(dp.get("delivery_date", "delivery_date"))),
            sale_pending_date=_parse_dt(
                props.get(dp.get("sale_pending_date", "sale_pending_date"))
            ),
            close_date=_parse_dt(props.get(dp.get("close_date", "closedate"))),
        )

    async def _associated_ids(self, contact_id: str, object_type: str) -> list[str]:
        data = await self._get(
            f"/crm/v3/objects/contacts/{contact_id}/associations/{object_type}"
        )
        return [r["id"] for r in data.get("results", [])]

    async def _batch_read(
        self, object_type: str, ids: list[str], properties: list[str]
    ) -> list[dict[str, Any]]:
        if not ids:
            return []
        results: list[dict[str, Any]] = []
        for i in range(0, len(ids), 100):
            chunk = ids[i : i + 100]
            resp = await self._post(
                f"/crm/v3/objects/{object_type}/batch/read",
                {"inputs": [{"id": id_} for id_ in chunk], "properties": properties},
            )
            results.extend(resp.get("results", []))
        return results

    async def _call_to_activity(self, obj: dict[str, Any]) -> Activity | None:
        props = obj.get("properties", {})
        ts = _parse_dt(props.get("hs_timestamp"))
        if ts is None:
            return None
        direction = (props.get("hs_call_direction") or "").upper()
        channel = (
            ActivityChannel.OUTBOUND_CALL
            if direction == "OUTBOUND"
            else ActivityChannel.INBOUND_CALL
        )
        dur_ms_raw = props.get("hs_call_duration") or "0"
        try:
            duration_seconds = int(int(dur_ms_raw) / 1000)
        except (ValueError, TypeError):
            duration_seconds = 0
        owner_id = props.get("hubspot_owner_id")
        return Activity(
            id=str(obj["id"]),
            timestamp=ts,
            channel=channel,
            advisor_id=str(owner_id) if owner_id else None,
            advisor_name=await self._owner_name(str(owner_id)) if owner_id else None,
            duration_seconds=duration_seconds,
            direction="outbound" if direction == "OUTBOUND" else "inbound",
        )

    async def _email_to_activity(self, obj: dict[str, Any]) -> Activity | None:
        props = obj.get("properties", {})
        ts = _parse_dt(props.get("hs_timestamp"))
        if ts is None:
            return None
        email_type = (props.get("hs_email_direction") or "EMAIL").upper()
        direction = "inbound" if email_type in ("INCOMING_EMAIL", "FORWARDED_EMAIL") else "outbound"
        owner_id = props.get("hubspot_owner_id")
        return Activity(
            id=str(obj["id"]),
            timestamp=ts,
            channel=ActivityChannel.EMAIL,
            advisor_id=str(owner_id) if owner_id else None,
            advisor_name=await self._owner_name(str(owner_id)) if owner_id else None,
            direction=direction,  # type: ignore[arg-type]
        )

    async def fetch_activities(self, contact_id: str) -> list[Activity]:
        call_ids, email_ids = await asyncio.gather(
            self._associated_ids(contact_id, "calls"),
            self._associated_ids(contact_id, "emails"),
        )
        call_objs, email_objs = await asyncio.gather(
            self._batch_read(
                "calls",
                call_ids,
                ["hs_timestamp", "hs_call_direction", "hs_call_duration", "hubspot_owner_id"],
            ),
            self._batch_read(
                "emails",
                email_ids,
                ["hs_timestamp", "hs_email_direction", "hubspot_owner_id"],
            ),
        )

        activities: list[Activity] = []
        for obj in call_objs:
            act = await self._call_to_activity(obj)
            if act:
                activities.append(act)
        for obj in email_objs:
            act = await self._email_to_activity(obj)
            if act:
                activities.append(act)

        return sorted(activities, key=lambda a: a.timestamp)
