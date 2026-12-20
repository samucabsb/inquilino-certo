"""Rotas de autenticação forte (Argon2id + cookie HttpOnly; SameSite=Strict)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from inquilino_certo.application.ports import SimulationRepository
from inquilino_certo.infrastructure.auth_repo import AuthRepository, AuthUser

SESSION_COOKIE_NAME = "ic_session"
router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class _StrictAuthModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class AuthCredentialsRequest(_StrictAuthModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)


class AuthUserResponse(_StrictAuthModel):
    id: str
    email: str


def _auth_repo(request: Request) -> AuthRepository:
    repo: AuthRepository = request.app.state.auth_repo
    return repo


def _cookie_secure(request: Request) -> bool:
    return str(getattr(request.app.state, "app_env", "local")) != "local"


def get_optional_user(request: Request) -> AuthUser | None:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    return _auth_repo(request).get_user_by_session(token)


@router.post("/register", response_model=AuthUserResponse, status_code=201)
async def register(
    payload: AuthCredentialsRequest,
    request: Request,
    response: Response,
) -> AuthUserResponse:
    auth = _auth_repo(request)
    user = auth.create_user(email=payload.email, password=payload.password)
    token = auth.create_session(user_id=user.id)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="strict",
        secure=_cookie_secure(request),
        max_age=86400,
        path="/",
    )
    return AuthUserResponse(id=user.id, email=user.email)


@router.post("/login", response_model=AuthUserResponse)
async def login(
    payload: AuthCredentialsRequest,
    request: Request,
    response: Response,
) -> AuthUserResponse:
    auth = _auth_repo(request)
    user = auth.authenticate(email=payload.email, password=payload.password)
    if user is None:
        raise HTTPException(status_code=401, detail="E-mail ou senha inválidos.")
    token = auth.create_session(user_id=user.id)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="strict",
        secure=_cookie_secure(request),
        max_age=86400,
        path="/",
    )
    return AuthUserResponse(id=user.id, email=user.email)


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response) -> Response:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    _auth_repo(request).revoke_session(token)
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    response.status_code = 204
    return response


@router.get("/me", response_model=AuthUserResponse)
async def me(request: Request) -> AuthUserResponse:
    user = get_optional_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Sessão ausente ou expirada.")
    return AuthUserResponse(id=user.id, email=user.email)


@router.delete("/me", status_code=204)
async def delete_me(request: Request, response: Response) -> Response:
    user = get_optional_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Sessão ausente ou expirada.")
    sim_repo: SimulationRepository = request.app.state.simulation_repo
    sim_repo.delete_by_user(user.id)
    _auth_repo(request).delete_user(user.id)
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    response.status_code = 204
    return response
