// =====================================================================
// X4Good - consultas Cypher dos requisitos funcionais
//
// Para rodar no Neo4j Browser (http://localhost:7474), depois do seed
// (python -m scripts.seed --reset) e do schema (cypher/01_schema.cypher).
// O editor executa o arquivo inteiro (comandos separados por ";") ou cada
// consulta selecionada. As consultas são idempotentes onde faz sentido
// (MERGE), para poderem ser executadas mais de uma vez.
//
// Parâmetros usados nas consultas:
// =====================================================================
:param username => 'ana';
:param new_username => 'joao_demo';
:param other_username => 'maria_demo';
:param topic => 'bancos de dados';
:param hashtag => 'neo4j';

// =====================================================================
// 3.1 GERENCIAMENTO DE USUÁRIOS
// =====================================================================

// --- Cadastro de usuário (com interesses e localização) ----------------
MERGE (u:User {username: $new_username})
  ON CREATE SET u.id = randomUUID(), u.name = 'João Demo', u.email = 'joao_demo@example.com',
                u.bio = 'Usuário criado pelo script de consultas', u.visibility = 'public',
                u.language = 'pt-BR', u.created_at = datetime(), u.updated_at = datetime()
WITH u
UNWIND ['bancos de dados', 'música'] AS topic_name
MERGE (t:Topic {name: topic_name}) ON CREATE SET t.id = randomUUID(), t.created_at = datetime()
MERGE (u)-[:INTERESTED_IN {since: datetime()}]->(t)
WITH DISTINCT u
MATCH (l:Location {name: 'Fortaleza'})
MERGE (u)-[:LOCATED_IN {since: datetime()}]->(l)
RETURN u.id, u.username;

MERGE (u:User {username: $other_username})
  ON CREATE SET u.id = randomUUID(), u.name = 'Maria Demo', u.email = 'maria_demo@example.com',
                u.visibility = 'friends', u.created_at = datetime(), u.updated_at = datetime()
RETURN u.id, u.username;

// --- Gerenciamento de perfil: atualizar ---------------------------------
MATCH (u:User {username: $new_username})
SET u += {bio: 'Estudando grafos na UFC', avatar_url: 'https://cdn.example.com/joao.png'},
    u.updated_at = datetime()
RETURN u {.username, .name, .bio, .visibility};

// --- Perfil com estatísticas -------------------------------------------
MATCH (u:User {username: $username})
RETURN u {.username, .name, .bio, .visibility} AS perfil,
       COUNT { (u)<-[:FOLLOWS]-() } AS seguidores,
       COUNT { (u)-[:FOLLOWS]->() } AS seguindo,
       COUNT { (u)-[:FRIEND_OF]-() } AS amigos,
       COUNT { (u)-[:POSTED]->(:Post) } AS posts,
       [(u)-[:INTERESTED_IN]->(t:Topic) | t.name] AS interesses;

// --- Seguir (FOLLOWS), respeitando bloqueios -----------------------------
MATCH (a:User {username: $new_username}), (b:User {username: $username})
WHERE NOT EXISTS { (a)-[:BLOCKED]-(b) }
MERGE (a)-[r:FOLLOWS]->(b) ON CREATE SET r.since = datetime(), r.notifications = true
RETURN a.username, type(r), b.username, r.since;

// --- Amizade mútua: pedido (FRIEND_REQUEST) e aceite (vira FRIEND_OF) -------
MATCH (a:User {username: $new_username}), (b:User {username: $other_username})
WHERE NOT EXISTS { (a)-[:BLOCKED]-(b) } AND NOT EXISTS { (a)-[:FRIEND_OF]-(b) }
MERGE (a)-[r:FRIEND_REQUEST]->(b) ON CREATE SET r.timestamp = datetime()
RETURN 'pedido enviado' AS status;

MATCH (b:User {username: $other_username})<-[pending:FRIEND_REQUEST]-(a:User {username: $new_username})
DELETE pending
MERGE (a)-[f:FRIEND_OF]-(b) ON CREATE SET f.since = datetime()
RETURN 'amizade aceita' AS status;

// --- Amigos de um usuário (FRIEND_OF é consultado sem direção) ---------
MATCH (:User {username: $new_username})-[f:FRIEND_OF]-(amigo:User)
RETURN amigo.username, f.since;

// --- Silenciar por 7 dias (MUTED com validade) ------------------------------
MATCH (a:User {username: $new_username}), (b:User {username: $other_username})
MERGE (a)-[m:MUTED]->(b)
SET m.since = datetime(), m.until = datetime() + duration({days: 7})
RETURN m.since, m.until;

MATCH (:User {username: $new_username})-[m:MUTED]->(:User {username: $other_username})
DELETE m;

// --- Bloquear (BLOCKED): desfaz seguimentos, amizade e pedidos nos dois sentidos -
MATCH (a:User {username: $other_username}), (b:User {username: $new_username})
OPTIONAL MATCH (a)-[r:FOLLOWS|FRIEND_OF|FRIEND_REQUEST]-(b)
DELETE r
WITH DISTINCT a, b
MERGE (a)-[bl:BLOCKED]->(b) ON CREATE SET bl.since = datetime(), bl.reason = 'demonstração'
RETURN a.username, 'bloqueou', b.username;

// desbloquear
MATCH (:User {username: $other_username})-[bl:BLOCKED]->(:User {username: $new_username})
DELETE bl;

// --- Dispositivo usado pelo usuário (USES_DEVICE) ---------------------------
MATCH (u:User {username: $new_username})
MERGE (u)-[r:USES_DEVICE]->(d:Device {model: 'Quest 3', type: 'vr_headset'})
  ON CREATE SET d.id = randomUUID(), d.os = 'Horizon OS', d.created_at = datetime(),
                r.since = datetime()
SET r.last_seen = datetime()
RETURN u.username, d.type, d.model;

// =====================================================================
// 3.2 GERENCIAMENTO DE CONTEÚDO
// =====================================================================

// --- Criação de conteúdo com marcação (tópico, hashtags, mídia, usuário marcado)
MATCH (a:User {username: $new_username}), (marcado:User {username: $username})
MERGE (a)-[:POSTED]->(p:Post {text: 'Modelando uma rede social em #neo4j com #cypher'})
  ON CREATE SET p.id = randomUUID(), p.visibility = 'public', p.language = 'pt-BR',
                p.created_at = datetime(), p.updated_at = datetime()
MERGE (t:Topic {name: $topic}) ON CREATE SET t.id = randomUUID()
MERGE (p)-[:HAS_TOPIC]->(t)
FOREACH (tag IN ['neo4j', 'cypher'] |
  MERGE (h:Hashtag {name: tag}) ON CREATE SET h.id = randomUUID(), h.created_at = datetime()
  MERGE (p)-[:HAS_HASHTAG {timestamp: datetime()}]->(h))
MERGE (p)-[:HAS_MEDIA {position: 0}]->(m:Media {url: 'https://cdn.example.com/diagrama.png'})
  ON CREATE SET m.id = randomUUID(), m.type = 'image', m.alt_text = 'diagrama do grafo'
MERGE (marcado)-[tg:TAGGED_IN]->(p) ON CREATE SET tg.timestamp = datetime(), tg.tagged_by = a.id
RETURN p.id, p.text;

// --- Curtida com reação (LIKES com propriedades temporais e contextuais) ------
MATCH (u:User {username: $username}), (:User {username: $new_username})-[:POSTED]->(p:Post)
MERGE (u)-[r:LIKES]->(p) ON CREATE SET r.timestamp = datetime()
SET r.reaction = 'love'
RETURN u.username, r.reaction, r.timestamp, p.text;

// --- Comentário: (:User)-[:POSTED]->(:Comment)-[:REPLY_TO]->(:Post) + atalho COMMENTS_ON
MATCH (u:User {username: $username}), (:User {username: $new_username})-[:POSTED]->(p:Post)
CREATE (c:Comment {id: randomUUID(), text: 'Ótimo exemplo!', created_at: datetime()})
CREATE (u)-[:POSTED {timestamp: datetime()}]->(c)
CREATE (c)-[:REPLY_TO]->(p)
CREATE (u)-[:COMMENTS_ON {timestamp: datetime(), comment_id: c.id}]->(p)
RETURN c.text;

// --- Comentários de um post (inclui respostas a comentários) ----------------
MATCH (:User {username: $new_username})-[:POSTED]->(p:Post)
MATCH (p)<-[:REPLY_TO*1..]-(c:Comment)<-[:POSTED]-(autor:User)
RETURN autor.username, c.text, c.created_at ORDER BY c.created_at;

// --- Compartilhamento (SHARES): só posts públicos de outros usuários -----------
MATCH (u:User {username: $username}), (a:User {username: $new_username})-[:POSTED]->(p:Post)
WHERE p.visibility = 'public' AND u <> a
CREATE (u)-[s:SHARES {timestamp: datetime(), comment: 'Recomendo!', visibility: 'public'}]->(p)
RETURN u.username, 'compartilhou', p.text;

// --- Visualização (VIEWED agregado por par usuário/post) -------------------
MATCH (u:User {username: $other_username}), (:User {username: $new_username})-[:POSTED]->(p:Post)
MERGE (u)-[r:VIEWED]->(p)
  ON CREATE SET r.first_at = datetime(), r.count = 0, r.total_seconds = 0.0
SET r.count = r.count + 1, r.total_seconds = r.total_seconds + 12.5,
    r.timestamp = datetime(), r.source = 'feed'
RETURN r.count, r.total_seconds;

// --- Engajamento de um post ------------------------------------------------
MATCH (a:User {username: $new_username})-[:POSTED]->(p:Post)
RETURN p.text,
       COUNT { (p)<-[:LIKES]-() } AS curtidas,
       COUNT { (p)<-[:REPLY_TO*1..]-(:Comment) } AS comentarios,
       COUNT { (p)<-[:SHARES]-() } AS compartilhamentos,
       COUNT { (p)<-[:VIEWED]-() } AS visualizadores,
       [(p)-[:HAS_HASHTAG]->(h) | h.name] AS hashtags,
       [(u:User)-[:TAGGED_IN]->(p) | u.username] AS marcados;

// --- Posts de uma hashtag ---------------------------------------------------
MATCH (:Hashtag {name: $hashtag})<-[:HAS_HASHTAG]-(p:Post)<-[:POSTED]-(a:User)
WHERE p.visibility = 'public'
RETURN a.username, p.text, p.created_at ORDER BY p.created_at DESC LIMIT 10;

// --- Feed com privacidade: seguidos + amigos + comunidades + compartilhamentos,
//     sem bloqueados/silenciados e respeitando a visibilidade de cada post
MATCH (v:User {username: $username})
CALL (v) {
  MATCH (v)-[:FOLLOWS]->(a:User)-[:POSTED]->(p:Post) RETURN a, p, 'seguindo' AS motivo
  UNION
  MATCH (v)-[:FRIEND_OF]-(a:User)-[:POSTED]->(p:Post) RETURN a, p, 'amigo' AS motivo
  UNION
  MATCH (v)-[:MEMBER_OF]->(:Community)<-[:POSTED_IN]-(p:Post)<-[:POSTED]-(a:User)
  RETURN a, p, 'comunidade' AS motivo
  UNION
  MATCH (v)-[:FOLLOWS]->(:User)-[:SHARES]->(p:Post)<-[:POSTED]-(a:User)
  RETURN a, p, 'compartilhado' AS motivo
}
WITH v, a, p, collect(DISTINCT motivo) AS motivos
WHERE NOT EXISTS { (v)-[:BLOCKED]-(a) }
  AND NOT EXISTS { (v)-[m:MUTED]->(a) WHERE m.until IS NULL OR m.until > datetime() }
  AND (a = v OR p.visibility = 'public'
       OR (p.visibility = 'followers' AND EXISTS { (v)-[:FOLLOWS]->(a) })
       OR (p.visibility = 'friends' AND EXISTS { (v)-[:FRIEND_OF]-(a) }))
  AND (NOT EXISTS { (p)-[:POSTED_IN]->(:Community {visibility: 'private'}) }
       OR EXISTS { (p)-[:POSTED_IN]->(:Community)<-[:MEMBER_OF]-(v) })
RETURN a.username AS autor, left(p.text, 60) AS texto, p.visibility, motivos, p.created_at
ORDER BY p.created_at DESC LIMIT 20;

// =====================================================================
// 3.3 SUPORTE AO MECANISMO DE RECOMENDAÇÃO
// =====================================================================

// --- Exemplo do enunciado (o modelo usa LIKES, conforme a tabela 2.2) ----------
MATCH (u:User {username: $username})-[:FOLLOWS]->(:User)-[:LIKES]->(p:Post)
WHERE NOT (u)-[:LIKES]->(p)
RETURN DISTINCT p.text LIMIT 10;

// --- Recomendação de amigos (amigos de amigos, seguidos de seguidos, interesses)
MATCH (v:User {username: $username})
CALL (v) {
  MATCH (v)-[:FRIEND_OF]-(:User)-[:FRIEND_OF]-(u:User) RETURN u
  UNION
  MATCH (v)-[:FOLLOWS]->(:User)-[:FOLLOWS]->(u:User) RETURN u
  UNION
  MATCH (v)<-[:FOLLOWS]-(u:User) RETURN u
  UNION
  MATCH (v)-[:INTERESTED_IN]->(:Topic)<-[:INTERESTED_IN]-(u:User) RETURN u
}
WITH v, u
WHERE u <> v AND u.visibility <> 'private'
  AND NOT EXISTS { (v)-[:FRIEND_OF]-(u) }
  AND NOT EXISTS { (v)-[:BLOCKED]-(u) }
WITH u,
     COUNT { (v)-[:FRIEND_OF]-(:User)-[:FRIEND_OF]-(u) } AS amigos_em_comum,
     COUNT { (v)-[:FOLLOWS]->(:User)-[:FOLLOWS]->(u) } AS seguido_por_quem_voce_segue,
     COUNT { (v)-[:INTERESTED_IN]->(:Topic)<-[:INTERESTED_IN]-(u) } AS interesses_em_comum,
     EXISTS { (v)-[:LOCATED_IN]->(:Location)<-[:LOCATED_IN]-(u) } AS mesma_cidade,
     EXISTS { (u)-[:FOLLOWS]->(v) } AS segue_voce
RETURN u.username, amigos_em_comum, seguido_por_quem_voce_segue, interesses_em_comum,
       mesma_cidade, segue_voce,
       3.0 * amigos_em_comum + 1.5 * seguido_por_quem_voce_segue + interesses_em_comum
       + CASE WHEN mesma_cidade THEN 2 ELSE 0 END + CASE WHEN segue_voce THEN 2 ELSE 0 END AS score
ORDER BY score DESC LIMIT 10;

// --- Recomendação de comunidades -------------------------------------------
MATCH (v:User {username: $username})
CALL (v) {
  MATCH (v)-[:FRIEND_OF]-(:User)-[:MEMBER_OF]->(c:Community) RETURN c
  UNION
  MATCH (v)-[:FOLLOWS]->(:User)-[:MEMBER_OF]->(c:Community) RETURN c
  UNION
  MATCH (v)-[:INTERESTED_IN]->(:Topic)<-[:HAS_TOPIC]-(c:Community) RETURN c
}
WITH v, c
WHERE c.visibility = 'public' AND NOT EXISTS { (v)-[:MEMBER_OF]->(c) }
WITH c,
     COUNT { (v)-[:FRIEND_OF]-(:User)-[:MEMBER_OF]->(c) } AS amigos_membros,
     COUNT { (v)-[:FOLLOWS]->(:User)-[:MEMBER_OF]->(c) } AS seguidos_membros,
     COUNT { (v)-[:INTERESTED_IN]->(:Topic)<-[:HAS_TOPIC]-(c) } AS topicos_em_comum
RETURN c.name, amigos_membros, seguidos_membros, topicos_em_comum,
       2.0 * amigos_membros + seguidos_membros + 1.5 * topicos_em_comum AS score
ORDER BY score DESC LIMIT 10;

// --- Recomendação de conteúdo (pontuada e explicável) ------------------------
MATCH (v:User {username: $username})
CALL (v) {
  MATCH (v)-[:FOLLOWS]->(:User)-[:LIKES]->(p:Post) RETURN p
  UNION
  MATCH (v)-[:FRIEND_OF]-(:User)-[:LIKES]->(p:Post) RETURN p
  UNION
  MATCH (v)-[:INTERESTED_IN]->(:Topic)<-[:HAS_TOPIC]-(p:Post) RETURN p
  UNION
  MATCH (v)-[:SIMILAR_TO]->(:User)-[:LIKES]->(p:Post) RETURN p
}
MATCH (a:User)-[:POSTED]->(p)
WITH v, a, p
WHERE a <> v AND p.visibility = 'public'
  AND NOT EXISTS { (v)-[:LIKES]->(p) }
  AND NOT EXISTS { (v)-[:BLOCKED]-(a) }
  AND NOT EXISTS { (v)-[m:MUTED]->(a) WHERE m.until IS NULL OR m.until > datetime() }
WITH p,
     COUNT { (v)-[:FOLLOWS]->(:User)-[:LIKES]->(p) } AS curtido_por_seguidos,
     COUNT { (v)-[:FRIEND_OF]-(:User)-[:LIKES]->(p) } AS curtido_por_amigos,
     COUNT { (v)-[:INTERESTED_IN]->(:Topic)<-[:HAS_TOPIC]-(p) } AS topicos_de_interesse,
     COUNT { (v)-[:SIMILAR_TO]->(:User)-[:LIKES]->(p) } AS curtido_por_semelhantes,
     duration.inSeconds(p.created_at, datetime()).seconds / 86400.0 AS idade_dias
RETURN left(p.text, 60) AS texto, curtido_por_seguidos, curtido_por_amigos,
       topicos_de_interesse, curtido_por_semelhantes,
       2.0 * curtido_por_seguidos + 2.0 * curtido_por_amigos + 1.5 * topicos_de_interesse
       + 1.0 * curtido_por_semelhantes + 2.0 / (1 + idade_dias / 7) AS score
ORDER BY score DESC LIMIT 10;

// --- Similaridade entre usuários (Jaccard sobre curtidas + interesses) -> SIMILAR_TO
MATCH (v:User {username: $username})
OPTIONAL MATCH (v)-[old:SIMILAR_TO]->(:User)
DELETE old
WITH DISTINCT v
MATCH (v)-[:LIKES|INTERESTED_IN]->(x)<-[:LIKES|INTERESTED_IN]-(u:User)
WHERE u <> v
WITH v, u, count(DISTINCT x) AS em_comum
WITH v, u, em_comum,
     toFloat(em_comum) / (COUNT { (v)-[:LIKES|INTERESTED_IN]->() }
                          + COUNT { (u)-[:LIKES|INTERESTED_IN]->() } - em_comum) AS jaccard
ORDER BY jaccard DESC LIMIT 10
MERGE (v)-[s:SIMILAR_TO]->(u)
SET s.score = jaccard, s.shared_items = em_comum, s.method = 'jaccard(likes+interests)',
    s.computed_at = datetime()
RETURN u.username, round(jaccard, 3) AS jaccard;

// --- Recomendações materializadas (RECOMMENDED) geradas pela aplicação ---------
MATCH (:User {username: $username})-[r:RECOMMENDED]->(alvo)
RETURN labels(alvo)[0] AS tipo, coalesce(alvo.username, alvo.name, left(alvo.text, 40)) AS item,
       r.score, r.algorithm, r.generated_at
ORDER BY tipo, r.score DESC;

// --- Anúncios segmentados por interesse e localização --------------------------
MATCH (v:User {username: $username})
MATCH (ad:Advertisement {active: true})-[:TARGETS]->(alvo)
WHERE EXISTS { (v)-[:INTERESTED_IN]->(alvo) } OR EXISTS { (v)-[:LOCATED_IN]->(alvo) }
RETURN ad.title, ad.advertiser, collect(coalesce(alvo.name, alvo.id)) AS segmentos
ORDER BY size(segmentos) DESC LIMIT 5;

// =====================================================================
// ANÁLISES E DESCOBERTA DE COMUNIDADES
// =====================================================================

// --- Influenciadores (centralidade de grau + engajamento) --------------------
MATCH (u:User)
WITH u, COUNT { (u)<-[:FOLLOWS]-() } AS seguidores,
     COUNT { (u)-[:POSTED]->(:Post)<-[:LIKES]-() } AS curtidas_recebidas
RETURN u.username, seguidores, curtidas_recebidas,
       seguidores + 0.5 * curtidas_recebidas AS influencia
ORDER BY influencia DESC LIMIT 10;

// --- Hashtags em alta nos últimos 7 dias --------------------------------------
MATCH (h:Hashtag)<-[:HAS_HASHTAG]-(p:Post)
WHERE p.created_at >= datetime() - duration({days: 7})
RETURN h.name, count(p) AS posts,
       sum(COUNT { (p)<-[:LIKES]-() }) AS curtidas
ORDER BY posts * 2 + curtidas DESC LIMIT 10;

// --- Graus de separação entre dois usuários ------------------------------------
MATCH (a:User {username: $username}), (b:User {username: $new_username})
MATCH path = shortestPath((a)-[:FOLLOWS|FRIEND_OF*..6]-(b))
RETURN length(path) AS graus, [n IN nodes(path) | n.username] AS caminho;

// --- Usuários num raio de 300 km de Fortaleza (dados geoespaciais) ------------
MATCH (centro:Location {name: 'Fortaleza'}), (u:User)-[:LOCATED_IN]->(l:Location)
WHERE point.distance(centro.coordinates, l.coordinates) <= 300000
RETURN l.name, count(u) AS usuarios,
       round(point.distance(centro.coordinates, l.coordinates) / 1000) AS km
ORDER BY km;

// --- Descoberta de comunidades com Louvain (plugin Graph Data Science) ----------
CALL gds.graph.project('social-demo', 'User', {
  FRIEND_OF: {orientation: 'UNDIRECTED'},
  FOLLOWS: {orientation: 'UNDIRECTED'}
}) YIELD graphName, nodeCount, relationshipCount
RETURN graphName, nodeCount, relationshipCount;

CALL gds.louvain.stream('social-demo') YIELD nodeId, communityId
WITH communityId, collect(gds.util.asNode(nodeId).username) AS membros
WHERE size(membros) > 1
RETURN communityId, size(membros) AS tamanho, membros[0..8] AS alguns_membros
ORDER BY tamanho DESC;

CALL gds.graph.drop('social-demo') YIELD graphName RETURN graphName;

// =====================================================================
// INTEGRAÇÃO COM IA: posts semelhantes pelo índice vetorial
// =====================================================================
MATCH (p:Post)-[:HAS_HASHTAG]->(:Hashtag {name: $hashtag})
WHERE p.embedding IS NOT NULL  // posts criados pela aplicação recebem o embedding
WITH p LIMIT 1
CALL db.index.vector.queryNodes('post_embedding', 6, p.embedding) YIELD node, score
WHERE node <> p
RETURN left(p.text, 50) AS origem, left(node.text, 50) AS semelhante, round(score, 3) AS similaridade;

// =====================================================================
// 4. EXEMPLOS GENÉRICOS DO ENUNCIADO
// =====================================================================
MATCH (a:User)-[:FOLLOWS]->(b:User) RETURN a.username, b.username LIMIT 5;
MATCH (u:User)-[:POSTED]->(p:Post) RETURN u.username, left(p.text, 40) LIMIT 5;
MATCH (u:User)-[:LIKES]->(p:Post) RETURN u.username, left(p.text, 40) LIMIT 5;
MATCH (u:User)-[:MEMBER_OF]->(c:Community) RETURN u.username, c.name LIMIT 5;
MATCH (p:Post)-[:HAS_TOPIC]->(t:Topic) RETURN left(p.text, 40), t.name LIMIT 5;
MATCH (u:User)-[:USES_DEVICE]->(d:Device) RETURN u.username, d.type, d.model LIMIT 5;
MATCH (u:User)-[:LOCATED_IN]->(l:Location) RETURN u.username, l.name LIMIT 5;

// --- Extensibilidade: um tipo de nó novo, sem alterar o esquema existente ------
MERGE (i:VirtualItem {name: 'Espada Lendária'})
  ON CREATE SET i.id = randomUUID(), i.rarity = 'epic', i.created_at = datetime()
WITH i
MATCH (u:User {username: $new_username})
MERGE (u)-[o:OWNS]->(i) ON CREATE SET o.timestamp = datetime(), o.price = 10
RETURN u.username, type(o), i.name;
