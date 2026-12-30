"""Feishu sender: one text message through a group's custom bot webhook.

The secrets file (`~/.cape/notify.json` names it, e.g. ~/.cape/feishu.json, mode 600, never in a repository):

    {"webhook": "https://open.feishu.cn/open-apis/bot/v2/hook/<token>", "secret": "<the signing secret, or leave it out>"}

With "secret" the message is signed (the bot's signature check setting): sign = base64(HMAC-SHA256(key="<timestamp>\\n<secret>",
message="")), as Feishu documents for custom bots.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import urllib.request


def payload(text: str, secret: str | None, now: int | None = None) -> dict:
    body: dict = {"msg_type": "text", "content": {"text": text}}
    if secret:
        ts = str(int(time.time()) if now is None else now)
        key = f"{ts}\n{secret}".encode()
        body.update(timestamp=ts, sign=base64.b64encode(hmac.new(key, b"", hashlib.sha256).digest()).decode())
    return body


def send(text: str, secrets: str) -> None:
    with open(secrets) as f:
        cfg = json.load(f)
    if not str(cfg.get("webhook") or "").startswith("https://"):
        raise ValueError(f"{secrets}: no https webhook (see cape/members/mainline/notify/feishu.py for the format)")
    req = urllib.request.Request(cfg["webhook"], data=json.dumps(payload(text, cfg.get("secret"))).encode(),
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        reply = json.loads(resp.read().decode() or "{}")
    code = reply.get("code", reply.get("StatusCode", 0))
    if code != 0:
        raise RuntimeError(f"Feishu refused the message: code {code}, {reply.get('msg') or reply.get('StatusMessage')}")
