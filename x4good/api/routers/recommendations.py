from fastapi import APIRouter, HTTPException, Query, status

from ...repositories import recommendations as rec
from ..deps import Actor, GraphDep

router = APIRouter(prefix="/users/{user_id}/recommendations", tags=["Recomendações (RF 3.3)"])

Limit = Query(10, ge=1, le=50)


def _self_only(actor: str, user_id: str) -> None:
    if actor != user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "recomendações são privadas do usuário")


@router.get("/friends", summary="Recomendação de amigos")
def friends(user_id: str, graph: GraphDep, actor: Actor, limit: int = Limit):
    _self_only(actor, user_id)
    return rec.recommend_friends(graph, user_id, limit)


@router.get("/communities", summary="Recomendação de comunidades")
def communities(user_id: str, graph: GraphDep, actor: Actor, limit: int = Limit):
    _self_only(actor, user_id)
    return rec.recommend_communities(graph, user_id, limit)


@router.get("/content", summary="Recomendação de conteúdo (pontuada e explicável)")
def content(user_id: str, graph: GraphDep, actor: Actor, limit: int = Limit):
    _self_only(actor, user_id)
    return rec.recommend_content(graph, user_id, limit)


@router.get("/content/spec-example", summary="Consulta de exemplo do enunciado (seção 3.3)")
def content_spec_example(user_id: str, graph: GraphDep, actor: Actor, limit: int = Limit):
    _self_only(actor, user_id)
    return rec.recommend_content_spec_example(graph, user_id, limit)


@router.get("/events", summary="Recomendação de eventos")
def events(user_id: str, graph: GraphDep, actor: Actor, limit: int = Limit):
    _self_only(actor, user_id)
    return rec.recommend_events(graph, user_id, limit)


@router.get("/ads", summary="Anúncios segmentados")
def ads(user_id: str, graph: GraphDep, actor: Actor, limit: int = Query(3, ge=1, le=10)):
    _self_only(actor, user_id)
    return rec.recommend_ads(graph, user_id, limit)


@router.get("/similar-users", summary="Usuários semelhantes (SIMILAR_TO)")
def similar_users(user_id: str, graph: GraphDep, actor: Actor, limit: int = Limit):
    _self_only(actor, user_id)
    return rec.similar_users(graph, user_id, limit)


@router.post("/similarity", summary="Recalcular SIMILAR_TO do usuário (Jaccard)")
def compute_similarity(user_id: str, graph: GraphDep, actor: Actor,
                       top_k: int = Query(10, ge=1, le=50)):
    _self_only(actor, user_id)
    return {"relationships": rec.compute_user_similarity(graph, user_id, top_k)}


@router.post("/materialize", summary="Gravar recomendações atuais como RECOMMENDED")
def materialize(user_id: str, graph: GraphDep, actor: Actor, limit: int = Limit):
    _self_only(actor, user_id)
    return rec.materialize(graph, user_id, limit)


@router.get("/stored", summary="Recomendações materializadas (RECOMMENDED)")
def stored(user_id: str, graph: GraphDep, actor: Actor):
    _self_only(actor, user_id)
    return rec.stored_recommendations(graph, user_id)
