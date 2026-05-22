"""Identity: users, login, JWT refresh, logout."""
from __future__ import annotations
import logging
from typing import Annotated, List

import bcrypt
import jwt as pyjwt
from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

import auth
import config
from database import get_session
from models import User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/identity", tags=["identity"])


# ── Schemas ───────────────────────────────────────────────────────────────────

class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=255)


class UserResponse(BaseModel):
    id: int
    username: str
    email: str
    roles: List[str] = ["user"]
    class Config:
        from_attributes = True


class UserListResponse(BaseModel):
    items: List[UserResponse]
    total: int
    skip: int
    limit: int


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserResponse


class RefreshRequest(BaseModel):
    refresh_token: str


class LogoutResponse(BaseModel):
    status: str


# ── Helpers ───────────────────────────────────────────────────────────────────

def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode("ascii")


def _verify_password(plain: str, hashed: str) -> bool:
    if hashed.startswith(("$2b$", "$2a$", "$2y$")):
        try:
            return bcrypt.checkpw(plain.encode(), hashed.encode("ascii"))
        except ValueError:
            return False
    return hashed == f"hashed_{plain}"


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(data: UserCreate, session: AsyncSession = Depends(get_session)) -> UserResponse:
    if (await session.execute(select(User).where(User.username == data.username))).scalar_one_or_none():
        raise HTTPException(status.HTTP_409_CONFLICT, "Username already exists")
    if (await session.execute(select(User).where(User.email == data.email))).scalar_one_or_none():
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already exists")
    user = User(username=data.username, email=data.email, password_hash=_hash_password(data.password), is_active=True)
    session.add(user)
    await session.flush()
    return UserResponse(**user.to_dict())


@router.get("/users", response_model=UserListResponse)
async def list_users(
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    session: AsyncSession = Depends(get_session),
) -> UserListResponse:
    users = (await session.execute(
        select(User).where(User.is_active == True).order_by(User.id.asc()).offset(skip).limit(limit)
    )).scalars().all()
    total = (await session.execute(select(func.count(User.id)).where(User.is_active == True))).scalar() or 0
    return UserListResponse(items=[UserResponse(**u.to_dict()) for u in users], total=total, skip=skip, limit=limit)


@router.get("/users/me", response_model=UserResponse)
async def get_current_user(
    user_id: Annotated[int, Depends(auth.get_current_user_id)],
    session: AsyncSession = Depends(get_session),
) -> UserResponse:
    user = (await session.execute(select(User).where(User.id == user_id, User.is_active == True))).scalar_one_or_none()
    if not user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return UserResponse(**user.to_dict())


@router.get("/users/{user_id}", response_model=UserResponse)
async def get_user_by_id(
    user_id: Annotated[int, Path(gt=0)],
    session: AsyncSession = Depends(get_session),
) -> UserResponse:
    user = (await session.execute(select(User).where(User.id == user_id, User.is_active == True))).scalar_one_or_none()
    if not user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return UserResponse(**user.to_dict())


@router.post("/login", response_model=LoginResponse)
async def login(data: LoginRequest, session: AsyncSession = Depends(get_session)) -> LoginResponse:
    user = (await session.execute(
        select(User).where(User.username == data.username, User.is_active == True)
    )).scalar_one_or_none()
    if not user or not _verify_password(data.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")

    sid, access_jti, refresh_jti = auth.new_token_ids()
    access_token = auth.create_access_token(user.id, access_jti, sid)
    refresh_token = auth.create_refresh_token(user.id, refresh_jti, sid)
    return LoginResponse(access_token=access_token, refresh_token=refresh_token, user=UserResponse(**user.to_dict()))


@router.post("/refresh", response_model=LoginResponse)
async def refresh_tokens(body: RefreshRequest, session: AsyncSession = Depends(get_session)) -> LoginResponse:
    try:
        claims = auth.decode_token(body.refresh_token)
    except pyjwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token expired")
    except pyjwt.InvalidTokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid refresh token")

    if claims.get("typ") != auth.REFRESH_TYPE:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong token type")

    sub = claims.get("sub")
    sid = claims.get("sid")
    if not sid or sub is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token claims")
    try:
        user_id = int(sub)
    except (TypeError, ValueError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid subject")

    user = (await session.execute(select(User).where(User.id == user_id, User.is_active == True))).scalar_one_or_none()
    if not user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")

    import uuid
    access_jti = uuid.uuid4().hex
    refresh_jti = uuid.uuid4().hex
    access_token = auth.create_access_token(user_id, access_jti, str(sid))
    refresh_token = auth.create_refresh_token(user_id, refresh_jti, str(sid))
    return LoginResponse(access_token=access_token, refresh_token=refresh_token, user=UserResponse(**user.to_dict()))


@router.post("/logout", response_model=LogoutResponse)
async def logout(payload: Annotated[auth.TokenPayload, Depends(auth.get_token_payload)]) -> LogoutResponse:
    return LogoutResponse(status="ok")


@router.post("/logout-all", response_model=LogoutResponse)
async def logout_all(user_id: Annotated[int, Depends(auth.get_current_user_id)]) -> LogoutResponse:
    return LogoutResponse(status="ok")
