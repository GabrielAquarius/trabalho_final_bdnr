"""Análises, integração com IA e extensibilidade do esquema."""


def test_influenciadores_e_tendencias(api):
    ana, bia, caio = api.user("ana"), api.user("bia"), api.user("caio")
    api.follow(bia, ana)
    api.follow(caio, ana)
    api.follow(ana, bia)
    pid = api.post(ana, "lançamento #x4good")
    api.post(bia, "outro #x4good #grafos")
    api.like(bia, pid)
    top = api.call("GET", "/analytics/influencers")
    assert top[0]["user"]["username"] == "ana" and top[0]["followers"] == 2
    trends = api.call("GET", "/analytics/trending-hashtags", params={"hours": 1})
    assert trends[0]["hashtag"] == "x4good" and trends[0]["recent_posts"] == 2
    engagement = api.call("GET", f"/analytics/users/{ana}/engagement")
    assert engagement["likes_received"] == 1


def test_graus_de_separacao(api):
    a, b, c, d = (api.user(n) for n in ("ana", "bia", "caio", "dani"))
    api.befriend(a, b)
    api.follow(b, c)
    res = api.call("GET", "/analytics/separation", params={"from_id": a, "to_id": c}, expect=200)
    assert res["degrees"] == 2 and res["path"] == ["ana", "bia", "caio"]
    api.call("GET", "/analytics/separation", params={"from_id": a, "to_id": d}, expect=404)


def test_descoberta_de_comunidades(api):
    grupo1 = [api.user(f"g1_{i}") for i in range(4)]
    grupo2 = [api.user(f"g2_{i}", interests=["xadrez"]) for i in range(4)]
    for grupo in (grupo1, grupo2):
        for i, x in enumerate(grupo):
            for y in grupo[i + 1:]:
                api.befriend(x, y)
    api.follow(grupo1[0], grupo2[0])  # ponte fraca entre os grupos
    clusters = api.call("GET", "/analytics/communities/discover", params={"write": True}, expect=200)
    members = sorted(sorted(c["members"]) for c in clusters)
    assert members == [[f"g1_{i}" for i in range(4)], [f"g2_{i}" for i in range(4)]]
    assert any(c["top_topics"] == ["xadrez"] for c in clusters)


def test_busca_semantica_e_posts_semelhantes(api):
    ana = api.user("ana")
    p1 = api.post(ana, "banco de dados em grafo neo4j cypher consultas")
    p2 = api.post(ana, "consultas cypher no neo4j para grafo social")
    api.post(ana, "receita de bolo de chocolate com cobertura")
    found = api.call("GET", "/ai/search", params={"q": "neo4j cypher grafo"})
    assert {r["post"]["id"] for r in found[:2]} == {p1, p2}
    similar = api.call("GET", f"/ai/posts/{p1}/similar", params={"store": True, "limit": 1})
    assert similar[0]["post"]["id"] == p2
    node = api.call("GET", f"/graph/nodes/Post/{p1}")
    assert any(r["type"] == "SIMILAR_TO" and r["to"] == p2 for r in node["outgoing"])


def test_contexto_para_llm(api):
    ana = api.user("ana", bio="Cientista de dados", interests=["IA"])
    api.post(ana, "Meu primeiro post")
    ctx = api.call("GET", f"/ai/users/{ana}/context", ana, expect=200)
    assert "@ana" in ctx["prompt"] and "Meu primeiro post" in ctx["prompt"]
    assert "email" not in str(ctx["context"])


def test_novos_tipos_sem_redesenho(api):
    ana = api.user("ana")
    item = api.call("POST", "/graph/nodes/VirtualItem", json={"properties": {"name": "Espada NFT", "rarity": "epic"}}, expect=201)
    assert item["labels"] == ["VirtualItem"] and item["node"]["id"]
    rel = api.call("POST", "/graph/relationships", expect=201, json={
        "from_label": "User", "from_id": ana, "type": "OWNS",
        "to_label": "VirtualItem", "to_id": item["node"]["id"], "properties": {"price": 10}})
    assert rel["type"] == "OWNS" and rel["properties"]["timestamp"]
    schema = api.call("GET", "/graph/schema")
    assert {"label": "VirtualItem", "nodes": 1} in schema["labels"]
    api.call("POST", "/graph/nodes/x;DROP", json={"properties": {}}, expect=422)
    api.call("POST", "/graph/nodes/Item", json={"properties": {"id": "fixo"}}, expect=422)
