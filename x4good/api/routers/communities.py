from fastapi import APIRouter, Query, status

from ...models import AttendCreate, CommunityCreate, EventCreate, MemberAdd
from ...repositories import communities
from ..deps import Actor, GraphDep, Viewer

router = APIRouter(tags=["Comunidades e eventos"])


@router.post("/communities", status_code=status.HTTP_201_CREATED, summary="Criar comunidade")
def create_community(body: CommunityCreate, graph: GraphDep, actor: Actor):
    return communities.create_community(graph, actor, body.model_dump(mode="json"))


@router.get("/communities", summary="Listar comunidades (filtro opcional por tópico)")
def list_communities(graph: GraphDep, topic: str | None = None,
                     skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200)):
    return communities.list_communities(graph, topic, skip, limit)


@router.get("/communities/{community_id}", summary="Detalhes da comunidade")
def get_community(community_id: str, graph: GraphDep):
    return communities.get_community(graph, community_id)


@router.put("/communities/{community_id}/membership", summary="Entrar (MEMBER_OF)")
def join(community_id: str, graph: GraphDep, actor: Actor):
    return communities.join(graph, actor, community_id)


@router.delete("/communities/{community_id}/membership", status_code=status.HTTP_204_NO_CONTENT,
               summary="Sair da comunidade")
def leave(community_id: str, graph: GraphDep, actor: Actor):
    communities.leave(graph, actor, community_id)


@router.post("/communities/{community_id}/members", summary="Adicionar membro (admin)")
def add_member(community_id: str, body: MemberAdd, graph: GraphDep, actor: Actor):
    return communities.add_member(graph, actor, body.user_id, community_id, body.role)


@router.get("/communities/{community_id}/members", summary="Membros")
def members(community_id: str, graph: GraphDep, viewer: Viewer,
            skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200)):
    return communities.members(graph, community_id, viewer, skip, limit)


@router.get("/communities/{community_id}/posts", summary="Publicações da comunidade")
def community_posts(community_id: str, graph: GraphDep, viewer: Viewer,
                    limit: int = Query(20, ge=1, le=100)):
    return communities.community_posts(graph, community_id, viewer, limit)


@router.post("/events", status_code=status.HTTP_201_CREATED, summary="Criar evento on-line/virtual")
def create_event(body: EventCreate, graph: GraphDep, actor: Actor):
    return communities.create_event(graph, actor, body.model_dump(mode="json"))


@router.get("/events", summary="Próximos eventos públicos")
def upcoming_events(graph: GraphDep, limit: int = Query(20, ge=1, le=100)):
    return communities.upcoming_events(graph, limit)


@router.get("/events/{event_id}", summary="Detalhes do evento")
def get_event(event_id: str, graph: GraphDep):
    return communities.get_event(graph, event_id)


@router.put("/events/{event_id}/attendance", summary="Participar de evento (ATTENDS)")
def attend(event_id: str, graph: GraphDep, actor: Actor, body: AttendCreate | None = None):
    return communities.attend(graph, actor, event_id, (body or AttendCreate()).status)
