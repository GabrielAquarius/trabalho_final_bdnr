"""RF 3.1 - Gerenciamento de usuários: cadastro, perfis e relacionamentos entre usuários."""

from __future__ import annotations

import re
from typing import Any

from ..db import Graph
from ..errors import Forbidden, InvalidInput, NotFound
from ._cypher import USER_CARD

PROFILE_FIELDS = {"name", "bio", "avatar_url", "visibility", "birth_date", "language"}

# ---------------------------------------------------------------------------
# Cadastro e perfil
# ---------------------------------------------------------------------------

CREATE_USER = """
CREATE (u:User {
  id: randomUUID(),
  username: $username,
  name: $name,
  email: $email,
  bio: $bio,
  avatar_url: $avatar_url,
  birth_date: CASE WHEN $birth_date IS NULL THEN null ELSE date($birth_date) END,
  language: $language,
  visibility: $visibility,
  created_at: datetime(),
  updated_at: datetime()
})
WITH u
CALL (u) {
  UNWIND $interests AS topic_name
  MERGE (t:Topic {name: toLower(trim(topic_name))})
    ON CREATE SET t.id = randomUUID(), t.created_at = datetime()
  MERGE (u)-[:INTERESTED_IN {since: datetime()}]->(t)
}
CALL (u) {
  OPTIONAL MATCH (l:Location {id: $location_id})
  WITH l WHERE l IS NOT NULL
  CREATE (u)-[:LOCATED_IN {since: datetime()}]->(l)
}
RETURN u.id AS id
"""


def create_user(graph: Graph, data: dict[str, Any]) -> dict:
    params = {
        "bio": None, "avatar_url": None, "birth_date": None, "language": "pt-BR",
        "visibility": "public", "interests": [], "location_id": None, **data,
    }
    params["username"] = params["username"].lower()
    params["email"] = params["email"].lower()
    row = graph.write_one(CREATE_USER, **params)
    return get_user(graph, row["id"], viewer_id=row["id"])


GET_USER = f"""
MATCH (u:User {{id: $user_id}})
OPTIONAL MATCH (v:User {{id: $viewer_id}})
WITH u, v,
     v IS NOT NULL AND EXISTS {{ (u)-[:BLOCKED]-(v) }} AS blocked,
     v IS NOT NULL AND u = v AS is_self,
     v IS NOT NULL AND EXISTS {{ (u)-[:FRIEND_OF]-(v) }} AS is_friend,
     v IS NOT NULL AND EXISTS {{ (v)-[:FOLLOWS]->(u) }} AS viewer_follows
RETURN u {{.*}} AS user, blocked, is_self, is_friend, viewer_follows,
       {USER_CARD} AS card,
       COUNT {{ (u)<-[:FOLLOWS]-() }} AS followers,
       COUNT {{ (u)-[:FOLLOWS]->() }} AS following,
       COUNT {{ (u)-[:FRIEND_OF]-() }} AS friends,
       COUNT {{ (u)-[:POSTED]->(:Post) }} AS posts,
       [(u)-[:INTERESTED_IN]->(t:Topic) | t.name] AS interests,
       [(u)-[:LOCATED_IN]->(l:Location) | l {{.id, .name, .city, .country}}][0] AS location
"""


def get_user(graph: Graph, user_id: str, viewer_id: str | None = None) -> dict:
    """Perfil respeitando privacidade: bloqueio esconde o perfil; perfis `friends`/`private`
    mostram só o cartão público para quem não tem acesso."""
    row = graph.read_one(GET_USER, user_id=user_id, viewer_id=viewer_id)
    if row is None or row["blocked"]:
        raise NotFound("usuário não encontrado")
    user = row["user"]
    visibility = user.get("visibility", "public")
    full_access = (
        row["is_self"]
        or visibility == "public"
        or (visibility == "friends" and row["is_friend"])
    )
    stats = {k: row[k] for k in ("followers", "following", "friends", "posts")}
    relation = {
        "is_self": row["is_self"], "is_friend": row["is_friend"],
        "viewer_follows": row["viewer_follows"],
    }
    if not full_access:
        return {**row["card"], "visibility": visibility, "restricted": True,
                "stats": stats, "relation": relation}
    if not row["is_self"]:
        user.pop("email", None)
        user.pop("birth_date", None)
    return {**user, "restricted": False, "interests": row["interests"],
            "location": row["location"], "stats": stats, "relation": relation}


def get_user_by_username(graph: Graph, username: str, viewer_id: str | None = None) -> dict:
    row = graph.read_one("MATCH (u:User {username: $username}) RETURN u.id AS id",
                         username=username.lower())
    if row is None:
        raise NotFound("usuário não encontrado")
    return get_user(graph, row["id"], viewer_id)


def update_profile(graph: Graph, user_id: str, changes: dict[str, Any]) -> dict:
    changes = {k: v for k, v in changes.items() if k in PROFILE_FIELDS and v is not None}
    if not changes:
        raise InvalidInput("nenhum campo de perfil para atualizar")
    birth_date = changes.pop("birth_date", None)
    row = graph.write_one(
        """
        MATCH (u:User {id: $user_id})
        SET u += $changes, u.updated_at = datetime()
        SET u.birth_date = CASE WHEN $birth_date IS NULL THEN u.birth_date
                                ELSE date($birth_date) END
        RETURN u.id AS id
        """,
        user_id=user_id, changes=changes, birth_date=birth_date,
    )
    if row is None:
        raise NotFound("usuário não encontrado")
    return get_user(graph, user_id, viewer_id=user_id)


def delete_user(graph: Graph, user_id: str) -> None:
    """Remove o usuário, o conteúdo que ele publicou e seus dispositivos."""
    row = graph.write_one(
        """
        MATCH (u:User {id: $user_id})
        OPTIONAL MATCH (u)-[:POSTED]->(content)
        OPTIONAL MATCH (content)-[:HAS_MEDIA]->(m:Media)
        OPTIONAL MATCH (content)<-[:REPLY_TO*1..]-(reply:Comment)
        OPTIONAL MATCH (u)-[:USES_DEVICE]->(d:Device)
        WITH u, collect(DISTINCT content) + collect(DISTINCT m) + collect(DISTINCT reply)
                + collect(DISTINCT d) AS owned
        FOREACH (n IN owned | DETACH DELETE n)
        DETACH DELETE u
        RETURN true AS deleted
        """,
        user_id=user_id,
    )
    if row is None:
        raise NotFound("usuário não encontrado")


_LUCENE_SPECIAL = re.compile(r'([+\-&|!(){}\[\]^"~*?:\\/])')


def search_users(graph: Graph, query: str, viewer_id: str | None = None, limit: int = 20) -> list[dict]:
    terms = [_LUCENE_SPECIAL.sub(r"\\\1", t) for t in query.split() if t]
    if not terms:
        return []
    lucene = " AND ".join(f"{t}*" for t in terms)
    return graph.read(
        f"""
        CALL db.index.fulltext.queryNodes('user_search', $lucene) YIELD node AS u, score
        OPTIONAL MATCH (v:User {{id: $viewer_id}})
        WITH u, v, score WHERE v IS NULL OR NOT EXISTS {{ (u)-[:BLOCKED]-(v) }}
        RETURN {USER_CARD} AS user, score
        ORDER BY score DESC LIMIT $limit
        """,
        lucene=lucene, viewer_id=viewer_id, limit=limit,
    )


def list_users(graph: Graph, skip: int = 0, limit: int = 50) -> list[dict]:
    return graph.read(
        f"MATCH (u:User) RETURN {USER_CARD} AS user ORDER BY u.username SKIP $skip LIMIT $limit",
        skip=skip, limit=limit,
    )


def require_users(graph: Graph, *user_ids: str) -> None:
    found = graph.read_one(
        "MATCH (u:User) WHERE u.id IN $ids RETURN count(u) AS n", ids=list(set(user_ids))
    )
    if found["n"] != len(set(user_ids)):
        raise NotFound("usuário não encontrado")


# ---------------------------------------------------------------------------
# Relacionamentos entre usuários
# ---------------------------------------------------------------------------

def _pair_op(graph: Graph, query: str, actor_id: str, target_id: str, error: str, **params) -> dict:
    if actor_id == target_id:
        raise InvalidInput("a operação exige dois usuários diferentes")
    require_users(graph, actor_id, target_id)
    row = graph.write_one(query, actor_id=actor_id, target_id=target_id, **params)
    if row is None:
        raise Forbidden(error)
    return row


def follow(graph: Graph, actor_id: str, target_id: str, notifications: bool = True) -> dict:
    return _pair_op(
        graph,
        """
        MATCH (a:User {id: $actor_id}), (b:User {id: $target_id})
        WHERE NOT EXISTS { (a)-[:BLOCKED]-(b) }
        MERGE (a)-[r:FOLLOWS]->(b)
          ON CREATE SET r.since = datetime()
        SET r.notifications = $notifications
        RETURN r.since AS since, r.notifications AS notifications
        """,
        actor_id, target_id, "não é possível seguir: existe um bloqueio entre os usuários",
        notifications=notifications,
    )


def unfollow(graph: Graph, actor_id: str, target_id: str) -> None:
    graph.write(
        "MATCH (:User {id: $actor_id})-[r:FOLLOWS]->(:User {id: $target_id}) DELETE r",
        actor_id=actor_id, target_id=target_id,
    )


def request_friendship(graph: Graph, actor_id: str, target_id: str) -> dict:
    """FRIEND_OF é mútua: a amizade só existe quando os dois lados pedem/aceitam.
    Se `target` já pediu amizade a `actor`, este pedido funciona como aceite."""
    return _pair_op(
        graph,
        """
        MATCH (a:User {id: $actor_id}), (b:User {id: $target_id})
        WHERE NOT EXISTS { (a)-[:BLOCKED]-(b) }
        OPTIONAL MATCH (b)-[pending:FRIEND_REQUEST]->(a)
        WITH a, b, pending, EXISTS { (a)-[:FRIEND_OF]-(b) } AS already
        FOREACH (_ IN CASE WHEN NOT already AND pending IS NOT NULL THEN [1] ELSE [] END |
          DELETE pending
          CREATE (b)-[:FRIEND_OF {since: datetime()}]->(a))
        FOREACH (_ IN CASE WHEN NOT already AND pending IS NULL THEN [1] ELSE [] END |
          MERGE (a)-[r:FRIEND_REQUEST]->(b) ON CREATE SET r.timestamp = datetime())
        RETURN CASE WHEN already OR pending IS NOT NULL THEN 'friends' ELSE 'pending' END AS status
        """,
        actor_id, target_id, "não é possível pedir amizade: existe um bloqueio entre os usuários",
    )


def decline_friendship(graph: Graph, actor_id: str, requester_id: str) -> None:
    graph.write(
        "MATCH (:User {id: $requester_id})-[r:FRIEND_REQUEST]->(:User {id: $actor_id}) DELETE r",
        actor_id=actor_id, requester_id=requester_id,
    )


def unfriend(graph: Graph, actor_id: str, target_id: str) -> None:
    graph.write(
        "MATCH (:User {id: $actor_id})-[r:FRIEND_OF|FRIEND_REQUEST]-(:User {id: $target_id}) DELETE r",
        actor_id=actor_id, target_id=target_id,
    )


def block(graph: Graph, actor_id: str, target_id: str, reason: str | None = None) -> dict:
    """Bloquear desfaz seguimentos, amizade e pedidos pendentes nos dois sentidos."""
    return _pair_op(
        graph,
        """
        MATCH (a:User {id: $actor_id}), (b:User {id: $target_id})
        OPTIONAL MATCH (a)-[r:FOLLOWS|FRIEND_OF|FRIEND_REQUEST]-(b)
        DELETE r
        WITH DISTINCT a, b
        MERGE (a)-[bl:BLOCKED]->(b)
          ON CREATE SET bl.since = datetime(), bl.reason = $reason
        RETURN bl.since AS since, bl.reason AS reason
        """,
        actor_id, target_id, "não foi possível bloquear", reason=reason,
    )


def unblock(graph: Graph, actor_id: str, target_id: str) -> None:
    graph.write(
        "MATCH (:User {id: $actor_id})-[r:BLOCKED]->(:User {id: $target_id}) DELETE r",
        actor_id=actor_id, target_id=target_id,
    )


def mute(graph: Graph, actor_id: str, target_id: str, days: int | None = None) -> dict:
    """Silenciar esconde o conteúdo de `target` do feed de `actor`, sem que `target` saiba.
    Com `days`, o silêncio expira automaticamente."""
    return _pair_op(
        graph,
        """
        MATCH (a:User {id: $actor_id}), (b:User {id: $target_id})
        MERGE (a)-[m:MUTED]->(b)
        SET m.since = datetime(),
            m.until = CASE WHEN $days IS NULL THEN null
                           ELSE datetime() + duration({days: $days}) END
        RETURN m.since AS since, m.until AS until
        """,
        actor_id, target_id, "não foi possível silenciar", days=days,
    )


def unmute(graph: Graph, actor_id: str, target_id: str) -> None:
    graph.write(
        "MATCH (:User {id: $actor_id})-[r:MUTED]->(:User {id: $target_id}) DELETE r",
        actor_id=actor_id, target_id=target_id,
    )


_LISTS = {
    "followers": "MATCH (u:User)-[r:FOLLOWS]->(:User {id: $user_id})",
    "following": "MATCH (:User {id: $user_id})-[r:FOLLOWS]->(u:User)",
    "friends": "MATCH (:User {id: $user_id})-[r:FRIEND_OF]-(u:User)",
    "friend_requests": "MATCH (u:User)-[r:FRIEND_REQUEST]->(:User {id: $user_id})",
    "blocked": "MATCH (:User {id: $user_id})-[r:BLOCKED]->(u:User)",
    "muted": "MATCH (:User {id: $user_id})-[r:MUTED]->(u:User)",
}


def list_connections(graph: Graph, user_id: str, kind: str, skip: int = 0, limit: int = 50) -> list[dict]:
    require_users(graph, user_id)
    return graph.read(
        f"""
        {_LISTS[kind]}
        RETURN {USER_CARD} AS user, coalesce(r.since, r.timestamp) AS since
        ORDER BY since DESC SKIP $skip LIMIT $limit
        """,
        user_id=user_id, skip=skip, limit=limit,
    )


def mutual_friends(graph: Graph, user_id: str, other_id: str) -> list[dict]:
    return graph.read(
        f"""
        MATCH (:User {{id: $user_id}})-[:FRIEND_OF]-(u:User)-[:FRIEND_OF]-(:User {{id: $other_id}})
        RETURN DISTINCT {USER_CARD} AS user
        """,
        user_id=user_id, other_id=other_id,
    )


# ---------------------------------------------------------------------------
# Interesses, dispositivos e localização
# ---------------------------------------------------------------------------

def set_interests(graph: Graph, user_id: str, add: list[str], remove: list[str]) -> list[str]:
    require_users(graph, user_id)
    row = graph.write_one(
        """
        MATCH (u:User {id: $user_id})
        CALL (u) {
          UNWIND $remove AS topic_name
          MATCH (u)-[r:INTERESTED_IN]->(:Topic {name: toLower(trim(topic_name))})
          DELETE r
        }
        CALL (u) {
          UNWIND $add AS topic_name
          MERGE (t:Topic {name: toLower(trim(topic_name))})
            ON CREATE SET t.id = randomUUID(), t.created_at = datetime()
          MERGE (u)-[r:INTERESTED_IN]->(t) ON CREATE SET r.since = datetime()
        }
        RETURN [(u)-[:INTERESTED_IN]->(t:Topic) | t.name] AS interests
        """,
        user_id=user_id, add=add, remove=remove,
    )
    return sorted(row["interests"])


def register_device(graph: Graph, user_id: str, data: dict[str, Any]) -> dict:
    require_users(graph, user_id)
    return graph.write_one(
        """
        MATCH (u:User {id: $user_id})
        CREATE (d:Device {id: randomUUID(), type: $type, os: $os, model: $model,
                          created_at: datetime()})
        CREATE (u)-[:USES_DEVICE {since: datetime(), last_seen: datetime()}]->(d)
        RETURN d {.*} AS device
        """,
        user_id=user_id, **{"os": None, "model": None, **data},
    )["device"]


def list_devices(graph: Graph, user_id: str) -> list[dict]:
    return graph.read(
        """
        MATCH (:User {id: $user_id})-[r:USES_DEVICE]->(d:Device)
        RETURN d {.*, since: r.since, last_seen: r.last_seen} AS device
        ORDER BY r.last_seen DESC
        """,
        user_id=user_id,
    )


def set_location(graph: Graph, user_id: str, location_id: str) -> dict:
    require_users(graph, user_id)
    row = graph.write_one(
        """
        MATCH (u:User {id: $user_id}), (l:Location {id: $location_id})
        OPTIONAL MATCH (u)-[old:LOCATED_IN]->(:Location)
        DELETE old
        WITH DISTINCT u, l
        CREATE (u)-[:LOCATED_IN {since: datetime()}]->(l)
        RETURN l {.id, .name, .city, .country} AS location
        """,
        user_id=user_id, location_id=location_id,
    )
    if row is None:
        raise NotFound("localização não encontrada")
    return row["location"]
