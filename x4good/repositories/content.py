"""RF 3.2 - Gerenciamento de conteúdo: criação, compartilhamento e marcação de conteúdo,
curtidas, comentários, compartilhamentos e visualizações, além do feed do usuário."""

from __future__ import annotations

from typing import Any

from ..db import Graph
from ..embeddings import embed, extract_hashtags
from ..errors import Forbidden, InvalidInput, NotFound
from ._cypher import CAN_SEE_POST, IS_MUTED, POST_SUMMARY, TAG_NODE, USER_CARD
from .users import require_users

# ---------------------------------------------------------------------------
# Posts
# ---------------------------------------------------------------------------

CREATE_POST = f"""
MATCH (a:User {{id: $author_id}})
CREATE (n:Post {{
  id: randomUUID(),
  text: $text,
  visibility: $visibility,
  language: $language,
  embedding: $embedding,
  created_at: datetime(),
  updated_at: datetime()
}})
CREATE (a)-[:POSTED {{timestamp: datetime(), device_id: $device_id}}]->(n)
WITH a, n
{TAG_NODE}
CALL (n) {{
  MATCH (c:Community {{id: $community_id}})
  CREATE (n)-[:POSTED_IN {{timestamp: datetime()}}]->(c)
}}
CALL (n) {{
  MATCH (l:Location {{id: $location_id}})
  CREATE (n)-[:LOCATED_IN]->(l)
}}
CALL (n) {{
  UNWIND range(0, size($media) - 1) AS i
  WITH n, i, $media[i] AS item
  CREATE (m:Media {{id: randomUUID(), type: item.type, url: item.url,
                    alt_text: item.alt_text, created_at: datetime()}})
  CREATE (n)-[:HAS_MEDIA {{position: i}}]->(m)
}}
CALL (a, n) {{
  UNWIND $tagged_user_ids AS tagged_id
  MATCH (t:User {{id: tagged_id}})
  WHERE t <> a AND NOT EXISTS {{ (t)-[:BLOCKED]-(a) }}
  MERGE (t)-[r:TAGGED_IN]->(n)
    ON CREATE SET r.timestamp = datetime(), r.tagged_by = a.id
}}
RETURN n.id AS id
"""


def create_post(graph: Graph, author_id: str, data: dict[str, Any]) -> dict:
    require_users(graph, author_id)
    community_id = data.get("community_id")
    if community_id:
        _require_member(graph, author_id, community_id)
    text = data["text"]
    params = {
        "author_id": author_id,
        "text": text,
        "visibility": data.get("visibility", "public"),
        "language": data.get("language", "pt-BR"),
        "embedding": embed(text),
        "device_id": data.get("device_id"),
        "topics": data.get("topics") or [],
        "hashtags": sorted(set(extract_hashtags(text)) | {h.lower().lstrip("#") for h in data.get("hashtags") or []}),
        "community_id": community_id,
        "location_id": data.get("location_id"),
        "media": data.get("media") or [],
        "tagged_user_ids": data.get("tagged_user_ids") or [],
    }
    row = graph.write_one(CREATE_POST, **params)
    return get_post(graph, row["id"], viewer_id=author_id)


def _require_member(graph: Graph, user_id: str, community_id: str) -> None:
    row = graph.read_one(
        """
        MATCH (c:Community {id: $community_id})
        RETURN EXISTS { (:User {id: $user_id})-[:MEMBER_OF]->(c) } AS member
        """,
        user_id=user_id, community_id=community_id,
    )
    if row is None:
        raise NotFound("comunidade não encontrada")
    if not row["member"]:
        raise Forbidden("apenas membros podem publicar na comunidade")


GET_POST = f"""
MATCH (a:User)-[:POSTED]->(p:Post {{id: $post_id}})
OPTIONAL MATCH (v:User {{id: $viewer_id}})
WITH a, p, v WHERE {CAN_SEE_POST}
RETURN {POST_SUMMARY},
       COUNT {{ (p)<-[:VIEWED]-() }} AS viewers,
       [(p)<-[l:LIKES]-() | l.reaction] AS reactions,
       [(u:User)-[:TAGGED_IN]->(p) | {USER_CARD}] AS tagged_users,
       [(p)-[:LOCATED_IN]->(l:Location) | l {{.id, .name}}][0] AS location,
       v IS NOT NULL AND EXISTS {{ (v)-[:LIKES]->(p) }} AS viewer_liked
"""


def get_post(graph: Graph, post_id: str, viewer_id: str | None = None) -> dict:
    row = graph.read_one(GET_POST, post_id=post_id, viewer_id=viewer_id)
    if row is None:
        # Inexistente ou invisível para o espectador: as duas situações respondem igual,
        # para não vazar a existência de conteúdo privado.
        raise NotFound("publicação não encontrada")
    reactions: dict[str, int] = {}
    for reaction in row.pop("reactions"):
        reactions[reaction] = reactions.get(reaction, 0) + 1
    return {**row, "reactions": reactions}


def _require_author(graph: Graph, user_id: str, post_id: str) -> None:
    row = graph.read_one(
        "MATCH (a:User)-[:POSTED]->(p:Post {id: $post_id}) RETURN a.id = $user_id AS is_author",
        post_id=post_id, user_id=user_id,
    )
    if row is None:
        raise NotFound("publicação não encontrada")
    if not row["is_author"]:
        raise Forbidden("apenas o autor pode alterar a publicação")


def update_post(graph: Graph, user_id: str, post_id: str, text: str | None, visibility: str | None) -> dict:
    _require_author(graph, user_id, post_id)
    graph.write(
        """
        MATCH (p:Post {id: $post_id})
        SET p.text = coalesce($text, p.text),
            p.visibility = coalesce($visibility, p.visibility),
            p.embedding = coalesce($embedding, p.embedding),
            p.updated_at = datetime()
        WITH p WHERE $text IS NOT NULL
        // hashtags são derivadas do texto: ao editar o texto, são recalculadas
        OPTIONAL MATCH (p)-[old:HAS_HASHTAG]->(:Hashtag)
        DELETE old
        WITH DISTINCT p
        UNWIND $hashtags AS tag
        MERGE (h:Hashtag {name: tag}) ON CREATE SET h.id = randomUUID(), h.created_at = datetime()
        MERGE (p)-[r:HAS_HASHTAG]->(h) ON CREATE SET r.timestamp = datetime()
        """,
        post_id=post_id, text=text, visibility=visibility,
        embedding=embed(text) if text is not None else None,
        hashtags=extract_hashtags(text) if text else [],
    )
    return get_post(graph, post_id, viewer_id=user_id)


def delete_post(graph: Graph, user_id: str, post_id: str) -> None:
    _require_author(graph, user_id, post_id)
    graph.write(
        """
        MATCH (p:Post {id: $post_id})
        OPTIONAL MATCH (p)<-[:REPLY_TO*1..]-(c:Comment)
        OPTIONAL MATCH (p)-[:HAS_MEDIA]->(m:Media)
        WITH p, collect(DISTINCT c) + collect(DISTINCT m) AS owned
        FOREACH (n IN owned | DETACH DELETE n)
        DETACH DELETE p
        """,
        post_id=post_id,
    )


def tag_post(graph: Graph, user_id: str, post_id: str, topics: list[str], hashtags: list[str],
             tagged_user_ids: list[str]) -> dict:
    """Marcação de conteúdo: tópicos, hashtags e usuários marcados (TAGGED_IN)."""
    _require_author(graph, user_id, post_id)
    graph.write(
        f"""
        MATCH (a:User {{id: $user_id}})-[:POSTED]->(n:Post {{id: $post_id}})
        {TAG_NODE}
        CALL (a, n) {{
          UNWIND $tagged_user_ids AS tagged_id
          MATCH (t:User {{id: tagged_id}})
          WHERE t <> a AND NOT EXISTS {{ (t)-[:BLOCKED]-(a) }}
          MERGE (t)-[r:TAGGED_IN]->(n)
            ON CREATE SET r.timestamp = datetime(), r.tagged_by = a.id
        }}
        """,
        user_id=user_id, post_id=post_id, topics=topics,
        hashtags=[h.lower().lstrip("#") for h in hashtags], tagged_user_ids=tagged_user_ids,
    )
    return get_post(graph, post_id, viewer_id=user_id)


def untag_user(graph: Graph, user_id: str, post_id: str) -> None:
    """O próprio usuário remove a marcação dele numa publicação."""
    graph.write(
        "MATCH (:User {id: $user_id})-[r:TAGGED_IN]->(:Post {id: $post_id}) DELETE r",
        user_id=user_id, post_id=post_id,
    )


# ---------------------------------------------------------------------------
# Interações: curtidas, comentários, compartilhamentos e visualizações
# ---------------------------------------------------------------------------

def _visible_interaction(graph: Graph, user_id: str, post_id: str, query: str, **params) -> dict:
    require_users(graph, user_id)
    row = graph.write_one(
        f"""
        MATCH (v:User {{id: $user_id}}), (a:User)-[:POSTED]->(p:Post {{id: $post_id}})
        WHERE {CAN_SEE_POST}
        {query}
        """,
        user_id=user_id, post_id=post_id, **params,
    )
    if row is None:
        raise NotFound("publicação não encontrada")
    return row


def like(graph: Graph, user_id: str, post_id: str, reaction: str = "like", device_id: str | None = None) -> dict:
    return _visible_interaction(
        graph, user_id, post_id,
        """
        MERGE (v)-[r:LIKES]->(p)
          ON CREATE SET r.timestamp = datetime()
        SET r.reaction = $reaction, r.device_id = $device_id
        RETURN r.timestamp AS timestamp, r.reaction AS reaction,
               COUNT { (p)<-[:LIKES]-() } AS likes
        """,
        reaction=reaction, device_id=device_id,
    )


def unlike(graph: Graph, user_id: str, post_id: str) -> None:
    graph.write(
        "MATCH (:User {id: $user_id})-[r:LIKES]->(:Post {id: $post_id}) DELETE r",
        user_id=user_id, post_id=post_id,
    )


def comment(graph: Graph, user_id: str, post_id: str, text: str, parent_id: str | None = None) -> dict:
    """Cria (:User)-[:POSTED]->(:Comment)-[:REPLY_TO]->(:Post | :Comment) e o atalho
    (:User)-[:COMMENTS_ON {comment_id}]->(:Post) usado nas travessias de engajamento."""
    if parent_id:
        row = graph.read_one(
            "MATCH (:Comment {id: $parent_id})-[:REPLY_TO*1..]->(p:Post {id: $post_id}) RETURN p.id AS id",
            parent_id=parent_id, post_id=post_id,
        )
        if row is None:
            raise InvalidInput("comentário pai não pertence a esta publicação")
    return _visible_interaction(
        graph, user_id, post_id,
        """
        OPTIONAL MATCH (parent:Comment {id: $parent_id})
        WITH v, p, coalesce(parent, p) AS target
        CREATE (c:Comment {id: randomUUID(), text: $text, created_at: datetime()})
        CREATE (v)-[:POSTED {timestamp: datetime()}]->(c)
        CREATE (c)-[:REPLY_TO]->(target)
        CREATE (v)-[:COMMENTS_ON {timestamp: datetime(), comment_id: c.id}]->(p)
        RETURN c {.id, .text, .created_at} AS comment, target.id AS reply_to
        """,
        text=text, parent_id=parent_id,
    )


def list_comments(graph: Graph, post_id: str, viewer_id: str | None = None) -> list[dict]:
    get_post(graph, post_id, viewer_id)  # aplica a regra de visibilidade do post
    return graph.read(
        f"""
        MATCH (p:Post {{id: $post_id}})<-[:REPLY_TO*1..]-(c:Comment)<-[:POSTED]-(u:User)
        MATCH (c)-[:REPLY_TO]->(target)
        OPTIONAL MATCH (v:User {{id: $viewer_id}})
        WITH c, u, target, v
        WHERE v IS NULL OR NOT EXISTS {{ (v)-[:BLOCKED]-(u) }}
        RETURN c {{.id, .text, .created_at}} AS comment, {USER_CARD} AS author,
               target.id AS reply_to
        ORDER BY c.created_at
        """,
        post_id=post_id, viewer_id=viewer_id,
    )


def delete_comment(graph: Graph, user_id: str, comment_id: str) -> None:
    """Remove o comentário (e suas respostas); pode ser feito pelo autor do comentário
    ou pelo autor da publicação."""
    row = graph.read_one(
        """
        MATCH (author:User)-[:POSTED]->(c:Comment {id: $comment_id})-[:REPLY_TO*1..]->(p:Post)
              <-[:POSTED]-(owner:User)
        RETURN $user_id IN [author.id, owner.id] AS allowed
        """,
        comment_id=comment_id, user_id=user_id,
    )
    if row is None:
        raise NotFound("comentário não encontrado")
    if not row["allowed"]:
        raise Forbidden("sem permissão para remover o comentário")
    graph.write(
        """
        MATCH (c:Comment {id: $comment_id})
        OPTIONAL MATCH (c)<-[:REPLY_TO*1..]-(reply:Comment)
        WITH c, collect(reply) + [c] AS doomed
        UNWIND doomed AS d
        OPTIONAL MATCH ()-[shortcut:COMMENTS_ON {comment_id: d.id}]->()
        DELETE shortcut
        WITH DISTINCT d
        DETACH DELETE d
        """,
        comment_id=comment_id,
    )


def share(graph: Graph, user_id: str, post_id: str, comment_text: str | None = None,
          visibility: str = "public") -> dict:
    """Apenas publicações públicas podem ser compartilhadas (evita vazar conteúdo restrito)."""
    row = _visible_interaction(
        graph, user_id, post_id,
        """
        WITH v, p, a, p.visibility = 'public' AND v <> a AS allowed
        FOREACH (_ IN CASE WHEN allowed THEN [1] ELSE [] END |
          CREATE (v)-[:SHARES {timestamp: datetime(), comment: $comment, visibility: $visibility}]->(p))
        RETURN allowed, COUNT { (p)<-[:SHARES]-() } AS shares
        """,
        comment=comment_text, visibility=visibility,
    )
    if not row["allowed"]:
        raise Forbidden("só é possível compartilhar publicações públicas de outros usuários")
    return {"shares": row["shares"]}


def view(graph: Graph, user_id: str, post_id: str, duration_seconds: float = 0,
         device_id: str | None = None, source: str = "feed") -> dict:
    """VIEWED agrega as visualizações por par (usuário, post): contagem, primeira e última."""
    return _visible_interaction(
        graph, user_id, post_id,
        """
        MERGE (v)-[r:VIEWED]->(p)
          ON CREATE SET r.first_at = datetime(), r.count = 0, r.total_seconds = 0.0
        SET r.count = r.count + 1,
            r.total_seconds = r.total_seconds + $duration_seconds,
            r.timestamp = datetime(),
            r.device_id = $device_id,
            r.source = $source
        RETURN r.count AS count, r.total_seconds AS total_seconds
        """,
        duration_seconds=float(duration_seconds), device_id=device_id, source=source,
    )


# ---------------------------------------------------------------------------
# Leitura: feed, posts de um usuário, hashtags e busca
# ---------------------------------------------------------------------------

FEED = f"""
MATCH (v:User {{id: $user_id}})
CALL (v) {{
  MATCH (v)-[:FOLLOWS]->(a:User)-[:POSTED]->(p:Post)
  RETURN a, p, 'following' AS reason, null AS shared_by
  UNION
  MATCH (v)-[:FRIEND_OF]-(a:User)-[:POSTED]->(p:Post)
  RETURN a, p, 'friend' AS reason, null AS shared_by
  UNION
  MATCH (v)-[:POSTED]->(p:Post)
  RETURN v AS a, p, 'own' AS reason, null AS shared_by
  UNION
  MATCH (v)-[:MEMBER_OF]->(:Community)<-[:POSTED_IN]-(p:Post)<-[:POSTED]-(a:User)
  RETURN a, p, 'community' AS reason, null AS shared_by
  UNION
  MATCH (v)-[:FOLLOWS]->(s:User)-[:SHARES]->(p:Post)<-[:POSTED]-(a:User)
  WHERE NOT EXISTS {{ (v)-[:BLOCKED]-(s) }}
  RETURN a, p, 'shared' AS reason, s.username AS shared_by
}}
WITH v, a, p, collect(DISTINCT reason) AS reasons, collect(DISTINCT shared_by) AS shared_by
WHERE {CAN_SEE_POST} AND NOT {IS_MUTED}
RETURN {POST_SUMMARY}, reasons, shared_by
ORDER BY p.created_at DESC
SKIP $skip LIMIT $limit
"""


def feed(graph: Graph, user_id: str, skip: int = 0, limit: int = 20) -> list[dict]:
    require_users(graph, user_id)
    return graph.read(FEED, user_id=user_id, skip=skip, limit=limit)


def user_posts(graph: Graph, author_id: str, viewer_id: str | None = None,
               skip: int = 0, limit: int = 20) -> list[dict]:
    require_users(graph, author_id)
    return graph.read(
        f"""
        MATCH (a:User {{id: $author_id}})-[:POSTED]->(p:Post)
        OPTIONAL MATCH (v:User {{id: $viewer_id}})
        WITH a, p, v WHERE {CAN_SEE_POST}
        RETURN {POST_SUMMARY}
        ORDER BY p.created_at DESC SKIP $skip LIMIT $limit
        """,
        author_id=author_id, viewer_id=viewer_id, skip=skip, limit=limit,
    )


def posts_by_hashtag(graph: Graph, tag: str, viewer_id: str | None = None, limit: int = 20) -> list[dict]:
    return graph.read(
        f"""
        MATCH (:Hashtag {{name: $tag}})<-[:HAS_HASHTAG]-(p:Post)<-[:POSTED]-(a:User)
        OPTIONAL MATCH (v:User {{id: $viewer_id}})
        WITH a, p, v WHERE {CAN_SEE_POST}
        RETURN {POST_SUMMARY}
        ORDER BY p.created_at DESC LIMIT $limit
        """,
        tag=tag.lower().lstrip("#"), viewer_id=viewer_id, limit=limit,
    )


def posts_by_topic(graph: Graph, topic: str, viewer_id: str | None = None, limit: int = 20) -> list[dict]:
    return graph.read(
        f"""
        MATCH (:Topic {{name: $topic}})<-[:HAS_TOPIC]-(p:Post)<-[:POSTED]-(a:User)
        OPTIONAL MATCH (v:User {{id: $viewer_id}})
        WITH a, p, v WHERE {CAN_SEE_POST}
        RETURN {POST_SUMMARY}
        ORDER BY p.created_at DESC LIMIT $limit
        """,
        topic=topic.lower(), viewer_id=viewer_id, limit=limit,
    )


def search_posts(graph: Graph, query: str, viewer_id: str | None = None, limit: int = 20) -> list[dict]:
    """Busca textual (índice full-text post_text) filtrada pela privacidade."""
    from .users import _LUCENE_SPECIAL

    terms = [_LUCENE_SPECIAL.sub(r"\\\1", t) for t in query.split() if t]
    if not terms:
        return []
    return graph.read(
        f"""
        CALL db.index.fulltext.queryNodes('post_text', $lucene) YIELD node AS p, score
        MATCH (a:User)-[:POSTED]->(p)
        OPTIONAL MATCH (v:User {{id: $viewer_id}})
        WITH a, p, v, score WHERE {CAN_SEE_POST}
        RETURN {POST_SUMMARY}, score
        ORDER BY score DESC LIMIT $limit
        """,
        lucene=" ".join(terms), viewer_id=viewer_id, limit=limit,
    )
