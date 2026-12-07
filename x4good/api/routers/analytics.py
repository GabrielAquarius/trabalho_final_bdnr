from fastapi import APIRouter, Query

from ...repositories import analytics, recommendations
from ..deps import GraphDep

router = APIRouter(prefix="/analytics", tags=["Análises"])


@router.get("/influencers", summary="Usuários mais influentes")
def influencers(graph: GraphDep, limit: int = Query(10, ge=1, le=100)):
    return analytics.influencers(graph, limit)


@router.get("/trending-hashtags", summary="Hashtags em alta na janela de tempo")
def trending(graph: GraphDep, hours: int = Query(168, ge=1, le=24 * 365),
             limit: int = Query(10, ge=1, le=100)):
    return analytics.trending_hashtags(graph, hours, limit)


@router.get("/users/{user_id}/engagement", summary="Engajamento recebido por um usuário")
def engagement(user_id: str, graph: GraphDep):
    return analytics.user_engagement(graph, user_id)


@router.get("/separation", summary="Graus de separação entre dois usuários")
def separation(graph: GraphDep, from_id: str, to_id: str, max_hops: int = Query(6, ge=1, le=10)):
    return analytics.degrees_of_separation(graph, from_id, to_id, max_hops)


@router.get("/communities/discover", summary="Descoberta de comunidades (Louvain/GDS)")
def discover(graph: GraphDep, min_size: int = Query(2, ge=1), write: bool = False):
    return analytics.discover_communities(graph, min_size, write)


@router.post("/similarity", summary="Recalcular SIMILAR_TO para todos os usuários (job em lote)")
def similarity_all(graph: GraphDep, top_k: int = Query(10, ge=1, le=50),
                   threshold: float = Query(0.05, ge=0, le=1)):
    return {"relationships": recommendations.compute_user_similarity(graph, None, top_k, threshold)}
