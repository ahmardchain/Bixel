"""Calls to outside services, through Sprites connectors.

On a Sprite, every outside call goes to the Sprites connector gateway:

    https://api.sprites.dev/v1/gateway/<provider>/<connection_id>/<path>

The gateway adds the stored key, so no API key ever lives on the Sprite.
Set one variable per service with the connection's base URL, for example

    BIXEL_ANTHROPIC_URL=https://api.sprites.dev/v1/gateway/anthropic/conn_abc

For local development you can instead give a direct key (BIXEL_ANTHROPIC_KEY),
and with neither the service runs in mock mode, so the whole flow can be
tested with no accounts at all.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import time
from dataclasses import dataclass

import httpx

from . import config

log = logging.getLogger("bixel.gateway")


@dataclass
class Service:
    name: str            # ANTHROPIC, DEEPGRAM, BOX, BOX_UPLOAD, PINECONE
    direct_base: str     # public API base, used only with a local key
    auth_header: str     # header the direct key goes in
    auth_prefix: str = ""

    @property
    def gateway_base(self) -> str | None:
        return config.env(f"BIXEL_{self.name}_URL")

    @property
    def key(self) -> str | None:
        return config.env(f"BIXEL_{self.name}_KEY")

    @property
    def mode(self) -> str:
        if self.gateway_base:
            return "connector"
        if self.key:
            return "direct"
        return "mock"

    def url(self, path: str) -> str:
        base = self.gateway_base or self.direct_base
        return base.rstrip("/") + "/" + path.lstrip("/")

    def headers(self, extra: dict | None = None) -> dict:
        h = dict(extra or {})
        if self.mode == "direct":
            h[self.auth_header] = f"{self.auth_prefix}{self.key}"
        return h

    def request(self, method: str, path: str, **kw) -> httpx.Response:
        if self.mode == "mock":
            raise RuntimeError(f"{self.name} is in mock mode")
        kw["headers"] = self.headers(kw.get("headers"))
        timeout = kw.pop("timeout", 120)
        with httpx.Client(timeout=timeout, follow_redirects=True) as c:
            r = c.request(method, self.url(path), **kw)
        if r.status_code >= 400:
            log.warning("%s %s -> %s %s", self.name, path, r.status_code, r.text[:300])
        r.raise_for_status()
        return r


ANTHROPIC = Service("ANTHROPIC", "https://api.anthropic.com", "x-api-key")
DEEPGRAM = Service("DEEPGRAM", "https://api.deepgram.com", "Authorization", "Token ")
BOX = Service("BOX", "https://api.box.com", "Authorization", "Bearer ")
BOX_UPLOAD = Service("BOX_UPLOAD", "https://upload.box.com/api", "Authorization", "Bearer ")
PINECONE = Service("PINECONE", "https://api.pinecone.io", "Api-Key")
PINECONE_INDEX = Service("PINECONE_INDEX", "", "Api-Key")
GEMINI = Service("GEMINI", "https://generativelanguage.googleapis.com", "x-goog-api-key")


def _limit(kind: str, n: int = 1, check: bool = True) -> None:
    """Count a paid call against the open demo's limits."""
    from . import demo  # demo needs memory, which needs this file
    demo.spend(kind, n, check)


def model_mode() -> str:
    """Which brain is wired up: Anthropic first, then Gemini, else mock."""
    for s in (ANTHROPIC, GEMINI):
        if s.mode != "mock":
            return s.name.lower()
    return "mock"


def status() -> dict:
    out = {"model": model_mode()}
    out.update({s.name.lower(): s.mode for s in (DEEPGRAM, BOX, PINECONE_INDEX)})
    return out


# --------------------------------------------------------------------- model

def ask_model(system: str, text: str, image: bytes | None = None,
              image_type: str = "image/jpeg", max_tokens: int = 2000) -> str:
    """One call to the model. Returns the reply text."""
    _limit("lesson" if max_tokens > 300 else "note")
    if ANTHROPIC.mode == "mock" and GEMINI.mode != "mock":
        return _ask_gemini(system, text, image, image_type, max_tokens)
    content: list[dict] = []
    if image:
        content.append({"type": "image", "source": {
            "type": "base64", "media_type": image_type,
            "data": base64.b64encode(image).decode()}})
    content.append({"type": "text", "text": text})
    r = ANTHROPIC.request("POST", "/v1/messages", json={
        "model": config.MODEL, "max_tokens": max_tokens, "system": system,
        "messages": [{"role": "user", "content": content}],
    }, headers={"anthropic-version": "2023-06-01", "content-type": "application/json"})
    data = r.json()
    return "".join(b.get("text", "") for b in data.get("content", []))


def _ask_gemini(system: str, text: str, image: bytes | None, image_type: str, max_tokens: int) -> str:
    parts: list[dict] = []
    if image:
        parts.append({"inline_data": {"mime_type": image_type, "data": base64.b64encode(image).decode()}})
    parts.append({"text": text})
    model = config.env("BIXEL_GEMINI_MODEL", "gemini-2.5-flash")
    r = GEMINI.request("POST", f"/v1beta/models/{model}:generateContent", json={
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"maxOutputTokens": max_tokens},
    }, headers={"Content-Type": "application/json"})
    data = r.json()
    log.info("gemini tokens: %s", {k: v for k, v in data.get("usageMetadata", {}).items() if isinstance(v, int)})
    cands = data.get("candidates", [])
    return "".join(p.get("text", "") for p in cands[0]["content"]["parts"]) if cands else ""


def ask_model_json(system: str, text: str, **kw) -> dict:
    raw = ask_model(system + "\nReply with one JSON object and nothing else.", text, **kw)
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        raise ValueError(f"model gave no JSON: {raw[:200]}")
    return json.loads(m.group(0))


# ------------------------------------------------------------------ deepgram

def transcribe(audio: bytes, mimetype: str = "audio/webm") -> str:
    """Speech to text. The audio is only ever held in memory and is
    dropped as soon as this returns."""
    if DEEPGRAM.mode == "mock":
        return ""
    _limit("listen")
    r = DEEPGRAM.request("POST", "/v1/listen?model=nova-3&smart_format=true&numerals=true",
                         content=audio, headers={"Content-Type": mimetype})
    data = r.json()
    extra = int(data.get("metadata", {}).get("duration", 0) // 10)
    if extra:
        _limit("listen", extra, check=False)
    alts = data["results"]["channels"][0]["alternatives"]
    return alts[0]["transcript"] if alts else ""


def speak(text: str, voice: str | None = None) -> bytes | None:
    """Text to speech, returned as mp3 bytes (None in mock mode)."""
    if DEEPGRAM.mode == "mock":
        return None
    _limit("voice", len(text[:1900]))
    voice = voice or config.env("BIXEL_VOICE", "aura-2-thalia-en")
    r = DEEPGRAM.request("POST", f"/v1/speak?model={voice}", json={"text": text[:1900]},
                         headers={"Content-Type": "application/json"})
    return r.content


# ----------------------------------------------------------------------- box

def box_list(folder_id: str) -> list[dict]:
    r = BOX.request("GET", f"/2.0/folders/{folder_id}/items?fields=id,name,type,created_at&limit=200")
    return r.json().get("entries", [])


def box_download(file_id: str) -> bytes:
    return BOX.request("GET", f"/2.0/files/{file_id}/content").content


def _box_post(service: Service, path: str, folder_id: str, name: str, data: bytes) -> dict:
    return service.request("POST", path,
                           data={"attributes": json.dumps({"name": name, "parent": {"id": folder_id}})},
                           files={"file": (name, data)}).json()


def box_upload(folder_id: str, name: str, data: bytes) -> dict | None:
    """Upload a file. The Sprites Box connector takes uploads at /upload on the
    same connection; a direct key uses Box's separate upload host. A failure is
    logged, because a missing copy in Box shouldn't stop a lesson."""
    if BOX.mode == "connector":
        service, path = BOX, "/upload/files/content"
    else:
        service, path = BOX_UPLOAD, "/2.0/files/content"
    if service.mode == "mock":
        log.info("box upload skipped (Box not connected): %s", name)
        return None
    try:
        try:
            return _box_post(service, path, folder_id, name, data)
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 409:
                raise
            # The name is taken: keep the old file and save this one beside it.
            stem, dot, ext = name.rpartition(".")
            return _box_post(service, path, folder_id, f"{stem}-{time.strftime('%H%M%S')}{dot}{ext}", data)
    except Exception as e:  # noqa: BLE001
        log.warning("box upload failed for %s: %s", name, e)
        return None
