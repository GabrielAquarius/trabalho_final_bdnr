"""Fragmentos Cypher reutilizados pelas consultas.

Os fragmentos usam nomes de variável fixos, documentados em cada um, e são
concatenados às consultas (nunca recebem dados do usuário: estes vão sempre
como parâmetros).
"""

# Pode o espectador `v` (pode ser null = anônimo) ver o post `p` do autor `a`?
# Regras de privacidade:
#   * bloqueio em qualquer direção esconde tudo;
#   * o autor sempre vê o próprio post;
#   * visibility: public | followers (quem segue o autor) | friends | private;
#   * post publicado numa comunidade privada só é visível para os membros.
CAN_SEE_POST = """
(
  (v IS NULL OR NOT EXISTS { (v)-[:BLOCKED]-(a) })
  AND (
    (v IS NOT NULL AND a = v)
    OR p.visibility = 'public'
    OR (v IS NOT NULL AND p.visibility = 'followers' AND EXISTS { (v)-[:FOLLOWS]->(a) })
    OR (v IS NOT NULL AND p.visibility = 'friends' AND EXISTS { (v)-[:FRIEND_OF]-(a) })
  )
  AND (
    NOT EXISTS { (p)-[:POSTED_IN]->(:Community {visibility: 'private'}) }
    OR (v IS NOT NULL AND EXISTS { (p)-[:POSTED_IN]->(:Community)<-[:MEMBER_OF]-(v) })
  )
)
"""

# `v` silenciou `a` e o silêncio ainda vale?
IS_MUTED = """
EXISTS { (v)-[m:MUTED]->(a) WHERE m.until IS NULL OR m.until > datetime() }
"""

# Projeção padrão de um post `p` do autor `a`.
POST_SUMMARY = """
p {.id, .text, .visibility, .created_at, .updated_at} AS post,
a {.id, .username, .name} AS author,
COUNT { (p)<-[:LIKES]-() } AS likes,
COUNT { (p)<-[:REPLY_TO*1..]-(:Comment) } AS comments,
COUNT { (p)<-[:SHARES]-() } AS shares,
[(p)-[:HAS_TOPIC]->(t:Topic) | t.name] AS topics,
[(p)-[:HAS_HASHTAG]->(h:Hashtag) | h.name] AS hashtags,
[(p)-[hm:HAS_MEDIA]->(m:Media) | m {.id, .type, .url, .alt_text, position: hm.position}] AS media,
[(p)-[:POSTED_IN]->(c:Community) | c {.id, .name}][0] AS community
"""

# Perfil público mínimo de um usuário `u`.
USER_CARD = "u {.id, .username, .name, .avatar_url}"

# Vincula tópicos ($topics) e hashtags ($hashtags) a um nó `n` (Post, Community, Event...).
TAG_NODE = """
CALL (n) {
  UNWIND $topics AS topic_name
  MERGE (t:Topic {name: toLower(trim(topic_name))})
    ON CREATE SET t.id = randomUUID(), t.created_at = datetime()
  MERGE (n)-[:HAS_TOPIC]->(t)
}
CALL (n) {
  UNWIND $hashtags AS tag
  MERGE (h:Hashtag {name: toLower(trim(tag))})
    ON CREATE SET h.id = randomUUID(), h.created_at = datetime()
  MERGE (n)-[r:HAS_HASHTAG]->(h)
    ON CREATE SET r.timestamp = datetime()
}
"""
