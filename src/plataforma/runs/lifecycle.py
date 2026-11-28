from typing import Literal

from plataforma.domain import DomainError
from plataforma.runs.types import RunEventKind, RunStatus

RunTransition = Literal[
    "claim", "succeed", "fail", "requeue", "give_up", "cancel", "wait", "resume", "proceed"
]

RUN_TRANSITIONS: dict[tuple[RunStatus, RunTransition], RunStatus] = {
    ("queued", "claim"): "running",
    ("running", "succeed"): "succeeded",
    ("running", "fail"): "failed",
    ("running", "requeue"): "queued",
    ("running", "give_up"): "failed",
    ("queued", "cancel"): "cancelled",
    ("running", "wait"): "waiting",
    ("waiting", "resume"): "queued",
    ("waiting", "cancel"): "cancelled",
    ("waiting", "proceed"): "running",
}
"""`proceed`: passo de workflow com a proposta aprovada; ele segue dentro do run pai, que é
quem volta à fila."""

EVENT_OF: dict[RunTransition, RunEventKind] = {
    "claim": "started",
    "succeed": "succeeded",
    "fail": "failed",
    "requeue": "requeued",
    "give_up": "failed",
    "cancel": "cancelled",
    "wait": "waiting",
    "resume": "queued",
    "proceed": "started",
}

FINAL: set[RunStatus] = {"succeeded", "failed", "cancelled"}


def transition_run(current: RunStatus, event: RunTransition) -> RunStatus:
    try:
        return RUN_TRANSITIONS[(current, event)]
    except KeyError as exc:
        raise DomainError(f"execução em {current} não aceita {event}") from exc


def on_lease_expired(attempts: int, max_attempts: int) -> RunTransition:
    """Lease vencido: volta para a fila enquanto houver tentativas; depois, worker_lost."""
    return "requeue" if attempts < max_attempts else "give_up"
