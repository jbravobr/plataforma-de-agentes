import pytest

from plataforma.config import ConfigError
from plataforma.settings import load_settings

PG = "postgresql+psycopg://u@localhost/db"
OIDC = {
    "OIDC_ISSUER": "https://idp.example/",
    "OIDC_AUDIENCE": "plataforma-api",
    "OIDC_JWKS_URL": "https://idp.example/jwks",
}


@pytest.mark.parametrize("env", [{}, {"PLATAFORMA_ENV": "production"}, {"PLATAFORMA_ENV": "Local"}])
def test_dev_auth_is_refused_outside_local(env):
    with pytest.raises(ConfigError, match="PLATAFORMA_AUTH_MODE=dev só é aceito com"):
        load_settings({**env, "PLATAFORMA_AUTH_MODE": "dev", "PLATAFORMA_DATABASE_URL": PG})


def test_dev_auth_is_accepted_in_local_without_oidc():
    settings = load_settings(
        {"PLATAFORMA_ENV": "local", "PLATAFORMA_AUTH_MODE": "dev", "PLATAFORMA_DATABASE_URL": PG}
    )

    assert (settings.auth_mode, settings.oidc) == ("dev", None)


def test_oidc_is_the_default_and_needs_every_variable():
    settings = load_settings({**OIDC, "PLATAFORMA_DATABASE_URL": PG})
    assert settings.auth_mode == "oidc"
    assert settings.oidc.audience == "plataforma-api"

    with pytest.raises(ConfigError, match="OIDC_JWKS_URL: Field required"):
        load_settings({**OIDC, "OIDC_JWKS_URL": "", "PLATAFORMA_DATABASE_URL": PG})
    with pytest.raises(ConfigError, match="modo oidc exige OIDC_ISSUER"):
        load_settings({"PLATAFORMA_DATABASE_URL": PG})


def test_api_and_worker_need_postgres():
    with pytest.raises(ConfigError, match="PLATAFORMA_DATABASE_URL: Field required"):
        load_settings(OIDC)
    with pytest.raises(ConfigError, match="deve apontar para Postgres"):
        load_settings({**OIDC, "PLATAFORMA_DATABASE_URL": "sqlite:///var/plataforma.db"})
