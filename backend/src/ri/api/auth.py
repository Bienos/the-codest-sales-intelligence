"""Authentication. OIDC (RS256 via JWKS) in staging/production; signed dev tokens only when env != production."""
from __future__ import annotations

import hashlib
import hmac
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

import jwt
from fastapi import Depends, HTTPException, Request

from ..access import Principal, principal_from_row
from ..config import Settings
from ..db import q1

SESSION_HOURS = 14 * 24       # a session lasts two weeks without use, and is renewed while the app is in use (so people stay signed in between visits)
MAX_SESSION_DAYS = 30         # a session can be renewed, but never beyond this long after the person last signed in with Google
GOOGLE_ISSUERS = {"https://accounts.google.com", "accounts.google.com"}


def session_key(s: Settings) -> str | None:
    secret = s.session_secret or s.dev_auth_secret
    return hmac.new(secret.encode(), b"ri-session-v1", hashlib.sha256).hexdigest() if secret else None


def issue_session(s: Settings, email: str, hours: int = SESSION_HOURS, auth_time: int | None = None) -> tuple[str, int]:
    """Our own signed session, so a person is not logged out every hour when the Google ID token expires. Still checked against the users table on every request.
    `auth_time` is when the person last proved who they are with Google; renewals carry it forward and stop after MAX_SESSION_DAYS."""
    key = session_key(s)
    if not key:
        raise HTTPException(503, "sessions are not configured: set RI_SESSION_SECRET")
    now = int(time.time())
    auth_time = auth_time or now
    if now - auth_time > MAX_SESSION_DAYS * 86400:
        raise HTTPException(401, "please sign in again")
    exp = min(now + hours * 3600, auth_time + MAX_SESSION_DAYS * 86400)
    return jwt.encode({"email": email, "typ": "session", "exp": exp, "auth_time": auth_time}, key, algorithm="HS256"), exp


class TokenVerifier:
    def __init__(self, settings: Settings, key_resolver: Callable[[str], Any] | None = None):
        self.s = settings
        self._resolver = key_resolver
        self._jwks = None

    def _key(self, token: str):
        if self._resolver:
            return self._resolver(token)
        if self._jwks is None:
            self._jwks = jwt.PyJWKClient(self.s.oidc_jwks_url)       # type: ignore[arg-type]
        return self._jwks.get_signing_key_from_jwt(token).key

    def session_claims(self, token: str) -> dict[str, Any] | None:
        key = session_key(self.s)
        if not key:
            return None
        try:
            claims = jwt.decode(token, key, algorithms=["HS256"], options={"require": ["exp", "email", "typ"]})
        except jwt.PyJWTError:
            return None
        if claims.get("typ") != "session":
            return None
        auth_time = int(claims.get("auth_time") or 0)
        if not auth_time or time.time() - auth_time > MAX_SESSION_DAYS * 86400:      # sessions from before the cap, or past it, end here
            return None
        return claims

    def _session_email(self, token: str) -> str | None:
        c = self.session_claims(token)
        return str(c["email"]).lower() if c else None

    def email_for(self, token: str) -> str:
        sess = self._session_email(token)
        if sess:
            dom = self.s.allowed_email_domain
            if dom and not sess.endswith("@" + dom):
                raise HTTPException(403, "email domain not allowed")
            return sess
        claims = self._sign_in_claims(token)
        email = str(claims["email"]).lower()
        dom = self.s.allowed_email_domain
        if dom and not email.endswith("@" + dom):
            raise HTTPException(403, "email domain not allowed")
        return email

    def profile_for(self, token: str) -> dict[str, str | None] | None:
        """The person's name and picture from a Google (or dev) sign-in token, checked exactly as for signing in.
        None for one of our own sessions, which carry neither. Only a picture served by Google over https is accepted."""
        if self.session_claims(token) is not None:
            return None
        claims = self._sign_in_claims(token)
        return {"name": clean_name(claims.get("name")), "picture": clean_picture(claims.get("picture"))}

    def _sign_in_claims(self, token: str) -> dict[str, Any]:
        """The verified claims of a sign-in token from the identity provider (or a dev token outside production)."""
        try:
            if self.s.auth_mode == "dev":
                if not self.s.dev_auth_allowed or not self.s.dev_auth_secret:
                    raise HTTPException(401, "dev auth unavailable")
                claims = jwt.decode(token, self.s.dev_auth_secret, algorithms=["HS256"], options={"require": ["exp", "email"]})
            else:
                issuers = [i.strip() for i in (self.s.oidc_issuer or "").split(",") if i.strip()]
                claims = jwt.decode(token, self._key(token), algorithms=["RS256"], audience=self.s.oidc_audience, issuer=issuers or None,
                                    options={"require": ["exp", "iss", "aud", "email"]})
                google = claims.get("iss") in GOOGLE_ISSUERS
                # Google always states whether it verified the address; other providers may omit it, but must not deny it
                if claims.get("email_verified") is False or (google and claims.get("email_verified") is not True):
                    raise HTTPException(401, "email not verified by the identity provider")
                dom = self.s.allowed_email_domain
                if google and dom and self.s.google_require_workspace and str(claims.get("hd") or "").lower() != dom:
                    # only accounts managed by the company's Google Workspace; a personal Google account registered on a work address is refused
                    raise HTTPException(403, "sign in with your company Google Workspace account")
        except jwt.PyJWTError as exc:
            raise HTTPException(401, "invalid or expired sign-in, please sign in again") from exc
        return claims


PICTURE_HOST = "googleusercontent.com"       # where Google serves profile pictures (lh3.googleusercontent.com and siblings)


def clean_name(v: Any) -> str | None:
    if not isinstance(v, str):
        return None
    v = " ".join(v.split())[:120]
    return v or None


def clean_picture(v: Any) -> str | None:
    if not isinstance(v, str) or len(v) > 1000:
        return None
    try:
        u = urlparse(v)
        host = (u.hostname or "").lower()
    except ValueError:
        return None
    return v if u.scheme == "https" and (host == PICTURE_HOST or host.endswith("." + PICTURE_HOST)) else None


def make_dev_token(secret: str, email: str, ttl: int = 3600, **claims: Any) -> str:
    return jwt.encode({"email": email, "exp": int(time.time()) + ttl, **claims}, secret, algorithm="HS256")


INTERNAL_PREFIX = "ri-internal."
INTERNAL_TTL_SECONDS = 300
# The only changes an assistant may make, and only the in-app one (a token issued with writes=True). Both stop at a draft: a draft campaign
# sends nothing, still needs a second person's approval, and is launched by hand in Lemlist. Everything else stays read-only.
INTERNAL_WRITES = frozenset({("POST", "/api/signal-campaigns/preview"), ("POST", "/api/signal-campaigns")})


def issue_internal(key: bytes, email: str, via: str, writes: bool = False) -> str:
    """A short-lived token the assistant tools use to read the app's own API AS an already-authenticated person (same role, same row scope).
    Signed with a key that exists only in this process's memory: it cannot be minted outside the running server and never leaves it.
    `writes` also opens the few draft-only changes in INTERNAL_WRITES; it is only ever set for the in-app assistant."""
    claims: dict[str, Any] = {"email": email, "typ": "internal", "via": via, "exp": int(time.time()) + INTERNAL_TTL_SECONDS}
    if writes:
        claims["writes"] = True
    return INTERNAL_PREFIX + jwt.encode(claims, key, algorithm="HS256")


def internal_email(request: Request, token: str) -> str | None:
    key = getattr(request.app.state, "internal_key", None)
    if not key or not token.startswith(INTERNAL_PREFIX):
        return None
    try:
        claims = jwt.decode(token[len(INTERNAL_PREFIX):], key, algorithms=["HS256"], options={"require": ["exp", "email", "typ"]})
    except jwt.PyJWTError as exc:
        raise HTTPException(401, "invalid or expired internal token") from exc
    if claims.get("typ") != "internal":
        raise HTTPException(401, "invalid internal token")
    if request.method != "GET":          # the assistants read; the in-app one may also prepare a draft campaign, and nothing else
        if not (claims.get("writes") is True and (request.method, request.url.path) in INTERNAL_WRITES):
            raise HTTPException(403, "the assistant can only read")
    return str(claims["email"]).lower()


def principal_dep(request: Request) -> Principal:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token")
    email = internal_email(request, auth[7:]) or request.app.state.verifier.email_for(auth[7:])
    with request.app.state.db.tx() as conn:
        u = q1(conn, "SELECT * FROM users WHERE lower(email)=%s AND active", (email,))
        if not u:
            u = _auto_join(conn, request.app.state.settings, email)
        if not u:
            conn.execute("INSERT INTO audit_events(actor, operation, record_type, detail) VALUES (%s,'login_denied_unknown_user','user','{}')", (email,))
            raise HTTPException(403, "no active account for this identity")
        return principal_from_row(u)


AUTO_JOIN_ROLES = {"bdm", "sales_manager", "research_analyst", "marketing", "delivery_expert", "compliance"}     # never admin


def _auto_join(conn: Any, s: Settings, email: str) -> dict[str, Any] | None:
    """Anyone with a verified address in the company's own domain gets an account the first time they sign in (role RI_AUTO_JOIN_ROLE,
    a salesperson by default), so nobody has to be added by hand. Someone an administrator deactivated stays out; other domains never get in."""
    dom, role = s.allowed_email_domain, s.auto_join_role
    if not dom or role not in AUTO_JOIN_ROLES or not email.endswith("@" + dom):
        return None
    if q1(conn, "SELECT 1 FROM users WHERE lower(email)=%s", (email,)):           # exists but deactivated: an administrator's decision
        return None
    name = " ".join(w.capitalize() for w in email.split("@")[0].replace("_", ".").replace("-", ".").split(".") if w) or email
    row = q1(conn, "INSERT INTO users(email, display_name, role) VALUES (%s,%s,%s) ON CONFLICT (email) DO NOTHING RETURNING *", (email, name, role))
    if row:
        conn.execute("INSERT INTO audit_events(actor, operation, record_type, detail) VALUES (%s,'user_auto_join','user',%s::jsonb)",
                     (email, '{"role": "%s"}' % role))
    return row or q1(conn, "SELECT * FROM users WHERE lower(email)=%s AND active", (email,))


def require(perm: str) -> Callable[[Principal], Principal]:
    def dep(p: Principal = Depends(principal_dep)) -> Principal:
        if not p.can(perm):
            raise HTTPException(403, f"missing permission {perm}")
        return p
    return dep
