"""Listener dos agentes: somente saude e recebimento, sem consultas ou cadastro."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from main import lifespan, receber_inventario

app = FastAPI(title="Lanobrasil Inventory - Agentes", lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def exigir_tls(request: Request, call_next):
    if request.scope.get("scheme") != "https":
        return JSONResponse(status_code=403, content={"detail": "Este listener exige HTTPS"})
    return await call_next(request)


@app.get("/health")
def saude():
    return {"status": "online"}


app.post("/api/inventarios", status_code=201)(receber_inventario)
