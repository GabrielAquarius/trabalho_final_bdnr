"""Acesso ao Neo4j: um driver por processo e helpers de leitura/escrita em Cypher."""

from __future__ import annotations

from typing import Any

from neo4j import GraphDatabase, RoutingControl
from neo4j.exceptions import ConstraintError
from neo4j.time import Date, DateTime, Duration, Time
from neo4j.spatial import Point

from .config import ROOT_DIR, Settings, get_settings
from .errors import Conflict

SCHEMA_FILE = ROOT_DIR / "cypher" / "01_schema.cypher"


def to_native(value: Any) -> Any:
    """Converte tipos do driver (datas, pontos, listas, mapas) em tipos serializáveis em JSON."""
    if isinstance(value, (DateTime, Date, Time)):
        return value.iso_format()
    if isinstance(value, Duration):
        return str(value)
    if isinstance(value, Point):
        return {"srid": value.srid, "x": value.x, "y": value.y}
    if isinstance(value, dict):
        return {k: to_native(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_native(v) for v in value]
    return value


def split_statements(script: str) -> list[str]:
    """Separa um script .cypher em comandos, ignorando comentários de linha."""
    lines = [ln for ln in script.splitlines() if not ln.strip().startswith("//")]
    return [stmt.strip() for stmt in "\n".join(lines).split(";") if stmt.strip()]


class Graph:
    def __init__(self, uri: str, user: str, password: str, database: str = "neo4j"):
        # Notificações desligadas: propriedades opcionais (ex.: avatar_url nulo) não
        # existem no banco e gerariam avisos "property key does not exist" a cada consulta.
        self.driver = GraphDatabase.driver(uri, auth=(user, password),
                                           notifications_min_severity="OFF")
        self.database = database

    @classmethod
    def from_settings(cls, settings: Settings | None = None, uri: str | None = None) -> "Graph":
        s = settings or get_settings()
        return cls(uri or s.neo4j_uri, s.neo4j_user, s.neo4j_password, s.neo4j_database)

    def close(self) -> None:
        self.driver.close()

    def _run(self, query: str, params: dict, routing: RoutingControl) -> list[dict]:
        try:
            records, _, _ = self.driver.execute_query(
                query, parameters_=params, database_=self.database, routing_=routing
            )
        except ConstraintError as exc:
            raise Conflict(exc.message or "violação de restrição de unicidade") from exc
        return [to_native(r.data()) for r in records]

    def read(self, query: str, **params: Any) -> list[dict]:
        return self._run(query, params, RoutingControl.READ)

    def write(self, query: str, **params: Any) -> list[dict]:
        return self._run(query, params, RoutingControl.WRITE)

    def read_one(self, query: str, **params: Any) -> dict | None:
        rows = self.read(query, **params)
        return rows[0] if rows else None

    def write_one(self, query: str, **params: Any) -> dict | None:
        rows = self.write(query, **params)
        return rows[0] if rows else None

    def apply_schema(self) -> None:
        """Cria constraints e índices (idempotente: todos usam IF NOT EXISTS)."""
        for stmt in split_statements(SCHEMA_FILE.read_text(encoding="utf-8")):
            self.write(stmt)
        self.write("CALL db.awaitIndexes(60)")

    def clear(self) -> None:
        """Apaga todos os nós e relacionamentos (usado pelo seed e pelos testes)."""
        # CALL ... IN TRANSACTIONS exige uma transação implícita (session.run).
        with self.driver.session(database=self.database) as session:
            session.run(
                "MATCH (n) CALL (n) { DETACH DELETE n } IN TRANSACTIONS OF 5000 ROWS"
            ).consume()
