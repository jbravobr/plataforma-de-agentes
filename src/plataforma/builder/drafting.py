"""A fronteira da resposta do assistente e o rascunho que sai dela.

A resposta chega de fora (o modelo, ou o fake) e passa aqui antes de qualquer coisa ser
guardada ou mostrada: só arquivos `agents/<id>.toml` e `workflows/<id>.toml`, TOML válido, sem
chave fora do schema, sem segredo e sem código Python. Recusada, nada dela fica. Aceita, os
arquivos entram por cima dos do commit-base e passam pelos mesmos checks de `agents check` e
`workflows check`; o diff é contra o commit-base."""

import difflib
import os
import re
import tomllib
from collections.abc import Iterable, Mapping
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import BaseModel, ValidationError

from plataforma.agents import (
    AgentDefinition,
    AgentRegistry,
    check_agents,
    unbudgeted,
    unpublished,
)
from plataforma.builder.types import (
    OUTSIDE,
    WRITABLE,
    BaseTree,
    BuilderReply,
    Draft,
    FileChange,
    IssuePayload,
    PullRequestPayload,
)
from plataforma.config import PlatformConfig
from plataforma.workflows.definition import WorkflowDefinition, check_workflows

DIRECTORIES: dict[str, type[BaseModel]] = {
    "agents": AgentDefinition,
    "workflows": WorkflowDefinition,
}
"""Onde o Builder escreve e o schema de cada diretório."""
SECRETS: dict[str, re.Pattern[str]] = {
    "um token do GitHub": re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{20,})"),
    "uma chave de API de modelo": re.compile(r"\bsk-(ant-)?[A-Za-z0-9_-]{20,}"),
    "uma chave da AWS": re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
    "um token do Slack": re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    "um token da Atlassian": re.compile(r"\bATATT[A-Za-z0-9_=-]{20,}"),
    "uma chave privada": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "um JWT": re.compile(r"\beyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]{10,}"),
    "uma senha ou token atribuído": re.compile(
        r"(?i)\b(password|passwd|senha|secret|token|api[_-]?key)\s*[=:]\s*[\"'][^\"'\s]{8,}[\"']"
    ),
}
"""Padrões de segredo. A recusa diz o tipo e onde, nunca o valor."""
PYTHON = re.compile(
    r"(?m)^\s*(import\s+[A-Za-z_]|from\s+[A-Za-z_][\w.]*\s+import\s)"
    r"|\b(def|class)\s+[A-Za-z_]\w*\s*[(:]"
    r"|__import__|\b(exec|eval|compile)\s*\(|\bos\.(system|popen)\b|\bsubprocess\b"
    r"|```py|#!\s*/usr/bin/(env\s+)?python"
)


def _unknown_keys(path: str, model: type[BaseModel], data: dict) -> list[str]:
    try:
        model.model_validate(data)
    except ValidationError as exc:
        return [
            f"{path}: chave desconhecida {'.'.join(str(part) for part in error['loc'])}"
            for error in exc.errors()
            if error["type"] == "extra_forbidden"
        ]
    return []


def _file_refusals(index: int, file: FileChange) -> list[str]:
    where = f"files[{index}]"
    found = WRITABLE.fullmatch(file.path)
    if found is None:
        return [f"{where}.path: {file.path!r} {OUTSIDE}"]
    if PYTHON.search(file.content):
        return [f"{file.path}: parece código Python; o Builder só gera TOML"]
    try:
        data = tomllib.loads(file.content)
    except tomllib.TOMLDecodeError as exc:
        return [f"{file.path}: TOML inválido: {exc}"]
    return _unknown_keys(file.path, DIRECTORIES[found["directory"]], data)


def secrets(texts: Mapping[str, str]) -> list[str]:
    """Onde cada texto parece trazer um segredo, e de que tipo; nunca o valor."""
    return [
        f"{where}: parece {kind}; o Builder não grava segredo"
        for where, text in texts.items()
        for kind, pattern in SECRETS.items()
        if pattern.search(text)
    ]


def refusals(reply: BuilderReply) -> list[str]:
    """O que a fronteira recusa na resposta do assistente. Vazio: ela pode ser guardada."""
    texts = {"title": reply.title, "message": reply.message}
    texts |= {f"files[{i}].content": file.content for i, file in enumerate(reply.files)}
    if reply.missing_skill is not None:
        texts |= {"missing_skill": reply.missing_skill.model_dump_json()}
    found = secrets(texts)
    paths = [file.path for file in reply.files]
    found += [f"{path}: arquivo repetido" for path in sorted(set(paths)) if paths.count(path) > 1]
    for index, file in enumerate(reply.files):
        found += _file_refusals(index, file)
    return found


def _relative(problem: str, root: Path) -> str:
    for directory in DIRECTORIES:
        problem = problem.replace(f"{root / directory}{os.sep}", f"{directory}/")
        problem = problem.replace(str(root / directory), directory)
    return problem


def check_tree(root: Path, config: PlatformConfig) -> list[str]:
    """`agents check` e `workflows check` sobre `root`/agents e `root`/workflows, com o
    destino de publicação de cada gerador e o teto de gasto de cada agente vindos do
    platform.toml."""
    agents, problems = check_agents(root / "agents", config.models)
    problems += unpublished(agents, config.generation.destinations)
    problems += unbudgeted(agents, config.budget.daily_usd)
    _, found = check_workflows(root / "workflows", AgentRegistry(agents))
    return [_relative(problem, root) for problem in problems + found]


def check_files(base: BaseTree, files: Iterable[FileChange], config: PlatformConfig) -> list[str]:
    """Os problemas dos checks com os arquivos por cima dos do commit-base."""
    tree = {**base.files, **{file.path: file.content for file in files}}
    with TemporaryDirectory() as scratch:
        root = Path(scratch)
        for directory in DIRECTORIES:
            (root / directory).mkdir()
        for path, content in tree.items():
            (root / path).write_text(content, "utf-8")
        return check_tree(root, config)


def diff(base: Mapping[str, str], files: Iterable[FileChange]) -> str:
    """O diff unificado de cada arquivo contra o commit-base; arquivo novo vem de /dev/null."""
    chunks: list[str] = []
    for file in files:
        before = base.get(file.path)
        lines = difflib.unified_diff(
            (before or "").splitlines(keepends=True),
            file.content.splitlines(keepends=True),
            fromfile="/dev/null" if before is None else f"a/{file.path}",
            tofile=f"b/{file.path}",
        )
        chunks.append("".join(line if line.endswith("\n") else line + "\n" for line in lines))
    return "".join(chunks)


def _asked(asked: list[str]) -> str:
    return "\n".join(f"> {line}" for text in asked for line in text.splitlines())


def pull_request_body(reply: BuilderReply, asked: list[str], base_sha: str) -> str:
    files = "\n".join(f"- `{file.path}`" for file in reply.files)
    return (
        "## Pedido\n\n"
        f"{_asked(asked)}\n\n"
        "## Recomendação do Builder\n\n"
        f"{reply.message}\n\n"
        "## Arquivos\n\n"
        f"{files}\n\n"
        "## Validação\n\n"
        f"`agents check` e `workflows check` sem problemas com os arquivos sobre `{base_sha}`.\n\n"
        "Aberto pelo Builder da plataforma depois da aprovação de uma pessoa. A plataforma "
        "nunca faz merge: a revisão e o merge são deste PR."
    )


def issue_body(reply: BuilderReply, asked: list[str]) -> str:
    skill = reply.missing_skill
    assert skill is not None
    return (
        "## Pedido\n\n"
        f"{_asked(asked)}\n\n"
        "## Skill que falta\n\n"
        f"- id proposto: `{skill.id}`\n"
        f"- propósito: {skill.purpose}\n"
        f"- efeito externo: `{skill.effect}`\n"
        f"- contrato: {skill.contract}\n\n"
        "## Recomendação do Builder\n\n"
        f"{reply.message}\n\n"
        "Solicitação de implementação aberta pelo Builder depois da aprovação de uma pessoa. "
        "Skill nova é código Python revisado por pessoa desenvolvedora; o Builder só gera TOML."
    )


def draft_of(
    reply: BuilderReply,
    base: BaseTree,
    *,
    asked: list[str],
    repo: str,
    base_branch: str,
    branch: str,
    config: PlatformConfig,
) -> Draft:
    """O rascunho de uma resposta. `asked`: as mensagens da pessoa na conversa, que entram na
    descrição do PR ou da issue; segredo nelas, ou no corpo montado, recusa o rascunho."""
    refused = refusals(reply) + secrets({f"asked[{i}]": text for i, text in enumerate(asked)})
    if refused:
        return Draft(reply=None, refused=refused, base_sha=base.sha)
    if reply.recommendation == "clarify":
        return Draft(reply=reply, base_sha=base.sha)
    if reply.missing_skill is not None:
        body = issue_body(reply, asked)
        leaked = secrets({"body": body})
        if leaked:
            return Draft(reply=None, refused=leaked, base_sha=base.sha)
        payload = IssuePayload(repo=repo, title=reply.title, body=body)
        return Draft(reply=reply, base_sha=base.sha, payload=payload)
    problems = check_files(base, reply.files, config)
    problems += [
        f"{file.path}: igual ao commit-base; nada muda"
        for file in reply.files
        if base.files.get(file.path) == file.content
    ]
    body = pull_request_body(reply, asked, base.sha)
    leaked = secrets({"body": body})
    if leaked:
        return Draft(reply=None, refused=leaked, base_sha=base.sha)
    payload = PullRequestPayload(
        repo=repo,
        base_branch=base_branch,
        base_sha=base.sha,
        branch=branch,
        title=reply.title,
        body=body,
        files=reply.files,
    )
    return Draft(
        reply=reply,
        problems=problems,
        base_sha=base.sha,
        diff=diff(base.files, reply.files),
        payload=None if problems else payload,
    )
