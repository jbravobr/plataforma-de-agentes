"""O que a API expõe além das rotas: a documentação interativa só no modo local, o
request id do cliente só quando é inteiro no formato, e os limites de tamanho das regras."""

import pytest
from builders import as_user
from fastapi.testclient import TestClient
from workers import OAUTH, worker_settings

from plataforma.api.app import create_app
from plataforma.settings import OidcSettings, Settings

pytestmark = pytest.mark.postgres
DOCS = ("/docs", "/redoc", "/openapi.json")


@pytest.mark.xfail(strict=True, reason="/docs, /redoc e /openapi.json abertos em produção")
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


@pytest.mark.xfail(strict=True, reason="regra e importação Rovo sem limite de tamanho")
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
