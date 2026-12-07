from fastapi import APIRouter, HTTPException, Query, status

from ...repositories import ai
from ..deps import Actor, GraphDep, Viewer

router = APIRouter(prefix="/ai", tags=["Integração com IA"])


@router.get("/search", summary="Busca semântica de publicações (índice vetorial)")
def semantic_search(q: str, graph: GraphDep, viewer: Viewer, limit: int = Query(10, ge=1, le=50)):
    return ai.semantic_search(graph, q, viewer, limit)


@router.get("/posts/{post_id}/similar", summary="Publicações semelhantes (embedding)")
def similar_posts(post_id: str, graph: GraphDep, viewer: Viewer,
                  limit: int = Query(5, ge=1, le=50), store: bool = False):
    return ai.similar_posts(graph, post_id, viewer, limit, store)


@router.get("/users/{user_id}/context", summary="Contexto do grafo para um LLM (Graph RAG)")
def user_context(user_id: str, graph: GraphDep, actor: Actor):
    if actor != user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "o contexto é privado do usuário")
    return ai.user_context(graph, user_id)
