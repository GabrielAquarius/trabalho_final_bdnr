"""RF 3.3 - Suporte ao mecanismo de recomendação.

Todas as recomendações são travessias no grafo com uma pontuação explicável:
cada resultado traz os componentes que formaram o `score`, para que a
recomendação possa ser justificada ao usuário (e auditada).
"""

from __future__ import annotations

from ..db import Graph
from ._cypher import CAN_SEE_POST, IS_MUTED, POST_SUMMARY, USER_CARD
from .users import require_users

# ---------------------------------------------------------------------------
# Amigos
# ---------------------------------------------------------------------------

RECOMMEND_FRIENDS = f"""
MATCH (v:User {{id: $user_id}})
CALL (v) {{
  MATCH (v)-[:FRIEND_OF]-(:User)-[:FRIEND_OF]-(u:User) RETURN u
  UNION
  MATCH (v)-[:FOLLOWS]->(:User)-[:FOLLOWS]->(u:User) RETURN u
  UNION
  MATCH (v)<-[:FOLLOWS]-(u:User) RETURN u
  UNION
  MATCH (v)-[:INTERESTED_IN]->(:Topic)<-[:INTERESTED_IN]-(u:User) RETURN u
}}
WITH v, u
WHERE u <> v
  AND u.visibility <> 'private'
  AND NOT EXISTS {{ (v)-[:FRIEND_OF]-(u) }}
  AND NOT EXISTS {{ (v)-[:FRIEND_REQUEST]->(u) }}
  AND NOT EXISTS {{ (v)-[:BLOCKED]-(u) }}
WITH v, u,
     COUNT {{ (v)-[:FRIEND_OF]-(:User)-[:FRIEND_OF]-(u) }} AS mutual_friends,
     COUNT {{ (v)-[:FOLLOWS]->(:User)-[:FOLLOWS]->(u) }} AS followed_by_your_follows,
     COUNT {{ (v)-[:INTERESTED_IN]->(:Topic)<-[:INTERESTED_IN]-(u) }} AS common_interests,
     EXISTS {{ (v)-[:LOCATED_IN]->(:Location)<-[:LOCATED_IN]-(u) }} AS same_location,
     EXISTS {{ (u)-[:FOLLOWS]->(v) }} AS follows_you
WITH u, mutual_friends, followed_by_your_follows, common_interests, same_location, follows_you,
     3.0 * mutual_friends + 1.5 * followed_by_your_follows + 1.0 * common_interests
     + CASE WHEN same_location THEN 2.0 ELSE 0.0 END
     + CASE WHEN follows_you THEN 2.0 ELSE 0.0 END AS score
RETURN {USER_CARD} AS user, round(score, 3) AS score,
       {{mutual_friends: mutual_friends, followed_by_your_follows: followed_by_your_follows,
        common_interests: common_interests, same_location: same_location,
        follows_you: follows_you}} AS because
ORDER BY score DESC, u.username
LIMIT $limit
"""


def recommend_friends(graph: Graph, user_id: str, limit: int = 10) -> list[dict]:
    require_users(graph, user_id)
    return graph.read(RECOMMEND_FRIENDS, user_id=user_id, limit=limit)


# ---------------------------------------------------------------------------
# Comunidades
# ---------------------------------------------------------------------------

RECOMMEND_COMMUNITIES = """
MATCH (v:User {id: $user_id})
CALL (v) {
  MATCH (v)-[:FRIEND_OF]-(:User)-[:MEMBER_OF]->(c:Community) RETURN c
  UNION
  MATCH (v)-[:FOLLOWS]->(:User)-[:MEMBER_OF]->(c:Community) RETURN c
  UNION
  MATCH (v)-[:INTERESTED_IN]->(:Topic)<-[:HAS_TOPIC]-(c:Community) RETURN c
}
WITH v, c
WHERE c.visibility = 'public' AND NOT EXISTS { (v)-[:MEMBER_OF]->(c) }
WITH v, c,
     COUNT { (v)-[:FRIEND_OF]-(:User)-[:MEMBER_OF]->(c) } AS friends_inside,
     COUNT { (v)-[:FOLLOWS]->(:User)-[:MEMBER_OF]->(c) } AS followed_inside,
     COUNT { (v)-[:INTERESTED_IN]->(:Topic)<-[:HAS_TOPIC]-(c) } AS matching_topics,
     COUNT { (c)<-[:MEMBER_OF]-() } AS members
WITH c, friends_inside, followed_inside, matching_topics, members,
     2.0 * friends_inside + 1.0 * followed_inside + 1.5 * matching_topics
     + 0.5 * log10(members + 1) AS score
RETURN c {.id, .name, .description} AS community, round(score, 3) AS score,
       {friends_inside: friends_inside, followed_inside: followed_inside,
        matching_topics: matching_topics, members: members} AS because
ORDER BY score DESC, c.name
LIMIT $limit
"""


def recommend_communities(graph: Graph, user_id: str, limit: int = 10) -> list[dict]:
    require_users(graph, user_id)
    return graph.read(RECOMMEND_COMMUNITIES, user_id=user_id, limit=limit)


# ---------------------------------------------------------------------------
# Conteúdo
# ---------------------------------------------------------------------------

# Exemplo da especificação (seção 3.3), com o nome do relacionamento do modelo (LIKES):
#   MATCH (u:User)-[:FOLLOWS]->(:User)-[:LIKES]->(p:Post)
#   WHERE NOT (u)-[:LIKES]->(p)
#   RETURN p
SPEC_EXAMPLE = """
MATCH (u:User {id: $user_id})-[:FOLLOWS]->(:User)-[:LIKES]->(p:Post)
WHERE NOT (u)-[:LIKES]->(p)
RETURN DISTINCT p {.id, .text} AS post
LIMIT $limit
"""

RECOMMEND_CONTENT = f"""
MATCH (v:User {{id: $user_id}})
CALL (v) {{
  MATCH (v)-[:FOLLOWS]->(:User)-[:LIKES]->(p:Post) RETURN p
  UNION
  MATCH (v)-[:FRIEND_OF]-(:User)-[:LIKES]->(p:Post) RETURN p
  UNION
  MATCH (v)-[:INTERESTED_IN]->(:Topic)<-[:HAS_TOPIC]-(p:Post) RETURN p
  UNION
  MATCH (v)-[:SIMILAR_TO]->(:User)-[:LIKES]->(p:Post) RETURN p
}}
MATCH (a:User)-[:POSTED]->(p)
WITH v, a, p
WHERE a <> v
  AND NOT EXISTS {{ (v)-[:LIKES]->(p) }}
  AND {CAN_SEE_POST}
  AND NOT {IS_MUTED}
WITH v, a, p,
     COUNT {{ (v)-[:FOLLOWS]->(:User)-[:LIKES]->(p) }} AS liked_by_followed,
     COUNT {{ (v)-[:FRIEND_OF]-(:User)-[:LIKES]->(p) }} AS liked_by_friends,
     COUNT {{ (v)-[:INTERESTED_IN]->(:Topic)<-[:HAS_TOPIC]-(p) }} AS matching_topics,
     coalesce(reduce(s = 0.0, x IN COLLECT {{
        MATCH (v)-[sim:SIMILAR_TO]->(:User)-[:LIKES]->(p) RETURN sim.score
     }} | s + x), 0.0) AS similar_users_signal,
     COUNT {{ (p)<-[:LIKES]-() }} AS total_likes,
     EXISTS {{ (v)-[:VIEWED]->(p) }} AS already_seen,
     duration.inSeconds(p.created_at, datetime()).seconds / 86400.0 AS age_days
WITH v, a, p, liked_by_followed, liked_by_friends, matching_topics, similar_users_signal,
     total_likes, already_seen,
     2.0 * liked_by_followed + 2.0 * liked_by_friends + 1.5 * matching_topics
     + 3.0 * similar_users_signal + 0.5 * log10(total_likes + 1)
     + 2.0 / (1.0 + age_days / 7.0)
     - CASE WHEN already_seen THEN 1.5 ELSE 0.0 END AS score
RETURN {POST_SUMMARY}, round(score, 3) AS score,
       {{liked_by_followed: liked_by_followed, liked_by_friends: liked_by_friends,
        matching_topics: matching_topics, similar_users_signal: round(similar_users_signal, 3),
        already_seen: already_seen}} AS because
ORDER BY score DESC
LIMIT $limit
"""


def recommend_content(graph: Graph, user_id: str, limit: int = 10) -> list[dict]:
    require_users(graph, user_id)
    return graph.read(RECOMMEND_CONTENT, user_id=user_id, limit=limit)


def recommend_content_spec_example(graph: Graph, user_id: str, limit: int = 10) -> list[dict]:
    """A consulta literal do enunciado, para comparação com a versão pontuada."""
    require_users(graph, user_id)
    return graph.read(SPEC_EXAMPLE, user_id=user_id, limit=limit)


# ---------------------------------------------------------------------------
# Eventos e anúncios
# ---------------------------------------------------------------------------

def recommend_events(graph: Graph, user_id: str, limit: int = 10) -> list[dict]:
    require_users(graph, user_id)
    return graph.read(
        """
        MATCH (v:User {id: $user_id})
        CALL (v) {
          MATCH (v)-[:MEMBER_OF]->(:Community)-[:HOSTS]->(e:Event) RETURN e
          UNION
          MATCH (v)-[:FRIEND_OF]-(:User)-[:ATTENDS]->(e:Event) RETURN e
          UNION
          MATCH (v)-[:INTERESTED_IN]->(:Topic)<-[:HAS_TOPIC]-(e:Event) RETURN e
        }
        WITH v, e
        WHERE e.starts_at >= datetime()
          AND NOT EXISTS { (v)-[:ATTENDS]->(e) }
          AND (NOT EXISTS { (e)<-[:HOSTS]-(:Community {visibility: 'private'}) }
               OR EXISTS { (e)<-[:HOSTS]-(:Community)<-[:MEMBER_OF]-(v) })
        WITH e,
             COUNT { (v)-[:FRIEND_OF]-(:User)-[:ATTENDS]->(e) } AS friends_going,
             EXISTS { (v)-[:MEMBER_OF]->(:Community)-[:HOSTS]->(e) } AS from_your_community,
             COUNT { (v)-[:INTERESTED_IN]->(:Topic)<-[:HAS_TOPIC]-(e) } AS matching_topics
        WITH e, friends_going, from_your_community, matching_topics,
             2.0 * friends_going + 1.5 * matching_topics
             + CASE WHEN from_your_community THEN 3.0 ELSE 0.0 END AS score
        RETURN e {.id, .title, .mode, .starts_at} AS event, round(score, 3) AS score,
               {friends_going: friends_going, from_your_community: from_your_community,
                matching_topics: matching_topics} AS because
        ORDER BY score DESC, e.starts_at
        LIMIT $limit
        """,
        user_id=user_id, limit=limit,
    )


def recommend_ads(graph: Graph, user_id: str, limit: int = 3) -> list[dict]:
    """Anúncios ativos segmentados pelos interesses e pela localização do usuário."""
    require_users(graph, user_id)
    return graph.read(
        """
        MATCH (v:User {id: $user_id})
        MATCH (ad:Advertisement {active: true})-[:TARGETS]->(target)
        WHERE EXISTS { (v)-[:INTERESTED_IN]->(target) } OR EXISTS { (v)-[:LOCATED_IN]->(target) }
        WITH v, ad, count(DISTINCT target) AS matches
        OPTIONAL MATCH (v)-[seen:VIEWED]->(ad)
        WITH ad, matches, coalesce(seen.count, 0) AS impressions
        RETURN ad {.id, .advertiser, .title, .text, .url} AS ad,
               round(matches - 0.2 * impressions, 3) AS score,
               {matching_targets: matches, previous_impressions: impressions} AS because
        ORDER BY score DESC
        LIMIT $limit
        """,
        user_id=user_id, limit=limit,
    )


# ---------------------------------------------------------------------------
# Similaridade entre usuários (SIMILAR_TO) e recomendações materializadas (RECOMMENDED)
# ---------------------------------------------------------------------------

COMPUTE_SIMILARITY = """
MATCH (v:User) WHERE $user_id IS NULL OR v.id = $user_id
OPTIONAL MATCH (v)-[old:SIMILAR_TO]->(:User)
DELETE old
WITH DISTINCT v
CALL (v) {
  MATCH (v)-[:LIKES|INTERESTED_IN]->(x)<-[:LIKES|INTERESTED_IN]-(u:User)
  WHERE u <> v AND NOT EXISTS { (v)-[:BLOCKED]-(u) }
  WITH u, count(DISTINCT x) AS shared
  WITH u, shared,
       COUNT { (v)-[:LIKES|INTERESTED_IN]->() } AS v_items,
       COUNT { (u)-[:LIKES|INTERESTED_IN]->() } AS u_items
  WITH u, shared, toFloat(shared) / (v_items + u_items - shared) AS jaccard
  WHERE jaccard >= $threshold
  RETURN u, shared, jaccard
  ORDER BY jaccard DESC
  LIMIT $top_k
}
MERGE (v)-[s:SIMILAR_TO]->(u)
SET s.score = jaccard, s.shared_items = shared,
    s.method = 'jaccard(likes+interests)', s.computed_at = datetime()
RETURN count(s) AS relationships
"""


def compute_user_similarity(graph: Graph, user_id: str | None = None, top_k: int = 10,
                            threshold: float = 0.05) -> int:
    """Calcula o índice de Jaccard entre usuários (curtidas + interesses) e grava os
    `top_k` vizinhos de cada usuário como (:User)-[:SIMILAR_TO {score}]->(:User)."""
    if user_id:
        require_users(graph, user_id)
    row = graph.write_one(COMPUTE_SIMILARITY, user_id=user_id, top_k=top_k, threshold=threshold)
    return row["relationships"] if row else 0


def similar_users(graph: Graph, user_id: str, limit: int = 10) -> list[dict]:
    require_users(graph, user_id)
    return graph.read(
        f"""
        MATCH (:User {{id: $user_id}})-[s:SIMILAR_TO]->(u:User)
        RETURN {USER_CARD} AS user, round(s.score, 3) AS score, s.shared_items AS shared_items,
               s.computed_at AS computed_at
        ORDER BY s.score DESC LIMIT $limit
        """,
        user_id=user_id, limit=limit,
    )


def materialize(graph: Graph, user_id: str, limit: int = 10) -> dict:
    """Grava as recomendações atuais como (:User)-[:RECOMMENDED {score, reason, algorithm,
    generated_at}]->(alvo), substituindo as anteriores. Assim o app lê recomendações
    pré-calculadas sem refazer as travessias a cada acesso."""
    friends = [{"id": r["user"]["id"], "score": r["score"], "reason": str(r["because"])}
               for r in recommend_friends(graph, user_id, limit)]
    communities = [{"id": r["community"]["id"], "score": r["score"], "reason": str(r["because"])}
                   for r in recommend_communities(graph, user_id, limit)]
    posts = [{"id": r["post"]["id"], "score": r["score"], "reason": str(r["because"])}
             for r in recommend_content(graph, user_id, limit)]
    graph.write(
        """
        MATCH (v:User {id: $user_id})
        OPTIONAL MATCH (v)-[old:RECOMMENDED]->()
        DELETE old
        WITH DISTINCT v
        CALL (v) {
          UNWIND $friends AS rec MATCH (t:User {id: rec.id})
          CREATE (v)-[:RECOMMENDED {score: rec.score, reason: rec.reason,
                                   algorithm: 'friends-v1', generated_at: datetime()}]->(t)
        }
        CALL (v) {
          UNWIND $communities AS rec MATCH (t:Community {id: rec.id})
          CREATE (v)-[:RECOMMENDED {score: rec.score, reason: rec.reason,
                                   algorithm: 'communities-v1', generated_at: datetime()}]->(t)
        }
        CALL (v) {
          UNWIND $posts AS rec MATCH (t:Post {id: rec.id})
          CREATE (v)-[:RECOMMENDED {score: rec.score, reason: rec.reason,
                                   algorithm: 'content-v1', generated_at: datetime()}]->(t)
        }
        """,
        user_id=user_id, friends=friends, communities=communities, posts=posts,
    )
    return {"friends": len(friends), "communities": len(communities), "posts": len(posts)}


def stored_recommendations(graph: Graph, user_id: str) -> list[dict]:
    require_users(graph, user_id)
    return graph.read(
        """
        MATCH (:User {id: $user_id})-[r:RECOMMENDED]->(t)
        RETURN labels(t)[0] AS type, t.id AS id,
               coalesce(t.username, t.name, left(t.text, 80)) AS label,
               r.score AS score, r.algorithm AS algorithm, r.generated_at AS generated_at
        ORDER BY type, score DESC
        """,
        user_id=user_id,
    )
