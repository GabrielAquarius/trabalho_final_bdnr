"""Comunidades (MEMBER_OF) e eventos on-line/virtuais (Event)."""

from __future__ import annotations

from typing import Any

from ..db import Graph
from ..errors import Conflict, Forbidden, InvalidInput, NotFound
from ._cypher import CAN_SEE_POST, POST_SUMMARY, TAG_NODE, USER_CARD
from .users import require_users

COMMUNITY_CARD = """
c {.id, .name, .description, .visibility, .created_at} AS community,
COUNT { (c)<-[:MEMBER_OF]-() } AS members,
[(c)-[:HAS_TOPIC]->(t:Topic) | t.name] AS topics
"""


def create_community(graph: Graph, creator_id: str, data: dict[str, Any]) -> dict:
    require_users(graph, creator_id)
    row = graph.write_one(
        f"""
        MATCH (u:User {{id: $creator_id}})
        CREATE (n:Community {{id: randomUUID(), name: $name, description: $description,
                              visibility: $visibility, created_at: datetime()}})
        CREATE (u)-[:MEMBER_OF {{since: datetime(), role: 'owner'}}]->(n)
        WITH n
        {TAG_NODE}
        RETURN n.id AS id
        """,
        creator_id=creator_id, name=data["name"], description=data.get("description"),
        visibility=data.get("visibility", "public"), topics=data.get("topics") or [], hashtags=[],
    )
    return get_community(graph, row["id"])


def get_community(graph: Graph, community_id: str) -> dict:
    row = graph.read_one(
        f"""
        MATCH (c:Community {{id: $community_id}})
        RETURN {COMMUNITY_CARD},
               [(c)<-[m:MEMBER_OF {{role: 'owner'}}]-(u:User) | {USER_CARD}][0] AS owner
        """,
        community_id=community_id,
    )
    if row is None:
        raise NotFound("comunidade não encontrada")
    return row


def list_communities(graph: Graph, topic: str | None = None, skip: int = 0, limit: int = 50) -> list[dict]:
    return graph.read(
        f"""
        MATCH (c:Community)
        WHERE $topic IS NULL OR EXISTS {{ (c)-[:HAS_TOPIC]->(:Topic {{name: toLower($topic)}}) }}
        RETURN {COMMUNITY_CARD}
        ORDER BY members DESC, c.name SKIP $skip LIMIT $limit
        """,
        topic=topic, skip=skip, limit=limit,
    )


def _role(graph: Graph, user_id: str, community_id: str) -> str | None:
    row = graph.read_one(
        """
        MATCH (c:Community {id: $community_id})
        OPTIONAL MATCH (:User {id: $user_id})-[m:MEMBER_OF]->(c)
        RETURN c.visibility AS visibility, m.role AS role
        """,
        user_id=user_id, community_id=community_id,
    )
    if row is None:
        raise NotFound("comunidade não encontrada")
    return row


def join(graph: Graph, user_id: str, community_id: str) -> dict:
    """Entrar numa comunidade pública. Comunidades privadas exigem convite de um admin."""
    require_users(graph, user_id)
    info = _role(graph, user_id, community_id)
    if info["role"]:
        raise Conflict("usuário já é membro")
    if info["visibility"] == "private":
        raise Forbidden("comunidade privada: peça a um administrador para adicioná-lo")
    return _add(graph, user_id, community_id, "member", invited_by=None)


def add_member(graph: Graph, admin_id: str, user_id: str, community_id: str, role: str = "member") -> dict:
    info = _role(graph, admin_id, community_id)
    if info["role"] not in ("owner", "admin"):
        raise Forbidden("apenas donos e administradores podem adicionar membros")
    if role == "owner":
        raise InvalidInput("uma comunidade tem um único dono")
    require_users(graph, user_id)
    return _add(graph, user_id, community_id, role, invited_by=admin_id)


def _add(graph: Graph, user_id: str, community_id: str, role: str, invited_by: str | None) -> dict:
    return graph.write_one(
        """
        MATCH (u:User {id: $user_id}), (c:Community {id: $community_id})
        MERGE (u)-[m:MEMBER_OF]->(c)
          ON CREATE SET m.since = datetime(), m.invited_by = $invited_by
        SET m.role = $role
        RETURN m.since AS since, m.role AS role
        """,
        user_id=user_id, community_id=community_id, role=role, invited_by=invited_by,
    )


def leave(graph: Graph, user_id: str, community_id: str) -> None:
    info = _role(graph, user_id, community_id)
    if info["role"] == "owner":
        raise Forbidden("o dono não pode sair da comunidade")
    graph.write(
        "MATCH (:User {id: $user_id})-[m:MEMBER_OF]->(:Community {id: $community_id}) DELETE m",
        user_id=user_id, community_id=community_id,
    )


def members(graph: Graph, community_id: str, viewer_id: str | None, skip: int = 0, limit: int = 50) -> list[dict]:
    _require_view(graph, community_id, viewer_id)
    return graph.read(
        f"""
        MATCH (u:User)-[m:MEMBER_OF]->(:Community {{id: $community_id}})
        RETURN {USER_CARD} AS user, m.role AS role, m.since AS since
        ORDER BY m.since SKIP $skip LIMIT $limit
        """,
        community_id=community_id, skip=skip, limit=limit,
    )


def _require_view(graph: Graph, community_id: str, viewer_id: str | None) -> None:
    info = _role(graph, viewer_id or "", community_id)
    if info["visibility"] == "private" and not info["role"]:
        raise Forbidden("comunidade privada: conteúdo visível apenas para membros")


def community_posts(graph: Graph, community_id: str, viewer_id: str | None, limit: int = 20) -> list[dict]:
    _require_view(graph, community_id, viewer_id)
    return graph.read(
        f"""
        MATCH (:Community {{id: $community_id}})<-[:POSTED_IN]-(p:Post)<-[:POSTED]-(a:User)
        OPTIONAL MATCH (v:User {{id: $viewer_id}})
        WITH a, p, v WHERE {CAN_SEE_POST}
        RETURN {POST_SUMMARY}
        ORDER BY p.created_at DESC LIMIT $limit
        """,
        community_id=community_id, viewer_id=viewer_id, limit=limit,
    )


# ---------------------------------------------------------------------------
# Eventos
# ---------------------------------------------------------------------------

EVENT_CARD = """
e {.id, .title, .description, .mode, .url, .starts_at, .ends_at} AS event,
[(e)<-[:HOSTS]-(c:Community) | c {.id, .name}][0] AS community,
[(e)<-[:ORGANIZES]-(o:User) | o {.id, .username}][0] AS organizer,
COUNT { (e)<-[:ATTENDS]-() } AS attendees,
[(e)-[:HAS_TOPIC]->(t:Topic) | t.name] AS topics
"""


def create_event(graph: Graph, organizer_id: str, data: dict[str, Any]) -> dict:
    require_users(graph, organizer_id)
    community_id = data.get("community_id")
    if community_id:
        info = _role(graph, organizer_id, community_id)
        if info["role"] not in ("owner", "admin"):
            raise Forbidden("apenas donos e administradores criam eventos da comunidade")
    row = graph.write_one(
        f"""
        MATCH (u:User {{id: $organizer_id}})
        CREATE (n:Event {{id: randomUUID(), title: $title, description: $description,
                          mode: $mode, url: $url,
                          starts_at: datetime($starts_at),
                          ends_at: CASE WHEN $ends_at IS NULL THEN null ELSE datetime($ends_at) END,
                          created_at: datetime()}})
        CREATE (u)-[:ORGANIZES {{timestamp: datetime()}}]->(n)
        CREATE (u)-[:ATTENDS {{timestamp: datetime(), status: 'going'}}]->(n)
        WITH n
        CALL (n) {{
          MATCH (c:Community {{id: $community_id}})
          CREATE (c)-[:HOSTS]->(n)
        }}
        {TAG_NODE}
        RETURN n.id AS id
        """,
        organizer_id=organizer_id, title=data["title"], description=data.get("description"),
        mode=data.get("mode", "online"), url=data.get("url"),
        starts_at=data["starts_at"], ends_at=data.get("ends_at"),
        community_id=community_id, topics=data.get("topics") or [], hashtags=[],
    )
    return get_event(graph, row["id"])


def get_event(graph: Graph, event_id: str) -> dict:
    row = graph.read_one(f"MATCH (e:Event {{id: $event_id}}) RETURN {EVENT_CARD}", event_id=event_id)
    if row is None:
        raise NotFound("evento não encontrado")
    return row


def attend(graph: Graph, user_id: str, event_id: str, status: str = "going") -> dict:
    require_users(graph, user_id)
    row = graph.write_one(
        """
        MATCH (u:User {id: $user_id}), (e:Event {id: $event_id})
        WHERE NOT EXISTS { (e)<-[:HOSTS]-(:Community {visibility: 'private'}) }
           OR EXISTS { (e)<-[:HOSTS]-(:Community)<-[:MEMBER_OF]-(u) }
        MERGE (u)-[r:ATTENDS]->(e)
          ON CREATE SET r.timestamp = datetime()
        SET r.status = $status
        RETURN r.status AS status, COUNT { (e)<-[:ATTENDS]-() } AS attendees
        """,
        user_id=user_id, event_id=event_id, status=status,
    )
    if row is None:
        get_event(graph, event_id)  # 404 se não existe
        raise Forbidden("evento de comunidade privada: apenas membros")
    return row


def upcoming_events(graph: Graph, limit: int = 20) -> list[dict]:
    return graph.read(
        f"""
        MATCH (e:Event) WHERE e.starts_at >= datetime()
        AND NOT EXISTS {{ (e)<-[:HOSTS]-(:Community {{visibility: 'private'}}) }}
        RETURN {EVENT_CARD}
        ORDER BY e.starts_at LIMIT $limit
        """,
        limit=limit,
    )
