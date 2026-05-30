from __future__ import annotations

from typing import Any

import requests


class LineMessagingService:
    def __init__(self, channel_access_token: str) -> None:
        self.channel_access_token = channel_access_token

    @property
    def enabled(self) -> bool:
        return bool(self.channel_access_token)

    def reply_texts(self, reply_token: str, texts: list[str]) -> dict[str, Any] | None:
        if not self.channel_access_token:
            return None
        endpoint = "https://api.line.me/v2/bot/message/reply"
        headers = {
            "Authorization": f"Bearer {self.channel_access_token}",
            "Content-Type": "application/json",
        }
        messages = [{"type": "text", "text": t} for t in texts[:5]]
        payload = {"replyToken": reply_token, "messages": messages}
        resp = requests.post(endpoint, headers=headers, json=payload, timeout=12)
        resp.raise_for_status()
        if resp.content:
            return resp.json()
        return {}

