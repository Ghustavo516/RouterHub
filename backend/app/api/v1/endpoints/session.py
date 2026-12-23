from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.core.security import SESSION_AGE_SECONDS, SESSION_COOKIE, create_session, valid_session
from app.services.central_user_store import create_first_user, has_user, valid_credentials

router = APIRouter(prefix="/session", tags=["Sessão"])


class LoginRequest(BaseModel):
    username: str
    password: str


class SetupRequest(BaseModel):
    username: str = Field(min_length=3, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=1000)


def _set_session_cookie(request: Request, response: Response) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=create_session(),
        max_age=SESSION_AGE_SECONDS,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
        path="/api/v1",
    )


@router.get("/status")
def status(request: Request) -> dict[str, bool]:
    setup_required = not has_user()
    return {"setupRequired": setup_required, "authenticated": not setup_required and valid_session(request.cookies.get(SESSION_COOKIE))}


@router.post("/setup", status_code=201)
def setup(data: SetupRequest, request: Request, response: Response) -> dict[str, str]:
    if not create_first_user(data.username, data.password):
        raise HTTPException(status_code=409, detail="O administrador já foi cadastrado.")
    _set_session_cookie(request, response)
    return {"status": "ok"}


@router.post("")
def login(data: LoginRequest, request: Request, response: Response) -> dict[str, str]:
    if not valid_credentials(data.username, data.password):
        raise HTTPException(status_code=401, detail="Credenciais da central inválidas.")
    _set_session_cookie(request, response)
    return {"status": "ok"}


@router.delete("")
def logout(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE, path="/api/v1", samesite="strict")
