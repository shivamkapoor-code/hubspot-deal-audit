# HubSpot Pre-Sale Missed-Claim Detector — Phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship a fully TDD'd, fixture-driven Objective detector (O1–O9) that walks HubSpot deal timelines and emits verdicts with zero API calls.

**Architecture:** Hexagonal (ports & adapters) with a pure-Python core. Core consumes typed `Activity` / `Deal` models and emits `AuditResult`. All I/O sits in adapters behind Protocol ports; Phase 1 has a stub `LLMJudge` that returns `NeedsSubjectiveReview`.

**Tech Stack:** Python 3.12+, uv, Pydantic v2, pytest, ruff, mypy, structlog, httpx, diskcache, google-api-python-client, python-dotenv.

---

## File Map

| File | Responsibility |
|------|---------------|
| `pyproject.toml` | uv project, deps, tool config (ruff, mypy, pytest) |
| `src/audit/models.py` | `Deal`, `Activity`, `AuditResult`, `Advisor`, `Verdict`, `ActivityChannel`, `SubjectiveJudgment` |
| `src/audit/ports.py` | `Clock`, `DealReader`, `ActivityFetcher`, `VerdictWriter`, `LLMJudge` Protocol definitions |
| `src/audit/core/anchor_date.py` | `select_anchor(deal) → (datetime, str) | (None, None)` — O3 |
| `src/audit/core/advisor_scope.py` | `filter_to_advisors(activities, advisors) → list[Activity]` |
| `src/audit/core/rules_objective.py` | Pure functions for O1, O2, O4–O9 |
| `src/audit/core/claim_detector.py` | `detect_claim(deal, scoped_activities, llm_judge) → AuditResult` |
| `src/audit/adapters/llm_judge_stub.py` | `LLMJudgeStub` — always returns `SubjectiveJudgment.DEFERRED` |
| `tests/fixtures/advisors.yaml` | Fixture allow-list (3 advisors with date ranges) |
| `tests/test_anchor_date.py` | O3 rule coverage |
| `tests/test_advisor_scope.py` | Allow-list filtering |
| `tests/test_rules_objective.py` | O1, O2, O4–O9 — 100% rule coverage |
| `tests/test_claim_detector.py` | ≥15 full-deal timeline verdicts |
| `.github/workflows/ci.yml` | ruff + mypy + pytest on PR |
| `config/advisors.yaml` | Real advisor allow-list skeleton |
| `config/settings.yaml` | Sheet IDs, schedule, semaphore limits |

---

### Task 1: pyproject.toml + project skeleton

**Files:**
- Create: `pyproject.toml`
- Create: `src/audit/__init__.py`
- Create: `src/audit/cli.py`
- Create: `src/audit/core/__init__.py`
- Create: `src/audit/adapters/__init__.py`
- Create: `src/audit/prompts/rules_definition.md`
- Create: `tests/__init__.py`
- Create: `tests/fixtures/` (directory)
- Create: `.github/workflows/ci.yml`
- Create: `.github/workflows/audit.yml`
- Create: `config/advisors.yaml`
- Create: `config/settings.yaml`
- Create: `.env.example`

- [ ] **Step 1: Create pyproject.toml**

```toml
[project]
name = "hubspot-deal-audit"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
    "pydantic>=2.0",
    "httpx>=0.27",
    "structlog>=24.0",
    "diskcache>=5.6",
    "google-api-python-client>=2.0",
    "python-dotenv>=1.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-asyncio>=0.23",
    "ruff>=0.4",
    "mypy>=1.10",
    "pyyaml>=6.0",
]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/audit"]

[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"

[tool.ruff]
line-length = 100
src = ["src"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP"]

[tool.mypy]
python_version = "3.12"
strict = true
mypy_path = "src"
```

- [ ] **Step 2: Create skeleton files**

`src/audit/__init__.py` — empty

`src/audit/cli.py`:
```python
"""CLI entrypoint: --month / --deal-id / --dry-run"""
```

`src/audit/core/__init__.py` — empty
`src/audit/adapters/__init__.py` — empty
`tests/__init__.py` — empty

`src/audit/prompts/rules_definition.md`:
```markdown
# Pre-Sale Ownership Rules (Phase 2 system prompt — reserved)
```

`config/advisors.yaml`:
```yaml
# name, hubspot_user_id, active_from, active_to (null = still active)
advisors:
  - name: Henry
    hubspot_user_id: "HUB_001"
    active_from: "2024-01-01"
    active_to: null
  - name: Aaron
    hubspot_user_id: "HUB_002"
    active_from: "2024-01-01"
    active_to: null
```

`config/settings.yaml`:
```yaml
sheets:
  master_sip_tracker_id: "1sorYmbt8dGlUVr107ZCU-AJ4tOnTrWqymGYF7MUMypE"
  unassigned_completed_tab: "Unassigned-Completed"
  audit_sheet_id: ""  # TBD
concurrency:
  hubspot_semaphore: 5
  sheets_semaphore: 3
schedule:
  cron: "0 6 * * 1"
```

`.env.example`:
```
HUBSPOT_PRIVATE_APP_TOKEN=pat-na1-...
GOOGLE_SA_JSON=path/to/service-account.json
# ANTHROPIC_API_KEY=sk-ant-...  # Phase 2 only
```

`.github/workflows/ci.yml`:
```yaml
name: CI
on:
  push:
    branches: [main]
  pull_request:
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v3
      - run: uv sync --extra dev
      - run: uv run ruff check src tests
      - run: uv run mypy src
      - run: uv run pytest
```

`.github/workflows/audit.yml`:
```yaml
name: Weekly Audit
on:
  schedule:
    - cron: "0 6 * * 1"
  workflow_dispatch:
    inputs:
      month:
        description: "YYYY-MM to audit"
        required: false
jobs:
  audit:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v3
      - run: uv sync
      - run: uv run python -m audit.cli --month ${{ github.event.inputs.month || '' }}
        env:
          HUBSPOT_PRIVATE_APP_TOKEN: ${{ secrets.HUBSPOT_PRIVATE_APP_TOKEN }}
          GOOGLE_SA_JSON: ${{ secrets.GOOGLE_SA_JSON }}
```

- [ ] **Step 3: Install deps and verify**

```bash
cd ~/Documents/hubspot-deal-audit
uv sync --extra dev
uv run python -c "import audit; print('ok')"
```
Expected: `ok`

---

### Task 2: models.py

**Files:**
- Create: `src/audit/models.py`

- [ ] **Step 1: Write models.py**

```python
from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class Verdict(str, Enum):
    SHOULD_BE_ASSIGNED = "Should Be Assigned"
    POSSIBLE_NEEDS_SUBJECTIVE_REVIEW = "Possible — Needs Subjective Review"
    NEEDS_DATA_REVIEW = "Needs Data Review"
    CORRECTLY_UNASSIGNED = "Correctly Unassigned"


class ActivityChannel(str, Enum):
    INBOUND_CALL = "InboundCall"
    OUTBOUND_CALL = "OutboundCall"
    EMAIL = "Email"
    SMS = "SMS"
    NOTE = "Note"


class SubjectiveJudgment(str, Enum):
    QUALIFIES = "qualifies"
    DOES_NOT_QUALIFY = "does_not_qualify"
    AMBIGUOUS = "ambiguous"
    DEFERRED = "deferred"  # Phase 1 stub: not yet judged


class Deal(BaseModel):
    reference_id: str
    customer_name: str
    customer_email: str | None = None
    hubspot_contact_id: str | None = None
    delivery_date: datetime | None = None
    sale_pending_date: datetime | None = None
    close_date: datetime | None = None


class Activity(BaseModel):
    id: str
    timestamp: datetime
    channel: ActivityChannel
    advisor_id: str | None = None
    advisor_name: str | None = None
    duration_seconds: int | None = None  # calls only
    direction: Literal["inbound", "outbound"] | None = None
    body: str | None = None


class Advisor(BaseModel):
    name: str
    hubspot_user_id: str
    active_from: date
    active_to: date | None = None


class AuditResult(BaseModel):
    deal: Deal
    verdict: Verdict
    suggested_advisor: str | None = None
    suggested_hubspot_id: str | None = None
    reason: str | None = None
    evidence: list[str] = Field(default_factory=list)
    anchor_event: Literal["delivered", "sale-pending", "closed"] | None = None
    anchor_date: datetime | None = None
```

- [ ] **Step 2: Verify models import**

```bash
uv run python -c "from audit.models import Deal, Activity, AuditResult, Advisor, Verdict; print('models ok')"
```
Expected: `models ok`

---

### Task 3: ports.py

**Files:**
- Create: `src/audit/ports.py`

- [ ] **Step 1: Write ports.py**

```python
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
```

- [ ] **Step 2: Verify ports import**

```bash
uv run python -c "from audit.ports import Clock, DealReader, ActivityFetcher, VerdictWriter, LLMJudge; print('ports ok')"
```
Expected: `ports ok`

---

### Task 4: core/anchor_date.py + tests

**Files:**
- Create: `src/audit/core/anchor_date.py`
- Create: `tests/test_anchor_date.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_anchor_date.py
from datetime import datetime, timezone

import pytest

from audit.core.anchor_date import select_anchor
from audit.models import Deal

UTC = timezone.utc
D = lambda s: datetime.fromisoformat(s).replace(tzinfo=UTC)


def _deal(**kwargs) -> Deal:
    return Deal(reference_id="REF-001", customer_name="Test Customer", **kwargs)


def test_delivery_date_takes_priority():
    deal = _deal(
        delivery_date=D("2026-04-20"),
        sale_pending_date=D("2026-04-15"),
        close_date=D("2026-04-10"),
    )
    dt, event = select_anchor(deal)
    assert dt == D("2026-04-20")
    assert event == "delivered"


def test_sale_pending_when_no_delivery():
    deal = _deal(sale_pending_date=D("2026-04-15"), close_date=D("2026-04-10"))
    dt, event = select_anchor(deal)
    assert dt == D("2026-04-15")
    assert event == "sale-pending"


def test_close_date_when_no_delivery_or_sale_pending():
    deal = _deal(close_date=D("2026-04-10"))
    dt, event = select_anchor(deal)
    assert dt == D("2026-04-10")
    assert event == "closed"


def test_no_dates_returns_none_pair():
    deal = _deal()
    dt, event = select_anchor(deal)
    assert dt is None
    assert event is None
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_anchor_date.py -v
```
Expected: `ModuleNotFoundError` or `ImportError` (anchor_date doesn't exist yet)

- [ ] **Step 3: Write anchor_date.py**

```python
# src/audit/core/anchor_date.py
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
```

- [ ] **Step 4: Run tests — expect green**

```bash
uv run pytest tests/test_anchor_date.py -v
```
Expected: 4 passed

---

### Task 5: core/advisor_scope.py + tests

**Files:**
- Create: `tests/fixtures/advisors.yaml`
- Create: `src/audit/core/advisor_scope.py`
- Create: `tests/test_advisor_scope.py`

- [ ] **Step 1: Write fixture advisors.yaml**

```yaml
# tests/fixtures/advisors.yaml
advisors:
  - name: Alice
    hubspot_user_id: "ADV_001"
    active_from: "2025-01-01"
    active_to: null
  - name: Bob
    hubspot_user_id: "ADV_002"
    active_from: "2025-06-01"
    active_to: "2025-12-31"
  - name: Carol
    hubspot_user_id: "ADV_003"
    active_from: "2026-01-01"
    active_to: null
```

- [ ] **Step 2: Write failing tests**

```python
# tests/test_advisor_scope.py
from datetime import date, datetime, timezone

import pytest

from audit.core.advisor_scope import filter_to_advisors
from audit.models import Activity, ActivityChannel, Advisor

UTC = timezone.utc
D = lambda s: datetime.fromisoformat(s).replace(tzinfo=UTC)

ALICE = Advisor(name="Alice", hubspot_user_id="ADV_001", active_from=date(2025, 1, 1))
BOB = Advisor(
    name="Bob",
    hubspot_user_id="ADV_002",
    active_from=date(2025, 6, 1),
    active_to=date(2025, 12, 31),
)
CAROL = Advisor(name="Carol", hubspot_user_id="ADV_003", active_from=date(2026, 1, 1))
ALL_ADVISORS = [ALICE, BOB, CAROL]


def _act(advisor_id: str, ts: str, channel=ActivityChannel.EMAIL) -> Activity:
    return Activity(id="a1", timestamp=D(ts), channel=channel, advisor_id=advisor_id)


def test_activity_by_listed_active_advisor_is_kept():
    acts = [_act("ADV_001", "2026-04-10")]
    result = filter_to_advisors(acts, ALL_ADVISORS)
    assert len(result) == 1


def test_activity_by_unknown_advisor_is_excluded():
    acts = [_act("UNKNOWN_99", "2026-04-10")]
    result = filter_to_advisors(acts, ALL_ADVISORS)
    assert result == []


def test_activity_before_advisor_active_from_is_excluded():
    acts = [_act("ADV_001", "2024-12-31")]  # Alice starts 2025-01-01
    result = filter_to_advisors(acts, ALL_ADVISORS)
    assert result == []


def test_activity_after_advisor_active_to_is_excluded():
    acts = [_act("ADV_002", "2026-01-15")]  # Bob ended 2025-12-31
    result = filter_to_advisors(acts, ALL_ADVISORS)
    assert result == []


def test_activity_on_last_day_of_active_range_is_kept():
    acts = [_act("ADV_002", "2025-12-31")]
    result = filter_to_advisors(acts, ALL_ADVISORS)
    assert len(result) == 1


def test_activity_with_no_advisor_id_is_excluded():
    act = Activity(id="a1", timestamp=D("2026-04-10"), channel=ActivityChannel.EMAIL)
    result = filter_to_advisors([act], ALL_ADVISORS)
    assert result == []


def test_mixed_list_returns_only_valid():
    acts = [
        _act("ADV_001", "2026-04-10"),   # valid
        _act("UNKNOWN", "2026-04-10"),   # invalid: unknown
        _act("ADV_002", "2026-04-10"),   # invalid: Bob ended 2025-12-31
        _act("ADV_003", "2026-03-01"),   # valid
    ]
    result = filter_to_advisors(acts, ALL_ADVISORS)
    assert len(result) == 2
    assert {r.advisor_id for r in result} == {"ADV_001", "ADV_003"}
```

- [ ] **Step 3: Run tests to verify they fail**

```bash
uv run pytest tests/test_advisor_scope.py -v
```
Expected: `ImportError`

- [ ] **Step 4: Write advisor_scope.py**

```python
# src/audit/core/advisor_scope.py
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
```

- [ ] **Step 5: Run tests — expect green**

```bash
uv run pytest tests/test_advisor_scope.py -v
```
Expected: 7 passed

---

### Task 6: core/rules_objective.py + tests (100% O1, O2, O4–O9)

**Files:**
- Create: `src/audit/core/rules_objective.py`
- Create: `tests/test_rules_objective.py`

- [ ] **Step 1: Write rules_objective.py**

```python
# src/audit/core/rules_objective.py
"""
Pure functions implementing Objective rules O1, O2, O4–O9.
No I/O. Each function returns bool (passes/fails the gate).
"""
from __future__ import annotations

from datetime import datetime, timedelta

from audit.models import Activity, ActivityChannel

OWNERSHIP_WINDOW_DAYS = 11
OUTBOUND_CALL_MIN_SECONDS = 120  # 2 minutes
SMS_MIN_TOTAL = 4
SMS_MIN_FROM_CUSTOMER = 2
SMS_MIN_FROM_ADVISOR = 2


# O1: 11-day ownership window
def o1_within_window(anchor_date: datetime, last_qualifying_contact: datetime) -> bool:
    """True if last qualifying contact is within 11 days before anchor."""
    delta = anchor_date - last_qualifying_contact
    return timedelta(0) <= delta <= timedelta(days=OWNERSHIP_WINDOW_DAYS)


# O2: window reset — not a function; callers replace last_qualifying_contact timestamp.
# Documented here as a reminder that establishing a new qualifying event resets the window.

# O4: Inbound Calls — first contact
def o4_first_inbound_qualifies(had_prior_advisor_contact: bool) -> bool:
    """True if no pre-sale advisor has contacted this customer before."""
    return not had_prior_advisor_contact


# O5: Inbound Calls — subsequent (delegate to O1; callers apply o1_within_window)

# O6: Outbound Calls — duration gate
def o6_duration_gate(duration_seconds: int) -> bool:
    """True if call duration is at least 2 minutes."""
    return duration_seconds >= OUTBOUND_CALL_MIN_SECONDS


# O7: Outbound Calls — 11-day gate (no advisor contact in prior 11 days)
def o7_no_prior_advisor_contact(
    call_timestamp: datetime,
    prior_advisor_contacts: list[datetime],
) -> bool:
    """True if no advisor contacted the customer in the 11 days before this call."""
    cutoff = call_timestamp - timedelta(days=OWNERSHIP_WINDOW_DAYS)
    return not any(cutoff <= ts < call_timestamp for ts in prior_advisor_contacts)


# O8: Email — response = ownership
def o8_outbound_email(activity: Activity) -> bool:
    """True if this is an outbound email from an advisor to the customer."""
    return (
        activity.channel == ActivityChannel.EMAIL and activity.direction == "outbound"
    )


# O9: SMS — count gate
def o9_sms_count_gate(
    sms_activities: list[Activity],
    advisor_id: str,
) -> bool:
    """True if thread meets: ≥4 total, ≥2 from customer (inbound), ≥2 from advisor (outbound)."""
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
```

- [ ] **Step 2: Write failing tests (100% rule coverage)**

```python
# tests/test_rules_objective.py
from datetime import datetime, timedelta, timezone

import pytest

from audit.core.rules_objective import (
    o1_within_window,
    o4_first_inbound_qualifies,
    o6_duration_gate,
    o7_no_prior_advisor_contact,
    o8_outbound_email,
    o9_sms_count_gate,
)
from audit.models import Activity, ActivityChannel

UTC = timezone.utc
D = lambda s: datetime.fromisoformat(s).replace(tzinfo=UTC)
ANCHOR = D("2026-04-20")


# ── O1 ──────────────────────────────────────────────────────────────────────
class TestO1WithinWindow:
    def test_same_day_qualifies(self):
        assert o1_within_window(ANCHOR, ANCHOR) is True

    def test_exactly_11_days_before_qualifies(self):
        assert o1_within_window(ANCHOR, ANCHOR - timedelta(days=11)) is True

    def test_12_days_before_does_not_qualify(self):
        assert o1_within_window(ANCHOR, ANCHOR - timedelta(days=12)) is False

    def test_1_day_before_qualifies(self):
        assert o1_within_window(ANCHOR, ANCHOR - timedelta(days=1)) is True

    def test_contact_after_anchor_does_not_qualify(self):
        # Contacts after anchor shouldn't be in scope; still returns False for safety
        assert o1_within_window(ANCHOR, ANCHOR + timedelta(days=1)) is False


# ── O4 ──────────────────────────────────────────────────────────────────────
class TestO4FirstInbound:
    def test_no_prior_contact_qualifies(self):
        assert o4_first_inbound_qualifies(had_prior_advisor_contact=False) is True

    def test_prior_contact_does_not_qualify(self):
        assert o4_first_inbound_qualifies(had_prior_advisor_contact=True) is False


# ── O6 ──────────────────────────────────────────────────────────────────────
class TestO6DurationGate:
    def test_exactly_120_seconds_passes(self):
        assert o6_duration_gate(120) is True

    def test_above_120_passes(self):
        assert o6_duration_gate(300) is True

    def test_119_seconds_fails(self):
        assert o6_duration_gate(119) is False

    def test_0_seconds_fails(self):
        assert o6_duration_gate(0) is False


# ── O7 ──────────────────────────────────────────────────────────────────────
class TestO7NoPriorAdvisorContact:
    def test_no_prior_contacts_passes(self):
        assert o7_no_prior_advisor_contact(D("2026-04-20"), []) is True

    def test_contact_exactly_11_days_before_fails(self):
        call_ts = D("2026-04-20")
        prior = [call_ts - timedelta(days=11)]
        assert o7_no_prior_advisor_contact(call_ts, prior) is False

    def test_contact_12_days_before_passes(self):
        call_ts = D("2026-04-20")
        prior = [call_ts - timedelta(days=12)]
        assert o7_no_prior_advisor_contact(call_ts, prior) is True

    def test_contact_1_day_before_fails(self):
        call_ts = D("2026-04-20")
        prior = [call_ts - timedelta(days=1)]
        assert o7_no_prior_advisor_contact(call_ts, prior) is False

    def test_contact_same_day_fails(self):
        call_ts = D("2026-04-20")
        prior = [call_ts]
        assert o7_no_prior_advisor_contact(call_ts, prior) is False

    def test_mix_old_and_recent_fails(self):
        call_ts = D("2026-04-20")
        prior = [call_ts - timedelta(days=30), call_ts - timedelta(days=5)]
        assert o7_no_prior_advisor_contact(call_ts, prior) is False


# ── O8 ──────────────────────────────────────────────────────────────────────
class TestO8OutboundEmail:
    def test_outbound_email_passes(self):
        act = Activity(
            id="e1",
            timestamp=D("2026-04-10"),
            channel=ActivityChannel.EMAIL,
            direction="outbound",
        )
        assert o8_outbound_email(act) is True

    def test_inbound_email_fails(self):
        act = Activity(
            id="e2",
            timestamp=D("2026-04-10"),
            channel=ActivityChannel.EMAIL,
            direction="inbound",
        )
        assert o8_outbound_email(act) is False

    def test_outbound_call_fails(self):
        act = Activity(
            id="c1",
            timestamp=D("2026-04-10"),
            channel=ActivityChannel.OUTBOUND_CALL,
            direction="outbound",
        )
        assert o8_outbound_email(act) is False

    def test_sms_outbound_fails(self):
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
    def test_exactly_meets_threshold_passes(self):
        sms = [
            _sms("outbound"),
            _sms("outbound"),
            _sms("inbound", None),
            _sms("inbound", None),
        ]
        assert o9_sms_count_gate(sms, "ADV_001") is True

    def test_fewer_than_4_total_fails(self):
        sms = [_sms("outbound"), _sms("inbound", None), _sms("outbound")]
        assert o9_sms_count_gate(sms, "ADV_001") is False

    def test_fewer_than_2_from_customer_fails(self):
        sms = [
            _sms("outbound"),
            _sms("outbound"),
            _sms("outbound"),
            _sms("inbound", None),
        ]
        assert o9_sms_count_gate(sms, "ADV_001") is False

    def test_fewer_than_2_from_advisor_fails(self):
        sms = [
            _sms("outbound"),
            _sms("inbound", None),
            _sms("inbound", None),
            _sms("inbound", None),
        ]
        assert o9_sms_count_gate(sms, "ADV_001") is False

    def test_empty_fails(self):
        assert o9_sms_count_gate([], "ADV_001") is False

    def test_outbound_from_different_advisor_not_counted(self):
        # ADV_002's outbound messages shouldn't count toward ADV_001's tally
        sms = [
            _sms("outbound", "ADV_002"),
            _sms("outbound", "ADV_002"),
            _sms("inbound", None),
            _sms("inbound", None),
        ]
        assert o9_sms_count_gate(sms, "ADV_001") is False

    def test_large_thread_passes(self):
        sms = [_sms("outbound")] * 5 + [_sms("inbound", None)] * 5
        assert o9_sms_count_gate(sms, "ADV_001") is True
```

- [ ] **Step 3: Run failing tests**

```bash
uv run pytest tests/test_rules_objective.py -v
```
Expected: `ImportError`

- [ ] **Step 4: Run tests after writing rules_objective.py — expect green**

```bash
uv run pytest tests/test_rules_objective.py -v
```
Expected: ~20 passed

---

### Task 7: adapters/llm_judge_stub.py

**Files:**
- Create: `src/audit/adapters/llm_judge_stub.py`

- [ ] **Step 1: Write llm_judge_stub.py**

```python
# src/audit/adapters/llm_judge_stub.py
"""Phase 1 LLMJudge stub — always defers Subjective rules."""
from __future__ import annotations

from audit.models import SubjectiveJudgment


class LLMJudgeStub:
    """Returns DEFERRED for any S1 or S2 invocation (Phase 1)."""

    async def judge(self, rule: str, context: dict[str, object]) -> SubjectiveJudgment:
        return SubjectiveJudgment.DEFERRED
```

- [ ] **Step 2: Verify import**

```bash
uv run python -c "from audit.adapters.llm_judge_stub import LLMJudgeStub; print('stub ok')"
```
Expected: `stub ok`

---

### Task 8: core/claim_detector.py + tests (≥15 full-deal timelines)

**Files:**
- Create: `src/audit/core/claim_detector.py`
- Create: `tests/test_claim_detector.py`

- [ ] **Step 1: Write claim_detector.py**

```python
# src/audit/core/claim_detector.py
"""
detect_claim: walks a scoped timeline and emits an AuditResult.

Ownership model:
- An advisor establishes a claim via a qualifying event.
- The claim is valid for 11 days (O1). A new qualifying event resets the window (O2).
- At anchor date, the advisor with the most recent qualifying event whose window
  still covers anchor wins. Ties broken by latest qualifying event.
- Hybrid channels (OutboundCall with O6∧O7, SMS with O9) require S1/S2 respectively.
  Phase 1 LLMJudge stub returns DEFERRED → verdict becomes Possible–NeedsSubjectiveReview.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from audit.core.anchor_date import select_anchor
from audit.core.rules_objective import (
    OWNERSHIP_WINDOW_DAYS,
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


def _all_advisor_timestamps(states: dict[str, _AdvisorState]) -> list[datetime]:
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
            reason="No anchor date found (deal missing Delivery, Sale Pending, and Close dates).",
        )

    timeline = sorted(
        (a for a in scoped_activities if a.timestamp <= anchor_dt),
        key=lambda a: a.timestamp,
    )

    states: dict[str, _AdvisorState] = {}
    had_any_advisor_contact = False
    evidence: list[str] = []

    for act in timeline:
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
                had_any_advisor_contact = True
                evidence.append(
                    f"[{ts_label}] Email — {act.advisor_name or aid} — outbound — O8 ✓"
                )

        elif act.channel == ActivityChannel.INBOUND_CALL:
            had_prior = had_any_advisor_contact
            if o4_first_inbound_qualifies(had_prior_advisor_contact=had_prior):
                st.last_qualifying_ts = act.timestamp
                st.last_qualifying_is_hybrid = False
                st.all_qualifying_ts.append(act.timestamp)
                had_any_advisor_contact = True
                evidence.append(
                    f"[{ts_label}] InboundCall — {act.advisor_name or aid} — first contact — O4 ✓"
                )
            else:
                # O5: subsequent inbound — ownership renews if within 11-day window
                # We treat any subsequent inbound call as a qualifying event (O5 delegates to O1
                # at anchor-check time, not here).
                st.last_qualifying_ts = act.timestamp
                st.last_qualifying_is_hybrid = False
                st.all_qualifying_ts.append(act.timestamp)
                had_any_advisor_contact = True
                evidence.append(
                    f"[{ts_label}] InboundCall — {act.advisor_name or aid} — subsequent — O5"
                )

        elif act.channel == ActivityChannel.OUTBOUND_CALL:
            dur = act.duration_seconds or 0
            prior_all = _all_advisor_timestamps(states)
            # Exclude this call itself from prior contacts check
            prior_contacts = [t for t in prior_all if t < act.timestamp]

            o6_ok = o6_duration_gate(dur)
            o7_ok = o7_no_prior_advisor_contact(act.timestamp, prior_contacts)

            if o6_ok and o7_ok:
                st.last_qualifying_ts = act.timestamp
                st.last_qualifying_is_hybrid = True
                st.all_qualifying_ts.append(act.timestamp)
                had_any_advisor_contact = True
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
            st.sms_activities.append(act)
            had_any_advisor_contact = True

        # NOTE: ActivityChannel.NOTE is not a qualifying channel.

    # Evaluate SMS O9 after collecting all messages
    for st in states.values():
        if st.sms_activities:
            if o9_sms_count_gate(st.sms_activities, st.advisor_id):
                # Use timestamp of last SMS as qualifying timestamp
                last_sms_ts = max(a.timestamp for a in st.sms_activities)
                # Only update if this SMS thread is more recent than existing qualifying event
                if st.last_qualifying_ts is None or last_sms_ts > st.last_qualifying_ts:
                    st.last_qualifying_ts = last_sms_ts
                    st.last_qualifying_is_hybrid = True
                ts_label = last_sms_ts.strftime("%Y-%m-%d %H:%M")
                evidence.append(
                    f"[{ts_label}] SMS — {st.advisor_name or st.advisor_id} — "
                    f"{len(st.sms_activities)} msgs — O9 ✓ (S2 pending)"
                )

    # Find advisor with the most recent qualifying event whose O1 window covers anchor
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

    # Hybrid channel: call LLMJudge
    if best.last_qualifying_is_hybrid:
        judgment = await llm_judge.judge(
            rule="S1" if any(
                a.channel == ActivityChannel.OUTBOUND_CALL for a in timeline
                if a.advisor_id == best.advisor_id
            ) else "S2",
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
                    "Subjective review required (S1/S2)."
                ),
                evidence=evidence,
            )
        if judgment == SubjectiveJudgment.QUALIFIES:
            verdict = Verdict.SHOULD_BE_ASSIGNED
        elif judgment == SubjectiveJudgment.DOES_NOT_QUALIFY:
            return AuditResult(
                deal=deal,
                verdict=Verdict.CORRECTLY_UNASSIGNED,
                anchor_event=anchor_event,
                anchor_date=anchor_dt,
                reason=f"LLM judge: {best.advisor_name or best.advisor_id} does not qualify (S1/S2).",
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
                reason="LLM judge returned ambiguous verdict for S1/S2.",
                evidence=evidence,
            )
    else:
        verdict = Verdict.SHOULD_BE_ASSIGNED

    return AuditResult(
        deal=deal,
        verdict=verdict,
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
```

- [ ] **Step 2: Write failing tests (≥15 full-deal timelines)**

```python
# tests/test_claim_detector.py
"""
≥15 handcrafted full-deal timelines covering each verdict and channel combination.
Uses LLMJudgeStub (always DEFERRED) for Phase 1.
"""
from datetime import datetime, timedelta, timezone

import pytest

from audit.adapters.llm_judge_stub import LLMJudgeStub
from audit.core.claim_detector import detect_claim
from audit.models import Activity, ActivityChannel, AuditResult, Deal, Verdict

UTC = timezone.utc
STUB = LLMJudgeStub()


def D(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


def _deal(delivery: str | None = None, sale_pending: str | None = None, close: str | None = None) -> Deal:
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


def _sms(ts: str, direction: str = "outbound", advisor_id: str | None = "ADV_001", advisor_name: str = "Alice") -> Activity:
    return Activity(
        id=f"sms-{ts}-{direction}",
        timestamp=D(ts),
        channel=ActivityChannel.SMS,
        direction=direction,  # type: ignore[arg-type]
        advisor_id=advisor_id,
        advisor_name=advisor_name,
    )


# ── 1. Simple email → Should Be Assigned ────────────────────────────────────
@pytest.mark.asyncio
async def test_01_outbound_email_within_window_should_be_assigned():
    deal = _deal(delivery="2026-04-20")
    activities = [_email("2026-04-15")]  # 5 days before anchor
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED
    assert result.suggested_advisor == "Alice"
    assert result.anchor_event == "delivered"


# ── 2. Email outside 11-day window → Correctly Unassigned ───────────────────
@pytest.mark.asyncio
async def test_02_email_outside_window_correctly_unassigned():
    deal = _deal(delivery="2026-04-20")
    activities = [_email("2026-04-08")]  # 12 days before — outside window
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.CORRECTLY_UNASSIGNED


# ── 3. Inbound call, first contact → Should Be Assigned ─────────────────────
@pytest.mark.asyncio
async def test_03_first_inbound_call_should_be_assigned():
    deal = _deal(delivery="2026-04-20")
    activities = [_inbound_call("2026-04-15")]
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED
    assert result.suggested_advisor == "Alice"


# ── 4. Inbound call (subsequent), within window → Should Be Assigned ─────────
@pytest.mark.asyncio
async def test_04_subsequent_inbound_call_within_window():
    deal = _deal(delivery="2026-04-20")
    # Alice had first contact (email), then Bob calls in later
    activities = [
        _email("2026-04-01", "ADV_001", "Alice"),
        _inbound_call("2026-04-15", "ADV_002", "Bob"),
    ]
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED
    # Bob's inbound call is most recent qualifying event within window
    assert result.suggested_advisor == "Bob"


# ── 5. Outbound call, O6+O7 pass → Possible (stub) ──────────────────────────
@pytest.mark.asyncio
async def test_05_outbound_call_objective_gates_pass_possible():
    deal = _deal(delivery="2026-04-20")
    # No prior contacts → O7 passes; 300s → O6 passes
    activities = [_outbound_call("2026-04-15", duration_seconds=300)]
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.POSSIBLE_NEEDS_SUBJECTIVE_REVIEW
    assert result.suggested_advisor == "Alice"


# ── 6. Outbound call, O6 fails (too short) → Correctly Unassigned ───────────
@pytest.mark.asyncio
async def test_06_outbound_call_too_short_correctly_unassigned():
    deal = _deal(delivery="2026-04-20")
    activities = [_outbound_call("2026-04-15", duration_seconds=60)]  # < 2 min
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.CORRECTLY_UNASSIGNED


# ── 7. Outbound call, O7 fails (prior advisor contact within 11 days) ────────
@pytest.mark.asyncio
async def test_07_outbound_call_o7_fails_correctly_unassigned():
    deal = _deal(delivery="2026-04-20")
    activities = [
        _email("2026-04-05", "ADV_001", "Alice"),           # Alice emails — sets contact
        _outbound_call("2026-04-10", 300, "ADV_002", "Bob"),  # Bob calls 5 days later → O7 fails
    ]
    result = await detect_claim(deal, activities, STUB)
    # Bob's outbound call fails O7 (Alice contacted within prior 11 days)
    # Alice's email is 15 days before anchor → outside O1 window
    assert result.verdict == Verdict.CORRECTLY_UNASSIGNED


# ── 8. SMS O9 passes → Possible (stub) ──────────────────────────────────────
@pytest.mark.asyncio
async def test_08_sms_o9_passes_possible():
    deal = _deal(delivery="2026-04-20")
    activities = [
        _sms("2026-04-12", "outbound", "ADV_001", "Alice"),
        _sms("2026-04-13", "outbound", "ADV_001", "Alice"),
        _sms("2026-04-14", "inbound", None, ""),
        _sms("2026-04-15", "inbound", None, ""),
    ]
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.POSSIBLE_NEEDS_SUBJECTIVE_REVIEW
    assert result.suggested_advisor == "Alice"


# ── 9. SMS O9 fails (not enough messages) → Correctly Unassigned ────────────
@pytest.mark.asyncio
async def test_09_sms_o9_fails_correctly_unassigned():
    deal = _deal(delivery="2026-04-20")
    activities = [
        _sms("2026-04-15", "outbound", "ADV_001", "Alice"),
        _sms("2026-04-16", "inbound", None, ""),
    ]  # only 2 messages — below O9 threshold
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.CORRECTLY_UNASSIGNED


# ── 10. No qualifying activity → Correctly Unassigned ───────────────────────
@pytest.mark.asyncio
async def test_10_no_activities_correctly_unassigned():
    deal = _deal(delivery="2026-04-20")
    result = await detect_claim(deal, [], STUB)
    assert result.verdict == Verdict.CORRECTLY_UNASSIGNED


# ── 11. Missing anchor date → Needs Data Review ──────────────────────────────
@pytest.mark.asyncio
async def test_11_no_anchor_date_needs_data_review():
    deal = Deal(reference_id="REF-001", customer_name="No Dates")
    activities = [_email("2026-04-15")]
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.NEEDS_DATA_REVIEW


# ── 12. Anchor falls back to sale_pending ────────────────────────────────────
@pytest.mark.asyncio
async def test_12_anchor_from_sale_pending():
    deal = _deal(sale_pending="2026-04-18")
    activities = [_email("2026-04-10")]  # 8 days before anchor → within window
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED
    assert result.anchor_event == "sale-pending"


# ── 13. Anchor falls back to close_date ─────────────────────────────────────
@pytest.mark.asyncio
async def test_13_anchor_from_close_date():
    deal = _deal(close="2026-04-18")
    activities = [_email("2026-04-10")]
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED
    assert result.anchor_event == "closed"


# ── 14. Multiple advisors — most recent qualifying wins ──────────────────────
@pytest.mark.asyncio
async def test_14_multiple_advisors_most_recent_wins():
    deal = _deal(delivery="2026-04-20")
    activities = [
        _email("2026-04-05", "ADV_001", "Alice"),  # 15 days before — OUTSIDE window
        _email("2026-04-15", "ADV_002", "Bob"),    # 5 days before — inside window
    ]
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED
    assert result.suggested_advisor == "Bob"


# ── 15. Email exactly on anchor date → qualifies (O1 boundary) ───────────────
@pytest.mark.asyncio
async def test_15_email_on_anchor_date_qualifies():
    deal = _deal(delivery="2026-04-20")
    activities = [_email("2026-04-20")]  # same day as anchor
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED


# ── 16. Email exactly 11 days before anchor → qualifies ─────────────────────
@pytest.mark.asyncio
async def test_16_email_exactly_11_days_before_qualifies():
    deal = _deal(delivery="2026-04-20")
    activities = [_email("2026-04-09")]  # exactly 11 days before
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED


# ── 17. Activities after anchor excluded ─────────────────────────────────────
@pytest.mark.asyncio
async def test_17_activities_after_anchor_excluded():
    deal = _deal(delivery="2026-04-20")
    activities = [_email("2026-04-21")]  # 1 day AFTER anchor
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.CORRECTLY_UNASSIGNED


# ── 18. Mixed channels — email wins over expired outbound call ───────────────
@pytest.mark.asyncio
async def test_18_mixed_channels_email_wins():
    deal = _deal(delivery="2026-04-20")
    activities = [
        _outbound_call("2026-04-01", 300, "ADV_001", "Alice"),  # O7 passes, but >11 days before anchor
        _email("2026-04-15", "ADV_001", "Alice"),               # wins: within window
    ]
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED
    assert result.suggested_advisor == "Alice"


# ── 19. O2 window reset: two emails, second resets window ────────────────────
@pytest.mark.asyncio
async def test_19_o2_window_reset_extends_ownership():
    deal = _deal(delivery="2026-04-20")
    activities = [
        _email("2026-04-01", "ADV_001", "Alice"),   # 19 days before anchor — alone would miss
        _email("2026-04-12", "ADV_001", "Alice"),   # 8 days before — resets window → qualifies
    ]
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.SHOULD_BE_ASSIGNED


# ── 20. Inbound call AFTER anchor date ignored ────────────────────────────────
@pytest.mark.asyncio
async def test_20_inbound_call_after_anchor_ignored():
    deal = _deal(delivery="2026-04-20")
    activities = [
        _inbound_call("2026-04-21", "ADV_001", "Alice"),
    ]
    result = await detect_claim(deal, activities, STUB)
    assert result.verdict == Verdict.CORRECTLY_UNASSIGNED
```

- [ ] **Step 3: Run failing tests to confirm ImportError**

```bash
uv run pytest tests/test_claim_detector.py -v 2>&1 | head -30
```
Expected: `ImportError` or similar

- [ ] **Step 4: Run all tests after implementing claim_detector.py**

```bash
uv run pytest -v
```
Expected: all green

---

### Task 9: Run full suite + ruff

- [ ] **Step 1: Run full test suite**

```bash
uv run pytest -v --tb=short
```
Expected: all green

- [ ] **Step 2: Lint**

```bash
uv run ruff check src tests
```
Expected: no errors

- [ ] **Step 3: Final commit**

```bash
git add -A
git commit -m "feat: Phase 1 core — models, ports, O1-O9 rules, claim detector (TDD, fixture-driven)"
```
