"""O Builder de ponta a ponta pela API e pelo worker, com o GitHub de httpx.MockTransport: o
pedido da demo até o PR aberto, só depois da aprovação presa ao hash; a Skill que falta até a
issue; o branch base que anda antes da branch existir (stale); a retomada depois de worker morto
sem branch nem PR duplicado; o erro passageiro do GitHub, que espera e tenta de novo sem duplicar
nada, e o definitivo, que falha na hora; o estado do PR acompanhado; e nunca um merge."""

import time
from contextlib import contextmanager

import httpx
import pytest
from builders import as_user
from fake_github import BASE, REPO, TOKEN, FakeGitHub, Glitch, WorkerDied
from fastapi.testclient import TestClient
from test_builder_drafting import DEMO, LOCAL, SLACK
from workers import ROOT, worker_settings

from plataforma.api.app import create_app
from plataforma.builder.github import GitHub
from plataforma.config import BuilderConfig
from plataforma.runtime import open_worker

pytestmark = pytest.mark.postgres

ANA, BIA = as_user("ana"), as_user("bia")
CONFIG = LOCAL.model_copy(update={"builder": BuilderConfig(repo=REPO, base_branch=BASE)})


class Lab:
    def __init__(self, db_url, github: FakeGitHub, token: str | None = TOKEN, config=CONFIG):
        self.github = github
        self.settings = worker_settings(db_url, github_token=token)
        self.config = config
        self.waits: list[float] = []
        """Cada espera do worker antes de repetir o GitHub, em segundos; ninguém dorme."""
        self.dies_waiting = False
        self._app = create_app(self.settings, config=config, github_transport=github.transport())

    def wait(self, seconds: float) -> None:
        self.waits.append(seconds)
        if self.dies_waiting:
            raise WorkerDied(f"esperando {seconds} s para repetir")

    @contextmanager
    def api(self):
        with TestClient(self._app) as client:
            yield client

    def drain(self) -> None:
        transport = self.github.transport()
        with open_worker(
            self.settings, self.config, {}, github_transport=transport, github_sleep=self.wait
        ) as worker:
            while worker.run_once():
                pass


@pytest.fixture
def github():
    return FakeGitHub.seeded(ROOT)


@pytest.fixture
def lab(db_url, github):
    return Lab(db_url, github)


def start(api, message=DEMO, key="k1", headers=ANA):
    response = api.post(
        "/api/v1/builder/requests",
        json={"message": message, "idempotency_key": key},
        headers=headers,
    )
    assert response.status_code in (200, 201), response.text
    return response.json()


def approve(api, request, shown_hash=None, headers=ANA):
    return api.post(
        f"/api/v1/builder/requests/{request['id']}/approve",
        json={"payload_hash": shown_hash or request["draft"]["payload_hash"]},
        headers=headers,
    )


def detail(api, request, headers=ANA):
    return api.get(f"/api/v1/builder/requests/{request['id']}", headers=headers).json()


def writes(github: FakeGitHub) -> list[str]:
    return [f"{r.method} {r.url.path}" for r in github.requests if r.method != "GET"]


def builder_branches(github: FakeGitHub) -> list[str]:
    return [name for name in github.refs if name.startswith("builder/")]


def test_the_demo_request_opens_a_pull_request_only_after_the_hash_bound_approval(lab, github):
    with lab.api() as api:
        request = start(api)
        draft = request["draft"]
        assert (request["status"], draft["recommendation"], draft["target"]) == (
            "draft",
            "create_workflow",
            "pull_request",
        )
        assert (draft["refused"], draft["problems"], draft["base_sha"]) == ([], [], github.base_sha)
        assert draft["branch"] == f"builder/{request['id']}"
        assert draft["diff"].startswith("--- /dev/null\n+++ b/workflows/adr_diagramas.toml")
        assert [m["role"] for m in request["messages"]] == ["person", "builder"]
        lab.drain()
        assert writes(github) == []

        wrong = approve(api, request, "0" * 64)
        assert (wrong.status_code, wrong.json()["code"]) == (409, "diff_mismatch")
        lab.drain()
        assert writes(github) == []

        approved = approve(api, request)
        assert approved.status_code == 200, approved.text
        assert approved.json()["status"] == "approved"
        assert approved.json()["approved_hash"] == draft["payload_hash"]
        lab.drain()
        opened = detail(api, request)

    assert opened["status"] == "opened"
    link = opened["link"]
    assert (link["kind"], link["state"]) == ("pull_request", "open")
    [pull] = github.pulls
    assert link["url"] == f"https://github.com/{REPO}/pull/{pull['number']}"
    assert (pull["head"], pull["base"]) == (draft["branch"], BASE)
    assert draft["payload_hash"] in pull["body"]
    assert builder_branches(github) == [draft["branch"]]
    commit = github.commits[github.refs[draft["branch"]]]
    assert commit["parents"] == [github.base_sha]
    files = github.files_at(draft["branch"])
    assert files == {**github.files_at(BASE), "workflows/adr_diagramas.toml": files[
        "workflows/adr_diagramas.toml"
    ]}
    assert f"+{files['workflows/adr_diagramas.toml'].splitlines()[0]}" in draft["diff"]
    assert not any("merge" in r.url.path or r.method == "PUT" for r in github.requests)


def test_a_request_that_needs_a_missing_skill_opens_an_issue_and_no_branch(lab, github):
    with lab.api() as api:
        request = start(api, SLACK)
        draft = request["draft"]
        assert (draft["recommendation"], draft["target"], draft["files"]) == (
            "missing_skill",
            "issue",
            [],
        )
        assert approve(api, request).status_code == 200
        lab.drain()
        opened = detail(api, request)

    [issue] = github.issues
    assert opened["status"] == "opened"
    assert (opened["link"]["kind"], opened["link"]["number"]) == ("issue", issue["number"])
    assert "slack.message.post@1" in issue["body"]
    assert f"plataforma-builder:{request['id']}" in issue["body"]
    assert builder_branches(github) == [] and github.pulls == []


def test_a_base_branch_that_moved_before_the_branch_existed_makes_the_request_stale(lab, github):
    with lab.api() as api:
        request = start(api)
        github.push(BASE, {"docs/nota.md": "outra mudança\n"}, "outra mudança")
        assert approve(api, request).status_code == 200
        lab.drain()
        stale = detail(api, request)
        assert stale["status"] == "stale"
        assert builder_branches(github) == [] and github.pulls == []
        assert [w for w in writes(github) if "/git/" in w] == []

        revised = api.post(
            f"/api/v1/builder/requests/{request['id']}/messages",
            json={"message": "refaça sobre o branch base novo"},
            headers=ANA,
        ).json()
        assert revised["status"] == "draft"
        assert revised["draft"]["base_sha"] == github.refs[BASE] != request["draft"]["base_sha"]
        assert approve(api, revised).status_code == 200
        lab.drain()

        assert detail(api, request)["status"] == "opened"
    assert builder_branches(github) == [f"builder/{request['id']}"]


@pytest.mark.parametrize(
    ("when", "route"),
    [(when, route) for route in ("/git/refs", "/pulls") for when in ("crash", "crash_after")],
)
def test_a_worker_that_died_while_opening_does_not_duplicate_the_branch_or_the_pr(
    lab, github, when, route
):
    with lab.api() as api:
        request = start(api)
        assert approve(api, request).status_code == 200
        setattr(github, when, lambda r: r.method == "POST" and r.url.path.endswith(route))
        with pytest.raises(WorkerDied):
            lab.drain()
        setattr(github, when, lambda _r: False)
        assert detail(api, request)["status"] == "opening"

        time.sleep(lab.settings.run_lease_seconds + 0.2)
        lab.drain()
        opened = detail(api, request)

    assert opened["status"] == "opened"
    assert builder_branches(github) == [f"builder/{request['id']}"]
    assert len(github.pulls) == 1
    created_refs = github.posts("/git/refs")
    assert created_refs == (2 if (when, route) == ("crash", "/git/refs") else 1)
    assert github.posts("/pulls") == (2 if (when, route) == ("crash", "/pulls") else 1)


def opened_after(lab, api, message=DEMO):
    """O pedido aprovado, depois que o worker esvazia a fila."""
    request = start(api, message)
    assert approve(api, request).status_code == 200
    lab.drain()
    return request, detail(api, request)


@pytest.mark.parametrize(
    "glitch",
    [
        Glitch(f"GET /git/ref/heads/{BASE}", error=httpx.ConnectError),
        Glitch("POST /git/blobs", error=httpx.ReadTimeout),
        Glitch("POST /git/commits", status=502),
        Glitch("POST /git/refs", status=503),
        Glitch("GET /pulls", status=504),
        Glitch("POST /pulls", status=502),
    ],
    ids=lambda glitch: f"{glitch.route}-{glitch.error.__name__ if glitch.error else glitch.status}",
)
def test_a_transient_github_error_is_retried_and_the_pull_request_opens(lab, github, glitch):
    with lab.api() as api:
        request = start(api)
        assert approve(api, request).status_code == 200
        github.glitches.append(glitch)
        lab.drain()
        opened = detail(api, request)

    assert (opened["status"], opened["error_code"]) == ("opened", None)
    assert lab.waits == [2.0]
    assert builder_branches(github) == [f"builder/{request['id']}"]
    [pull] = github.pulls
    assert opened["link"]["number"] == pull["number"]


@pytest.mark.parametrize(
    ("glitch", "waited"),
    [
        (Glitch("POST /pulls", status=429, headers={"Retry-After": "7"}), 7.0),
        (Glitch("POST /pulls", status=403, message="You have exceeded a secondary rate limit"), 60),
        (Glitch("POST /git/refs", status=403, headers={"Retry-After": "3600"}), 60.0),
    ],
    ids=["429-retry-after", "403-secondary", "403-retry-after-above-the-ceiling"],
)
def test_a_rate_limit_waits_what_github_asked_for_up_to_the_ceiling(lab, github, glitch, waited):
    github.glitches.append(glitch)
    with lab.api() as api:
        _, opened = opened_after(lab, api)

    assert opened["status"] == "opened"
    assert lab.waits == [waited]
    assert len(github.pulls) == 1


@pytest.mark.parametrize("route", ["/git/refs", "/pulls"])
def test_a_transient_error_after_github_created_the_branch_or_the_pr_does_not_duplicate_it(
    lab, github, route
):
    """A resposta se perde depois de o GitHub criar: a nova tentativa acha o que existe."""
    github.glitches.append(Glitch(f"POST {route}", status=502, after=True))
    with lab.api() as api:
        request, opened = opened_after(lab, api)

    assert opened["status"] == "opened"
    assert lab.waits == [2.0]
    assert builder_branches(github) == [f"builder/{request['id']}"]
    [pull] = github.pulls
    assert opened["link"]["number"] == pull["number"]
    assert (github.posts("/git/refs"), github.posts("/pulls")) == (1, 1)


def test_a_transient_error_after_the_pull_request_was_created_does_not_open_a_second_one(
    lab, github
):
    github.glitches.append(Glitch("POST /pulls", error=httpx.ReadTimeout, after=True))
    with lab.api() as api:
        _, opened = opened_after(lab, api)

    [pull] = github.pulls
    assert opened["status"] == "opened"
    assert opened["link"]["url"] == f"https://github.com/{REPO}/pull/{pull['number']}"
    assert github.posts("/pulls") == 1


def test_a_transient_error_after_the_issue_was_created_does_not_open_a_second_one(lab, github):
    github.glitches.append(Glitch("POST /issues", error=httpx.ReadTimeout, after=True))
    with lab.api() as api:
        request, opened = opened_after(lab, api, SLACK)

    [issue] = github.issues
    assert opened["status"] == "opened"
    assert (opened["link"]["kind"], opened["link"]["number"]) == ("issue", issue["number"])
    assert f"plataforma-builder:{request['id']}" in issue["body"]
    assert github.posts("/issues") == 1
    assert lab.waits == [2.0]


def test_a_worker_that_died_while_waiting_to_retry_resumes_without_a_second_pull_request(
    lab, github
):
    with lab.api() as api:
        request = start(api)
        assert approve(api, request).status_code == 200
        github.glitches.append(Glitch("POST /pulls", status=503, after=True))
        lab.dies_waiting = True
        with pytest.raises(WorkerDied):
            lab.drain()
        assert detail(api, request)["status"] == "opening"

        lab.dies_waiting = False
        time.sleep(lab.settings.run_lease_seconds + 0.2)
        lab.drain()
        opened = detail(api, request)

    assert opened["status"] == "opened"
    assert len(github.pulls) == 1 and github.posts("/pulls") == 1
    assert builder_branches(github) == [f"builder/{request['id']}"]


@pytest.mark.parametrize("when", ["crash", "crash_after"])
def test_a_worker_that_died_while_opening_the_issue_does_not_open_a_second_one(lab, github, when):
    with lab.api() as api:
        request = start(api, SLACK)
        assert approve(api, request).status_code == 200
        setattr(github, when, lambda r: r.method == "POST" and r.url.path.endswith("/issues"))
        with pytest.raises(WorkerDied):
            lab.drain()
        setattr(github, when, lambda _r: False)

        time.sleep(lab.settings.run_lease_seconds + 0.2)
        lab.drain()
        opened = detail(api, request)

    assert opened["status"] == "opened"
    assert len(github.issues) == 1
    assert github.posts("/issues") == (2 if when == "crash" else 1)


@pytest.mark.parametrize(
    ("glitch", "code", "waited"),
    [
        (Glitch("POST /git/blobs", status=503), "github_transient", [2.0, 4.0, 8.0]),
        (
            Glitch("POST /git/blobs", status=429, headers={"Retry-After": "1"}),
            "github_rate_limited",
            [1.0, 1.0, 1.0],
        ),
    ],
    ids=["503", "429"],
)
def test_a_github_error_that_does_not_pass_fails_the_request_after_the_last_attempt(
    lab, github, glitch, code, waited
):
    github.glitches.extend([glitch] * 10)
    with lab.api() as api:
        _, failed = opened_after(lab, api)

    assert (failed["status"], failed["error_code"]) == ("failed", code)
    assert lab.waits == waited
    assert github.posts("/git/blobs") == 4
    assert github.pulls == [] and builder_branches(github) == []


def test_the_attempt_ceiling_comes_from_the_builder_config(db_url, github):
    retry = {"attempts": 2, "first_wait_seconds": 5, "max_wait_seconds": 30}
    builder = BuilderConfig(repo=REPO, base_branch=BASE, retry=retry)
    lab = Lab(db_url, github, config=CONFIG.model_copy(update={"builder": builder}))
    github.glitches.extend([Glitch("POST /git/blobs", status=502)] * 10)
    with lab.api() as api:
        _, failed = opened_after(lab, api)

    assert (failed["status"], failed["error_code"]) == ("failed", "github_transient")
    assert lab.waits == [5.0]
    assert github.posts("/git/blobs") == 2


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (401, "github_forbidden"),
        (403, "github_forbidden"),
        (422, "github_error"),
        (500, "github_error"),
    ],
)
def test_a_definitive_github_error_fails_the_request_at_once(lab, github, status, code):
    github.fail["POST /pulls"] = status
    with lab.api() as api:
        _, failed = opened_after(lab, api)

    assert (failed["status"], failed["error_code"]) == ("failed", code)
    assert lab.waits == []
    assert github.posts("/pulls") == 1 and github.pulls == []


def test_a_repository_github_no_longer_shows_fails_the_request_instead_of_going_stale(lab, github):
    with lab.api() as api:
        request = start(api)
        assert approve(api, request).status_code == 200
        github.gone = True
        lab.drain()
        failed = detail(api, request)

    assert (failed["status"], failed["error_code"]) == ("failed", "github_error")
    assert lab.waits == []
    assert [w for w in writes(github) if "/git/" in w] == []


def test_the_pull_request_state_is_followed_until_merged_or_closed(lab, github):
    with lab.api() as api:
        request = start(api)
        approve(api, request)
        lab.drain()
        assert detail(api, request)["link"]["state"] == "open"

        github.pulls[0] |= {"state": "closed", "merged_at": "2026-11-28T10:00:00Z"}
        assert detail(api, request)["link"]["state"] == "merged"
        listed = api.get("/api/v1/builder/requests", headers=ANA).json()

    assert [(item["id"], item["link"]["state"]) for item in listed] == [(request["id"], "merged")]


def test_a_closed_pull_request_shows_closed_and_a_github_outage_keeps_the_last_state(lab, github):
    with lab.api() as api:
        request = start(api)
        approve(api, request)
        lab.drain()
        github.fail[f"GET /pulls/{github.pulls[0]['number']}"] = 502
        assert detail(api, request)["link"]["state"] == "open"
        github.fail.clear()
        github.pulls[0]["state"] = "closed"

        assert detail(api, request)["link"]["state"] == "closed"


def test_a_github_refusal_fails_the_request_without_a_pull_request(lab, github):
    github.fail["POST /git/blobs"] = 403
    with lab.api() as api:
        request = start(api)
        approve(api, request)
        lab.drain()
        failed = detail(api, request)

    assert (failed["status"], failed["error_code"]) == ("failed", "github_forbidden")
    assert github.pulls == [] and builder_branches(github) == []


def test_a_builder_run_that_ends_without_opening_fails_the_request(lab, github, monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError("defeito no worker")

    monkeypatch.setattr(GitHub, "tree_with", broken)
    with lab.api() as api:
        request = start(api)
        approve(api, request)
        lab.drain()
        failed = detail(api, request)

    assert (failed["status"], failed["error_code"]) == ("failed", "run_ended")
    assert github.pulls == []


def test_only_a_draft_with_something_to_open_can_be_approved_and_only_once(lab):
    with lab.api() as api:
        vague = start(api, "melhore a plataforma", key="vago")
        refused = approve(api, vague, "1" * 64)
        assert (refused.status_code, refused.json()["code"]) == (409, "not_approvable")

        request = start(api)
        assert approve(api, request).status_code == 200
        again = approve(api, request)
        late = api.post(
            f"/api/v1/builder/requests/{request['id']}/messages",
            json={"message": "mude"},
            headers=ANA,
        )

    assert (again.status_code, again.json()["code"]) == (409, "invalid_transition")
    assert (late.status_code, late.json()["code"]) == (409, "invalid_transition")


def test_a_new_message_redrafts_and_a_repeated_start_returns_the_same_request(lab, github):
    with lab.api() as api:
        first = start(api, "melhore a plataforma")
        repeated = start(api, "melhore a plataforma")
        assert repeated["id"] == first["id"]
        assert first["draft"]["target"] is None

        revised = api.post(
            f"/api/v1/builder/requests/{first['id']}/messages",
            json={"message": DEMO},
            headers=ANA,
        ).json()

    assert [m["role"] for m in revised["messages"]] == ["person", "builder", "person", "builder"]
    assert revised["draft"]["target"] == "pull_request"
    assert f"> {DEMO}" in revised["draft"]["diff"] or revised["draft"]["payload_hash"]
    assert writes(github) == []


def test_a_message_with_a_secret_is_refused_before_the_model_and_nothing_is_stored(lab, github):
    token = "ghp_" + "Z9y8X7w6V5u4T3s2R1q0P9o8N7m6L5k4J3i2"
    with lab.api() as api:
        started = api.post(
            "/api/v1/builder/requests",
            json={"message": f"{DEMO}; token {token}", "idempotency_key": "k"},
            headers=ANA,
        )
        request = start(api)
        said = api.post(
            f"/api/v1/builder/requests/{request['id']}/messages",
            json={"message": f"use o token {token}"},
            headers=ANA,
        )
        listed = api.get("/api/v1/builder/requests", headers=ANA).json()
        kept = detail(api, request)

    for response in (started, said):
        assert (response.status_code, response.json()["code"]) == (422, "secret_in_message")
        assert token not in response.text
    assert [item["id"] for item in listed] == [request["id"]]
    assert all(token not in message["text"] for message in kept["messages"])
    assert len(kept["messages"]) == 2


def test_only_the_requester_sees_the_request(lab):
    with lab.api() as api:
        request = start(api)
        seen = api.get(f"/api/v1/builder/requests/{request['id']}", headers=BIA)
        approved = approve(api, request, headers=BIA)
        listed = api.get("/api/v1/builder/requests", headers=BIA).json()

    assert (seen.status_code, approved.status_code, listed) == (404, 404, [])


@pytest.mark.parametrize("missing", ["token", "config"])
def test_without_token_or_config_the_builder_says_it_is_unavailable(db_url, github, missing):
    config = CONFIG if missing == "token" else LOCAL
    lab = Lab(db_url, github, token=None if missing == "token" else TOKEN, config=config)
    with lab.api() as api:
        info = api.get("/api/v1/builder", headers=ANA).json()
        response = api.post(
            "/api/v1/builder/requests",
            json={"message": DEMO, "idempotency_key": "k"},
            headers=ANA,
        )

    assert info["available"] is False
    assert info["reason"] in {
        "falta GITHUB_TOKEN no ambiente da API e do worker",
        "falta [builder] no platform.toml",
    }
    assert (response.status_code, response.json()["code"]) == (503, "builder_unavailable")
    assert github.requests == []


def test_the_builder_routes_need_a_signed_in_user(lab):
    with lab.api() as api:
        responses = [
            api.get("/api/v1/builder"),
            api.get("/api/v1/builder/requests"),
            api.post("/api/v1/builder/requests", json={"message": "x", "idempotency_key": "k"}),
        ]

    assert {response.status_code for response in responses} == {401}


def test_the_github_client_never_merges():
    assert not [name for name in dir(GitHub) if "merge" in name.lower()]
