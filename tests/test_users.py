"""RF 3.1 - cadastro, perfis e relacionamentos entre usuários."""


def test_cadastro_e_perfil(api):
    uid = api.user("ana", bio="Dev", interests=["Python", "Grafos"])
    me = api.call("GET", f"/users/{uid}", uid, expect=200)
    assert me["username"] == "ana"
    assert me["email"] == "ana@example.com"  # o próprio usuário vê o e-mail
    assert sorted(me["interests"]) == ["grafos", "python"]

    other = api.user("bia")
    seen = api.call("GET", f"/users/{uid}", other, expect=200)
    assert "email" not in seen  # terceiros não veem dados privados


def test_username_e_email_unicos(api):
    api.user("ana")
    api.call("POST", "/users", json={"username": "ana", "name": "X", "email": "outro@example.com"}, expect=409)
    api.call("POST", "/users", json={"username": "outra", "name": "X", "email": "ana@example.com"}, expect=409)


def test_atualizar_e_excluir_perfil(api):
    uid = api.user("ana")
    other = api.user("bia")
    api.call("PATCH", f"/users/{uid}", other, json={"bio": "hack"}, expect=403)
    updated = api.call("PATCH", f"/users/{uid}", uid, json={"bio": "Nova bio", "visibility": "friends"}, expect=200)
    assert updated["bio"] == "Nova bio" and updated["visibility"] == "friends"

    api.post(uid, "um post")
    api.call("DELETE", f"/users/{uid}", uid, expect=204)
    api.call("GET", f"/users/{uid}", expect=404)


def test_perfil_privado(api):
    ana = api.user("ana", visibility="friends", bio="segredo")
    bia, caio = api.user("bia"), api.user("caio")
    api.befriend(ana, bia)
    assert api.call("GET", f"/users/{ana}", bia)["restricted"] is False
    restricted = api.call("GET", f"/users/{ana}", caio)
    assert restricted["restricted"] is True and "bio" not in restricted


def test_seguir_e_listas(api):
    ana, bia = api.user("ana"), api.user("bia")
    api.follow(ana, bia)
    followers = api.call("GET", f"/users/{bia}/connections/followers", expect=200)
    assert [f["user"]["username"] for f in followers] == ["ana"]
    assert followers[0]["since"]  # propriedade temporal
    api.call("PUT", f"/users/{ana}/follow", ana, expect=422)  # seguir a si mesmo
    api.call("DELETE", f"/users/{bia}/follow", ana, expect=204)
    assert api.call("GET", f"/users/{bia}/connections/followers") == []


def test_amizade_mutua(api):
    ana, bia = api.user("ana"), api.user("bia")
    assert api.call("PUT", f"/users/{bia}/friendship", ana)["status"] == "pending"
    assert api.call("GET", f"/users/{ana}/connections/friends") == []
    requests = api.call("GET", f"/users/{bia}/connections/friend_requests", bia)
    assert [r["user"]["username"] for r in requests] == ["ana"]
    assert api.call("PUT", f"/users/{ana}/friendship", bia)["status"] == "friends"
    assert [f["user"]["username"] for f in api.call("GET", f"/users/{ana}/connections/friends")] == ["bia"]
    assert [f["user"]["username"] for f in api.call("GET", f"/users/{bia}/connections/friends")] == ["ana"]


def test_bloqueio_desfaz_relacoes_e_esconde_perfil(api):
    ana, bia = api.user("ana"), api.user("bia")
    api.befriend(ana, bia)
    api.follow(bia, ana)
    api.call("PUT", f"/users/{bia}/block", ana, json={"reason": "spam"}, expect=200)
    assert api.call("GET", f"/users/{ana}/connections/friends") == []
    assert api.call("GET", f"/users/{ana}/connections/followers") == []
    api.call("GET", f"/users/{ana}", bia, expect=404)
    api.call("PUT", f"/users/{ana}/follow", bia, expect=403)
    api.call("DELETE", f"/users/{bia}/block", ana, expect=204)
    api.follow(bia, ana)


def test_silenciar_com_expiracao(api):
    ana, bia = api.user("ana"), api.user("bia")
    muted = api.call("PUT", f"/users/{bia}/mute", ana, json={"days": 7}, expect=200)
    assert muted["until"] > muted["since"]
    assert [m["user"]["username"] for m in api.call("GET", f"/users/{ana}/connections/muted", ana)] == ["bia"]
    api.call("GET", f"/users/{ana}/connections/muted", bia, expect=403)


def test_interesses_dispositivo_localizacao(api):
    ana = api.user("ana")
    assert api.call("PUT", f"/users/{ana}/interests", ana, json={"add": ["IA", "Música"]})["interests"] == ["ia", "música"]
    assert api.call("PUT", f"/users/{ana}/interests", ana, json={"remove": ["ia"]})["interests"] == ["música"]
    device = api.call("POST", f"/users/{ana}/devices", ana, json={"type": "vr_headset", "model": "Quest 3"}, expect=201)
    assert api.call("GET", f"/users/{ana}/devices", ana)[0]["device"]["id"] == device["id"]
    loc = api.call("POST", "/locations", json={"name": "Fortaleza", "country": "BR",
                                                "latitude": -3.73, "longitude": -38.52}, expect=201)
    api.call("PUT", f"/users/{ana}/location", ana, json={"location_id": loc["id"]}, expect=200)
    assert api.call("GET", f"/users/{ana}", ana)["location"]["name"] == "Fortaleza"


def test_busca_de_usuarios(api):
    api.user("ana_silva", bio="amo grafos")
    api.user("bruno")
    found = api.call("GET", "/users", params={"q": "ana"}, expect=200)
    assert [f["user"]["username"] for f in found] == ["ana_silva"]
