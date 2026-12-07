def test_comunidade_publica_e_privada(api):
    ana, bia, caio = api.user("ana"), api.user("bia"), api.user("caio")
    pub = api.call("POST", "/communities", ana, json={"name": "Pythonistas", "topics": ["Python"]}, expect=201)
    assert pub["members"] == 1 and pub["owner"]["username"] == "ana"
    api.call("PUT", f"/communities/{pub['community']['id']}/membership", bia, expect=200)
    api.call("PUT", f"/communities/{pub['community']['id']}/membership", bia, expect=409)

    priv = api.call("POST", "/communities", ana, json={"name": "Secreta", "visibility": "private"}, expect=201)
    cid = priv["community"]["id"]
    api.call("PUT", f"/communities/{cid}/membership", caio, expect=403)
    api.call("POST", f"/communities/{cid}/members", bia, json={"user_id": caio}, expect=403)
    api.call("POST", f"/communities/{cid}/members", ana, json={"user_id": caio}, expect=200)

    pid = api.post(caio, "post interno", community_id=cid)
    api.call("GET", f"/posts/{pid}", bia, expect=404)  # não membro não vê
    assert api.call("GET", f"/posts/{pid}", ana)["community"]["name"] == "Secreta"
    api.call("GET", f"/communities/{cid}/posts", bia, expect=403)
    assert len(api.call("GET", f"/communities/{cid}/posts", caio)) == 1
    api.call("POST", "/posts", bia, json={"text": "x", "community_id": cid}, expect=403)
    api.call("DELETE", f"/communities/{cid}/membership", ana, expect=403)  # dono não sai


def test_eventos(api):
    ana, bia = api.user("ana"), api.user("bia")
    cid = api.call("POST", "/communities", ana, json={"name": "VR"})["community"]["id"]
    api.call("POST", "/events", bia, json={"title": "Meetup", "starts_at": "2099-01-01T20:00:00Z",
                                         "community_id": cid}, expect=403)
    event = api.call("POST", "/events", ana, expect=201, json={
        "title": "Show no metaverso", "mode": "virtual", "starts_at": "2099-01-01T20:00:00Z",
        "community_id": cid, "topics": ["Música"]})
    eid = event["event"]["id"]
    assert event["attendees"] == 1 and event["community"]["name"] == "VR"
    assert api.call("PUT", f"/events/{eid}/attendance", bia, json={"status": "interested"})["attendees"] == 2
    assert [e["event"]["id"] for e in api.call("GET", "/events")] == [eid]
