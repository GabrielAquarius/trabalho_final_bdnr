"""RF 3.2 - criação, compartilhamento e marcação de conteúdo; curtidas, comentários,
compartilhamentos, seguimentos e visualizações; privacidade."""


def test_criar_post_com_marcacoes(api):
    ana, bia = api.user("ana"), api.user("bia")
    pid = api.call("POST", "/posts", ana, expect=201, json={
        "text": "Estudando #Neo4j e #grafos hoje",
        "topics": ["Banco de Dados"],
        "hashtags": ["nosql"],
        "media": [{"type": "image", "url": "https://img.test/1.png", "alt_text": "diagrama"}],
        "tagged_user_ids": [bia],
    })["post"]["id"]
    post = api.call("GET", f"/posts/{pid}", expect=200)
    assert sorted(post["hashtags"]) == ["grafos", "neo4j", "nosql"]
    assert post["topics"] == ["banco de dados"]
    assert post["media"][0]["alt_text"] == "diagrama"
    assert [u["username"] for u in post["tagged_users"]] == ["bia"]
    assert [p["post"]["id"] for p in api.call("GET", "/hashtags/neo4j/posts")] == [pid]
    assert [p["post"]["id"] for p in api.call("GET", "/topics/banco de dados/posts")] == [pid]


def test_marcacao_posterior_somente_autor(api):
    ana, bia = api.user("ana"), api.user("bia")
    pid = api.post(ana, "post")
    api.call("POST", f"/posts/{pid}/tags", bia, json={"hashtags": ["x"]}, expect=403)
    post = api.call("POST", f"/posts/{pid}/tags", ana, json={"hashtags": ["#Tag"], "tagged_user_ids": [bia]}, expect=200)
    assert post["hashtags"] == ["tag"]
    api.call("DELETE", f"/posts/{pid}/tags/me", bia, expect=204)
    assert api.call("GET", f"/posts/{pid}")["tagged_users"] == []


def test_curtidas_com_reacao(api):
    ana, bia, caio = api.user("ana"), api.user("bia"), api.user("caio")
    pid = api.post(ana, "olá")
    api.like(bia, pid, "love")
    assert api.like(caio, pid)["likes"] == 2
    assert api.like(caio, pid, "wow")["likes"] == 2  # MERGE: troca a reação, não duplica
    post = api.call("GET", f"/posts/{pid}", bia)
    assert post["reactions"] == {"love": 1, "wow": 1} and post["viewer_liked"] is True
    api.call("DELETE", f"/posts/{pid}/like", bia, expect=204)
    assert api.call("GET", f"/posts/{pid}")["likes"] == 1


def test_comentarios_e_respostas(api):
    ana, bia = api.user("ana"), api.user("bia")
    pid = api.post(ana, "pergunta?")
    c1 = api.call("POST", f"/posts/{pid}/comments", bia, json={"text": "resposta"}, expect=201)
    c2 = api.call("POST", f"/posts/{pid}/comments", ana, json={"text": "obrigada", "parent_id": c1["comment"]["id"]}, expect=201)
    assert c2["reply_to"] == c1["comment"]["id"]
    comments = api.call("GET", f"/posts/{pid}/comments")
    assert [c["comment"]["text"] for c in comments] == ["resposta", "obrigada"]
    assert api.call("GET", f"/posts/{pid}")["comments"] == 2
    # apagar o comentário pai apaga a resposta
    api.call("DELETE", f"/comments/{c1['comment']['id']}", bia, expect=204)
    assert api.call("GET", f"/posts/{pid}/comments") == []


def test_compartilhamento(api):
    ana, bia, caio = api.user("ana"), api.user("bia"), api.user("caio")
    public = api.post(ana, "público")
    private = api.post(ana, "só amigos", visibility="friends")
    api.befriend(ana, bia)
    assert api.call("POST", f"/posts/{public}/shares", bia, json={"comment": "vejam"}, expect=201)["shares"] == 1
    api.call("POST", f"/posts/{private}/shares", bia, expect=403)  # não vaza conteúdo restrito
    api.call("POST", f"/posts/{public}/shares", ana, expect=403)   # o autor não compartilha o próprio
    # o compartilhamento aparece no feed de quem segue quem compartilhou
    api.follow(caio, bia)
    feed = api.call("GET", f"/users/{caio}/feed", caio)
    assert feed[0]["post"]["id"] == public and feed[0]["shared_by"] == ["bia"]


def test_visualizacoes_agregadas(api):
    ana, bia = api.user("ana"), api.user("bia")
    pid = api.post(ana, "vídeo")
    api.call("POST", f"/posts/{pid}/views", bia, json={"duration_seconds": 10})
    view = api.call("POST", f"/posts/{pid}/views", bia, json={"duration_seconds": 5.5}, expect=200)
    assert view == {"count": 2, "total_seconds": 15.5}
    assert api.call("GET", f"/posts/{pid}")["viewers"] == 1


def test_visibilidade_dos_posts(api):
    ana, amiga, seguidor, estranho = (api.user(n) for n in ("ana", "amiga", "seguidor", "estranho"))
    api.befriend(ana, amiga)
    api.follow(seguidor, ana)
    posts = {vis: api.post(ana, vis, visibility=vis) for vis in ("public", "followers", "friends", "private")}

    def visible(viewer):
        return {p["post"]["text"] for p in api.call("GET", f"/users/{ana}/posts", viewer)}

    assert visible(ana) == {"public", "followers", "friends", "private"}
    assert visible(amiga) == {"public", "friends"}
    assert visible(seguidor) == {"public", "followers"}
    assert visible(estranho) == {"public"}
    assert visible(None) == {"public"}
    api.call("GET", f"/posts/{posts['private']}", estranho, expect=404)
    api.call("PUT", f"/posts/{posts['friends']}/like", estranho, expect=404)


def test_bloqueio_esconde_conteudo(api):
    ana, bia = api.user("ana"), api.user("bia")
    pid = api.post(ana, "público")
    api.call("PUT", f"/users/{bia}/block", ana)
    api.call("GET", f"/posts/{pid}", bia, expect=404)
    api.call("PUT", f"/posts/{pid}/like", bia, expect=404)


def test_feed_respeita_silencio_e_ordem(api):
    ana, bia, caio = api.user("ana"), api.user("bia"), api.user("caio")
    api.follow(ana, bia)
    api.befriend(ana, caio)
    p1 = api.post(bia, "primeiro")
    p2 = api.post(caio, "segundo")
    p3 = api.post(ana, "meu")
    feed = api.call("GET", f"/users/{ana}/feed", ana, expect=200)
    assert [f["post"]["id"] for f in feed] == [p3, p2, p1]
    assert feed[1]["reasons"] == ["friend"]
    api.call("PUT", f"/users/{bia}/mute", ana)
    assert [f["post"]["id"] for f in api.call("GET", f"/users/{ana}/feed", ana)] == [p3, p2]
    api.call("GET", f"/users/{ana}/feed", bia, expect=403)


def test_editar_e_excluir_post(api):
    ana, bia = api.user("ana"), api.user("bia")
    pid = api.post(ana, "texto #velho")
    api.call("PATCH", f"/posts/{pid}", bia, json={"text": "x"}, expect=403)
    post = api.call("PATCH", f"/posts/{pid}", ana, json={"text": "texto #novo"}, expect=200)
    assert post["hashtags"] == ["novo"]
    api.call("POST", f"/posts/{pid}/comments", bia, json={"text": "c"})
    api.call("DELETE", f"/posts/{pid}", ana, expect=204)
    api.call("GET", f"/posts/{pid}", expect=404)


def test_busca_textual(api):
    ana = api.user("ana")
    pid = api.post(ana, "Aprendendo Cypher com Neo4j")
    api.post(ana, "Receita de bolo")
    assert [r["post"]["id"] for r in api.call("GET", "/posts/search", params={"q": "cypher"})] == [pid]


def test_sem_cabecalho_de_usuario(api):
    api.call("POST", "/posts", json={"text": "x"}, expect=401)
