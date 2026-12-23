from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1.endpoints import backups, inventory, routers, session
from app.services.router_store import initialize_storage


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_storage()
    yield


app = FastAPI(title="RoteadorHub", version="0.1.0", lifespan=lifespan)
app.include_router(routers.router, prefix="/api/v1")
app.include_router(backups.router, prefix="/api/v1")
app.include_router(session.router, prefix="/api/v1")
app.include_router(inventory.router, prefix="/api/v1")


@app.get("/api/v1/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
def unknown_api(path: str):
    raise HTTPException(status_code=404, detail="Função ainda não disponível.")


FRONTEND_DIR = Path(__file__).parent / "static"
if FRONTEND_DIR.exists():
    if (FRONTEND_DIR / "assets").exists():
        app.mount("/assets", StaticFiles(directory=FRONTEND_DIR / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        target = FRONTEND_DIR / path
        if path and target.is_file() and target.resolve().is_relative_to(FRONTEND_DIR.resolve()):
            return FileResponse(target)
        return FileResponse(FRONTEND_DIR / "index.html")
