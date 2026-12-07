"""Integração com ferramentas de IA.

* Busca semântica e posts semelhantes pelo índice vetorial `post_embedding`.
* Contexto do grafo de um usuário (Graph RAG): um resumo estruturado e um texto
  pronto para ser incluído no prompt de um LLM, sem dados privados (e-mail, data
  de nascimento) e respeitando bloqueios e visibilidade.
"""

from __future__ import annotations

from ..db import Graph
from ..embeddings import embed
from ..errors import NotFound
from ._cypher import CAN_SEE_POST, POST_SUMMARY
from .users import require_users


def semantic_search(graph: Graph, query: str, viewer_id: str | None = None, limit: int = 10) -> list[dict]:
    return graph.read(
        f"""
        CALL db.index.vector.queryNodes('post_embedding', $k, $vector) YIELD node AS p, score
        MATCH (a:User)-[:POSTED]->(p)
        OPTIONAL MATCH (v:User {{id: $viewer_id}})
        WITH a, p, v, score WHERE {CAN_SEE_POST}
        RETURN {POST_SUMMARY}, round(score, 4) AS similarity
        ORDER BY similarity DESC LIMIT $limit
        """,
        k=limit * 5, vector=embed(query), viewer_id=viewer_id, limit=limit,
    )


def similar_posts(graph: Graph, post_id: str, viewer_id: str | None = None, limit: int = 5,
                  store: bool = False) -> list[dict]:
    """Posts semanticamente próximos. Com `store=True`, grava
    (:Post)-[:SIMILAR_TO {score, method: 'embedding'}]->(:Post)."""
    source = graph.read_one("MATCH (p:Post {id: $post_id}) RETURN p.embedding AS e", post_id=post_id)
    if source is None:
        raise NotFound("publicação não encontrada")
    rows = graph.read(
        f"""
        CALL db.index.vector.queryNodes('post_embedding', $k, $vector) YIELD node AS p, score
        WHERE p.id <> $post_id
        MATCH (a:User)-[:POSTED]->(p)
        OPTIONAL MATCH (v:User {{id: $viewer_id}})
        WITH a, p, v, score WHERE {CAN_SEE_POST}
        RETURN {POST_SUMMARY}, round(score, 4) AS similarity
        ORDER BY similarity DESC LIMIT $limit
        """,
        k=limit * 5 + 1, vector=source["e"], post_id=post_id, viewer_id=viewer_id, limit=limit,
    )
    if store and rows:
        graph.write(
            """
            MATCH (src:Post {id: $post_id})
            UNWIND $rows AS row
            MATCH (dst:Post {id: row.id})
            MERGE (src)-[s:SIMILAR_TO]->(dst)
            SET s.score = row.score, s.method = 'embedding', s.computed_at = datetime()
            """,
            post_id=post_id,
            rows=[{"id": r["post"]["id"], "score": r["similarity"]} for r in rows],
        )
    return rows


def user_context(graph: Graph, user_id: str) -> dict:
    """Vizinhança do usuário no grafo, resumida para servir de contexto a um LLM."""
    require_users(graph, user_id)
    ctx = graph.read_one(
        """
        MATCH (u:User {id: $user_id})
        RETURN u.username AS username, u.name AS name, u.bio AS bio,
               [(u)-[:INTERESTED_IN]->(t:Topic) | t.name] AS interests,
               [(u)-[:LOCATED_IN]->(l:Location) | l.name][0] AS location,
               [(u)-[:MEMBER_OF]->(c:Community) | c.name] AS communities,
               COUNT { (u)-[:FRIEND_OF]-() } AS friends,
               COUNT { (u)<-[:FOLLOWS]-() } AS followers,
               COLLECT {
                 MATCH (u)-[:POSTED]->(p:Post)
                 RETURN p.text ORDER BY p.created_at DESC LIMIT 5
               } AS recent_posts,
               COLLECT {
                 MATCH (u)-[l:LIKES]->(p:Post)-[:HAS_TOPIC]->(t:Topic)
                 WITH t, count(*) AS n ORDER BY n DESC LIMIT 5
                 RETURN t.name
               } AS liked_topics,
               COLLECT {
                 MATCH (u)-[:SIMILAR_TO]->(s:User)
                 RETURN s.username ORDER BY s.username LIMIT 5
               } AS similar_users
        """,
        user_id=user_id,
    )
    lines = [
        f"Usuário @{ctx['username']} ({ctx['name']}).",
        f"Bio: {ctx['bio']}" if ctx["bio"] else None,
        f"Localização: {ctx['location']}." if ctx["location"] else None,
        f"Interesses declarados: {', '.join(ctx['interests']) or 'nenhum'}.",
        f"Tópicos que mais curte: {', '.join(ctx['liked_topics']) or 'nenhum'}.",
        f"Comunidades: {', '.join(ctx['communities']) or 'nenhuma'}.",
        f"Rede: {ctx['friends']} amigos e {ctx['followers']} seguidores.",
        f"Usuários semelhantes: {', '.join('@' + s for s in ctx['similar_users']) or 'não calculado'}.",
        "Publicações recentes:" if ctx["recent_posts"] else None,
        *[f"- {text}" for text in ctx["recent_posts"]],
    ]
    return {"context": ctx, "prompt": "\n".join(line for line in lines if line)}
