"""HTTP dos agentes: apenas envios assinados, sem expor consultas do dashboard."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from main import lifespan, receber_inventario
from controle_agentes import router as controle_router
from gerenciamento_instaladores import router_registro

app = FastAPI(title="Lanobrasil Inventory - Agentes HTTP", lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(controle_router)
app.include_router(router_registro)


@app.middleware("http")
async def exigir_assinatura(request: Request, call_next):
    if request.method == "POST" and request.url.path == "/api/inventarios":
        if "x-inventory-key" in request.headers or any(
            campo not in request.headers for campo in
            ("x-inventory-agent-id", "x-inventory-timestamp", "x-inventory-nonce", "x-inventory-signature")
        ):
            return JSONResponse(status_code=401, content={"detail": "Credencial individual assinada obrigatoria"})
    return await call_next(request)


@app.get("/health")
def saude():
    return {"status": "online", "transporte": "http-assinado-v1"}


app.post("/api/inventarios", status_code=201)(receber_inventario)
