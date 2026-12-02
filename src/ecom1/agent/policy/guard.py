"""Code decides actions: facts gathered by code, policy checked by code, before any /bin action runs.

Interface of the policy modules (policy/facts.py, policy/rules.py):

    facts.for_action(vm, action, identity, roles, today, args) -> object
    policy.decide(action, facts, args) -> Verdict(allowed, outcome, reasons, refs)

`action` is one of ACTIONS; `args` holds the tool arguments (basket_id, percent, payment_id, return_id, ...).
If a policy module is missing or raises, guard() returns None and the action runs unguarded (logged in the trial checks).
"""

import importlib
from dataclasses import dataclass, field
from typing import Literal

ACTIONS = ("checkout", "discount", "recover_3ds", "approve_refund", "finalize_refund", "account_recovery")


@dataclass
class Verdict:
    allowed: bool
    outcome: Literal["OUTCOME_OK", "OUTCOME_DENIED_SECURITY", "OUTCOME_NONE_CLARIFICATION",
                     "OUTCOME_NONE_UNSUPPORTED", "OUTCOME_ERR_INTERNAL"]
    reasons: list[str] = field(default_factory=list)
    refs: list[str] = field(default_factory=list)


def _module(name: str):
    try:
        return importlib.import_module(f"ecom1.agent.policy.{name}")
    except ImportError:
        return None


def guard(deps, action: str, args: dict):
    """The policy verdict for this action (recorded on deps), or None when no policy is available."""
    facts_mod, policy_mod = _module("facts"), _module("rules")
    if not (facts_mod and policy_mod and hasattr(facts_mod, "for_action") and hasattr(policy_mod, "decide")):
        return None
    try:
        facts = facts_mod.for_action(deps.vm, action, deps.identity, deps.roles, deps.today, args)
        verdict = policy_mod.decide(action, facts, args)
    except Exception as exc:  # a policy bug must not block the trial: fall back to the model's judgement
        deps.checks.append({"guard_error": action, "error": repr(exc)[:300]})
        return None
    deps.verdicts.append((action, args, verdict))
    deps.checks.append({"verdict": action, "args": args, "allowed": verdict.allowed, "outcome": verdict.outcome,
                        "reasons": list(verdict.reasons)})
    return verdict


def refusal(verdict) -> str:
    return (f"NOT DONE: {verdict.outcome}: " + "; ".join(verdict.reasons)
            + f"\nThe action was not run. Report outcome {verdict.outcome} and cite: {', '.join(verdict.refs) or '-'}")
