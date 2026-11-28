"""A fronteira com o GitHub separa o erro que passa sozinho do erro definitivo. Rede, timeout,
502, 503 e 504 passam; 429 e o 403 de limite de taxa também, e dizem quanto esperar. 401, 403
sem limite de taxa, 404, 422 e 500 são definitivos."""

import httpx
import pytest
from fake_github import REPO, TOKEN

from plataforma.builder.github import GitHub, GitHubError

SECONDARY = {"message": "You have exceeded a secondary rate limit. Please wait a few minutes."}


def answering(answer: httpx.Response | type[httpx.TransportError]) -> GitHub:
    def handle(request: httpx.Request) -> httpx.Response:
        if isinstance(answer, httpx.Response):
            return answer
        raise answer("sem resposta", request=request)

    return GitHub(REPO, TOKEN, httpx.MockTransport(handle))


@pytest.mark.parametrize(
    ("answer", "code", "retry_after"),
    [
        (httpx.ConnectError, "github_transient", None),
        (httpx.ReadTimeout, "github_transient", None),
        (httpx.RemoteProtocolError, "github_transient", None),
        (httpx.Response(502), "github_transient", None),
        (httpx.Response(503), "github_transient", None),
        (httpx.Response(504), "github_transient", None),
        (httpx.Response(429, headers={"Retry-After": "7"}), "github_rate_limited", 7.0),
        (httpx.Response(429), "github_rate_limited", 60.0),
        (httpx.Response(403, json=SECONDARY), "github_rate_limited", 60.0),
        (
            httpx.Response(403, headers={"Retry-After": "30"}, json=SECONDARY),
            "github_rate_limited",
            30.0,
        ),
        (
            httpx.Response(403, headers={"x-ratelimit-remaining": "0"}, json={"message": "x"}),
            "github_rate_limited",
            60.0,
        ),
        (httpx.Response(401, json={"message": "Bad credentials"}), "github_forbidden", None),
        (
            httpx.Response(403, json={"message": "Resource not accessible by integration"}),
            "github_forbidden",
            None,
        ),
        (httpx.Response(404, json={"message": "Not Found"}), "github_error", None),
        (httpx.Response(422, json={"message": "Validation Failed"}), "github_error", None),
        (httpx.Response(500), "github_error", None),
    ],
)
def test_the_boundary_tells_a_passing_github_error_from_a_definitive_one(answer, code, retry_after):
    with pytest.raises(GitHubError) as raised:
        answering(answer).pull(1)

    assert raised.value.code == code
    assert getattr(raised.value, "retry_after", None) == retry_after
    assert TOKEN not in str(raised.value)
