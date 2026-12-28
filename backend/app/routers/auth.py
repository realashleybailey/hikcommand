import json
import secrets
from typing import Optional
from urllib.parse import urlparse
from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlmodel import Session, select
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)
from ..auth import (
    COOKIE_NAME,
    create_session_token,
    generate_api_key,
    get_current_user,
    verify_password,
)
from ..db import get_session, hash_password
from ..models import ApiKey, OIDCProvider, PasskeyCredential, User

router = APIRouter(prefix="/api", tags=["Auth & API Keys"])

_PASSKEY_CHALLENGES: dict[str, bytes] = {}


def _rp_id(request: Request) -> str:
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.hostname or "localhost"
    return host.split(":")[0]


def _origin(request: Request) -> str:
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or "localhost"
    return f"{proto}://{host}"


class LoginBody(BaseModel):
    username: str
    password: str


class PasswordChangeBody(BaseModel):
    current_password: str
    new_password: str


class ApiKeyCreateBody(BaseModel):
    name: str
    scopes: str = "admin"


class OIDCUpdateBody(BaseModel):
    name: str = "Primary SSO"
    enabled: bool
    discovery_url: str
    client_id: str
    client_secret: Optional[str] = None
    scopes: str = "openid profile email"
    auto_create_users: bool = True


class PasskeyVerifyBody(BaseModel):
    name: str = "Passkey"
    credential: dict


@router.get("/auth/methods")
def auth_methods(session: Session = Depends(get_session)):
    oidc = session.exec(select(OIDCProvider).where(OIDCProvider.enabled == True)).all()
    has_passkeys = session.exec(select(PasskeyCredential)).first() is not None
    return {
        "password": True,
        "passkeys": has_passkeys,
        "oidc": [{"id": p.id, "name": p.name} for p in oidc],
    }


@router.post("/auth/login")
def login(body: LoginBody, response: Response, session: Session = Depends(get_session)):
    user = session.exec(select(User).where(User.username == body.username)).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    token = create_session_token(user)
    response.set_cookie(COOKIE_NAME, token, httponly=True, samesite="lax", max_age=7 * 86400)
    return {"user": {"id": user.id, "username": user.username, "display_name": user.display_name, "role": user.role}}


@router.post("/auth/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME)
    return {"ok": True}


@router.get("/auth/me")
def me(user: User = Depends(get_current_user)):
    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name,
        "email": user.email,
        "role": user.role,
    }


@router.post("/auth/password")
def change_password(body: PasswordChangeBody, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    if user.password_hash and not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password incorrect")
    user.password_hash = hash_password(body.new_password)
    session.add(user)
    session.commit()
    return {"ok": True}


# --- Passkeys (WebAuthn) ---

@router.get("/auth/passkeys")
def list_passkeys(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    rows = session.exec(select(PasskeyCredential).where(PasskeyCredential.user_id == user.id)).all()
    return [{"id": r.id, "name": r.name, "created_at": r.created_at} for r in rows]


@router.delete("/auth/passkeys/{pk_id}")
def delete_passkey(pk_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    row = session.get(PasskeyCredential, pk_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Passkey not found")
    session.delete(row)
    session.commit()
    return {"ok": True}


@router.post("/auth/passkey/register/options")
def passkey_register_options(request: Request, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    opts = generate_registration_options(
        rp_id=_rp_id(request),
        rp_name="HikCommand",
        user_id=str(user.id).encode("utf-8"),
        user_name=user.username,
        user_display_name=user.display_name or user.username,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.PREFERRED,
        ),
    )
    _PASSKEY_CHALLENGES[f"reg:{user.id}"] = opts.challenge
    return json.loads(options_to_json(opts))


@router.post("/auth/passkey/register/verify")
def passkey_register_verify(body: PasskeyVerifyBody, request: Request, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    challenge = _PASSKEY_CHALLENGES.pop(f"reg:{user.id}", None)
    if not challenge:
        raise HTTPException(status_code=400, detail="Missing registration challenge")
    verification = verify_registration_response(
        credential=body.credential,
        expected_challenge=challenge,
        expected_rp_id=_rp_id(request),
        expected_origin=_origin(request),
    )
    pk = PasskeyCredential(
        user_id=user.id,
        name=body.name or "Passkey",
        credential_id=bytes_to_base64url(verification.credential_id),
        public_key=bytes_to_base64url(verification.credential_public_key),
        sign_count=verification.sign_count,
    )
    session.add(pk)
    session.commit()
    return {"ok": True, "id": pk.id, "name": pk.name}


@router.post("/auth/passkey/login/options")
def passkey_login_options(request: Request):
    opts = generate_authentication_options(
        rp_id=_rp_id(request),
        user_verification=UserVerificationRequirement.PREFERRED,
    )
    cid = secrets.token_urlsafe(16)
    _PASSKEY_CHALLENGES[f"auth:{cid}"] = opts.challenge
    data = json.loads(options_to_json(opts))
    data["challenge_id"] = cid
    return data


@router.post("/auth/passkey/login/verify")
def passkey_login_verify(body: dict, request: Request, response: Response, session: Session = Depends(get_session)):
    cid = body.get("challenge_id", "")
    challenge = _PASSKEY_CHALLENGES.pop(f"auth:{cid}", None)
    if not challenge:
        raise HTTPException(status_code=400, detail="Missing or expired challenge")
    cred = body.get("credential", {})
    cred_id = cred.get("id", "")
    pk = session.exec(select(PasskeyCredential).where(PasskeyCredential.credential_id == cred_id)).first()
    if not pk:
        raise HTTPException(status_code=401, detail="Unknown passkey")
    verification = verify_authentication_response(
        credential=cred,
        expected_challenge=challenge,
        expected_rp_id=_rp_id(request),
        expected_origin=_origin(request),
        credential_public_key=base64url_to_bytes(pk.public_key),
        credential_current_sign_count=pk.sign_count,
    )
    pk.sign_count = verification.new_sign_count
    session.add(pk)
    user = session.get(User, pk.user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User inactive")
    session.commit()
    token = create_session_token(user)
    response.set_cookie(COOKIE_NAME, token, httponly=True, samesite="lax", max_age=7 * 86400)
    return {"user": {"id": user.id, "username": user.username, "display_name": user.display_name, "role": user.role}}


# --- OIDC ---

@router.get("/auth/oidc/config")
def get_oidc_config(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    p = session.exec(select(OIDCProvider)).first()
    if not p:
        return {}
    return {
        "id": p.id,
        "name": p.name,
        "enabled": p.enabled,
        "discovery_url": p.discovery_url,
        "client_id": p.client_id,
        "has_secret": bool(p.client_secret),
        "scopes": p.scopes,
        "auto_create_users": p.auto_create_users,
    }


@router.put("/auth/oidc/config")
def update_oidc_config(body: OIDCUpdateBody, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    p = session.exec(select(OIDCProvider)).first()
    if not p:
        p = OIDCProvider(name=body.name)
    p.name = body.name
    p.enabled = body.enabled
    p.discovery_url = body.discovery_url
    p.client_id = body.client_id
    if body.client_secret:
        p.client_secret = body.client_secret
    p.scopes = body.scopes
    p.auto_create_users = body.auto_create_users
    session.add(p)
    session.commit()
    return {"ok": True}


@router.get("/auth/oidc/login")
async def oidc_login(request: Request, session: Session = Depends(get_session)):
    p = session.exec(select(OIDCProvider).where(OIDCProvider.enabled == True)).first()
    if not p or not p.discovery_url or not p.client_id:
        raise HTTPException(status_code=400, detail="OIDC is not configured or enabled")
    oauth = OAuth()
    oauth.register(
        name="sso",
        client_id=p.client_id,
        client_secret=p.client_secret,
        server_metadata_url=p.discovery_url,
        client_kwargs={"scope": p.scopes},
    )
    redirect_uri = f"{_origin(request)}/api/auth/oidc/callback"
    return await oauth.sso.authorize_redirect(request, redirect_uri)


@router.get("/auth/oidc/callback")
async def oidc_callback(request: Request, response: Response, session: Session = Depends(get_session)):
    p = session.exec(select(OIDCProvider).where(OIDCProvider.enabled == True)).first()
    if not p:
        raise HTTPException(status_code=400, detail="OIDC disabled")
    oauth = OAuth()
    oauth.register(
        name="sso",
        client_id=p.client_id,
        client_secret=p.client_secret,
        server_metadata_url=p.discovery_url,
        client_kwargs={"scope": p.scopes},
    )
    token_data = await oauth.sso.authorize_access_token(request)
    userinfo = token_data.get("userinfo") or {}
    sub = userinfo.get("sub")
    if not sub:
        raise HTTPException(status_code=400, detail="OIDC response missing sub")
    user = session.exec(select(User).where(User.oidc_subject == sub)).first()
    if not user:
        email = userinfo.get("email")
        uname = userinfo.get("preferred_username") or email or f"oidc_{sub[:8]}"
        user = session.exec(select(User).where(User.username == uname)).first()
        if user:
            user.oidc_subject = sub
        elif p.auto_create_users:
            user = User(
                username=uname,
                display_name=userinfo.get("name") or uname,
                email=email,
                oidc_subject=sub,
                role="admin",
            )
            session.add(user)
        else:
            raise HTTPException(status_code=403, detail="User auto-provisioning disabled")
        session.commit()
        session.refresh(user)
    jwt_token = create_session_token(user)
    redirect = Response(status_code=302, headers={"Location": "/"})
    redirect.set_cookie(COOKIE_NAME, jwt_token, httponly=True, samesite="lax", max_age=7 * 86400)
    return redirect


# --- API Keys ---

@router.get("/keys")
def list_api_keys(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    rows = session.exec(select(ApiKey).where(ApiKey.user_id == user.id)).all()
    return [
        {"id": r.id, "name": r.name, "prefix": r.prefix, "scopes": r.scopes, "last_used_at": r.last_used_at, "created_at": r.created_at}
        for r in rows
    ]


@router.post("/keys")
def create_api_key(body: ApiKeyCreateBody, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    raw, prefix, khash = generate_api_key()
    row = ApiKey(user_id=user.id, name=body.name, prefix=prefix, key_hash=khash, scopes=body.scopes)
    session.add(row)
    session.commit()
    session.refresh(row)
    return {"id": row.id, "name": row.name, "prefix": row.prefix, "key": raw}


@router.delete("/keys/{key_id}")
def revoke_api_key(key_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    row = session.get(ApiKey, key_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="API key not found")
    session.delete(row)
    session.commit()
    return {"ok": True}
