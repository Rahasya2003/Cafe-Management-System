from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from cryptography.fernet import Fernet
from jose import JWTError, jwt
from pwdlib import PasswordHash

from app.core.config import get_settings
from app.core.errors import AppError

password_hasher = PasswordHash.recommended()


def hash_secret(plain: str) -> str:
    return password_hasher.hash(plain)


def verify_secret(plain: str, hashed: str) -> bool:
    try:
        return password_hasher.verify(plain, hashed)
    except Exception:
        return False


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def generate_qr_token() -> str:
    """Generate a high-entropy, URL-safe opaque token for a permanent table QR URL."""
    return secrets.token_urlsafe(24)


def _get_fernet() -> Fernet:
    secret = get_settings().qr_encryption_secret.encode("utf-8")
    key = base64.urlsafe_b64encode(hashlib.sha256(secret).digest())
    return Fernet(key)


def encrypt_qr_token(raw_token: str) -> str:
    return _get_fernet().encrypt(raw_token.encode("utf-8")).decode("utf-8")


def decrypt_qr_token(encrypted_token: str) -> str:
    return _get_fernet().decrypt(encrypted_token.encode("utf-8")).decode("utf-8")


def create_local_access_token(
    subject: str,
    role: str,
    email: str | None = None,
    session_id: str | None = None,
) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=settings.jwt_expire_minutes)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "email": email,
        "sid": session_id,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "iss": "cafe-management-local",
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


_jwks_cache: dict[str, Any] = {}


def verify_access_token(token: str) -> dict[str, Any]:
    """
    Validate staff access token using either local JWT (AUTH_MODE=mock)
    or Amazon Cognito JWKS (AUTH_MODE=cognito).
    """
    settings = get_settings()
    if settings.auth_mode == "cognito":
        return _verify_cognito_jwt(token, settings.aws_region, settings.cognito_user_pool_id, settings.cognito_app_client_id)

    try:
        return jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=["HS256"],
            issuer="cafe-management-local",
        )
    except JWTError as exc:
        raise AppError(401, "INVALID_TOKEN", "Session token is invalid or expired.") from exc


def _verify_cognito_jwt(
    token: str,
    region: str,
    user_pool_id: str,
    client_id: str,
) -> dict[str, Any]:
    issuer = f"https://cognito-idp.{region}.amazonaws.com/{user_pool_id}"
    jwks_url = f"{issuer}/.well-known/jwks.json"

    jwks = _jwks_cache.get(jwks_url)
    if not jwks:
        resp = httpx.get(jwks_url, timeout=5.0)
        resp.raise_for_status()
        jwks = resp.json()
        _jwks_cache[jwks_url] = jwks

    try:
        headers = jwt.get_unverified_header(token)
        kid = headers.get("kid")
        key = next((k for k in jwks.get("keys", []) if k.get("kid") == kid), None)
        if not key:
            raise AppError(401, "INVALID_TOKEN", "Signing key not found for Cognito token.")
        payload = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            audience=client_id,
            issuer=issuer,
        )
        return payload
    except JWTError as exc:
        raise AppError(401, "INVALID_TOKEN", "Cognito token is invalid or expired.") from exc
