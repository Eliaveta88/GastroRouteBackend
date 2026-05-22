"""JWT auth: token creation, decoding, FastAPI dependencies."""
from __future__ import annotations
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import config

_ACCESS = "access"
_REFRESH = "refresh"
_bearer = HTTPBearer(auto_error=False)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def create_access_token(user_id: int, jti: str, sid: str) -> str:
    now = _now()
    exp = now + timedelta(minutes=config.ACCESS_TOKEN_EXPIRE_MINUTES)
    return jwt.encode(
        {"sub": str(user_id), "jti": jti, "sid": sid, "typ": _ACCESS,
         "iat": int(now.timestamp()), "exp": int(exp.timestamp())},
        config.JWT_SECRET, algorithm=config.JWT_ALGORITHM,
    )


def create_refresh_token(user_id: int, jti: str, sid: str) -> str:
    now = _now()
    exp = now + timedelta(days=config.REFRESH_TOKEN_EXPIRE_DAYS)
    return jwt.encode(
        {"sub": str(user_id), "jti": jti, "sid": sid, "typ": _REFRESH,
         "iat": int(now.timestamp()), "exp": int(exp.timestamp())},
        config.JWT_SECRET, algorithm=config.JWT_ALGORITHM,
    )


def decode_token(token: str) -> dict:
    return jwt.decode(token, config.JWT_SECRET, algorithms=[config.JWT_ALGORITHM])


def new_token_ids() -> tuple[str, str, str]:
    return uuid.uuid4().hex, uuid.uuid4().hex, uuid.uuid4().hex


@dataclass(frozen=True)
class TokenPayload:
    user_id: int
    jti: str
    session_id: str


async def get_token_payload(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> TokenPayload:
    if not creds or creds.scheme.lower() != "bearer":
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        claims = decode_token(creds.credentials)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token expired",
                            headers={"WWW-Authenticate": "Bearer"})
    except jwt.InvalidTokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token",
                            headers={"WWW-Authenticate": "Bearer"})

    if claims.get("typ") != _ACCESS:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token type")

    jti, sid, sub = claims.get("jti"), claims.get("sid"), claims.get("sub")
    if not jti or not sid or sub is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token claims")

    try:
        user_id = int(sub)
    except (TypeError, ValueError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid subject")

    return TokenPayload(user_id=user_id, jti=str(jti), session_id=str(sid))


async def get_current_user_id(payload: TokenPayload = Depends(get_token_payload)) -> int:
    return payload.user_id


REFRESH_TYPE = _REFRESH
