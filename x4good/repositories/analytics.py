"""Análises sobre o grafo: influenciadores, tendências, engajamento, graus de separação
e descoberta de comunidades (Louvain, via Graph Data Science)."""

from __future__ import annotations

import uuid

from ..db import Graph
from ..errors import NotFound, Unavailable
from ._cypher import USER_CARD
from .users import require_users


def influencers(graph: Graph, limit: int = 10) -> list[dict]:
    """Centralidade de grau (seguidores) combinada ao engajamento recebido."""
    return graph.read(
        f"""
        MATCH (u:User)
        WITH u,
             COUNT {{ (u)<-[:FOLLOWS]-() }} AS followers,
             COUNT {{ (u)-[:POSTED]->(:Post)<-[:LIKES]-() }} AS likes_received,
             COUNT {{ (u)-[:POSTED]->(:Post)<-[:SHARES]-() }} AS shares_received
        WHERE followers > 0
        RETURN {USER_CARD} AS user, followers, likes_received, shares_received,
               followers * 1.0 + likes_received * 0.5 + shares_received * 2.0 AS influence
        ORDER BY influence DESC LIMIT $limit
        """,
        limit=limit,
    )


def trending_hashtags(graph: Graph, hours: int = 24 * 7, limit: int = 10) -> list[dict]:
    """Hashtags com mais posts e interações na janela de tempo (propriedades temporais)."""
    return graph.read(
        """
        WITH datetime() - duration({hours: $hours}) AS since
        MATCH (h:Hashtag)<-[:HAS_HASHTAG]-(p:Post)
        WHERE p.created_at >= since
        WITH h, since, collect(p) AS posts
        WITH h, size(posts) AS recent_posts,
             reduce(total = 0, p IN posts |
               total + COUNT { (p)<-[l:LIKES]-() WHERE l.timestamp >= since }
                     + COUNT { (p)<-[s:SHARES]-() WHERE s.timestamp >= since }) AS interactions
        RETURN h.name AS hashtag, recent_posts, interactions,
               recent_posts * 2 + interactions AS trend_score
        ORDER BY trend_score DESC, hashtag LIMIT $limit
        """,
        hours=hours, limit=limit,
    )


def user_engagement(graph: Graph, user_id: str) -> dict:
    require_users(graph, user_id)
    return graph.read_one(
        """
        MATCH (u:User {id: $user_id})
        OPTIONAL MATCH (u)-[:POSTED]->(p:Post)
        WITH u, collect(p) AS posts
        RETURN size(posts) AS posts,
               reduce(n = 0, p IN posts | n + COUNT { (p)<-[:LIKES]-() }) AS likes_received,
               reduce(n = 0, p IN posts | n + COUNT { (p)<-[:COMMENTS_ON]-() }) AS comments_received,
               reduce(n = 0, p IN posts | n + COUNT { (p)<-[:SHARES]-() }) AS shares_received,
               COUNT { MATCH (u)-[:POSTED]->(:Post)<-[:VIEWED]-(viewer:User)
                       RETURN DISTINCT viewer } AS reach
        """,
        user_id=user_id,
    )


def degrees_of_separation(graph: Graph, from_id: str, to_id: str, max_hops: int = 6) -> dict:
    """Menor caminho social (FOLLOWS/FRIEND_OF, sem direção) que não passa por bloqueios."""
    require_users(graph, from_id, to_id)
    row = graph.read_one(
        f"""
        MATCH (a:User {{id: $from_id}}), (b:User {{id: $to_id}})
        MATCH path = shortestPath((a)-[:FOLLOWS|FRIEND_OF*..{int(max_hops)}]-(b))
        WHERE none(r IN relationships(path) WHERE EXISTS {{
                MATCH (x)-[:BLOCKED]-(y) WHERE x = startNode(r) AND y = endNode(r) }})
        RETURN length(path) AS degrees,
               [u IN nodes(path) | u.username] AS path,
               [r IN relationships(path) | type(r)] AS via
        """,
        from_id=from_id, to_id=to_id,
    )
    if row is None:
        raise NotFound(f"não há caminho social com até {max_hops} passos")
    return row


def _gds_available(graph: Graph) -> bool:
    row = graph.read_one(
        "SHOW PROCEDURES YIELD name WHERE name = 'gds.louvain.stream' RETURN count(*) AS n"
    )
    return bool(row and row["n"])


def discover_communities(graph: Graph, min_size: int = 2, write: bool = False) -> list[dict]:
    """Descoberta de comunidades implícitas com o algoritmo de Louvain sobre o grafo
    social (FRIEND_OF + FOLLOWS, tratados como não direcionados). Com `write=True`,
    grava o agrupamento em User.cluster_id para uso em outras consultas."""
    if not _gds_available(graph):
        raise Unavailable("plugin Graph Data Science não está instalado no Neo4j")
    name = f"x4good-social-{uuid.uuid4().hex[:8]}"
    graph.write(
        """
        CALL gds.graph.project($name, 'User', {
          FRIEND_OF: {orientation: 'UNDIRECTED'},
          FOLLOWS: {orientation: 'UNDIRECTED'}
        })
        YIELD graphName RETURN graphName
        """,
        name=name,
    )
    try:
        rows = graph.read(
            """
            CALL gds.louvain.stream($name)
            YIELD nodeId, communityId
            WITH gds.util.asNode(nodeId) AS u, communityId
            RETURN communityId AS cluster, collect(u.id) AS ids, collect(u.username) AS members
            """,
            name=name,
        )
    finally:
        graph.write("CALL gds.graph.drop($name, false) YIELD graphName RETURN graphName", name=name)

    clusters = [r for r in rows if len(r["ids"]) >= min_size]
    if write:
        graph.write(
            """
            UNWIND $clusters AS c
            UNWIND c.ids AS id
            MATCH (u:User {id: id})
            SET u.cluster_id = c.cluster
            """,
            clusters=clusters,
        )
    # Tópicos que caracterizam cada agrupamento: interesses mais frequentes dos membros.
    topics = graph.read(
        """
        UNWIND $clusters AS c
        MATCH (u:User)-[:INTERESTED_IN]->(t:Topic) WHERE u.id IN c.ids
        WITH c.cluster AS cluster, t.name AS topic, count(*) AS n
        ORDER BY n DESC
        RETURN cluster, collect(topic)[0..3] AS top_topics
        """,
        clusters=clusters,
    )
    top = {r["cluster"]: r["top_topics"] for r in topics}
    return sorted(
        ({"cluster": r["cluster"], "size": len(r["ids"]), "members": sorted(r["members"]),
          "top_topics": top.get(r["cluster"], [])} for r in clusters),
        key=lambda c: -c["size"],
    )
