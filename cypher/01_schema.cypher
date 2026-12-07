// =====================================================================
// X4Good - schema do grafo (constraints e índices)
// Idempotente: pode ser executado várias vezes. A aplicação aplica este
// arquivo na inicialização (x4good/db.py -> Graph.apply_schema).
// =====================================================================

// --- Identificador único (UUID) em cada tipo de nó ---------------------
CREATE CONSTRAINT user_id IF NOT EXISTS FOR (n:User) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT post_id IF NOT EXISTS FOR (n:Post) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT comment_id IF NOT EXISTS FOR (n:Comment) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT community_id IF NOT EXISTS FOR (n:Community) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT topic_id IF NOT EXISTS FOR (n:Topic) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT hashtag_id IF NOT EXISTS FOR (n:Hashtag) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT event_id IF NOT EXISTS FOR (n:Event) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT device_id IF NOT EXISTS FOR (n:Device) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT location_id IF NOT EXISTS FOR (n:Location) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT media_id IF NOT EXISTS FOR (n:Media) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT advertisement_id IF NOT EXISTS FOR (n:Advertisement) REQUIRE n.id IS UNIQUE;

// --- Chaves naturais ----------------------------------------------------
CREATE CONSTRAINT user_username IF NOT EXISTS FOR (n:User) REQUIRE n.username IS UNIQUE;
CREATE CONSTRAINT user_email IF NOT EXISTS FOR (n:User) REQUIRE n.email IS UNIQUE;
CREATE CONSTRAINT topic_name IF NOT EXISTS FOR (n:Topic) REQUIRE n.name IS UNIQUE;
CREATE CONSTRAINT hashtag_name IF NOT EXISTS FOR (n:Hashtag) REQUIRE n.name IS UNIQUE;
CREATE CONSTRAINT community_name IF NOT EXISTS FOR (n:Community) REQUIRE n.name IS UNIQUE;

// --- Índices para ordenação e filtros frequentes ---------------------------
CREATE INDEX post_created_at IF NOT EXISTS FOR (n:Post) ON (n.created_at);
CREATE INDEX post_visibility IF NOT EXISTS FOR (n:Post) ON (n.visibility);
CREATE INDEX event_starts_at IF NOT EXISTS FOR (n:Event) ON (n.starts_at);
CREATE INDEX ad_active IF NOT EXISTS FOR (n:Advertisement) ON (n.active);

// --- Índices de relacionamento (consultas temporais) -----------------------
CREATE INDEX likes_timestamp IF NOT EXISTS FOR ()-[r:LIKES]-() ON (r.timestamp);
CREATE INDEX viewed_timestamp IF NOT EXISTS FOR ()-[r:VIEWED]-() ON (r.timestamp);

// --- Busca textual ---------------------------------------------------------
CREATE FULLTEXT INDEX post_text IF NOT EXISTS FOR (n:Post) ON EACH [n.text];
CREATE FULLTEXT INDEX user_search IF NOT EXISTS FOR (n:User) ON EACH [n.name, n.username, n.bio];

// --- Índice vetorial (integração com IA: busca semântica de posts) --------
CREATE VECTOR INDEX post_embedding IF NOT EXISTS
FOR (n:Post) ON (n.embedding)
OPTIONS {indexConfig: {`vector.dimensions`: 128, `vector.similarity_function`: 'cosine'}};
