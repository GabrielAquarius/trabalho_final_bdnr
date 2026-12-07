# X4Good: plataforma de mídia social sobre banco de dados em grafo

Trabalho final de Banco de Dados Não-Relacionais (UFC). Implementa a
*Especificação de Requisitos para uma Plataforma de Mídia Social* com:

- **Neo4j 5.26** como banco de dados em grafo (com o plugin Graph Data Science);
- **Python** com o driver oficial `neo4j` e uma API REST em **FastAPI**;
- requisitos funcionais escritos em **Cypher** (`x4good/repositories/*.py` e `cypher/02_consultas.cypher`).

## Como executar

Pré-requisitos: Docker Desktop e a `.venv` do projeto (Python 3.11+).

```powershell
# 1. Configuração (o .env não vai para o Git)
copy .env.example .env          # ajuste NEO4J_PASSWORD se quiser

# 2. Dependências
.venv\Scripts\python -m pip install -r requirements.txt

# 3. Neo4j (Browser em http://localhost:7474, usuário neo4j / senha do .env)
docker compose up -d neo4j

# 4. Dados fictícios (80 usuários, 300 posts, comunidades, eventos, interações...)
.venv\Scripts\python -m scripts.seed --reset

# 5. API (documentação interativa em http://localhost:8000/docs)
.venv\Scripts\python -m uvicorn x4good.api.main:app --reload
```

A aplicação aplica o schema (`cypher/01_schema.cypher`) automaticamente ao iniciar.
Na API, o usuário que executa uma ação vai no cabeçalho `X-User-Id` (autenticação
está fora do escopo). O seed sempre cria a usuária `ana`, e
`GET /users/by-username/ana` devolve o id dela.

### Consultas no Neo4j Browser

`cypher/02_consultas.cypher` reúne as consultas de todos os requisitos com
parâmetros (`:param`), pronto para colar no Neo4j Browser depois do seed.

### Testes

Os testes usam um segundo Neo4j, descartável (dados em memória), na porta 7688:

```powershell
docker compose --profile test up -d neo4j-test
.venv\Scripts\python -m pytest
```

São 37 testes cobrindo cadastro e perfis, relacionamentos (seguir, amizade mútua,
bloqueio, silêncio), conteúdo (criação, marcação, curtidas, comentários,
compartilhamentos, visualizações), as regras de privacidade, as recomendações, as
análises, a integração com IA, o esquema extensível e a execução do arquivo
`02_consultas.cypher` inteiro.

## Estrutura

```
cypher/
  01_schema.cypher        constraints e índices (aplicado pela aplicação)
  02_consultas.cypher     consultas avulsas para o Neo4j Browser
x4good/
  db.py                   driver, leitura/escrita, aplicação do schema
  embeddings.py           embeddings de texto (integração com IA)
  models.py               validação das entradas da API (Pydantic)
  repositories/           consultas Cypher, um módulo por requisito
    users.py              RF 3.1 usuários, perfis e relacionamentos
    content.py            RF 3.2 conteúdo, interações e feed
    recommendations.py    RF 3.3 recomendações, SIMILAR_TO e RECOMMENDED
    communities.py        comunidades e eventos
    catalog.py            tópicos, hashtags, localizações e anúncios
    analytics.py          influenciadores, tendências, separação, Louvain
    ai.py                 busca semântica, posts semelhantes, contexto para LLM
    graph.py              novos tipos de nó/relacionamento sem redesenho
    _cypher.py            fragmentos compartilhados (regra de privacidade)
  api/                    FastAPI: main.py, deps.py e routers/
scripts/seed.py           gerador de dados fictícios (determinístico)
tests/                    pytest contra o Neo4j de testes
```

## Modelo de dados em grafo

```mermaid
graph LR
  User -- FOLLOWS / FRIEND_OF / FRIEND_REQUEST / BLOCKED / MUTED / SIMILAR_TO --> User
  User -- POSTED --> Post
  User -- POSTED --> Comment
  User -- LIKES / SHARES / VIEWED / COMMENTS_ON --> Post
  User -- TAGGED_IN --> Post
  Comment -- REPLY_TO --> Post
  Comment -- REPLY_TO --> Comment
  User -- MEMBER_OF --> Community
  User -- INTERESTED_IN --> Topic
  User -- USES_DEVICE --> Device
  User -- LOCATED_IN --> Location
  User -- ORGANIZES / ATTENDS --> Event
  User -- RECOMMENDED --> Post & User & Community
  User -- VIEWED --> Advertisement
  Post -- HAS_TOPIC --> Topic
  Post -- HAS_HASHTAG --> Hashtag
  Post -- HAS_MEDIA --> Media
  Post -- POSTED_IN --> Community
  Post -- LOCATED_IN --> Location
  Post -- SIMILAR_TO --> Post
  Community -- HAS_TOPIC --> Topic
  Community -- HOSTS --> Event
  Event -- HAS_TOPIC --> Topic
  Advertisement -- TARGETS --> Topic & Location
```

### Nós (seção 2.1)

Todo nó tem `id` (UUID, com constraint de unicidade por rótulo) e `created_at`.

| Rótulo | Propriedades principais |
|---|---|
| `User` | `username` (único), `email` (único), `name`, `bio`, `avatar_url`, `birth_date`, `language`, `visibility` (`public`/`friends`/`private`), `updated_at`, `cluster_id` (Louvain) |
| `Post` | `text`, `visibility` (`public`/`followers`/`friends`/`private`), `language`, `embedding` (vetor de 128 dimensões), `updated_at` |
| `Comment` | `text` |
| `Community` | `name` (único), `description`, `visibility` (`public`/`private`) |
| `Topic` | `name` (único) |
| `Hashtag` | `name` (único, minúsculo, sem `#`) |
| `Event` | `title`, `description`, `mode` (`online`/`virtual`), `url`, `starts_at`, `ends_at` |
| `Device` | `type` (`mobile`, `desktop`, `tablet`, `vr_headset`...), `os`, `model` |
| `Location` | `name`, `city`, `country`, `coordinates` (`point` geográfico) |
| `Media` | `type` (`image`, `video`, `audio`, `gif`, `3d`), `url`, `alt_text` |
| `Advertisement` | `advertiser`, `title`, `text`, `url`, `budget`, `active` |

**Novos tipos sem redesenho:** o grafo de propriedades não exige esquema prévio.
`POST /graph/nodes/{Rotulo}` cria um nó de qualquer tipo novo (ex.: `VirtualItem`)
seguindo as mesmas convenções (`id` com constraint criada na hora, `created_at`), e
`POST /graph/relationships` liga quaisquer dois nós com um tipo novo (ex.: `OWNS`).
Rótulos e tipos são validados por expressão regular antes de entrar na consulta,
porque o Cypher não aceita rótulos como parâmetro.

### Relacionamentos (seção 2.2)

Todos são direcionados e têm propriedades temporais (`timestamp`/`since`) e,
quando faz sentido, contextuais:

| Relacionamento | De → Para | Propriedades |
|---|---|---|
| `FOLLOWS` | User → User | `since`, `notifications` |
| `FRIEND_OF` | User → User | `since` |
| `LIKES` | User → Post | `timestamp`, `reaction` (`like`, `love`, `haha`, `wow`, `sad`, `angry`, `support`), `device_id` |
| `SHARES` | User → Post | `timestamp`, `comment`, `visibility` |
| `COMMENTS_ON` | User → Post | `timestamp`, `comment_id` |
| `POSTED` | User → Post / Comment | `timestamp`, `device_id` |
| `MEMBER_OF` | User → Community | `since`, `role` (`owner`/`admin`/`member`), `invited_by` |
| `TAGGED_IN` | User → Post | `timestamp`, `tagged_by` |
| `BLOCKED` | User → User | `since`, `reason` |
| `MUTED` | User → User | `since`, `until` (opcional: silêncio com validade) |
| `VIEWED` | User → Post / Advertisement | `first_at`, `timestamp`, `count`, `total_seconds`, `device_id`, `source`, `clicked` (anúncios) |
| `RECOMMENDED` | User → User / Community / Post | `score`, `reason`, `algorithm`, `generated_at` |
| `SIMILAR_TO` | User → User, Post → Post | `score`, `method`, `shared_items`, `computed_at` |
| `HAS_TOPIC`, `USES_DEVICE`, `LOCATED_IN` | conforme a seção 4 do enunciado | `since` / `last_seen` |

Relacionamentos auxiliares: `FRIEND_REQUEST`, `INTERESTED_IN`, `REPLY_TO`,
`POSTED_IN`, `HAS_HASHTAG`, `HAS_MEDIA`, `HOSTS`, `ORGANIZES`, `ATTENDS` e `TARGETS`.

### Decisões de modelagem

- **`LIKES` e não `LIKED`.** A tabela 2.2 define `LIKES`; os exemplos das seções
  3.3 e 4 usam `LIKED`. O modelo segue a tabela, e a consulta de exemplo da seção 3.3
  está implementada literalmente com `LIKES` (`/recommendations/content/spec-example`).
- **Amizade mútua.** `FRIEND_OF` só nasce quando os dois lados pedem (ou um pede e o
  outro aceita) via `FRIEND_REQUEST`. É gravada uma única vez e consultada sem direção
  (`(a)-[:FRIEND_OF]-(b)`), o que evita duplicar a aresta e deixar as duas cópias
  dessincronizadas.
- **Comentário como nó e como aresta.** O comentário é um nó `Comment` (tem texto,
  pode ser respondido e curtido no futuro), ligado por `REPLY_TO` ao post ou ao
  comentário pai. Além disso, cada comentário grava o atalho
  `(:User)-[:COMMENTS_ON {comment_id}]->(:Post)` da tabela 2.2, que as travessias de
  engajamento e recomendação usam sem descer pela árvore de respostas.
- **`VIEWED` agregado.** Uma aresta por par (usuário, conteúdo) com contador, primeira e
  última visualização e tempo total, em vez de uma aresta por evento. Isso limita o
  crescimento do grafo e preserva o sinal útil para recomendação.
- **Bloqueio desfaz vínculos.** `BLOCKED` remove `FOLLOWS`, `FRIEND_OF` e
  `FRIEND_REQUEST` nos dois sentidos e impede que eles sejam recriados.
- **Recomendações materializadas.** As recomendações são calculadas por travessia na
  hora e também podem ser gravadas como `RECOMMENDED` (job em lote). `SIMILAR_TO` é
  calculado pelo índice de Jaccard entre os conjuntos de curtidas e interesses, e guarda
  os *k* vizinhos mais próximos de cada usuário.

### Privacidade

A regra de visibilidade fica num único fragmento Cypher (`CAN_SEE_POST` em
`x4good/repositories/_cypher.py`), reutilizado por todas as leituras de posts: feed,
perfil, hashtag, busca, recomendações e busca semântica. Um espectador vê um post se:

1. não há `BLOCKED` entre ele e o autor, em nenhuma direção;
2. ele é o autor, ou o post é `public`, ou é `followers` e ele segue o autor, ou é
   `friends` e eles são amigos;
3. o post não está numa comunidade privada, ou ele é membro dela.

Além disso: posts não visíveis respondem 404 (não revelam que existem), perfis
`friends`/`private` mostram só o cartão público, e-mail e data de nascimento só
aparecem para o próprio usuário, só posts públicos podem ser compartilhados e o feed
esconde autores silenciados enquanto `MUTED.until` não vence.

### Índices e constraints

Constraints de unicidade em `id` para todos os rótulos e em `User.username`,
`User.email`, `Topic.name`, `Hashtag.name` e `Community.name`; índices em
`Post.created_at`, `Post.visibility`, `Event.starts_at`, `Advertisement.active` e nos
`timestamp` de `LIKES`/`VIEWED`; índices full-text em `Post.text` e
`User(name, username, bio)`; e um índice vetorial (cosseno, 128 dimensões) em
`Post.embedding`.

## Requisitos funcionais

| Requisito | Onde | Endpoints principais |
|---|---|---|
| 3.1 Cadastro de usuários | `users.create_user` | `POST /users` |
| 3.1 Perfis | `users.get_user`, `update_profile`, `delete_user`, `set_interests`, `register_device`, `set_location` | `GET/PATCH/DELETE /users/{id}`, `/interests`, `/devices`, `/location` |
| 3.1 Relacionamentos entre usuários | `users.follow`, `request_friendship`, `block`, `mute`, `list_connections` | `PUT/DELETE /users/{id}/follow`, `/friendship`, `/block`, `/mute`; `GET /users/{id}/connections/{tipo}` |
| 3.2 Criação de conteúdo | `content.create_post` | `POST /posts` |
| 3.2 Compartilhamento | `content.share` | `POST /posts/{id}/shares` |
| 3.2 Marcação de conteúdo | `content.tag_post` (tópicos, hashtags e usuários) | `POST /posts/{id}/tags` |
| 3.2 Curtidas, comentários, compartilhamentos, seguimentos | `content.like`, `comment`, `share`, `users.follow` | `/posts/{id}/like`, `/comments`, `/shares` |
| 3.3 Recomendação de amigos | `recommendations.recommend_friends` | `GET /users/{id}/recommendations/friends` |
| 3.3 Recomendação de comunidades | `recommendations.recommend_communities` | `GET /users/{id}/recommendations/communities` |
| 3.3 Recomendação de conteúdo | `recommendations.recommend_content` | `GET /users/{id}/recommendations/content` |

Cada recomendação traz um `score` e o objeto `because` com os componentes que o
formaram (amigos em comum, interesses, curtidas de seguidos, similaridade...), o que
deixa a recomendação explicável e auditável.

Também estão implementados: feed (`GET /users/{id}/feed`), comunidades e eventos,
recomendação de eventos e de anúncios segmentados, influenciadores, hashtags em alta,
graus de separação (`shortestPath`), usuários próximos (distância geográfica entre
`point`s), descoberta de comunidades com Louvain (GDS) e a integração com IA (abaixo).

## Integração com IA

- **Embeddings e índice vetorial.** Cada post recebe um vetor de 128 dimensões
  (`x4good/embeddings.py`, *hashing trick* sem dependências externas), consultado pelo
  índice vetorial do Neo4j: busca semântica (`GET /ai/search?q=`) e posts semelhantes
  (`GET /ai/posts/{id}/similar`, que pode gravar `SIMILAR_TO` entre posts). Para usar um
  modelo de embeddings real, basta trocar a função `embed` e ajustar a dimensão do índice.
- **Contexto do grafo para LLMs (Graph RAG).** `GET /ai/users/{id}/context` resume a
  vizinhança do usuário (interesses, tópicos curtidos, comunidades, rede, usuários
  semelhantes, posts recentes) em JSON e num texto pronto para o prompt, sem dados
  privados.

## Escalabilidade e implantação distribuída

O enunciado pede suporte a bilhões de entidades e implantação distribuída. O que o
projeto já faz nessa direção, e como escalaria:

- **Travessias locais.** Toda consulta parte de um nó encontrado por índice (`id`,
  `username`, `name`) e percorre só a vizinhança dele. Não há varreduras globais nos
  caminhos quentes (feed, perfil, interações, recomendações).
- **Separação leitura/escrita.** O acesso ao banco (`Graph.read`/`Graph.write`)
  declara o tipo de cada transação (`RoutingControl.READ/WRITE`). Num cluster Neo4j
  (Enterprise ou Aura), basta usar uma URI `neo4j://`: o driver manda escritas ao líder
  e distribui leituras entre as réplicas, sem mudança no código.
- **Pré-cálculo.** `SIMILAR_TO`, `RECOMMENDED` e Louvain (`cluster_id`) são jobs em lote
  que gravam o resultado no grafo. A leitura online fica barata.
- **Crescimento controlado.** `VIEWED` é agregado por par e as interações usam `MERGE`
  onde a repetição não traz informação nova.
- **Particionamento.** Para além de um único cluster, o Neo4j oferece bancos compostos
  (Fabric) para fragmentar o grafo, por exemplo por região, mantendo a consulta em Cypher.

## Limitações

- Não há autenticação: o `X-User-Id` é confiado como está (em produção, viria de um token).
- Os embeddings por hashing captam sobreposição de palavras, não significado. Servem para
  demonstrar a integração com o índice vetorial.
- "Tempo real" aqui quer dizer que cada interação é gravada e já aparece na consulta
  seguinte. Não há notificações por push/WebSocket.
