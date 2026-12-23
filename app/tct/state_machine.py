"""Alert state machine rules (pure, no I/O). Persistence lives in repo.py, orchestration in service.py.

OPEN -> ANALYSING -> SOLUTION_READY -> SIMULATING -> AWAITING_APPROVAL -> APPROVED -> EXECUTING -> RESOLVED
                                                                      \\-> OVERRIDDEN (manager denial: plan unchanged, terminal)
"""

STATES = ("OPEN", "ANALYSING", "SOLUTION_READY", "SIMULATING", "AWAITING_APPROVAL",
          "APPROVED", "OVERRIDDEN", "EXECUTING", "RESOLVED")

TRANSITIONS = {
    "OPEN": {"ANALYSING"},
    "ANALYSING": {"SOLUTION_READY"},
    "SOLUTION_READY": {"SIMULATING"},
    "SIMULATING": {"SIMULATING", "AWAITING_APPROVAL"},
    "AWAITING_APPROVAL": {"SIMULATING", "APPROVED", "OVERRIDDEN"},
    "APPROVED": {"EXECUTING"},
    "EXECUTING": {"RESOLVED"},
    "OVERRIDDEN": set(),
    "RESOLVED": set(),
}

# Approval tiers from ref.dim_guardrail: 0 = agent auto, 1 = coordinator, 2 = manager
ROLE_RANK = {"Agent": 0, "Transportation coordinator": 1, "Coordinator": 1,
             "Transportation manager": 2, "Manager": 2}


class InvalidTransition(Exception):
    pass


class NotAuthorised(Exception):
    pass


class GuardrailViolation(Exception):
    def __init__(self, failures: list[str]):
        super().__init__("; ".join(failures))
        self.failures = failures


def check_transition(current: str, target: str) -> None:
    if target not in TRANSITIONS.get(current, set()):
        raise InvalidTransition(f"{current} -> {target} is not allowed")


def check_approver(role: str, approval_tier: int | None) -> None:
    """The approver's rank must meet the alert's approval tier."""
    rank = ROLE_RANK.get(role)
    if rank is None:
        raise NotAuthorised(f"Unknown role: {role}")
    if rank < (approval_tier or 0):
        raise NotAuthorised(f"{role} cannot decide a tier-{approval_tier} alert")
