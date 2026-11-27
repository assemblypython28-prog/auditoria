"""api/main.py - ponto de entrada.  Rodar:  uvicorn api.main:app --reload"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api import config
from api.db import Base, engine
from api.routers import auth, itens, obras
from api.security import validar_config_producao


@asynccontextmanager
async def lifespan(app: FastAPI):
    validar_config_producao()
    if config.AMBIENTE == "dev":
        Base.metadata.create_all(engine)  # conveniencia local; em prod: `alembic upgrade head`
    yield


app = FastAPI(title="Auditoria de Ativos API", version="0.1.0", lifespan=lifespan)

if config.CORS_ORIGINS:
    app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS,
                       allow_methods=["*"], allow_headers=["*"])

app.include_router(auth.router)
app.include_router(obras.router)
app.include_router(itens.router)


@app.get("/saude", tags=["infra"])
def saude():
    return {"status": "ok"}
