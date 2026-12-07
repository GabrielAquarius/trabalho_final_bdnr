"""Embeddings de texto leves para a integração com IA.

Usa o *hashing trick* (bag-of-words com hash) para gerar vetores de 128
dimensões sem dependências externas. O vetor é gravado em Post.embedding e
consultado pelo índice vetorial do Neo4j (post_embedding). Para usar um modelo
real (ex.: sentence-transformers ou uma API de embeddings), basta substituir
`embed` mantendo a dimensão ou ajustando o índice em cypher/01_schema.cypher.
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata

DIMENSIONS = 128
_TOKEN = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "a", "o", "as", "os", "de", "da", "do", "das", "dos", "e", "em", "no", "na", "nos", "nas",
    "um", "uma", "para", "por", "com", "que", "se", "mais", "the", "and", "of", "to", "in",
}


def tokenize(text: str) -> list[str]:
    norm = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return [t for t in _TOKEN.findall(norm) if len(t) > 2 and t not in _STOPWORDS]


def embed(text: str) -> list[float]:
    vec = [0.0] * DIMENSIONS
    for token in tokenize(text):
        digest = hashlib.md5(token.encode()).digest()
        index = int.from_bytes(digest[:4], "little") % DIMENSIONS
        vec[index] += 1.0 if digest[4] & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0:
        vec[0] = 1.0  # o índice vetorial com cosseno não aceita o vetor nulo
        return vec
    return [v / norm for v in vec]


HASHTAG = re.compile(r"#(\w+)", re.UNICODE)


def extract_hashtags(text: str) -> list[str]:
    return sorted({tag.lower() for tag in HASHTAG.findall(text)})
