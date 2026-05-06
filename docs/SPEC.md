# HubSpot Pre-Sale Missed-Claim Detector — Objective-First POA

## Context

Replaces the prior single-engine spec at `~/.claude/plans/the-idea-is-to-virtual-tiger.md`, and supersedes the earlier draft of this file (which described a bidirectional ownership audit).

**What this tool actually does:** for completed deals listed on the Master SIP Tracker's `Unassigned-Completed` tab — deals that closed without any pre-sale advisor claiming ownership — the agent walks the HubSpot activity log of each customer and asks one question: *did some advisor's behavior actually qualify them to claim ownership under the Objective rules?* If yes, the deal is flagged for assignment. If no, the deal is left alone (the unassigned state was correct).

**Why:** today an auditor manually reviews every completed-but-unassigned deal to spot the cases where someone *should have* claimed it but didn't. This is volume-driven, inconsistent, and time-consuming. The agent automates the Objective portion of that review and produces a single shortlist of actionable rows.

**Plan of action:** the rule book is split into Objective rules (O1–O9, pure-code answerable) and Subjective rules (S1–S2, need transcript / message-body reading), and the system is built in two production-quality phases with a sharp seam between them:

- **Phase 1** ships the Objective detector standalone; advisors flagged here are decided by deterministic rules alone.
- **Phase 2** adds an Anthropic Claude judge for hybrid channels (Outbound Calls, SMS) where Objective gates pass but a Subjective gate is required to confirm.

Both phases are built to "fine quality" — Phase 1 is not a prototype.

## Rule Book — Objective vs Subjective Split

### Objective rules (Phase 1, deterministic)

| # | Rule | Engine check |
|---|---|---|
| O1 | 11-day ownership window | `anchor_date − last_value_added_contact ≤ 11 days` |
| O2 | Window reset on new qualifying contact | Replace `last_contact` timestamp with the new event |
| O3 | Anchor date selection | `Delivery Date` → else `Sale Pending Date` → else `Close Date` |
| O4 | Inbound Calls — first contact | If no prior pre-sale advisor on contact → caller qualifies |
| O5 | Inbound Calls — subsequent | Apply O1 |
| O6 | Outbound Calls — duration gate | `duration ≥ 2 minutes` |
| O7 | Outbound Calls — 11-day gate | No advisor contact in prior 11 days |
| O8 | Email — response = ownership | Outbound email from advisor to customer exists |
| O9 | SMS — count gate | `≥4` total messages with `≥2` from customer **and** `≥2` from advisor |

### Subjective rules (Phase 2, LLM judge)

| # | Rule | Why subjective |
|---|---|---|
| S1 | Outbound Calls — "value added" | Requires reading Avoma transcript / summary |
| S2 | SMS/Sinch — "meaningful engagement" | Requires reading message bodies; disqualifies intros, contact-info exchanges, business-hours auto-replies |

### Hybrid channels

Outbound Calls = `O6 ∧ O7 ∧ S1`. SMS/Sinch = `O9 ∧ S2`. In Phase 1 these channels never produce a final "qualifies" verdict on their own; if all Objective gates pass, the row is emitted as `Possible — Needs Subjective Review`. Phase 2 closes the loop.

## Verdict Taxonomy

| Verdict | Writes to output? | Meaning |
|---|---|---|
| `Should Be Assigned: <Advisor>` | ✅ | Objective rules cleanly identify a qualifying advisor at anchor date |
| `Possible — Needs Subjective Review` | ✅ | Objective gates pass for an advisor; a Subjective gate (S1 or S2) is required to confirm (Phase 1 only — Phase 2 LLM resolves these) |
| `Needs Data Review` | ✅ | Missing or inconsistent data prevents a decision (HubSpot contact not found, advisor outside allow-list date range, malformed timeline) |
| `Correctly Unassigned` | ❌ (filtered out) | No advisor's activity satisfied any Objective rule — the existing unassigned state is right; logged to JSONL run file for audit trail but not written to the output sheet |

## Architecture — Hexagonal (ports & adapters)

```
┌──────────────────────────────────────────────────────────┐
│                    CORE (pure Python, no I/O)            │
│  rules_engine.objective         advisor_scope             │
│  claim_detector                  anchor_date              │
└──────────────────────────────────────────────────────────┘
                  │ depends only on Ports
   ┌──────────────┼─────────────┬─────────────┬──────────┐
   ▼              ▼             ▼             ▼          ▼
DealReader  ActivityFetcher  VerdictWriter  LLMJudge   Clock
   │              │             │             │
   ▼              ▼             ▼             ▼  (Adapters)
GoogleSheets    HubSpot       GoogleSheets   Phase 1: Stub
(Unassigned-    (engagement   (audit sheet,  Phase 2: Anthropic
 Completed       timeline,    actionable
 tab)            calls, SMS,  rows only)
                 emails, notes)
```

- Core has zero I/O. Logic is a pure function `(scoped_timeline, deal, clock, llm_judge) → AuditResult`.
- `LLMJudge` port exists from day one. Phase 1 adapter is a stub returning `NeedsSubjectiveReview` for any S1/S2 invocation. Phase 2 swaps in the Anthropic adapter — no core changes.
- A single `ActivityFetcher` adapter (HubSpot) is sufficient for Phase 1; Avoma / Sinch / Aircall adapters become relevant only in Phase 2 and only if the data they provide isn't already mirrored in HubSpot's timeline.

## Tech Stack

| Layer | Choice |
|---|---|
| Language | Python 3.12+ |
| Dependency / env | `uv` |
| Data models | Pydantic v2 (`Deal`, `Activity`, `AuditResult`, `Advisor`) |
| HTTP | `httpx` async |
| Concurrency | `asyncio` + bounded semaphores per host (separate budgets for HubSpot vs Sheets) |
| Sheets I/O | `google-api-python-client` with service account |
| HubSpot I/O | Direct REST calls via `httpx` (or `hubspot-api-python` SDK if it cleanly fits) using a Private App token, read-only scopes |
| Local cache | SQLite via `diskcache` (per-deal fetched timelines; debugging and re-runs don't re-hit APIs) |
| Logging | `structlog` → JSONL per run (every API call + verdict reasoning archived as evidence) |
| Testing | `pytest`, recorded JSON fixtures, env-gated end-to-end test |
| Static checks | `ruff` + `mypy` (CI gate) |
| Phase 2 LLM | Anthropic SDK with prompt caching on the rules-definition system prompt |
| Schedule / host | GitHub Actions (cron `0 6 * * 1` weekly + `workflow_dispatch` for ad-hoc) |
| Config | `config/advisors.yaml`, `config/settings.yaml`, `.env` for secrets |

No frontend stack. The dedicated audit Google Sheet is the human interface.

## Project Layout

```
hubspot-deal-audit/                  # new repo at ~/Documents/hubspot-deal-audit/
├── pyproject.toml                   # uv-managed
├── .env.example                     # HUBSPOT_PRIVATE_APP_TOKEN, GOOGLE_SA_JSON, etc.
├── README.md
├── docs/
│   ├── SPEC.md                      # this document
│   └── rule_book.md                 # human-readable rule reference
├── config/
│   ├── advisors.yaml                # name, hubspot_user_id, active_from, active_to
│   └── settings.yaml                # sheet ids, tab names, schedule, semaphore limits
├── src/audit/
│   ├── __init__.py
│   ├── cli.py                       # entrypoint: --month / --deal-id / --dry-run
│   ├── models.py                    # Pydantic v2 models
│   ├── ports.py                     # DealReader, ActivityFetcher, VerdictWriter, LLMJudge, Clock protocols
│   ├── core/
│   │   ├── advisor_scope.py         # filter timeline to allow-listed pre-sale advisors
│   │   ├── anchor_date.py           # O3 selection
│   │   ├── rules_objective.py       # O1, O2, O4–O9
│   │   └── claim_detector.py        # walks scoped timeline, emits AuditResult
│   ├── adapters/
│   │   ├── sheets_reader.py         # read-only Master SIP Tracker / Unassigned-Completed tab
│   │   ├── sheets_writer.py         # writes to dedicated audit sheet only
│   │   ├── hubspot.py               # engagement timeline via Private App token
│   │   └── llm_judge_stub.py        # Phase 1: returns NeedsSubjectiveReview
│   └── prompts/
│       └── rules_definition.md      # cached system prompt (used in Phase 2)
├── tests/
│   ├── fixtures/                    # sample timelines, sheet rows, HubSpot responses (JSON)
│   ├── test_rules_objective.py      # 100% rule coverage, no API calls
│   ├── test_advisor_scope.py
│   ├── test_anchor_date.py
│   ├── test_claim_detector.py       # full deal verdicts against handcrafted timelines
│   └── test_e2e.py                  # one real deal, gated by RUN_E2E=1
└── .github/workflows/
    ├── ci.yml                       # ruff + mypy + pytest on PR
    └── audit.yml                    # cron + workflow_dispatch
```

## Data Flow per Deal

1. `cli.py` resolves run scope (month or single deal id), creates the audit sheet tab if missing.
2. `sheets_reader.py` reads the `Unassigned-Completed` tab, returns typed `Deal` records. The `Name` column hyperlink yields a HubSpot contact ID.
3. For each deal (concurrent, bounded semaphore):
   1. `hubspot.py` fetches the contact's full engagement timeline (calls, emails, SMS, notes) via the HubSpot CRM v3 API using the Private App token. Each event arrives with actor (HubSpot user id + name), timestamp, type, direction, duration (calls), body (emails/SMS/notes).
   2. `advisor_scope` filters the timeline using `config/advisors.yaml` (advisor must be in the allow-list and active at the event timestamp).
   3. `anchor_date` picks `Delivery → Sale Pending → Close`.
   4. `claim_detector` walks the scoped timeline up to anchor:
      - Applies O1–O9 deterministically.
      - For Outbound Calls or SMS where Objective gates pass, calls the `LLMJudge` port (stub in Phase 1 → `NeedsSubjectiveReview`; Anthropic in Phase 2 → `qualifies` / `does_not_qualify` / `ambiguous`).
      - Identifies the advisor (if any) who held a valid ownership claim at anchor date — the most recent qualifying contact whose 11-day window covers anchor.
      - Emits `AuditResult { verdict, suggested_advisor, suggested_hubspot_id, reason, evidence[] }`.
   5. Per-deal log written to JSONL run file regardless of verdict.
4. `sheets_writer.py` writes only actionable rows (`Should Be Assigned`, `Possible — Needs Subjective Review`, `Needs Data Review`) to a tab named `Audit YYYY-MM` (or `Audit YYYY-MM-DD` for ad-hoc), with summary row at top.

## Audit Sheet Output Schema

One tab per run. Header row frozen. Conditional formatting: green `Should Be Assigned` / yellow `Possible — Needs Subjective Review` / orange `Needs Data Review`.

| Column | Notes |
|---|---|
| Reference ID | hyperlinked to HubSpot deal |
| Customer Name | from SIP `Name` column |
| Customer Email | |
| Anchor Event | `delivered` / `sale-pending` / `closed` |
| Anchor Date | |
| Suggested Pre-Sale Owner | advisor name; populated for `Should Be Assigned` and `Possible` verdicts |
| Suggested HubSpot ID | |
| Verdict | enum |
| Reason | one-line rule-citation, e.g. `Email O8: outbound reply on 2026-04-12 grants ownership; window covers Delivery Date 2026-04-18` |
| Evidence | multi-line: `[YYYY-MM-DD HH:MM] Channel — Advisor — meta — gate result` |
| HubSpot Contact Link | |
| Run SHA | git sha of audit code that produced row |

Top summary row: total deals scanned, # actionable, # correctly unassigned (filtered out), runtime, run sha.

## Schedule & Triggers

- **Scheduled:** GitHub Actions cron, weekly Monday 06:00 UTC (`audit.yml`). Audits the prior week's additions to `Unassigned-Completed`.
- **Ad-hoc:** `workflow_dispatch` with `--month YYYY-MM` input; same code path is `python -m audit.cli --month 2026-04` locally.
- **Single-deal debug:** `python -m audit.cli --deal-id REF` for investigation.
- Secrets: GitHub Actions repository secrets for `HUBSPOT_PRIVATE_APP_TOKEN`, `GOOGLE_SA_JSON`, and (Phase 2) `ANTHROPIC_API_KEY`.

## HubSpot Access

- **Auth:** HubSpot Private App access token, provisioned once in HubSpot settings.
- **Required read scopes:** `crm.objects.contacts.read`, `crm.objects.deals.read`, `crm.objects.calls.read`, `crm.objects.emails.read`, `crm.objects.notes.read`, `sales-email-read`, plus any custom-object scopes Sinch SMS engagements require (TBD at first integration).
- **No write scopes.** No HubSpot mutation under any verdict.
- **Rate-limit handling:** per-host semaphore at `hubspot.py`, exponential backoff on 429s, cached responses in `diskcache` for re-runs.

## Phase Gates & Verification

### Phase 1 — Objective Detector

Ship-readiness criteria:
1. **Unit coverage:** every Objective rule (O1–O9) and the advisor-scope filter has handcrafted timeline tests covering qualifies, doesn't-qualify, and edge cases. CI fails if rule coverage drops.
2. **Claim-detector tests:** at least 15 handcrafted full-deal timelines covering each verdict type and channel combination, including "no advisor qualified" → `Correctly Unassigned`.
3. **Single-deal smoke test:** pick 5 deals from a recent manual review of `Unassigned-Completed` where the human verdict is known. Run `python -m audit.cli --deal-id <ref>` for each. Goal: ≥4/5 match on the Objective-decidable verdicts; disagreements get walked through and become regression fixtures.
4. **Full-month dry run:** `--dry-run` against a recent month; cross-tab the agent's flagged deals vs. the human auditor's. Examine every false-positive `Should Be Assigned` and every missed flag.
5. **Shadow mode:** one full month of live writes to the audit sheet with no human action taken downstream — auditors compare and file regressions.

Then Phase 1 is authoritative for `Should Be Assigned` and `Correctly Unassigned` decisions; auditors handle the `Possible — Needs Subjective Review` queue manually until Phase 2.

### Phase 2 — Subjective LLM Judge

Ship-readiness criteria:
1. **Eval harness:** ≥50 hand-labeled examples per Subjective rule (S1 transcripts, S2 SMS threads) covering qualifying and disqualifying cases.
2. **Agreement gate:** ≥90% agreement with human labels on the eval set before LLM verdicts are treated as authoritative.
3. **Cost guard:** prompt caching configured; per-deal LLM cost logged; alert if it exceeds threshold.
4. **Shadow run:** one month of LLM verdicts written to the sheet alongside Phase 1 output; auditors review before cutover.

Note: if SMS bodies are present in HubSpot's engagement timeline, Sinch API integration is unnecessary for Phase 2. Avoma will likely still be needed for call transcripts.

## Out of Scope

- Writing anything to HubSpot.
- Editing the Master SIP Tracker.
- Auto-reassigning deal owners.
- Auditing deals that already have an owner (different problem; this tool only looks at unassigned-completed).
- Auditing post-sale teams.
- Any web frontend or dashboard.
- Backfilling audits for periods before the first scheduled run.

## Future Direction (Not in this Build)

**Cowork-based interactive investigation skill.** Once the engine is solid, build a Claude Cowork skill/plugin that lets an auditor open a `Should Be Assigned` or `Possible — Needs Subjective Review` row in Cowork, ask follow-up questions, see the evidence chain, and write a note. Python engine remains the source of truth.

## Open Questions for Implementation Kickoff

Resolve in the first implementation session, not now:

1. Exact column header strings on the `Unassigned-Completed` tab.
2. Format of the `Name` column hyperlink — does it point at a HubSpot contact ID, deal ID, or a custom URL we need to parse?
3. Pre-sale advisor allow-list — name, HubSpot user id, active date range per advisor (Henry, Aaron, Shivam, Pratishtha, Cleo, Ravneet, Karan, Alisa, Abdullahi, Max, Ahiraam, Chris, Van were visible in SIP Tracker history).
4. Whether HubSpot's engagement timeline already carries Sinch SMS bodies (drives whether Phase 2 needs a Sinch adapter at all).
5. Owner of the dedicated audit Google Sheet (likely the same service account; share view access with the audit team).
6. HubSpot Private App provisioning — who has admin rights to create the token and grant the read scopes listed above.

## Critical Files / References

- Source sheet (read-only): `https://docs.google.com/spreadsheets/d/1sorYmbt8dGlUVr107ZCU-AJ4tOnTrWqymGYF7MUMypE/edit` — `Unassigned-Completed` tab.
- Prior single-engine spec (superseded by this POA): `~/.claude/plans/the-idea-is-to-virtual-tiger.md`.

## Recommended Next Step

In a fresh Claude Code session opened at `~/Documents/hubspot-deal-audit/`:

1. `git init` and move this spec to `docs/SPEC.md`.
2. Scaffold the project skeleton above (`pyproject.toml`, `src/audit/`, `tests/`, `.github/workflows/`).
3. Build the core in this order — TDD, fixture-driven, zero API calls:
   1. `models.py`
   2. `ports.py`
   3. `core/anchor_date.py` + tests
   4. `core/advisor_scope.py` + tests (use a fixture allow-list; real names land later)
   5. `core/rules_objective.py` + tests (O1, O2, O4–O9)
   6. `core/claim_detector.py` + tests (≥15 handcrafted full-deal timelines)
   7. `adapters/llm_judge_stub.py`
4. Stop and demo. The full Phase 1 logic now runs end-to-end against fixtures with zero external dependencies.
5. Then wire adapters one at a time: `sheets_reader` → `hubspot` → `sheets_writer`. Run the single-deal smoke test after each.
6. Wire `audit.yml`, run the full-month dry-run, then enter shadow mode per the Phase 1 ship criteria.
