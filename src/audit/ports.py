from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from audit.models import Activity, AuditResult, Deal, SubjectiveJudgment


@runtime_checkable
class Clock(Protocol):
    def now(self) -> datetime: ...


@runtime_checkable
class DealReader(Protocol):
    def read_deals(self) -> list[Deal]: ...


@runtime_checkable
class ActivityFetcher(Protocol):
    async def fetch_activities(self, contact_id: str) -> list[Activity]: ...


@runtime_checkable
class VerdictWriter(Protocol):
    async def write_results(self, results: list[AuditResult], run_label: str) -> None: ...


@runtime_checkable
class LLMJudge(Protocol):
    async def judge(self, rule: str, context: dict[str, object]) -> SubjectiveJudgment: ...
