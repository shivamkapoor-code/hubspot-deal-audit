"""Phase 1 LLMJudge stub — always defers Subjective rules S1 and S2."""
from __future__ import annotations

from audit.models import SubjectiveJudgment


class LLMJudgeStub:
    """Returns DEFERRED for any S1 or S2 invocation (Phase 1)."""

    async def judge(self, rule: str, context: dict[str, object]) -> SubjectiveJudgment:
        return SubjectiveJudgment.DEFERRED
