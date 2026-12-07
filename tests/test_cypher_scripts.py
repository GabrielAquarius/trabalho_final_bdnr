"""Executa cypher/02_consultas.cypher inteiro sobre um seed pequeno, para garantir que o
arquivo avulso (usado no Neo4j Browser) continua válido."""

import re

from scripts.seed import seed
from x4good.db import ROOT_DIR, split_statements

PARAM = re.compile(r"^:param\s+(\w+)\s*=>\s*'([^']*)'\s*;?\s*$")


def test_arquivo_de_consultas_executa(graph):
    graph.clear()
    graph.apply_schema()
    seed(graph, n_users=25, n_posts=60, seed_value=7)

    script = (ROOT_DIR / "cypher" / "02_consultas.cypher").read_text(encoding="utf-8")
    params, body = {}, []
    for line in script.splitlines():
        match = PARAM.match(line.strip())
        if match:
            params[match[1]] = match[2]
        else:
            body.append(line)
    statements = split_statements("\n".join(body))
    assert len(statements) > 30
    results = [graph.write(stmt, **params) for stmt in statements]

    assert any(results), "as consultas deveriam retornar dados sobre o seed"
    # o script cria a amizade joao-maria e depois demonstra o bloqueio, que a desfaz
    pair = graph.read_one(
        """
        MATCH (j:User {username: 'joao_demo'}), (m:User {username: 'maria_demo'})
        RETURN EXISTS { (j)-[:FRIEND_OF]-(m) } AS friends, EXISTS { (j)-[:BLOCKED]-(m) } AS blocked,
               EXISTS { (j)-[:OWNS]->(:VirtualItem) } AS owns_item
        """
    )
    assert pair == {"friends": False, "blocked": False, "owns_item": True}
