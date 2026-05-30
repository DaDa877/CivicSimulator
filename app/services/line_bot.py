from __future__ import annotations

import base64
import hashlib
import hmac
import json
from typing import Any

from app.store import InMemoryStore


class LineBotService:
    def __init__(self, store: InMemoryStore, channel_secret: str) -> None:
        self.store = store
        self.channel_secret = channel_secret

    def verify_signature(self, body: bytes, signature: str | None) -> bool:
        if not self.channel_secret:
            return True
        if not signature:
            return False
        digest = hmac.new(self.channel_secret.encode("utf-8"), body, hashlib.sha256).digest()
        expected = base64.b64encode(digest).decode("utf-8")
        return hmac.compare_digest(expected, signature)

    def parse_events(self, body: bytes) -> list[dict[str, Any]]:
        payload = json.loads(body.decode("utf-8"))
        events = payload.get("events", [])
        if isinstance(events, list):
            return [e for e in events if isinstance(e, dict)]
        return []

