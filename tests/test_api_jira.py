import pytest
from builders import as_user

pytestmark = pytest.mark.postgres


@pytest.mark.parametrize(
    ("method", "path", "headers"),
    [
        ("GET", "/api/v1/jira/connect", as_user("ana")),
        ("GET", "/api/v1/jira/connection", as_user("ana")),
        ("DELETE", "/api/v1/jira/connection", as_user("ana")),
        ("GET", "/api/v1/jira/callback?code=c&state=s", {}),
    ],
)
def test_jira_routes_are_a_contract_that_answers_501(api, method, path, headers):
    response = api.request(method, path, headers=headers)

    assert response.status_code == 501
    assert response.json()["code"] == "not_implemented"


def test_jira_routes_other_than_callback_need_login(api):
    assert api.get("/api/v1/jira/connection").status_code == 401
