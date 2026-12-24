"""JWT issue/verify + stub user store (MVP).

Replace with LDAP/AD connector in production (ADD §3.1).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import NAMESPACE_DNS, uuid5

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from shared.config import get_settings

_bearer = HTTPBearer(auto_error=False)


def _stub_user_id(username: str) -> str:
    return str(uuid5(NAMESPACE_DNS, f"stub-user:{username}"))


@dataclass(frozen=True)
class User:
    user_id: str
    username: str
    roles: list[str]


# Stub users (demo only — replace with AD/LDAP)
_STUB_USERS: dict[str, tuple[str, list[str]]] = {
    # username: (password, roles)
    "alice": ("alice-pass", ["finance"]),
    "bob": ("bob-pass", ["viewer"]),
    "admin": ("admin-pass", ["admin"]),
}


# def authenticate(username: str, password: str) -> User | None:
#     entry = _STUB_USERS.get(username)
#     if not entry or entry[0] != password:
#         return None
#     return User(user_id=f"u-{username}", username=username, roles=list(entry[1]))
def authenticate(username: str, password: str) -> User | None:
    entry = _STUB_USERS.get(username)
    if not entry or entry[0] != password:
        return None
    return User(user_id=_stub_user_id(username), username=username, roles=list(entry[1]))


def issue_token(user: User) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": user.user_id,
        "username": user.username,
        "roles": user.roles,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=settings.jwt_ttl_seconds)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> User:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid token: {exc}",
        ) from exc
    return User(
        user_id=payload["sub"],
        username=payload.get("username", ""),
        roles=list(payload.get("roles", [])),
    )


# async def current_user(
#     creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
# ) -> User:
#     if creds is None:
#         raise HTTPException(
#             status_code=status.HTTP_401_UNAUTHORIZED,
#             detail="Missing Bearer token",
#         )
#     return decode_token(creds.credentials)
async def current_user(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if creds is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer token",
        )
    return decode_token(creds.credentials)
