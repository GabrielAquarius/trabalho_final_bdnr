from fastapi import APIRouter, Query, status

from ...models import AdCreate, AdView, LocationCreate
from ...repositories import catalog
from ..deps import Actor, GraphDep

router = APIRouter(tags=["Catálogo: tópicos, hashtags, localizações e anúncios"])


@router.get("/topics", summary="Tópicos")
def topics(graph: GraphDep):
    return catalog.list_topics(graph)


@router.get("/hashtags", summary="Hashtags mais usadas")
def hashtags(graph: GraphDep, limit: int = Query(50, ge=1, le=200)):
    return catalog.list_hashtags(graph, limit)


@router.post("/locations", status_code=status.HTTP_201_CREATED, summary="Criar localização")
def create_location(body: LocationCreate, graph: GraphDep):
    return catalog.create_location(graph, body.model_dump(mode="json"))


@router.get("/locations", summary="Localizações")
def locations(graph: GraphDep):
    return catalog.list_locations(graph)


@router.get("/locations/{location_id}/nearby-users", summary="Usuários num raio (km)")
def nearby(location_id: str, graph: GraphDep, radius_km: float = Query(50, gt=0, le=20000)):
    return catalog.nearby_users(graph, location_id, radius_km)


@router.post("/ads", status_code=status.HTTP_201_CREATED, summary="Criar anúncio")
def create_ad(body: AdCreate, graph: GraphDep):
    return catalog.create_ad(graph, body.model_dump(mode="json"))


@router.get("/ads", summary="Anúncios com impressões e cliques")
def ads(graph: GraphDep):
    return catalog.list_ads(graph)


@router.post("/ads/{ad_id}/views", summary="Registrar impressão/clique de anúncio (VIEWED)")
def ad_view(ad_id: str, graph: GraphDep, actor: Actor, body: AdView | None = None):
    return catalog.record_ad_view(graph, actor, ad_id, (body or AdView()).clicked)
