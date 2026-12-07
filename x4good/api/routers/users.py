from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status

from ...models import (BlockOptions, DeviceCreate, FollowOptions, InterestsUpdate, LocationRef,
                       MuteOptions, ProfileUpdate, UserCreate)
from ...repositories import content, users
from ..deps import Actor, GraphDep, Viewer

router = APIRouter(prefix="/users", tags=["Usuários (RF 3.1)"])


def _self_only(actor: str, user_id: str) -> None:
    if actor != user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "só o próprio usuário pode fazer isso")


# --- Cadastro e perfil ------------------------------------------------------

@router.post("", status_code=status.HTTP_201_CREATED, summary="Cadastrar usuário")
def create_user(body: UserCreate, graph: GraphDep):
    return users.create_user(graph, body.model_dump(mode="json"))


@router.get("", summary="Listar ou buscar usuários")
def list_users(graph: GraphDep, viewer: Viewer, q: str | None = None,
               skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200)):
    if q:
        return users.search_users(graph, q, viewer, limit)
    return users.list_users(graph, skip, limit)


@router.get("/by-username/{username}", summary="Perfil pelo username")
def get_by_username(username: str, graph: GraphDep, viewer: Viewer):
    return users.get_user_by_username(graph, username, viewer)


@router.get("/{user_id}", summary="Perfil (respeita privacidade e bloqueios)")
def get_user(user_id: str, graph: GraphDep, viewer: Viewer):
    return users.get_user(graph, user_id, viewer)


@router.patch("/{user_id}", summary="Atualizar perfil")
def update_profile(user_id: str, body: ProfileUpdate, graph: GraphDep, actor: Actor):
    _self_only(actor, user_id)
    return users.update_profile(graph, user_id, body.model_dump(mode="json", exclude_unset=True))


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Excluir conta")
def delete_user(user_id: str, graph: GraphDep, actor: Actor):
    _self_only(actor, user_id)
    users.delete_user(graph, user_id)


@router.put("/{user_id}/interests", summary="Adicionar/remover tópicos de interesse")
def set_interests(user_id: str, body: InterestsUpdate, graph: GraphDep, actor: Actor):
    _self_only(actor, user_id)
    return {"interests": users.set_interests(graph, user_id, body.add, body.remove)}


@router.post("/{user_id}/devices", status_code=status.HTTP_201_CREATED, summary="Registrar dispositivo")
def register_device(user_id: str, body: DeviceCreate, graph: GraphDep, actor: Actor):
    _self_only(actor, user_id)
    return users.register_device(graph, user_id, body.model_dump(mode="json"))


@router.get("/{user_id}/devices", summary="Dispositivos do usuário")
def list_devices(user_id: str, graph: GraphDep, actor: Actor):
    _self_only(actor, user_id)
    return users.list_devices(graph, user_id)


@router.put("/{user_id}/location", summary="Definir localização")
def set_location(user_id: str, body: LocationRef, graph: GraphDep, actor: Actor):
    _self_only(actor, user_id)
    return users.set_location(graph, user_id, body.location_id)


# --- Relacionamentos entre usuários ----------------------------------------------

@router.put("/{target_id}/follow", summary="Seguir (FOLLOWS)")
def follow(target_id: str, graph: GraphDep, actor: Actor, body: FollowOptions | None = None):
    return users.follow(graph, actor, target_id, (body or FollowOptions()).notifications)


@router.delete("/{target_id}/follow", status_code=status.HTTP_204_NO_CONTENT, summary="Deixar de seguir")
def unfollow(target_id: str, graph: GraphDep, actor: Actor):
    users.unfollow(graph, actor, target_id)


@router.put("/{target_id}/friendship", summary="Pedir ou aceitar amizade (FRIEND_OF mútua)")
def request_friendship(target_id: str, graph: GraphDep, actor: Actor):
    return users.request_friendship(graph, actor, target_id)


@router.delete("/{target_id}/friendship", status_code=status.HTTP_204_NO_CONTENT,
               summary="Desfazer amizade ou cancelar pedido")
def unfriend(target_id: str, graph: GraphDep, actor: Actor):
    users.unfriend(graph, actor, target_id)


@router.delete("/{requester_id}/friend-request", status_code=status.HTTP_204_NO_CONTENT,
               summary="Recusar pedido de amizade recebido")
def decline_friendship(requester_id: str, graph: GraphDep, actor: Actor):
    users.decline_friendship(graph, actor, requester_id)


@router.put("/{target_id}/block", summary="Bloquear (BLOCKED)")
def block(target_id: str, graph: GraphDep, actor: Actor, body: BlockOptions | None = None):
    return users.block(graph, actor, target_id, (body or BlockOptions()).reason)


@router.delete("/{target_id}/block", status_code=status.HTTP_204_NO_CONTENT, summary="Desbloquear")
def unblock(target_id: str, graph: GraphDep, actor: Actor):
    users.unblock(graph, actor, target_id)


@router.put("/{target_id}/mute", summary="Silenciar (MUTED), opcionalmente por N dias")
def mute(target_id: str, graph: GraphDep, actor: Actor, body: MuteOptions | None = None):
    return users.mute(graph, actor, target_id, (body or MuteOptions()).days)


@router.delete("/{target_id}/mute", status_code=status.HTTP_204_NO_CONTENT, summary="Remover silêncio")
def unmute(target_id: str, graph: GraphDep, actor: Actor):
    users.unmute(graph, actor, target_id)


Connection = Literal["followers", "following", "friends", "friend_requests", "blocked", "muted"]
PRIVATE_LISTS = {"friend_requests", "blocked", "muted"}


@router.get("/{user_id}/connections/{kind}", summary="Seguidores, seguidos, amigos, pedidos, bloqueados...")
def connections(user_id: str, kind: Connection, graph: GraphDep, viewer: Viewer,
                skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200)):
    if kind in PRIVATE_LISTS and viewer != user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "lista visível apenas para o próprio usuário")
    users.get_user(graph, user_id, viewer)  # 404 se bloqueado/inexistente
    return users.list_connections(graph, user_id, kind, skip, limit)


@router.get("/{user_id}/mutual-friends/{other_id}", summary="Amigos em comum")
def mutual_friends(user_id: str, other_id: str, graph: GraphDep):
    return users.mutual_friends(graph, user_id, other_id)


@router.get("/{user_id}/posts", summary="Publicações de um usuário visíveis ao espectador")
def user_posts(user_id: str, graph: GraphDep, viewer: Viewer,
               skip: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
    return content.user_posts(graph, user_id, viewer, skip, limit)


@router.get("/{user_id}/feed", summary="Feed: seguidos, amigos, comunidades e compartilhamentos")
def feed(user_id: str, graph: GraphDep, actor: Actor,
         skip: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
    _self_only(actor, user_id)
    return content.feed(graph, user_id, skip, limit)
