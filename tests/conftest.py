"""Os testes rodam contra o Neo4j descartável do serviço `neo4j-test`
(docker compose --profile test up -d neo4j-test), que é limpo antes de cada teste."""

import pytest
from fastapi.testclient import TestClient

from x4good.api.main import create_app
from x4good.config import get_settings
from x4good.db import Graph


@pytest.fixture(scope="session")
def graph():
    settings = get_settings()
    g = Graph.from_settings(settings, uri=settings.neo4j_test_uri)
    try:
        g.read("RETURN 1")
    except Exception as exc:  # noqa: BLE001
        pytest.exit(f"Neo4j de testes indisponível em {settings.neo4j_test_uri}: {exc}", returncode=2)
    yield g
    g.close()


@pytest.fixture
def client(graph):
    graph.clear()
    with TestClient(create_app(graph)) as c:
        yield c


class Api:
    """Atalhos para montar cenários nos testes."""

    def __init__(self, client: TestClient):
        self.c = client

    def call(self, method: str, url: str, actor: str | None = None, expect: int | None = None, **kw):
        headers = {"X-User-Id": actor} if actor else {}
        resp = self.c.request(method, url, headers=headers, **kw)
        if expect is not None:
            assert resp.status_code == expect, (resp.status_code, resp.text)
        return resp.json() if resp.content else None

    def user(self, username: str, **extra) -> str:
        body = {"username": username, "name": username.title(), "email": f"{username}@example.com", **extra}
        return self.call("POST", "/users", json=body, expect=201)["id"]

    def post(self, actor: str, text: str, **extra) -> str:
        return self.call("POST", "/posts", actor, json={"text": text, **extra}, expect=201)["post"]["id"]

    def follow(self, a: str, b: str):
        return self.call("PUT", f"/users/{b}/follow", a, expect=200)

    def befriend(self, a: str, b: str):
        self.call("PUT", f"/users/{b}/friendship", a, expect=200)
        return self.call("PUT", f"/users/{a}/friendship", b, expect=200)

    def like(self, actor: str, post_id: str, reaction: str = "like"):
        return self.call("PUT", f"/posts/{post_id}/like", actor, json={"reaction": reaction}, expect=200)


@pytest.fixture
def api(client):
    return Api(client)
