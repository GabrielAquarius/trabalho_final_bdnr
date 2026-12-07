"""Popula o banco X4Good com dados fictícios (determinísticos) para demonstração.

Uso:
    python -m scripts.seed --reset              # apaga o banco e recria tudo
    python -m scripts.seed --reset --users 200 --posts 800

O usuário `ana` é sempre criado, para servir de ponto de partida nas consultas de
exemplo (README e cypher/02_consultas.cypher).
"""

from __future__ import annotations

import argparse
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from faker import Faker  # noqa: E402

from x4good.db import Graph  # noqa: E402
from x4good.errors import X4GoodError  # noqa: E402
from x4good.repositories import (catalog, communities, content, recommendations,  # noqa: E402
                                 users)

LOCATIONS = [
    ("Fortaleza", "CE", -3.7319, -38.5267), ("Sobral", "CE", -3.6880, -40.3497),
    ("Recife", "PE", -8.0476, -34.8770), ("Natal", "RN", -5.7945, -35.2110),
    ("São Paulo", "SP", -23.5505, -46.6333), ("Rio de Janeiro", "RJ", -22.9068, -43.1729),
    ("Belo Horizonte", "MG", -19.9167, -43.9345), ("Porto Alegre", "RS", -30.0346, -51.2177),
]

# Tópico -> vocabulário usado para gerar textos coerentes (dá sentido à busca semântica).
TOPICS = {
    "tecnologia": ["python", "código", "deploy", "api", "open source", "linux", "cloud"],
    "bancos de dados": ["neo4j", "cypher", "grafo", "consultas", "índices", "nosql", "modelagem"],
    "inteligência artificial": ["llm", "modelos", "embeddings", "redes neurais", "dados", "agentes"],
    "música": ["show", "álbum", "playlist", "guitarra", "forró", "festival", "banda"],
    "esportes": ["futebol", "jogo", "treino", "corrida", "campeonato", "gol", "torcida"],
    "culinária": ["receita", "bolo", "tapioca", "baião de dois", "forno", "tempero", "jantar"],
    "viagens": ["praia", "trilha", "mochilão", "hotel", "passagem", "sertão", "jericoacoara"],
    "games": ["jogo", "console", "speedrun", "rpg", "multiplayer", "fase", "chefão"],
    "realidade virtual": ["metaverso", "óculos vr", "avatar", "mundo virtual", "imersão", "3d"],
    "sustentabilidade": ["reciclagem", "energia solar", "clima", "horta", "bicicleta", "água"],
    "cinema": ["filme", "série", "roteiro", "diretor", "estreia", "trilha sonora"],
    "educação": ["aula", "prova", "universidade", "estudo", "professor", "curso", "ufc"],
}

COMMUNITIES = [
    ("Grafos & Cypher", "bancos de dados", "public"), ("Pythonistas do Ceará", "tecnologia", "public"),
    ("IA para o Bem", "inteligência artificial", "public"), ("Forró e Afins", "música", "public"),
    ("Corredores de Fortaleza", "esportes", "public"), ("Cozinha Nordestina", "culinária", "public"),
    ("Mochileiros", "viagens", "public"), ("Gamers Retrô", "games", "public"),
    ("Metaverso BR", "realidade virtual", "public"), ("Verde Urbano", "sustentabilidade", "public"),
    ("Clube do Filme Secreto", "cinema", "private"), ("Monitores UFC", "educação", "private"),
]

REACTIONS = ["like"] * 6 + ["love"] * 2 + ["haha", "wow", "support"]
DEVICES = [("mobile", "Android", "Galaxy S24"), ("mobile", "iOS", "iPhone 15"),
           ("desktop", "Linux", "Notebook"), ("desktop", "Windows", "PC"),
           ("tablet", "iPadOS", "iPad"), ("vr_headset", "Horizon OS", "Quest 3")]


def make_text(fake: Faker, rng: random.Random, topic: str) -> str:
    words = rng.sample(TOPICS[topic], k=3)
    tags = " ".join(f"#{w.replace(' ', '')}" for w in rng.sample(words, k=rng.randint(0, 2)))
    templates = [
        "Hoje foi dia de {0}, {1} e {2}. {s}",
        "Alguém mais curte {0}? Estou pesquisando sobre {1} e {2}.",
        "Dica rápida sobre {0}: combine {1} com {2}. {s}",
        "{s} Pensando em {0} e {1} o dia inteiro.",
        "Primeira vez testando {0} com {1}. Resultado: {2} incrível!",
    ]
    text = rng.choice(templates).format(*words, s=fake.sentence(nb_words=8))
    return f"{text} {tags}".strip()


def seed(graph: Graph, n_users: int, n_posts: int, seed_value: int) -> dict:
    rng = random.Random(seed_value)
    fake = Faker("pt_BR")
    Faker.seed(seed_value)
    topics = list(TOPICS)

    locations = [catalog.create_location(graph, {"name": n, "city": n, "country": "BR",
                                                 "latitude": lat, "longitude": lon})["id"]
                 for n, _, lat, lon in LOCATIONS]

    # --- Usuários ---------------------------------------------------------
    user_ids: list[str] = []
    interests: dict[str, list[str]] = {}
    for i in range(n_users):
        if i == 0:
            username, name = "ana", "Ana Lima"
            chosen = ["bancos de dados", "inteligência artificial", "música"]
        else:
            name = fake.name()
            username = f"{fake.user_name()}{i}"[:30].replace("-", "_")
            chosen = rng.sample(topics, k=rng.randint(1, 4))
        data = {
            "username": username, "name": name, "email": f"{username}@example.com",
            "bio": fake.sentence(nb_words=10),
            "visibility": rng.choices(["public", "friends", "private"], [80, 15, 5])[0] if i else "public",
            "interests": chosen,
            "location_id": locations[0] if i == 0 else rng.choice(locations),
            "birth_date": fake.date_of_birth(minimum_age=16, maximum_age=70).isoformat(),
        }
        uid = users.create_user(graph, data)["id"]
        user_ids.append(uid)
        interests[uid] = chosen
        for _ in range(rng.randint(1, 2)):
            dtype, dos, dmodel = rng.choice(DEVICES)
            users.register_device(graph, uid, {"type": dtype, "os": dos, "model": dmodel})

    # --- Rede social: amizades e seguimentos com preferência por interesses em comum
    def affinity(a: str, b: str) -> int:
        return len(set(interests[a]) & set(interests[b]))

    for uid in user_ids:
        candidates = [u for u in user_ids if u != uid]
        weights = [1 + 3 * affinity(uid, u) for u in candidates]
        for target in set(rng.choices(candidates, weights, k=rng.randint(3, 12))):
            users.follow(graph, uid, target)
        for target in set(rng.choices(candidates, weights, k=rng.randint(1, 4))):
            users.request_friendship(graph, uid, target)
            if rng.random() < 0.8:  # 80% dos pedidos são aceitos
                users.request_friendship(graph, target, uid)

    for _ in range(max(1, n_users // 20)):
        a, b = rng.sample(user_ids, 2)
        users.block(graph, a, b, reason=rng.choice(["spam", "assédio", None]))
    for _ in range(max(1, n_users // 15)):
        a, b = rng.sample(user_ids, 2)
        users.mute(graph, a, b, days=rng.choice([None, 7, 30]))

    # --- Comunidades e eventos ------------------------------------------------
    community_ids: dict[str, str] = {}
    community_topic: dict[str, str] = {}
    for name, topic, visibility in COMMUNITIES:
        owner = rng.choice([u for u in user_ids if topic in interests[u]] or user_ids)
        cid = communities.create_community(graph, owner, {
            "name": name, "description": f"Comunidade sobre {topic}.", "visibility": visibility,
            "topics": [topic]})["community"]["id"]
        community_ids[cid] = owner
        community_topic[cid] = topic
        fans = [u for u in user_ids if topic in interests[u] and u != owner]
        for uid in rng.sample(fans, k=min(len(fans), rng.randint(3, 15))):
            if visibility == "public":
                communities.join(graph, uid, cid)
            else:
                communities.add_member(graph, owner, uid, cid)

    event_count = 0
    for cid, owner in community_ids.items():
        for _ in range(rng.randint(0, 2)):
            topic = community_topic[cid]
            days = rng.randint(1, 60)
            start = f"{time.strftime('%Y-%m-%d', time.gmtime(time.time() + days * 86400))}T{rng.randint(10, 21)}:00:00Z"
            event = communities.create_event(graph, owner, {
                "title": f"Encontro {rng.choice(['online', 'virtual', 'ao vivo'])}: {rng.choice(TOPICS[topic])}",
                "mode": rng.choice(["online", "virtual"]), "url": "https://meet.example.com/x4good",
                "starts_at": start, "community_id": cid, "topics": [topic]})
            event_count += 1
            members = [r["user"]["id"] for r in communities.members(graph, cid, owner, limit=200)]
            for uid in rng.sample(members, k=min(len(members), rng.randint(1, 6))):
                try:
                    communities.attend(graph, uid, event["event"]["id"], rng.choice(["going", "interested"]))
                except X4GoodError:
                    pass

    # --- Posts ------------------------------------------------------------
    member_of: dict[str, list[str]] = {}
    for cid in community_ids:
        for r in communities.members(graph, cid, community_ids[cid], limit=500):
            member_of.setdefault(r["user"]["id"], []).append(cid)

    post_ids: list[str] = []
    post_topic: dict[str, str] = {}
    for _ in range(n_posts):
        author = rng.choice(user_ids)
        topic = rng.choice(interests[author])
        community = None
        own_communities = [c for c in member_of.get(author, []) if community_topic[c] == topic]
        if own_communities and rng.random() < 0.3:
            community = rng.choice(own_communities)
        tagged = rng.sample(user_ids, k=rng.choice([0, 0, 0, 1, 2]))
        media = [{"type": rng.choice(["image", "video", "3d"]),
                  "url": f"https://cdn.example.com/{fake.uuid4()}.bin", "alt_text": fake.sentence(nb_words=4)}
                 ] if rng.random() < 0.3 else []
        post = content.create_post(graph, author, {
            "text": make_text(fake, rng, topic),
            "visibility": rng.choices(["public", "followers", "friends", "private"], [70, 12, 13, 5])[0],
            "topics": [topic], "community_id": community, "media": media,
            "tagged_user_ids": [t for t in tagged if t != author],
            "location_id": rng.choice(locations) if rng.random() < 0.2 else None,
        })
        post_ids.append(post["post"]["id"])
        post_topic[post["post"]["id"]] = topic

    # --- Interações (só acontecem se o post for visível para quem interage) --------
    stats = {"likes": 0, "comments": 0, "shares": 0, "views": 0}
    for uid in user_ids:
        liked_topics = set(interests[uid])
        pool = [p for p in post_ids if post_topic[p] in liked_topics] or post_ids
        for pid in rng.sample(pool, k=min(len(pool), rng.randint(5, 25))):
            try:
                content.view(graph, uid, pid, duration_seconds=round(rng.uniform(1, 90), 1),
                             source=rng.choice(["feed", "profile", "search", "recommendation"]))
                stats["views"] += 1
                if rng.random() < 0.55:
                    content.like(graph, uid, pid, rng.choice(REACTIONS))
                    stats["likes"] += 1
                if rng.random() < 0.15:
                    content.comment(graph, uid, pid, fake.sentence(nb_words=rng.randint(4, 14)))
                    stats["comments"] += 1
                if rng.random() < 0.05:
                    content.share(graph, uid, pid, rng.choice([None, "Vale a leitura!", "Olha isso"]))
                    stats["shares"] += 1
            except X4GoodError:
                pass  # post invisível para o usuário (privacidade) ou do próprio autor

    # --- Anúncios ----------------------------------------------------------------
    for advertiser, title, topic in [
        ("TechStore", "Notebooks para devs", "tecnologia"), ("SomMax", "Fones sem fio", "música"),
        ("CorraBem", "Tênis de corrida", "esportes"), ("SaborCE", "Curso de culinária", "culinária"),
        ("ViajaJá", "Pacotes para Jeri", "viagens"), ("VRZone", "Óculos VR", "realidade virtual"),
    ]:
        ad = catalog.create_ad(graph, {"advertiser": advertiser, "title": title, "text": f"Oferta: {title}",
                                       "budget": rng.choice([500.0, 1000.0, 5000.0]), "topics": [topic],
                                       "location_ids": rng.sample(locations, k=2)})
        for uid in rng.sample(user_ids, k=min(len(user_ids), 10)):
            catalog.record_ad_view(graph, uid, ad["id"], clicked=rng.random() < 0.2)

    # --- Espalha datas: posts nos últimos 30 dias e interações depois da publicação ----
    graph.write(
        """
        MATCH (p:Post)
        SET p.created_at = datetime() - duration({minutes: toInteger(rand() * 43200)}),
            p.updated_at = p.created_at
        WITH p
        MATCH (p)<-[r:LIKES|SHARES|COMMENTS_ON|VIEWED|TAGGED_IN]-()
        WITH p, r, duration.inSeconds(p.created_at, datetime()).seconds AS age
        SET r.timestamp = p.created_at + duration({seconds: toInteger(rand() * age)})
        """
    )
    graph.write(
        """
        MATCH (c:Comment)-[:REPLY_TO]->(p:Post)
        MATCH (u:User)-[r:COMMENTS_ON {comment_id: c.id}]->(p)
        SET c.created_at = r.timestamp
        """
    )

    # --- Jobs de recomendação: similaridade e recomendações materializadas -------
    similar = recommendations.compute_user_similarity(graph, None, top_k=10, threshold=0.05)
    for uid in user_ids[:10]:
        recommendations.materialize(graph, uid, limit=10)

    return {"users": len(user_ids), "posts": len(post_ids), "communities": len(community_ids),
            "events": event_count, "similar_to": similar, **stats}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="apaga TODOS os dados do banco antes do seed")
    parser.add_argument("--users", type=int, default=80)
    parser.add_argument("--posts", type=int, default=300)
    parser.add_argument("--seed", type=int, default=42, help="semente do gerador aleatório")
    args = parser.parse_args()

    graph = Graph.from_settings()
    try:
        existing = graph.read_one("MATCH (n) RETURN count(n) AS n")["n"]
        if existing and not args.reset:
            sys.exit(f"O banco já tem {existing} nós. Use --reset para apagá-los e popular de novo.")
        if args.reset:
            graph.clear()
        graph.apply_schema()
        started = time.perf_counter()
        summary = seed(graph, args.users, args.posts, args.seed)
        print(f"Seed concluído em {time.perf_counter() - started:.1f}s:")
        for key, value in summary.items():
            print(f"  {key:12} {value}")
        ana = graph.read_one("MATCH (u:User {username: 'ana'}) RETURN u.id AS id")
        print(f"\nUsuária de demonstração: ana (id {ana['id']})")
    finally:
        graph.close()


if __name__ == "__main__":
    main()
