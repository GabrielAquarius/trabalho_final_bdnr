"""Aplicação FastAPI do X4Good. Execute com: uvicorn x4good.api.main:app --reload"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ..db import Graph
from ..errors import Conflict, Forbidden, InvalidInput, NotFound, Unavailable, X4GoodError
from .routers import ai, analytics, catalog, communities, graph, posts, recommendations, users

STATUS = {NotFound: 404, Forbidden: 403, Conflict: 409, InvalidInput: 422, Unavailable: 503}


def create_app(graph_db: Graph | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.graph = graph_db or Graph.from_settings()
        app.state.graph.apply_schema()
        yield
        if graph_db is None:
            app.state.graph.close()

    app = FastAPI(
        title="X4Good API",
        description="Plataforma de mídia social sobre banco de dados em grafo (Neo4j). "
                    "Informe o usuário que age no cabeçalho `X-User-Id`.",
        version="1.0.0",
        lifespan=lifespan,
    )

    @app.exception_handler(X4GoodError)
    async def domain_error(_: Request, exc: X4GoodError):
        return JSONResponse(status_code=STATUS.get(type(exc), 400), content={"detail": str(exc)})

    @app.get("/health", tags=["Infra"])
    def health(request: Request):
        request.app.state.graph.read("RETURN 1 AS ok")
        return {"status": "ok"}

    for module in (users, posts, communities, recommendations, analytics, catalog, ai, graph):
        app.include_router(module.router)
    return app


app = create_app()
