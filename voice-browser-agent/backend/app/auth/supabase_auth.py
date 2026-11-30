"""
Supabase JWT authentication and user-isolation dependencies.

Design:
- Production (`ENV=production` or `RENDER=true`) ALWAYS requires valid auth.
- Validates JWT structure (`iss`, `aud`, `exp`, `sub`) and verifies tokens
  against Supabase Auth (`/auth/v1/user`) using `SUPABASE_PUBLISHABLE_KEY`
  with a short-lived in-memory cache (max 30s, never exceeding token `exp`).
- Never trusts client-supplied user IDs; `user_id` always comes from the
  verified token's `sub` claim.
- In explicit offline test mode (`AUTH_MODE=offline_test` with `AUTH_TEST_SECRET`,
  never allowed in production), validates HMAC-SHA256 test tokens for
  deterministic multi-user isolation testing without network calls.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import time
import uuid
from dataclasses import dataclass

import httpx
from fastapi import Depends, HTTPException, Request, status

logger = logging.getLogger("vba.auth")

_TOKEN_CACHE: dict[str, tuple[AuthUser, float]] = {}
_CACHE_TTL_SECONDS = 30.0
_OFFLINE_DEFAULT_USER_ID = "00000000-0000-4000-8000-000000000001"


@dataclass(frozen=True)
class AuthUser:
    """Verified authenticated user identity."""
    user_id: str
    email: str | None
    access_token: str
    exp: int


def is_production_env() -> bool:
    """Return True if running in production (Render or ENV=production)."""
    return (
        os.environ.get("ENV", "").strip().lower() == "production"
        or os.environ.get("RENDER", "").strip().lower() == "true"
    )


def get_auth_mode() -> str:
    """
    Determine active auth mode:
      - 'required': always require valid Supabase (or test) JWT
      - 'offline_test': accept HMAC-SHA256 test tokens signed with AUTH_TEST_SECRET
      - 'disabled': only allowed in local dev / MOCK_LLM=1 offline suites
    """
    if is_production_env():
        return "required"
    explicit = os.environ.get("AUTH_MODE", "").strip().lower()
    if explicit in ("required", "offline_test", "disabled"):
        return explicit
    if os.environ.get("MOCK_LLM", "") == "1":
        return "disabled"
    if os.environ.get("SUPABASE_URL", "") and os.environ.get("SUPABASE_PUBLISHABLE_KEY", ""):
        return "required"
    return "disabled"


def is_auth_required() -> bool:
    return get_auth_mode() in ("required", "offline_test")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def create_offline_test_token(
    user_id: str,
    email: str = "test@example.com",
    exp_offset: int = 3600,
    secret: str | None = None,
) -> str:
    """Create a deterministic HS256 JWT for offline multi-user tests only."""
    if is_production_env():
        raise RuntimeError("create_offline_test_token is forbidden in production.")
    key = secret or os.environ.get("AUTH_TEST_SECRET", "")
    if not key:
        raise RuntimeError("AUTH_TEST_SECRET must be set to create offline test tokens.")
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode("utf-8"))
    now = int(time.time())
    payload = _b64url_encode(
        json.dumps({
            "sub": user_id,
            "email": email,
            "aud": "authenticated",
            "iss": "offline-test",
            "iat": now,
            "exp": now + exp_offset,
        }).encode("utf-8")
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = _b64url_encode(hmac.new(key.encode("utf-8"), signing_input, hashlib.sha256).digest())
    return f"{header}.{payload}.{sig}"


def _decode_jwt_claims(token: str) -> dict:
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Malformed JWT.")
    try:
        claims = json.loads(_b64url_decode(parts[1]).decode("utf-8"))
    except Exception as exc:
        raise ValueError("Invalid JWT payload.") from exc
    if not isinstance(claims, dict):
        raise ValueError("JWT claims must be a JSON object.")
    return claims


def _validate_basic_claims(claims: dict, expected_iss: str | None = None) -> tuple[str, int, str | None]:
    sub = claims.get("sub")
    if not sub or not isinstance(sub, str):
        raise ValueError("Missing subject claim.")
    try:
        uuid.UUID(sub)
    except ValueError as exc:
        raise ValueError("Subject claim must be a valid UUID.") from exc

    exp = claims.get("exp")
    if not isinstance(exp, (int, float)) or int(exp) <= int(time.time()):
        raise ValueError("Token has expired.")

    aud = claims.get("aud")
    if aud != "authenticated" and (not isinstance(aud, list) or "authenticated" not in aud):
        raise ValueError("Invalid token audience.")

    if expected_iss and claims.get("iss") != expected_iss:
        raise ValueError("Invalid token issuer.")

    email = claims.get("email") if isinstance(claims.get("email"), str) else None
    return sub, int(exp), email


def _verify_offline_test_token(token: str) -> AuthUser:
    secret = os.environ.get("AUTH_TEST_SECRET", "")
    if not secret:
        raise ValueError("Offline test auth secret is not configured.")
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Malformed JWT.")
    signing_input = f"{parts[0]}.{parts[1]}".encode("ascii")
    expected_sig = _b64url_encode(
        hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    )
    if not hmac.compare_digest(parts[2], expected_sig):
        raise ValueError("Invalid token signature.")
    claims = _decode_jwt_claims(token)
    sub, exp, email = _validate_basic_claims(claims, expected_iss="offline-test")
    return AuthUser(user_id=sub, email=email, access_token=token, exp=exp)


async def verify_access_token(token: str) -> AuthUser:
    """
    Validate a Supabase (or offline_test) access token.

    Raises ValueError on any invalid, expired, or unverified token.
    Never logs the token itself.
    """
    if not token or not isinstance(token, str) or len(token) > 8192:
        raise ValueError("Invalid token.")

    mode = get_auth_mode()
    if mode == "offline_test" and not is_production_env():
        return _verify_offline_test_token(token)

    supabase_url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    publishable_key = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "").strip()
    if not supabase_url or not publishable_key:
        raise ValueError("Supabase authentication is not configured.")

    claims = _decode_jwt_claims(token)
    sub, exp, claim_email = _validate_basic_claims(claims, expected_iss=f"{supabase_url}/auth/v1")

    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = time.time()
    cached = _TOKEN_CACHE.get(token_hash)
    if cached is not None:
        user, cached_until = cached
        if now < cached_until and now < user.exp:
            return user
        _TOKEN_CACHE.pop(token_hash, None)

    # Authoritatively verify signature & session revocation with Supabase Auth.
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(
                f"{supabase_url}/auth/v1/user",
                headers={
                    "apikey": publishable_key,
                    "Authorization": f"Bearer {token}",
                },
            )
    except httpx.HTTPError as exc:
        logger.warning("Supabase auth verification request failed: %s", type(exc).__name__)
        raise ValueError("Authentication service unavailable.") from exc

    if resp.status_code != 200:
        raise ValueError("Token rejected by authentication server.")

    data = resp.json()
    remote_id = data.get("id")
    if remote_id != sub:
        raise ValueError("Token subject mismatch.")

    user = AuthUser(
        user_id=sub,
        email=data.get("email") or claim_email,
        access_token=token,
        exp=exp,
    )
    _TOKEN_CACHE[token_hash] = (user, min(now + _CACHE_TTL_SECONDS, float(exp)))
    # Bound cache size
    if len(_TOKEN_CACHE) > 512:
        oldest_key = next(iter(_TOKEN_CACHE))
        _TOKEN_CACHE.pop(oldest_key, None)
    return user


def clear_token_cache() -> None:
    """Clear the verified-token cache (used in tests or shutdown)."""
    _TOKEN_CACHE.clear()


def _extract_bearer(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header:
        return None
    parts = auth_header.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1].strip() or None


async def get_current_user(request: Request) -> AuthUser:
    """FastAPI dependency returning the verified AuthUser or raising 401."""
    mode = get_auth_mode()
    if mode == "disabled":
        return AuthUser(
            user_id=_OFFLINE_DEFAULT_USER_ID,
            email="offline@local.test",
            access_token="",
            exp=int(time.time()) + 86400,
        )

    token = _extract_bearer(request)

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return await verify_access_token(token)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
