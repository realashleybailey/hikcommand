import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
import bcrypt
import jwt
from fastapi import Cookie, Depends, Header, HTTPException, status
from sqlmodel import Session, select
from .config import get_secret_key
from .db import get_session
from .models import ApiKey, User

COOKIE_NAME = "hikcommand_session"
JWT_ALG = "HS256"
SESSION_HOURS = 24 * 7


def verify_password(password: str, password_hash: Optional[str]) -> bool:
    if not password_hash:
        return False
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def create_session_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=SESSION_HOURS)).timestamp()),
    }
    return jwt.encode(payload, get_secret_key(), algorithm=JWT_ALG)


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    raw = f"hikc_{secrets.token_urlsafe(32)}"
    return raw, raw[:12], hash_api_key(raw)


def get_current_user(
    session: Session = Depends(get_session),
    hikcommand_session: Optional[str] = Cookie(default=None),
    authorization: Optional[str] = Header(default=None),
    x_api_key: Optional[str] = Header(default=None),
) -> User:
    # 1. Check API Key (X-API-Key or Authorization: Bearer hikc_...)
    raw_api_key = x_api_key
    bearer_token = None
    if authorization and authorization.lower().startswith("bearer "):
        tok = authorization[7:].strip()
        if tok.startswith("hikc_"):
            raw_api_key = tok
        else:
            bearer_token = tok

    if raw_api_key:
        khash = hash_api_key(raw_api_key)
        api_key = session.exec(select(ApiKey).where(ApiKey.key_hash == khash)).first()
        if not api_key:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")
        user = session.get(User, api_key.user_id)
        if not user or not user.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive user")
        api_key.last_used_at = datetime.now(timezone.utc)
        session.add(api_key)
        session.commit()
        return user

    # 2. Check JWT session cookie or Bearer JWT
    token = bearer_token or hikcommand_session
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    try:
        payload = jwt.decode(token, get_secret_key(), algorithms=[JWT_ALG])
        user_id = int(payload["sub"])
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session")

    user = session.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return user
