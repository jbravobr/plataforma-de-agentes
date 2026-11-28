from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any, Protocol
from uuid import uuid4

from plataforma.config import GabaritoConfig
from plataforma.domain import DomainError, Frozen
from plataforma.evaluation.mandates import MandateCatalog
from plataforma.evaluation.types import Finding, FindingStatus, IssueSnapshot, Mandate
from plataforma.gabarito.bundle import Bundle, pack, unpack
from plataforma.gabarito.lifecycle import (
    accept_effect,
    check_critique_target,
    transition_case,
    transition_critique,
    transition_suite,
)
from plataforma.gabarito.metrics import (
    agreement,
    case_results,
    compute_metrics,
    current_labels,
    expected,
)
from plataforma.gabarito.store import Repository, Store
from plataforma.gabarito.types import (
    AgreementReport,
    Case,
    CaseEvent,
    CaseSource,
    CaseStatus,
    Consensus,
    Critique,
    CritiqueKind,
    CritiqueStatus,
    CritiqueTarget,
    EvalRun,
    Label,
    Suite,
)


class NotFoundError(DomainError):
    pass


class Measure(Protocol):
    """Os achados de um caso, com as regras da suite e a data do eval; `model_alias` e
    `prompt_version` vão para o EvalRun."""

    @property
    def model_alias(self) -> str: ...

    @property
    def prompt_version(self) -> str: ...

    def findings(self, case: Case, mandates: list[Mandate], today: date) -> list[Finding]: ...


class PermissionDeniedError(DomainError):
    pass


class ImportSummary(Frozen):
    suite_created: bool
    cases: int
    labels: int
    critiques: int
    skipped: int


DEFAULT_LIMITS = GabaritoConfig()
LIVE: tuple[CaseStatus, ...] = ("proposed", "accepted")
"""Os casos que contam no limite da suite: os que rodam no eval ou podem vir a rodar."""


def snapshot_chars(snapshot: IssueSnapshot) -> int:
    """O texto do snapshot, somado nos campos: o que o modelo lê do caso."""
    return sum(len(value) for value in snapshot.fields.values() if value)


def _new_id() -> str:
    return uuid4().hex[:12]


def _found(item: Any, kind: str, key: str) -> Any:
    if item is None:
        raise NotFoundError(f"{kind} {key} não encontrado")
    return item


def _case_of(repo: Repository, critique: Critique) -> str | None:
    """Caso do alvo da crítica: o próprio caso, ou o caso do rótulo. Derivado, nunca gravado."""
    match critique.target:
        case "case":
            return critique.target_id
        case "label":
            return _found(repo.get_label(critique.target_id), "rótulo", critique.target_id).case_id
        case "suite" | "mandate":
            return None


class GabaritoService:
    """Casca fina sobre o repositório: permissões simples e as regras puras do gabarito.

    Configurar a suite, aceitar casos e resolver críticas: só owners da suite.
    Propor casos, rotular e criticar: qualquer arquiteto.
    """

    def __init__(
        self,
        store: Store,
        catalog: MandateCatalog,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        new_id: Callable[[], str] = _new_id,
        limits: GabaritoConfig = DEFAULT_LIMITS,
    ):
        self._store = store
        self._catalog = catalog
        self._clock = clock
        self._new_id = new_id
        self._limits = limits

    # -- apoio -------------------------------------------------------------

    @staticmethod
    def _suite(repo: Repository, suite_id: str) -> Suite:
        return _found(repo.get_suite(suite_id), "suite", suite_id)

    @staticmethod
    def _case(repo: Repository, case_id: str) -> Case:
        return _found(repo.get_case(case_id), "caso", case_id)

    @staticmethod
    def _require_owner(suite: Suite, actor: str) -> None:
        if actor not in suite.owners:
            raise PermissionDeniedError(
                f"{actor} não é owner da suite {suite.id} (owners: {', '.join(suite.owners)})"
            )

    def _check_snapshot(self, snapshot: IssueSnapshot) -> None:
        size, limit = snapshot_chars(snapshot), self._limits.max_snapshot_chars
        if size > limit:
            raise DomainError(
                f"o snapshot de {snapshot.issue_key} tem {size} caracteres nos campos; o limite "
                f"é {limit} caracteres"
            )

    def _check_room(self, repo: Repository, suite_id: str) -> None:
        live, limit = repo.count_cases(suite_id, LIVE), self._limits.max_cases
        if live > limit:
            raise DomainError(
                f"a suite {suite_id} aceita no máximo {limit} casos propostos ou aceitos; "
                f"ficaria com {live}. Retire ou rejeite casos antes"
            )

    def _active(self, suite: Suite, today: date | None = None) -> dict[str, Mandate]:
        """Os Mandates aprovados e vigentes do agente da suite, lidos do catálogo agora."""
        today = today or self._clock().date()
        return {m.id: m for m in self._catalog.active(today, suite.agent_id)}

    def _versions(self, suite: Suite) -> dict[str, int]:
        return {mandate_id: mandate.version for mandate_id, mandate in self._active(suite).items()}

    def _check_mandates(
        self, suite: Suite, mandate_ids: list[str], today: date | None = None
    ) -> dict[str, Mandate]:
        """Recusa id sem versão aprovada e vigente ligada ao agente da suite; devolve os
        vigentes por id."""
        active = self._active(suite, today)
        unknown = [mandate_id for mandate_id in mandate_ids if mandate_id not in active]
        if unknown:
            raise DomainError(
                f"Mandate(s) sem versão aprovada e vigente para o agente {suite.agent_id}: "
                f"{', '.join(unknown)}"
            )
        return active

    # -- configurar --------------------------------------------------------

    def create_suite(self, actor: str, suite: Suite) -> Suite:
        self._require_owner(suite, actor)
        self._check_mandates(suite, suite.mandate_ids)
        with self._store.transaction() as repo:
            if repo.get_suite(suite.id):
                raise DomainError(f"suite {suite.id} já existe")
            repo.save(suite)
        return suite

    def update_suite(self, actor: str, suite_id: str, changes: dict[str, Any]) -> Suite:
        with self._store.transaction() as repo:
            suite = self._suite(repo, suite_id)
            self._require_owner(suite, actor)
            if "status" in changes:
                transition_suite(suite.status, changes["status"])
            data = {**suite.model_dump(), **changes}
            data["thresholds"] = {**suite.thresholds.model_dump(), **changes.get("thresholds", {})}
            updated = Suite.model_validate(data)
            self._check_mandates(updated, updated.mandate_ids)
            repo.save(updated)
        return updated

    def archive_suite(self, actor: str, suite_id: str) -> Suite:
        return self.update_suite(actor, suite_id, {"status": "archived"})

    def get_suite(self, suite_id: str) -> tuple[Suite, dict[CaseStatus, int]]:
        with self._store.transaction() as repo:
            suite = self._suite(repo, suite_id)
            counts: dict[CaseStatus, int] = {}
            for case in repo.list_cases(suite_id):
                counts[case.status] = counts.get(case.status, 0) + 1
        return suite, counts

    def list_suites(self) -> list[Suite]:
        with self._store.transaction() as repo:
            return repo.list_suites()

    # -- incrementar -------------------------------------------------------

    def _add_case(
        self,
        repo: Repository,
        actor: str,
        suite_id: str,
        snapshot: IssueSnapshot,
        tags: list[str],
        source: CaseSource | None,
    ) -> Case:
        suite = self._suite(repo, suite_id)
        if suite.status == "archived":
            raise DomainError(f"suite {suite_id} está arquivada")
        self._check_snapshot(snapshot)
        case = Case(
            id=self._new_id(),
            suite_id=suite_id,
            snapshot=snapshot,
            source=source or CaseSource(kind="manual"),
            tags=tags,
            status="proposed",
            created_by=actor,
            created_at=self._clock(),
        )
        repo.save(case)
        self._check_room(repo, suite_id)
        return case

    def add_case(
        self,
        actor: str,
        suite_id: str,
        snapshot: IssueSnapshot,
        tags: list[str],
        source: CaseSource | None = None,
    ) -> Case:
        with self._store.transaction() as repo:
            return self._add_case(repo, actor, suite_id, snapshot, tags, source)

    def list_cases(self, suite_id: str, status: CaseStatus | None = None) -> list[Case]:
        with self._store.transaction() as repo:
            self._suite(repo, suite_id)
            return repo.list_cases(suite_id, status)

    def get_case(self, case_id: str) -> tuple[Case, list[Label]]:
        """O caso e todos os rótulos dele, inclusive os substituídos (histórico)."""
        with self._store.transaction() as repo:
            case = self._case(repo, case_id)
            return case, repo.labels_for([case_id])

    def case_consensus(self, case_id: str) -> dict[str, Consensus]:
        with self._store.transaction() as repo:
            case = self._case(repo, case_id)
            suite = self._suite(repo, case.suite_id)
            labels = repo.labels_for([case_id])
        versions = self._versions(suite)
        return {
            mandate_id: expected(labels, mandate_id, versions.get(mandate_id))
            for mandate_id in suite.mandate_ids
        }

    def transition_case(self, actor: str, case_id: str, event: CaseEvent) -> Case:
        with self._store.transaction() as repo:
            case = self._case(repo, case_id)
            self._require_owner(self._suite(repo, case.suite_id), actor)
            updated = case.model_copy(update={"status": transition_case(case.status, event)})
            repo.save(updated)
        return updated

    def _label(
        self,
        repo: Repository,
        actor: str,
        case: Case,
        mandate_id: str,
        verdict: FindingStatus,
        rationale: str,
    ) -> Label:
        suite = self._suite(repo, case.suite_id)
        if mandate_id not in suite.mandate_ids:
            raise DomainError(f"suite {suite.id} não cobre o Mandate {mandate_id}")
        if case.status not in ("proposed", "accepted"):
            raise DomainError(f"caso {case.id} está {case.status}; não aceita rótulo")
        pair = [label for label in repo.labels_for([case.id]) if label.mandate_id == mandate_id]
        mine = [label for label in current_labels(pair) if label.author == actor]
        now = self._clock()
        active = self._check_mandates(suite, [mandate_id], now.date())
        label = Label(
            id=self._new_id(),
            case_id=case.id,
            mandate_id=mandate_id,
            mandate_version=active[mandate_id].version,
            verdict=verdict,
            rationale=rationale,
            author=actor,
            created_at=now,
            supersedes=mine[0].id if mine else None,
        )
        repo.save(label)
        return label

    def label(
        self, actor: str, case_id: str, mandate_id: str, verdict: FindingStatus, rationale: str
    ) -> Label:
        with self._store.transaction() as repo:
            case = self._case(repo, case_id)
            return self._label(repo, actor, case, mandate_id, verdict, rationale)

    def propose_case_from_run(
        self,
        actor: str,
        suite_id: str,
        run_ref: str,
        snapshot: IssueSnapshot,
        mandate_id: str,
        verdict: FindingStatus,
        rationale: str,
    ) -> tuple[Case, Label]:
        """Feedback de uma execução vira caso proposto com o rótulo de quem deu o feedback.

        Caso e rótulo entram juntos: se o rótulo é recusado, o caso também não fica.
        """
        source = CaseSource(kind="run_feedback", ref=run_ref)
        with self._store.transaction() as repo:
            case = self._add_case(repo, actor, suite_id, snapshot, ["run_feedback"], source)
            return case, self._label(repo, actor, case, mandate_id, verdict, rationale)

    # -- criticar ----------------------------------------------------------

    def _critique_suite(
        self, repo: Repository, target: CritiqueTarget, target_id: str, suite_id: str | None
    ) -> Suite:
        match target:
            case "suite":
                return self._suite(repo, target_id)
            case "case":
                return self._suite(repo, self._case(repo, target_id).suite_id)
            case "label":
                label = _found(repo.get_label(target_id), "rótulo", target_id)
                return self._suite(repo, self._case(repo, label.case_id).suite_id)
            case "mandate":
                if suite_id is None:
                    raise DomainError("crítica a Mandate precisa da suite (--suite)")
                suite = self._suite(repo, suite_id)
                if target_id not in suite.mandate_ids:
                    raise DomainError(f"suite {suite_id} não cobre o Mandate {target_id}")
                return suite

    def _open_critique(
        self,
        repo: Repository,
        actor: str,
        target: CritiqueTarget,
        target_id: str,
        kind: CritiqueKind,
        body: str,
        proposed_verdict: FindingStatus | None,
        suite_id: str | None,
    ) -> Critique:
        check_critique_target(kind, target, proposed_verdict)
        suite = self._critique_suite(repo, target, target_id, suite_id)
        critique = Critique(
            id=self._new_id(),
            suite_id=suite.id,
            target=target,
            target_id=target_id,
            kind=kind,
            body=body,
            proposed_verdict=proposed_verdict,
            author=actor,
            created_at=self._clock(),
        )
        repo.save(critique)
        return critique

    def open_critique(
        self,
        actor: str,
        target: CritiqueTarget,
        target_id: str,
        kind: CritiqueKind,
        body: str,
        proposed_verdict: FindingStatus | None = None,
        suite_id: str | None = None,
    ) -> Critique:
        with self._store.transaction() as repo:
            return self._open_critique(
                repo, actor, target, target_id, kind, body, proposed_verdict, suite_id
            )

    def resolve_critique(self, actor: str, critique_id: str, accept: bool, note: str) -> Critique:
        if not note.strip():
            raise DomainError("resolver uma crítica exige nota")
        now = self._clock()
        with self._store.transaction() as repo:
            critique = _found(repo.get_critique(critique_id), "crítica", critique_id)
            self._require_owner(self._suite(repo, critique.suite_id), actor)
            status = transition_critique(critique.status, accept)
            if accept:
                label = repo.get_label(critique.target_id) if critique.target == "label" else None
                case_id = _case_of(repo, critique)
                effect = accept_effect(
                    critique,
                    label=label,
                    case=repo.get_case(case_id) if case_id else None,
                    resolver=actor,
                    note=note,
                    now=now,
                    new_label_id=self._new_id(),
                )
                for change in (effect.new_label, effect.case):
                    if change is not None:
                        repo.save(change)
            resolved = critique.model_copy(
                update={
                    "status": status,
                    "resolution_note": note,
                    "resolved_by": actor,
                    "resolved_at": now,
                }
            )
            repo.save(resolved)
        return resolved

    def list_critiques(
        self, suite_id: str | None = None, status: CritiqueStatus | None = None
    ) -> list[Critique]:
        with self._store.transaction() as repo:
            return repo.list_critiques(suite_id, status)

    def get_critique(self, critique_id: str) -> Critique:
        with self._store.transaction() as repo:
            return _found(repo.get_critique(critique_id), "crítica", critique_id)

    def cases_of(self, critiques: list[Critique]) -> list[str | None]:
        """O caso de cada crítica, na mesma ordem: o caso alvo, ou o caso do rótulo alvo."""
        with self._store.transaction() as repo:
            return [_case_of(repo, critique) for critique in critiques]

    # -- medir -------------------------------------------------------------

    def _accepted_with_labels(
        self, repo: Repository, suite_id: str
    ) -> tuple[list[Case], dict[str, list[Label]]]:
        cases = repo.list_cases(suite_id, "accepted")
        labels_by_case: dict[str, list[Label]] = {case.id: [] for case in cases}
        for label in repo.labels_for(list(labels_by_case)):
            labels_by_case[label.case_id].append(label)
        return cases, labels_by_case

    def agreement(self, suite_id: str) -> AgreementReport:
        with self._store.transaction() as repo:
            suite = self._suite(repo, suite_id)
            _, labels_by_case = self._accepted_with_labels(repo, suite_id)
        return agreement(suite_id, suite.mandate_ids, labels_by_case, self._versions(suite))

    def run_suite(
        self, suite_id: str, measure: Measure, git_sha: str | None, run_id: str | None = None
    ) -> EvalRun:
        """`measure` dá os achados de cada caso aceito; o EvalRun registra o modelo e a versão
        do prompt dela."""
        with self._store.transaction() as repo:
            suite = self._suite(repo, suite_id)
            if suite.status != "active":
                raise DomainError(f"suite {suite_id} está {suite.status}; só active roda")
            cases, labels_by_case = self._accepted_with_labels(repo, suite_id)
            previous = repo.last_run(suite_id)
        if len(cases) > self._limits.max_cases:
            raise DomainError(
                f"a suite {suite_id} tem {len(cases)} casos aceitos; o eval roda no máximo "
                f"{self._limits.max_cases}"
            )
        started = self._clock()
        active = self._check_mandates(suite, suite.mandate_ids, started.date())
        catalog = [active[mandate_id] for mandate_id in suite.mandate_ids]
        versions = {mandate.id: mandate.version for mandate in catalog}
        results = []
        for case in cases:
            findings = measure.findings(case, catalog, started.date())
            results += case_results(case.id, findings, versions, labels_by_case[case.id])
        run = EvalRun(
            id=run_id or self._new_id(),
            suite_id=suite_id,
            started_at=started,
            model_alias=measure.model_alias,
            prompt_version=measure.prompt_version,
            mandate_versions=versions,
            git_sha=git_sha,
            results=results,
            metrics=compute_metrics(
                results, suite.thresholds, previous.results if previous else None
            ),
        )
        with self._store.transaction() as repo:
            repo.save(run)
        return run

    def get_run(self, run_id: str) -> EvalRun:
        with self._store.transaction() as repo:
            return _found(repo.get_run(run_id), "run", run_id)

    def last_run(self, suite_id: str) -> EvalRun:
        with self._store.transaction() as repo:
            self._suite(repo, suite_id)
            return _found(repo.last_run(suite_id), "run da suite", suite_id)

    # -- YAML --------------------------------------------------------------

    @staticmethod
    def _check_import_scope(
        repo: Repository,
        suite: Suite,
        cases: list[Case],
        labels: list[Label],
        critiques: list[Critique],
    ) -> None:
        """Recusa o bundle que gravaria em outra suite ou apontaria para fora da própria."""
        stored_cases = repo.list_cases(suite.id)
        case_ids = {case.id for case in stored_cases} | {case.id for case in cases}
        label_ids = {label.id for label in repo.labels_for([case.id for case in stored_cases])}
        label_ids |= {label.id for label in labels}
        for case in cases:
            stored = repo.get_case(case.id)
            if stored and stored.suite_id != suite.id:
                raise DomainError(f"caso {case.id} já existe na suite {stored.suite_id}")
        for label in labels:
            stored_label = repo.get_label(label.id)
            if stored_label and stored_label.case_id not in case_ids:
                raise DomainError(f"rótulo {label.id} já existe em outra suite")
            if label.mandate_id not in suite.mandate_ids:
                raise DomainError(f"rótulo {label.id} usa Mandate fora da suite")
            if label.supersedes and label.supersedes not in label_ids:
                raise DomainError(f"rótulo {label.id} substitui rótulo fora da suite")
        scope: dict[CritiqueTarget, set[str]] = {
            "suite": {suite.id},
            "case": case_ids,
            "label": label_ids,
            "mandate": set(suite.mandate_ids),
        }
        for critique in critiques:
            stored_critique = repo.get_critique(critique.id)
            if critique.suite_id != suite.id or (
                stored_critique and stored_critique.suite_id != suite.id
            ):
                raise DomainError(f"crítica {critique.id} é de outra suite")
            if critique.target_id not in scope[critique.target]:
                raise DomainError(
                    f"crítica {critique.id} aponta para {critique.target} "
                    f"{critique.target_id} fora da suite"
                )

    @staticmethod
    def _restore(
        repo: Repository,
        cases: list[Case],
        labels: list[Label],
        critiques: list[Critique],
    ) -> dict[str, int]:
        """Owner: grava o arquivo como veio, com autores, status e datas."""
        counts = {"cases": 0, "labels": 0, "critiques": 0, "skipped": 0}
        getters = {"cases": repo.get_case, "labels": repo.get_label, "critiques": repo.get_critique}
        ordered_labels = sorted(labels, key=lambda label: (label.created_at, label.id))
        for kind, items in (("cases", cases), ("labels", ordered_labels), ("critiques", critiques)):
            for item in items:
                if getters[kind](item.id) is None:
                    repo.save(item)
                    counts[kind] += 1
                else:
                    counts["skipped"] += 1
        return counts

    def _replay(
        self,
        repo: Repository,
        actor: str,
        cases: list[Case],
        labels: list[Label],
        critiques: list[Critique],
    ) -> dict[str, int]:
        """Não-owner: cada item novo passa pelo verbo da CLI, em nome do ator e na data do servidor.

        Do arquivo valem só as entradas do verbo; autor, data, status, resolução e id não.
        """
        counts = {"cases": 0, "labels": 0, "critiques": 0, "skipped": 0}
        stored: dict[tuple[CritiqueTarget, str], str] = {}
        for case in cases:
            if repo.get_case(case.id):
                counts["skipped"] += 1
                continue
            source = CaseSource(kind="import")
            new = self._add_case(repo, actor, case.suite_id, case.snapshot, case.tags, source)
            stored["case", case.id] = new.id
            counts["cases"] += 1
        fresh = [label for label in labels if repo.get_label(label.id) is None]
        counts["skipped"] += len(labels) - len(fresh)
        own = {label.id for label in fresh}
        for label in fresh:
            previous = label.supersedes
            if previous and previous not in own and repo.get_label(previous).author != actor:
                raise PermissionDeniedError(
                    f"rótulo de {label.case_id} {label.mandate_id} substitui {previous}, "
                    f"que não é de {actor}"
                )
            case = self._case(repo, stored.get(("case", label.case_id), label.case_id))
            new = self._label(repo, actor, case, label.mandate_id, label.verdict, label.rationale)
            stored["label", label.id] = new.id
            counts["labels"] += 1
        for critique in critiques:
            if repo.get_critique(critique.id):
                counts["skipped"] += 1
                continue
            target_id = stored.get((critique.target, critique.target_id), critique.target_id)
            self._open_critique(
                repo,
                actor,
                critique.target,
                target_id,
                critique.kind,
                critique.body,
                critique.proposed_verdict,
                critique.suite_id,
            )
            counts["critiques"] += 1
        return counts

    def import_bundle(self, actor: str, bundle: Bundle) -> ImportSummary:
        """Insere o que falta (suite, casos, rótulos, críticas por id); não altera o que existe.

        Suite nova: o ator precisa estar nos owners do bundle. Suite existente: a suite do
        arquivo é ignorada. Owner restaura o arquivo como veio. Não-owner repete add_case,
        label e open_critique em nome próprio, com as regras desses verbos.
        Tudo ou nada: o que a suite ou um verbo recusaria recusa o bundle inteiro.
        """
        cases, labels = unpack(bundle)
        with self._store.transaction() as repo:
            stored_suite = repo.get_suite(bundle.suite.id)
            suite = stored_suite or bundle.suite
            if stored_suite is None:
                self._require_owner(suite, actor)
            self._check_mandates(suite, suite.mandate_ids)
            self._check_import_scope(repo, suite, cases, labels, bundle.critiques)
            for case in cases:
                self._check_snapshot(case.snapshot)
            if stored_suite is None:
                repo.save(suite)
            if actor in suite.owners:
                counts = self._restore(repo, cases, labels, bundle.critiques)
            else:
                counts = self._replay(repo, actor, cases, labels, bundle.critiques)
            self._check_room(repo, suite.id)
        return ImportSummary(suite_created=stored_suite is None, **counts)

    def export_bundle(self, suite_id: str) -> Bundle:
        with self._store.transaction() as repo:
            suite = self._suite(repo, suite_id)
            cases = repo.list_cases(suite_id)
            labels = repo.labels_for([case.id for case in cases])
            critiques = repo.list_critiques(suite_id)
        return pack(suite, cases, labels, critiques)
