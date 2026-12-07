from fastapi import APIRouter, Query, status

from ...models import (CommentCreate, LikeCreate, PostCreate, PostTagging, PostUpdate, ShareCreate,
                       ViewCreate)
from ...repositories import content
from ..deps import Actor, GraphDep, Viewer

router = APIRouter(tags=["Conteúdo (RF 3.2)"])


@router.post("/posts", status_code=status.HTTP_201_CREATED, summary="Criar publicação")
def create_post(body: PostCreate, graph: GraphDep, actor: Actor):
    return content.create_post(graph, actor, body.model_dump(mode="json"))


@router.get("/posts/search", summary="Busca textual em publicações")
def search_posts(q: str, graph: GraphDep, viewer: Viewer, limit: int = Query(20, ge=1, le=100)):
    return content.search_posts(graph, q, viewer, limit)


@router.get("/posts/{post_id}", summary="Ler publicação (respeita visibilidade)")
def get_post(post_id: str, graph: GraphDep, viewer: Viewer):
    return content.get_post(graph, post_id, viewer)


@router.patch("/posts/{post_id}", summary="Editar publicação")
def update_post(post_id: str, body: PostUpdate, graph: GraphDep, actor: Actor):
    return content.update_post(graph, actor, post_id, body.text, body.visibility)


@router.delete("/posts/{post_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Excluir publicação")
def delete_post(post_id: str, graph: GraphDep, actor: Actor):
    content.delete_post(graph, actor, post_id)


@router.post("/posts/{post_id}/tags", summary="Marcar conteúdo: tópicos, hashtags e usuários")
def tag_post(post_id: str, body: PostTagging, graph: GraphDep, actor: Actor):
    return content.tag_post(graph, actor, post_id, body.topics, body.hashtags, body.tagged_user_ids)


@router.delete("/posts/{post_id}/tags/me", status_code=status.HTTP_204_NO_CONTENT,
               summary="Remover a própria marcação (TAGGED_IN)")
def untag_me(post_id: str, graph: GraphDep, actor: Actor):
    content.untag_user(graph, actor, post_id)


@router.put("/posts/{post_id}/like", summary="Curtir / reagir (LIKES)")
def like(post_id: str, graph: GraphDep, actor: Actor, body: LikeCreate | None = None):
    body = body or LikeCreate()
    return content.like(graph, actor, post_id, body.reaction, body.device_id)


@router.delete("/posts/{post_id}/like", status_code=status.HTTP_204_NO_CONTENT, summary="Descurtir")
def unlike(post_id: str, graph: GraphDep, actor: Actor):
    content.unlike(graph, actor, post_id)


@router.post("/posts/{post_id}/comments", status_code=status.HTTP_201_CREATED,
             summary="Comentar (COMMENTS_ON) ou responder a um comentário")
def comment(post_id: str, body: CommentCreate, graph: GraphDep, actor: Actor):
    return content.comment(graph, actor, post_id, body.text, body.parent_id)


@router.get("/posts/{post_id}/comments", summary="Comentários da publicação")
def list_comments(post_id: str, graph: GraphDep, viewer: Viewer):
    return content.list_comments(graph, post_id, viewer)


@router.delete("/comments/{comment_id}", status_code=status.HTTP_204_NO_CONTENT,
               summary="Excluir comentário")
def delete_comment(comment_id: str, graph: GraphDep, actor: Actor):
    content.delete_comment(graph, actor, comment_id)


@router.post("/posts/{post_id}/shares", status_code=status.HTTP_201_CREATED,
             summary="Compartilhar (SHARES)")
def share(post_id: str, graph: GraphDep, actor: Actor, body: ShareCreate | None = None):
    body = body or ShareCreate()
    return content.share(graph, actor, post_id, body.comment, body.visibility)


@router.post("/posts/{post_id}/views", summary="Registrar visualização (VIEWED)")
def view(post_id: str, graph: GraphDep, actor: Actor, body: ViewCreate | None = None):
    body = body or ViewCreate()
    return content.view(graph, actor, post_id, body.duration_seconds, body.device_id, body.source)


@router.get("/hashtags/{tag}/posts", summary="Publicações de uma hashtag")
def posts_by_hashtag(tag: str, graph: GraphDep, viewer: Viewer, limit: int = Query(20, ge=1, le=100)):
    return content.posts_by_hashtag(graph, tag, viewer, limit)


@router.get("/topics/{topic}/posts", summary="Publicações de um tópico")
def posts_by_topic(topic: str, graph: GraphDep, viewer: Viewer, limit: int = Query(20, ge=1, le=100)):
    return content.posts_by_topic(graph, topic, viewer, limit)
