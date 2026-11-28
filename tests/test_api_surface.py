"""O que a API expõe além das rotas: a documentação interativa só no modo local, o
request id do cliente só quando é inteiro no formato, e os limites de tamanho das regras e
do corpo das requisições."""

import json

import pytest
from builders import as_user
from fastapi.testclient import TestClient
from workers import CONFIG, OAUTH, worker_settings

from plataforma.api.app import create_app
from plataforma.api.routes.mandates import IMPORT_MAX_BYTES
from plataforma.settings import OidcSettings, Settings

pytestmark = pytest.mark.postgres
DOCS = ("/docs", "/redoc", "/openapi.json")
JSON = {**as_user("ana"), "Content-Type": "application/json"}


def _limited(db_url: str, max_body_bytes: int) -> TestClient:
    settings = worker_settings(db_url, max_body_bytes=max_body_bytes)
    return TestClient(create_app(settings, config=CONFIG))


def _in_chunks(body: bytes):
    yield body


def test_the_interactive_docs_exist_only_in_local(db_url):
    oidc = OidcSettings(issuer="https://idp.example/", audience="a", jwks_url="https://idp/jwks")
    production = Settings(oidc=oidc, database_url=db_url, jira_cloud_id="cloud-1", **OAUTH)
    with TestClient(create_app(production)) as api:
        hidden = [api.get(path).status_code for path in DOCS]
        spec = api.app.openapi()
    with TestClient(create_app(worker_settings(db_url))) as api:
        shown = [api.get(path).status_code for path in DOCS]

    assert hidden == [404, 404, 404]
    assert shown == [200, 200, 200]
    assert "/api/v1/runs/{run_id}" in spec["paths"], "plataforma openapi continua gerando"


def test_a_rule_text_and_an_import_have_a_size_limit(api):
    rule = {"id": "ARQ-099", "title": "Grande", "text": "x" * 20_001}
    prompt = {
        "confluence_url": "https://exemplo.atlassian.net/wiki/spaces/ARQ/pages/1",
        "page_title": "Página",
        "prompt": "Verifique.",
        "captured_at": "2026-11-20T10:00:00Z",
    }

    created = api.post("/api/v1/mandates", json=rule, headers=as_user("ana"))
    patched = api.patch(
        "/api/v1/mandates/ARQ-014/versions/3", json={"text": "x" * 20_001}, headers=as_user("ana")
    )
    imported = api.post("/api/v1/mandates/import", json=[prompt] * 201, headers=as_user("ana"))
    long_prompt = api.post(
        "/api/v1/mandates/import", json=[{**prompt, "prompt": "x" * 20_001}], headers=as_user("ana")
    )

    codes = [r.status_code for r in (created, patched, imported, long_prompt)]
    assert codes == [422, 422, 422, 422]


def test_a_body_above_the_limit_gets_413_by_content_length_or_by_chunks(db_url):
    big = json.dumps({"id": "ARQ-099", "title": "x" * 2_000}).encode()

    with _limited(db_url, max_body_bytes=1_000) as api:
        declared = api.post("/api/v1/mandates", content=big, headers=JSON)
        chunked = api.post("/api/v1/mandates", content=_in_chunks(big), headers=JSON)
        small = api.post("/api/v1/mandates", json={"id": "ARQ-099"}, headers=as_user("ana"))

    assert "content-length" not in chunked.request.headers
    for response in (declared, chunked):
        assert response.status_code == 413
        body = response.json()
        assert body["code"] == "payload_too_large"
        assert "1000 bytes" in body["message"]
        assert body["request_id"] == response.headers["X-Request-ID"]
    assert small.status_code == 422, "abaixo do teto, o corpo chega à validação"


def test_the_rovo_import_has_its_own_larger_limit(db_url):
    prompt = {
        "confluence_url": "https://exemplo.atlassian.net/wiki/spaces/ARQ/pages/1",
        "page_title": "Página",
        "prompt": "x" * 20_000,
        "captured_at": "2026-11-20T10:00:00Z",
    }
    above = b"[" + b" " * IMPORT_MAX_BYTES + b"]"

    with _limited(db_url, max_body_bytes=1_000) as api:
        within = api.post("/api/v1/mandates/import", json=[prompt] * 201, headers=as_user("ana"))
        refused = api.post("/api/v1/mandates/import", content=above, headers=JSON)

    assert within.status_code == 422, "4 MB passam do teto padrão; quem recusa os 201 é a validação"
    assert refused.status_code == 413
    assert refused.json()["code"] == "payload_too_large"
