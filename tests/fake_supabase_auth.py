"""Just enough of Supabase Auth (GoTrue) for app/auth.py, on a local port.

Signs access tokens with ES256 and publishes the public key at
/auth/v1/.well-known/jwks.json, like a project on the new signing keys.
"""
from __future__ import annotations

import json
import secrets
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import jwt
from cryptography.hazmat.primitives.asymmetric import ec


class FakeAuth:
    def __init__(self, ttl: int = 3600):
        self.users: dict[str, dict] = {}            # id -> {email, password}
        self.refresh: dict[str, str] = {}           # refresh token -> user id
        self.ttl, self.calls = ttl, []
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.kid = "test-kid"
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def _send(self, code, body):
                raw = json.dumps(body).encode()
                self.send_response(code); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

            def _body(self):
                n = int(self.headers.get("Content-Length") or 0)
                return json.loads(self.rfile.read(n)) if n else {}

            def _bearer_user(self):
                tok = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
                try:
                    claims = jwt.decode(tok, outer.key.public_key(), algorithms=["ES256"], audience="authenticated")
                    return claims["sub"]
                except jwt.PyJWTError:
                    return None

            def do_GET(self):
                outer.calls.append(("GET", self.path))
                if self.path == "/auth/v1/.well-known/jwks.json":
                    jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(outer.key.public_key()))
                    return self._send(200, {"keys": [{**jwk, "kid": outer.kid, "alg": "ES256", "use": "sig"}]})
                self._send(404, {"msg": "not found"})

            def do_POST(self):
                outer.calls.append(("POST", self.path))
                b = self._body()
                if self.path == "/auth/v1/token?grant_type=password":
                    u = next((i for i, u in outer.users.items() if u["email"] == b.get("email")), None)
                    if u is None or outer.users[u]["password"] != b.get("password"):
                        return self._send(400, {"error": "invalid_grant", "error_description": "Invalid login credentials"})
                    return self._send(200, outer.tokens(u))
                if self.path == "/auth/v1/token?grant_type=refresh_token":
                    u = outer.refresh.pop(b.get("refresh_token"), None)
                    if u is None:
                        return self._send(400, {"error": "invalid_grant", "error_description": "Invalid Refresh Token"})
                    return self._send(200, outer.tokens(u))
                if self.path == "/auth/v1/logout":
                    return self._send(204, {})
                if self.path == "/auth/v1/admin/users":
                    if self.headers.get("apikey") != "sb_secret_test":
                        return self._send(401, {"msg": "no"})
                    if any(u["email"] == b["email"] for u in outer.users.values()):
                        return self._send(422, {"msg": "A user with this email address has already been registered"})
                    uid = str(uuid.uuid4())
                    outer.users[uid] = {"email": b["email"], "password": b["password"]}
                    return self._send(200, {"id": uid, "email": b["email"]})
                self._send(404, {"msg": "not found"})

            def do_PUT(self):
                outer.calls.append(("PUT", self.path))
                b = self._body()
                if self.path == "/auth/v1/user":
                    uid = self._bearer_user()
                    if uid is None:
                        return self._send(401, {"msg": "bad token"})
                    outer.users[uid]["password"] = b["password"]
                    return self._send(200, {"id": uid})
                if self.path.startswith("/auth/v1/admin/users/"):
                    uid = self.path.rsplit("/", 1)[1]
                    if uid not in outer.users:
                        return self._send(404, {"msg": "User not found"})
                    outer.users[uid]["password"] = b["password"]
                    return self._send(200, {"id": uid})
                self._send(404, {"msg": "not found"})

            def do_DELETE(self):
                outer.calls.append(("DELETE", self.path))
                uid = self.path.rsplit("/", 1)[1]
                if outer.users.pop(uid, None) is None:
                    return self._send(404, {"msg": "User not found"})
                self._send(200, {})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_port}"

    def tokens(self, uid: str) -> dict:
        now = int(time.time())
        access = jwt.encode({"sub": uid, "aud": "authenticated", "role": "authenticated", "iat": now,
                             "exp": now + self.ttl, "email": self.users[uid]["email"]},
                            self.key, algorithm="ES256", headers={"kid": self.kid})
        rt = secrets.token_urlsafe(16)
        self.refresh[rt] = uid
        return {"access_token": access, "refresh_token": rt, "token_type": "bearer", "expires_in": self.ttl}

    def close(self):
        self.srv.shutdown()
