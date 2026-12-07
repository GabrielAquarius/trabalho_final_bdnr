"""RF 3.3 - recomendações de amigos, comunidades e conteúdo."""


def _rede(api):
    """ana - bia - caio formam uma cadeia de amizades; dani segue bia."""
    ids = {n: api.user(n, interests=interests) for n, interests in [
        ("ana", ["python", "grafos"]), ("bia", ["python"]), ("caio", ["grafos"]),
        ("dani", ["culinária"]), ("eva", ["python", "grafos"]),
    ]}
    api.befriend(ids["ana"], ids["bia"])
    api.befriend(ids["bia"], ids["caio"])
    return ids


def test_recomendacao_de_amigos(api):
    u = _rede(api)
    recs = api.call("GET", f"/users/{u['ana']}/recommendations/friends", u["ana"], expect=200)
    names = [r["user"]["username"] for r in recs]
    assert names[0] == "caio"  # amigo de amigo + interesse em comum
    assert recs[0]["because"]["mutual_friends"] == 1
    assert "eva" in names       # mesmos interesses
    assert "bia" not in names and "ana" not in names
    api.call("PUT", f"/users/{u['caio']}/block", u["ana"])
    names = [r["user"]["username"] for r in api.call("GET", f"/users/{u['ana']}/recommendations/friends", u["ana"])]
    assert "caio" not in names
    api.call("GET", f"/users/{u['ana']}/recommendations/friends", u["bia"], expect=403)


def test_recomendacao_de_comunidades(api):
    u = _rede(api)
    c1 = api.call("POST", "/communities", u["bia"], json={"name": "Amigos do Python"})["community"]["id"]
    api.call("POST", "/communities", u["dani"], json={"name": "Grafos BR", "topics": ["grafos"]})
    api.call("POST", "/communities", u["dani"], json={"name": "Secreta", "visibility": "private", "topics": ["python"]})
    recs = api.call("GET", f"/users/{u['ana']}/recommendations/communities", u["ana"])
    assert [r["community"]["name"] for r in recs] == ["Amigos do Python", "Grafos BR"]
    api.call("PUT", f"/communities/{c1}/membership", u["ana"])
    recs = api.call("GET", f"/users/{u['ana']}/recommendations/communities", u["ana"])
    assert [r["community"]["name"] for r in recs] == ["Grafos BR"]


def test_exemplo_do_enunciado(api):
    """MATCH (u:User)-[:FOLLOWS]->(:User)-[:LIKES]->(p:Post) WHERE NOT (u)-[:LIKES]->(p) RETURN p"""
    ana, bia, caio = api.user("ana"), api.user("bia"), api.user("caio")
    api.follow(ana, bia)
    p1, p2 = api.post(caio, "post 1"), api.post(caio, "post 2")
    api.like(bia, p1)
    api.like(bia, p2)
    api.like(ana, p2)
    recs = api.call("GET", f"/users/{ana}/recommendations/content/spec-example", ana)
    assert [r["post"]["id"] for r in recs] == [p1]


def test_recomendacao_de_conteudo(api):
    ana, bia, caio, dani = (api.user(n, interests=["grafos"] if n == "ana" else []) for n in ("ana", "bia", "caio", "dani"))
    api.follow(ana, bia)
    curtido_por_seguido = api.post(caio, "post curtido")
    do_topico = api.post(dani, "post sobre o tópico", topics=["grafos"])
    ja_curtido = api.post(caio, "já curti")
    privado = api.post(caio, "privado", visibility="private")
    proprio = api.post(ana, "meu", topics=["grafos"])
    api.like(bia, curtido_por_seguido)
    api.like(bia, ja_curtido)
    api.like(ana, ja_curtido)

    recs = api.call("GET", f"/users/{ana}/recommendations/content", ana)
    ids = [r["post"]["id"] for r in recs]
    assert set(ids) == {curtido_por_seguido, do_topico}
    assert proprio not in ids and ja_curtido not in ids and privado not in ids
    by_id = {r["post"]["id"]: r["because"] for r in recs}
    assert by_id[curtido_por_seguido]["liked_by_followed"] == 1
    assert by_id[do_topico]["matching_topics"] == 1

    # silenciar o autor remove o post das recomendações
    api.call("PUT", f"/users/{dani}/mute", ana)
    ids = [r["post"]["id"] for r in api.call("GET", f"/users/{ana}/recommendations/content", ana)]
    assert ids == [curtido_por_seguido]


def test_similaridade_e_materializacao(api):
    ana, bia, caio = api.user("ana"), api.user("bia"), api.user("caio")
    autor = api.user("autor")
    posts = [api.post(autor, f"p{i}") for i in range(4)]
    for p in posts[:3]:
        api.like(ana, p)
        api.like(bia, p)
    api.like(bia, posts[3])
    api.like(caio, posts[0])
    api.follow(autor, ana)  # gera um candidato a amigo ("follows_you")
    assert api.call("POST", f"/users/{ana}/recommendations/similarity", ana)["relationships"] == 2
    similar = api.call("GET", f"/users/{ana}/recommendations/similar-users", ana)
    assert [s["user"]["username"] for s in similar] == ["bia", "caio"]
    assert similar[0]["score"] == 0.75  # |{p0,p1,p2}| / |{p0,p1,p2,p3}|

    # o sinal de usuários semelhantes leva p3 (curtido por bia) às recomendações de ana
    recs = api.call("GET", f"/users/{ana}/recommendations/content", ana)
    assert recs[0]["post"]["id"] == posts[3] and recs[0]["because"]["similar_users_signal"] == 0.75

    counts = api.call("POST", f"/users/{ana}/recommendations/materialize", ana, expect=200)
    assert counts["posts"] == 1
    stored = api.call("GET", f"/users/{ana}/recommendations/stored", ana)
    assert {s["type"] for s in stored} >= {"Post", "User"}
    assert all(s["algorithm"] and s["generated_at"] for s in stored)


def test_eventos_e_anuncios(api):
    ana, bia = api.user("ana", interests=["música"]), api.user("bia")
    api.befriend(ana, bia)
    event = api.call("POST", "/events", bia, json={"title": "Live", "starts_at": "2099-05-01T18:00:00Z"})
    recs = api.call("GET", f"/users/{ana}/recommendations/events", ana)
    assert recs[0]["event"]["id"] == event["event"]["id"] and recs[0]["because"]["friends_going"] == 1

    ad = api.call("POST", "/ads", json={"advertiser": "Loja", "title": "Fones", "text": "Promo",
                                        "topics": ["música"]}, expect=201)
    api.call("POST", "/ads", json={"advertiser": "Outra", "title": "Panelas", "text": "x", "topics": ["culinária"]})
    recs = api.call("GET", f"/users/{ana}/recommendations/ads", ana)
    assert [r["ad"]["id"] for r in recs] == [ad["id"]]
    api.call("POST", f"/ads/{ad['id']}/views", ana, json={"clicked": True}, expect=200)
    stats = {a["ad"]["title"]: a for a in api.call("GET", "/ads")}
    assert stats["Fones"]["impressions"] == 1 and stats["Fones"]["clicks"] == 1
