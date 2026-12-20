"""Authentication, bcrypt password verification, signed HttpOnly session cookies, and rate limiting."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from collections import defaultdict, deque
from typing import Optional

import bcrypt
from fastapi import HTTPException, Request, Response, status

from app.config import Settings

COOKIE_NAME = "scenaria_session"
MAX_LOGIN_ATTEMPTS = 10
LOGIN_WINDOW_SECONDS = 300


class AuthManager:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._password_hash: Optional[bytes] = None
        self._failed_attempts: dict[str, deque[float]] = defaultdict(deque)
        self._init_password_hash()

    def _init_password_hash(self) -> None:
        if self._settings.admin_password_hash:
            raw_hash = self._settings.admin_password_hash.encode("utf-8")
            if not raw_hash.startswith((b"$2a$", b"$2b$", b"$2y$")):
                raise ValueError("ADMIN_PASSWORD_HASH must be a valid bcrypt hash ($2b$...).")
            self._password_hash = raw_hash
        elif self._settings.admin_password:
            self._password_hash = bcrypt.hashpw(
                self._settings.admin_password.encode("utf-8"),
                bcrypt.gensalt(rounds=12),
            )
        else:
            self._password_hash = None

    @property
    def is_configured(self) -> bool:
        return self._password_hash is not None

    def _client_ip(self, request: Request) -> str:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

    def check_rate_limit(self, request: Request) -> None:
        ip = self._client_ip(request)
        now = time.time()
        attempts = self._failed_attempts[ip]
        while attempts and now - attempts[0] > LOGIN_WINDOW_SECONDS:
            attempts.popleft()
        if len(attempts) >= MAX_LOGIN_ATTEMPTS:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Trop de tentatives de connexion. Réessayez dans quelques minutes.",
            )

    def record_failure(self, request: Request) -> None:
        ip = self._client_ip(request)
        self._failed_attempts[ip].append(time.time())

    def clear_failures(self, request: Request) -> None:
        ip = self._client_ip(request)
        self._failed_attempts.pop(ip, None)

    def verify_password(self, password: str) -> bool:
        if not self._password_hash or not password:
            return False
        try:
            return bcrypt.checkpw(password.encode("utf-8"), self._password_hash)
        except ValueError:
            return False

    def create_session_token(self) -> str:
        now = int(time.time())
        payload = {
            "sub": "admin",
            "iat": now,
            "exp": now + self._settings.session_ttl_seconds,
        }
        payload_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        payload_b64 = base64.urlsafe_b64encode(payload_bytes).rstrip(b"=").decode("ascii")
        sig = hmac.new(
            self._settings.session_secret.encode("utf-8"),
            payload_b64.encode("ascii"),
            hashlib.sha256,
        ).digest()
        sig_b64 = base64.urlsafe_b64encode(sig).rstrip(b"=").decode("ascii")
        return f"{payload_b64}.{sig_b64}"

    def verify_session_token(self, token: Optional[str]) -> bool:
        if not token or "." not in token:
            return False
        try:
            payload_b64, sig_b64 = token.split(".", 1)
            expected_sig = hmac.new(
                self._settings.session_secret.encode("utf-8"),
                payload_b64.encode("ascii"),
                hashlib.sha256,
            ).digest()
            expected_sig_b64 = base64.urlsafe_b64encode(expected_sig).rstrip(b"=").decode("ascii")
            if not hmac.compare_digest(sig_b64, expected_sig_b64):
                return False
            padding = "=" * (-len(payload_b64) % 4)
            payload = json.loads(base64.urlsafe_b64decode(payload_b64 + padding).decode("utf-8"))
            if payload.get("sub") != "admin":
                return False
            if int(payload.get("exp", 0)) < int(time.time()):
                return False
            return True
        except Exception:
            return False

    def _should_set_secure_cookie(self, request: Request) -> bool:
        mode = self._settings.cookie_secure_mode
        if mode == "true":
            return True
        if mode == "false":
            return False
        forwarded_proto = request.headers.get("x-forwarded-proto", "").lower()
        return request.url.scheme == "https" or forwarded_proto == "https"

    def set_session_cookie(self, response: Response, request: Request, token: str) -> None:
        response.set_cookie(
            key=COOKIE_NAME,
            value=token,
            max_age=self._settings.session_ttl_seconds,
            httponly=True,
            samesite="lax",
            secure=self._should_set_secure_cookie(request),
            path="/",
        )

    def clear_session_cookie(self, response: Response) -> None:
        response.delete_cookie(key=COOKIE_NAME, path="/", samesite="lax", httponly=True)

    def is_authenticated(self, request: Request) -> bool:
        token = request.cookies.get(COOKIE_NAME)
        return self.verify_session_token(token)

    def require_auth(self, request: Request) -> None:
        if not self.is_authenticated(request):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentification requise.",
            )
