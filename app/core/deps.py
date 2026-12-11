from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request

from app.core.db import tenant_connection
from app.core.security import decode_token


@dataclass
class CurrentUser:
    user_id: str
    role: str


async def get_current_user(request: Request) -> CurrentUser:
    token = None
    auth_header = request.headers.get("authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        token = auth_header.split(" ", 1)[1]
    if token is None:
        token = request.cookies.get("access_token")
    if token is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = decode_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    if payload.get("type") != "access":
        raise HTTPException(status_code=401, detail="Invalid token type")
    return CurrentUser(user_id=payload["sub"], role=payload.get("role", "STANDARD_USER"))


def require_roles(*roles: str):
    async def _dep(current_user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if current_user.role not in roles:
            raise HTTPException(status_code=403, detail="Insufficient role")
        return current_user

    return _dep


async def get_tenant_conn(current_user: CurrentUser = Depends(get_current_user)):
    async with tenant_connection(current_user.user_id) as conn:
        yield conn
