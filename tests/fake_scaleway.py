"""A stand-in for Scaleway's OpenAI-compatible API, over real HTTP.

It lets the paid path (speech-to-text, then the language model) run end to end
through the real openai client, with no key and no cost. Each test sets what
the fake should answer and reads back what the app sent.
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Fake:
    def __init__(self):
        self.transcripts: list[str] = []          # answered in order, one per transcription call
        self.chat_reply: str = "{}"
        self.chat_status = 200
        self.stt_status = 200
        self.requests: list[dict] = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()

    def _handler(self):
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, status, body):
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                rec = {"path": self.path, "auth": self.headers.get("Authorization"), "body": body}
                fake.requests.append(rec)
                if self.path.endswith("/audio/transcriptions"):
                    if fake.stt_status != 200:
                        return self._send(fake.stt_status, {"error": {"message": "down"}})
                    return self._send(200, {"text": fake.transcripts.pop(0) if fake.transcripts else ""})
                if self.path.endswith("/chat/completions"):
                    rec["json"] = json.loads(body)
                    if fake.chat_status != 200:
                        return self._send(fake.chat_status, {"error": {"message": "down"}})
                    return self._send(200, {
                        "id": "x", "object": "chat.completion", "created": 0, "model": rec["json"]["model"],
                        "choices": [{"index": 0, "finish_reason": "stop",
                                     "message": {"role": "assistant", "content": fake.chat_reply}}],
                        "usage": {"prompt_tokens": 812, "completion_tokens": 143, "total_tokens": 955}})
                self._send(404, {"error": {"message": "no route"}})

        return H
