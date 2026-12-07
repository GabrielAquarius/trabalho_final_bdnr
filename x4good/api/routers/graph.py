from fastapi import APIRouter, status

from ...models import GenericNode, GenericRelationship
from ...repositories import graph as generic
from ..deps import GraphDep

router = APIRouter(prefix="/graph", tags=["Esquema extensível"])


@router.get("/schema", summary="Rótulos e tipos de relacionamento existentes, com contagens")
def schema(graph: GraphDep):
    return generic.schema_overview(graph)


@router.post("/nodes/{label}", status_code=status.HTTP_201_CREATED,
             summary="Criar nó de qualquer tipo (inclusive novos, sem redesenho)")
def create_node(label: str, body: GenericNode, graph: GraphDep):
    return generic.create_node(graph, label, body.properties)


@router.get("/nodes/{label}/{node_id}", summary="Ler nó genérico e seus relacionamentos")
def get_node(label: str, node_id: str, graph: GraphDep):
    return generic.get_node(graph, label, node_id)


@router.post("/relationships", status_code=status.HTTP_201_CREATED,
             summary="Criar relacionamento de qualquer tipo entre dois nós")
def create_relationship(body: GenericRelationship, graph: GraphDep):
    return generic.create_relationship(graph, body.from_label, body.from_id, body.type,
                                       body.to_label, body.to_id, body.properties)
