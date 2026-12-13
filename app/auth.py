"""Personal logins: each person at each company signs in with their own email.

Sign-in is Supabase Auth (the same EU project as the database; included in the
plan). The server does the sign-in for the browser, so the screens need no
Supabase library:

    POST /api/auth/login {email, password}  -> two httponly cookies
    (sb_access: a short-lived signed token; sb_refresh: renews it)

On every request the access token is checked here (its signature, against the
project's public keys, or the legacy JWT secret), and the person is looked up
in `members`: which company they belong to and their role. An expired token is
renewed with the refresh token and the cookies are replaced.

Roles:
  technician  record jobs, answer questions, add photos
  manager     also edit lines, approve, change site settings, see prices
  admin       also add and remove people of the company

No email is sent by Supabase in this flow: an admin adds a person with a
one-time password (shown once), and the person picks their own at first sign
in. Magic links and "forgot password" need a custom SMTP sender in Supabase
(free tiers exist); see LOGINS.md.
"""
from __future__ import annotations

import json
import os
import secrets
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from . import db, filestore

URL = (os.getenv("SUPABASE_URL") or "").rstrip("/")
# Any project API key works as apikey for sign-in; the admin calls need the
# secret key. filestore already reads the secret key.
JWT_SECRET = os.getenv("SUPABASE_JWT_SECRET", "")     # only for projects still on the legacy HS256 secret

ROLES = ("technician", "manager", "admin")
RANK = {r: i for i, r in enumerate(ROLES)}


def enabled() -> bool:
    """Supabase is configured and the members table exists (LOGINS.md, step 2)."""
    return bool(URL and filestore.KEY and db.ENABLED and db.has_members_table())


class AuthError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


@dataclass
class Person:
    user_id: str
    email: str
    name: str
    company_id: str
    role: str
    must_change_password: bool = False

    def can(self, role: str) -> bool:
        return RANK[self.role] >= RANK[role]

    def public(self) -> dict:
        return {"email": self.email, "name": self.name, "company": self.company_id, "role": self.role,
                "must_change_password": self.must_change_password}


# ------------------------------------------------------------ Supabase Auth
def _call(method: str, path: str, body: dict | None = None, token: str | None = None) -> dict:
    headers = {"apikey": filestore.KEY, "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    elif filestore.KEY.startswith("eyJ"):              # legacy service_role JWT
        headers["Authorization"] = f"Bearer {filestore.KEY}"
    req = urllib.request.Request(f"{URL}/auth/v1{path}", method=method, headers=headers,
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read())
        except Exception:
            detail = {}
        msg = detail.get("msg") or detail.get("error_description") or detail.get("message") or str(e)
        raise AuthError(e.code, msg)


def sign_in(email: str, password: str) -> dict:
    """{access_token, refresh_token, ...}"""
    try:
        return _call("POST", "/token?grant_type=password", {"email": email.strip().lower(), "password": password})
    except AuthError as e:
        if e.status in (400, 401):
            raise AuthError(401, "Wrong email or password")
        if e.status == 429:
            raise AuthError(429, "Too many sign-ins. Wait a few minutes.")
        raise


def refresh(refresh_token: str) -> dict:
    return _call("POST", "/token?grant_type=refresh_token", {"refresh_token": refresh_token})


def sign_out(access_token: str) -> None:
    try:
        _call("POST", "/logout", {}, token=access_token)
    except Exception as e:                              # signing out locally still works
        print(f"[auth] logout: {e!r}")


def set_own_password(access_token: str, password: str) -> None:
    _call("PUT", "/user", {"password": password}, token=access_token)


def admin_create_user(email: str, password: str) -> str:
    out = _call("POST", "/admin/users", {"email": email.strip().lower(), "password": password, "email_confirm": True})
    return out["id"]


def admin_set_password(user_id: str, password: str) -> None:
    _call("PUT", f"/admin/users/{user_id}", {"password": password})


def admin_delete_user(user_id: str) -> None:
    _call("DELETE", f"/admin/users/{user_id}")


def one_time_password() -> str:
    """Easy to read out or type on a phone: three groups of four."""
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3))


# --------------------------------------------------------------- tokens
_jwks: tuple[float, dict] = (0.0, {})


def _keys(kid: str | None = None) -> dict:
    """The project's public signing keys, cached for ten minutes, or one minute
    when a token names a key we don't have yet (Supabase rotated its keys)."""
    global _jwks
    age = time.monotonic() - _jwks[0]
    if age > 600 or not _jwks[1] or (kid not in _jwks[1] and age > 60):
        req = urllib.request.Request(f"{URL}/auth/v1/.well-known/jwks.json", headers={"apikey": filestore.KEY})
        with urllib.request.urlopen(req, timeout=10) as r:
            keys = json.loads(r.read()).get("keys", [])
        _jwks = (time.monotonic(), {k.get("kid"): k for k in keys})
    return _jwks[1]


def verify(token: str) -> dict | None:
    """The token's claims if it is valid and not expired, else None."""
    import jwt
    try:
        header = jwt.get_unverified_header(token)
        alg = header.get("alg")
        if alg == "HS256":
            if not JWT_SECRET:
                return None
            key = JWT_SECRET
        elif alg in ("ES256", "RS256"):
            jwk = _keys(header.get("kid")).get(header.get("kid"))
            if jwk is None:
                return None
            key = jwt.PyJWK(jwk).key
        else:
            return None
        return jwt.decode(token, key, algorithms=[alg], audience="authenticated", leeway=10)
    except jwt.ExpiredSignatureError:
        return None
    except jwt.PyJWTError:
        return None


_people: dict[str, tuple[float, dict | None]] = {}     # user id -> (when, member row): a role change or removal takes effect within 30 s


def forget_people() -> None:
    _people.clear()


def person_for(claims: dict) -> Person | None:
    uid = claims.get("sub", "")
    hit = _people.get(uid)
    if hit and time.monotonic() - hit[0] < 30:
        m = hit[1]
    else:
        m = db.member(uid)
        _people[uid] = (time.monotonic(), m)
    if m is None:
        return None
    return Person(user_id=m["user_id"], email=m["email"], name=m["name"], company_id=m["company_id"],
                  role=m["role"], must_change_password=m["must_change_password"])


def from_cookies(access: str, refresh_token: str) -> tuple[Person | None, dict | None]:
    """(the signed-in person, new tokens to set as cookies or None)."""
    if not (access or refresh_token) or not enabled():
        return None, None
    claims = verify(access) if access else None
    fresh = None
    if claims is None and refresh_token:
        try:
            fresh = refresh(refresh_token)
            claims = verify(fresh["access_token"])
        except Exception as e:
            print(f"[auth] refresh failed: {e!r}")
            return None, {}                      # {} = clear the cookies
    if claims is None:
        return None, {}
    return person_for(claims), fresh


# ---------------------------------------------------------------- people
def add_person(company_id: str, email: str, name: str, role: str) -> tuple[Person, str]:
    """A new person with a one-time password, returned once."""
    email = email.strip().lower()
    if "@" not in email or len(email) > 200:
        raise AuthError(400, "Not an email address")
    if role not in ROLES:
        raise AuthError(400, f"Role must be one of {', '.join(ROLES)}")
    if db.member_by_email(email):
        raise AuthError(409, "That email already has a login")
    pw = one_time_password()
    try:
        uid = admin_create_user(email, pw)
    except AuthError as e:
        if e.status == 422:
            raise AuthError(409, "That email already has a login")
        raise
    db.add_member(uid, company_id, email, (name or email.split("@")[0]).strip()[:100], role)
    return Person(uid, email, name, company_id, role, True), pw


def reset_password(user_id: str) -> str:
    pw = one_time_password()
    admin_set_password(user_id, pw)
    db.set_must_change(user_id, True)
    _people.pop(user_id, None)
    return pw


def remove_person(user_id: str) -> None:
    db.remove_member(user_id)
    _people.pop(user_id, None)
    try:
        admin_delete_user(user_id)
    except AuthError as e:
        if e.status != 404:
            raise
