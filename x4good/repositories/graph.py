"""Extensibilidade do esquema: novos tipos de nó e de relacionamento sem redesenho.

O grafo de propriedades do Neo4j não exige esquema prévio; esta camada só
garante as mesmas convenções dos tipos nativos (id UUID único, created_at,
timestamp nos relacionamentos) para qualquer rótulo novo.

Rótulos e tipos não podem ser parâmetros em Cypher, então são validados por
expressão regular antes de entrarem na consulta (entre crases).
"""

from __future__ import annotations

import re
from typing import Any

from ..db import Graph
from ..errors import InvalidInput, NotFound

LABEL = re.compile(r"^[A-Z][A-Za-z0-9]{0,63}$")
REL_TYPE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
RESERVED_PROPS = {"id", "created_at"}


def _label(label: str) -> str:
    if not LABEL.match(label):
        raise InvalidInput("rótulo inválido: use PascalCase (ex.: VirtualItem)")
    return label


def _rel_type(rel_type: str) -> str:
    if not REL_TYPE.match(rel_type):
        raise InvalidInput("tipo de relacionamento inválido: use MAIUSCULAS_COM_UNDERSCORE")
    return rel_type


def _props(properties: dict[str, Any]) -> dict[str, Any]:
    clash = RESERVED_PROPS & properties.keys()
    if clash:
        raise InvalidInput(f"propriedades reservadas: {sorted(clash)}")
    return properties


def create_node(graph: Graph, label: str, properties: dict[str, Any]) -> dict:
    label = _label(label)
    graph.write(
        f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS FOR (n:`{label}`) REQUIRE n.id IS UNIQUE"
    )
    return graph.write_one(
        f"""
        CREATE (n:`{label}`)
        SET n = $props, n.id = randomUUID(), n.created_at = datetime()
        RETURN n {{.*}} AS node, labels(n) AS labels
        """,
        props=_props(properties),
    )


def get_node(graph: Graph, label: str, node_id: str) -> dict:
    label = _label(label)
    row = graph.read_one(
        f"""
        MATCH (n:`{label}` {{id: $id}})
        RETURN n {{.*}} AS node, labels(n) AS labels,
               COLLECT {{ MATCH (n)-[r]->(m) RETURN {{type: type(r), to: m.id, label: labels(m)[0]}} }} AS outgoing,
               COLLECT {{ MATCH (n)<-[r]-(m) RETURN {{type: type(r), from: m.id, label: labels(m)[0]}} }} AS incoming
        """,
        id=node_id,
    )
    if row is None:
        raise NotFound(f"{label} não encontrado")
    row["node"].pop("embedding", None)
    return row


def create_relationship(graph: Graph, from_label: str, from_id: str, rel_type: str,
                        to_label: str, to_id: str, properties: dict[str, Any]) -> dict:
    from_label, to_label, rel_type = _label(from_label), _label(to_label), _rel_type(rel_type)
    row = graph.write_one(
        f"""
        MATCH (a:`{from_label}` {{id: $from_id}}), (b:`{to_label}` {{id: $to_id}})
        CREATE (a)-[r:`{rel_type}`]->(b)
        SET r = $props, r.timestamp = coalesce($props.timestamp, datetime())
        RETURN type(r) AS type, r {{.*}} AS properties
        """,
        from_id=from_id, to_id=to_id, props=properties,
    )
    if row is None:
        raise NotFound("origem ou destino não encontrado")
    return row


def schema_overview(graph: Graph) -> dict:
    labels = graph.read(
        """
        CALL db.labels() YIELD label
        CALL (label) { MATCH (n) WHERE label IN labels(n) RETURN count(n) AS nodes }
        RETURN label, nodes ORDER BY label
        """
    )
    rel_types = graph.read(
        """
        CALL db.relationshipTypes() YIELD relationshipType AS type
        CALL (type) { MATCH ()-[r]->() WHERE type(r) = type RETURN count(r) AS relationships }
        RETURN type, relationships ORDER BY type
        """
    )
    return {"labels": labels, "relationship_types": rel_types}
