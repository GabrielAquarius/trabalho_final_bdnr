"""Dependências comuns da API.

Autenticação está fora do escopo do trabalho: o usuário que executa a ação é
informado no cabeçalho `X-User-Id` (em produção viria de um token validado).
"""

from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request

from ..db import Graph


def get_graph(request: Request) -> Graph:
    return request.app.state.graph


def require_actor(x_user_id: Annotated[str | None, Header()] = None) -> str:
    if not x_user_id:
        raise HTTPException(status_code=401, detail="informe o usuário no cabeçalho X-User-Id")
    return x_user_id


def optional_viewer(x_user_id: Annotated[str | None, Header()] = None) -> str | None:
    return x_user_id or None


GraphDep = Annotated[Graph, Depends(get_graph)]
Actor = Annotated[str, Depends(require_actor)]
Viewer = Annotated[str | None, Depends(optional_viewer)]
