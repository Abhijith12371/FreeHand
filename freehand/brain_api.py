"""Freehand's careful step-by-step mode with any service that speaks the OpenAI chat format."""
from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request

from .brain_claude import BrainError
from .brain_cloudflare import ANSWER, _NoRedirect, fit, read
from .brain_local import LocalBrain
from .config import Settings
from .providers import BY_ID, Provider, base_url, key_for, model_for, valid_base

log = logging.getLogger("freehand")
TIMEOUT = 60


class Refused(BrainError):
    """The service did not accept the request as written. A plainer one may work."""


def call(name: str, url: str, key: str | None, body: dict | None = None, timeout: float = TIMEOUT) -> dict:
    headers = {"Content-Type": "application/json", "User-Agent": "desktop-client/1.0"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = json.dumps(body).encode() if body is not None else None
    for attempt in range(3):
        try:
            with urllib.request.build_opener(_NoRedirect).open(urllib.request.Request(url, data, headers), timeout=timeout) as r:
                out = json.loads(r.read())
            if not isinstance(out, dict):
                raise ValueError("not an object")
            return out
        except urllib.error.HTTPError as e:
            said = e.read().decode(errors="replace")[:300]
            log.info("%s: HTTP %d", name, e.code)
            if e.code == 401 or (e.code in (400, 403) and "api key" in said.lower()):
                raise BrainError(f"{name} did not accept the key. Check it under Brain.") from e
            if e.code == 402:
                raise BrainError(f"Your {name} balance is empty. Add credit on its website.") from e
            if e.code == 404:
                raise BrainError(f"{name} does not know that model or address. Check them under Brain.") from e
            if e.code in (400, 422):
                raise Refused(f"{name} refused the request: {said[:200]}") from e
            if attempt == 2 or e.code not in (408, 429, 500, 502, 503, 504, 529):
                raise BrainError(f"{name} is limiting requests. Wait a moment, or check your plan's limits." if e.code == 429
                                 else f"{name} had a problem ({e.code}). Try again in a moment.") from e
        except OSError as e:  # URLError and timeouts
            if attempt == 2:
                raise BrainError(f"Could not reach {name}. Check your internet connection.") from e
        except ValueError as e:
            raise BrainError(f"{name} sent an answer Freehand can't read.") from e
        time.sleep(1.5 * (attempt + 1))
    raise AssertionError("unreachable")


def ways(p: Provider, shape: dict, think: bool) -> list[dict]:
    """Ways to ask, strictest first. Services differ in what they accept, and the last way is accepted by all."""
    strict = {"type": "json_schema", "json_schema": {"name": "answer", "schema": shape}}
    if p.id == "deepseek":  # has no strict format, and thinks unless told not to
        extra = {"thinking": {"type": "enabled" if think else "disabled"}, "max_tokens": 8000 if think else 700}
        return [{**extra, "response_format": {"type": "json_object"}}, extra]
    extra = {"provider": {"zdr": True, "data_collection": "deny"}} if p.id == "openrouter" else {}
    room = {**extra, "max_tokens": 4000}
    return [{**room, "temperature": 0, "response_format": strict}, {**room, "temperature": 0, "response_format": {"type": "json_object"}},
            {**extra, "response_format": {"type": "json_object"}}, extra]


def list_models(s: Settings, p: Provider) -> list[str]:
    out = call(p.name, base_url(s, p) + "/models", key_for(s, p), timeout=20).get("data")
    names = [str(m["id"]).removeprefix("models/") for m in out if isinstance(m, dict) and m.get("id")] if isinstance(out, list) else []
    return sorted(set(names))


class ApiBrain(LocalBrain):
    controls_shown, lines_shown = 120, 200  # big models can take in a whole screen
    way: dict[tuple, int] = {}  # which way of asking each service and model accepted

    def _ask(self, messages: list[dict], shape: dict) -> dict:
        p = BY_ID[self.s.brain]
        base, key, model = base_url(self.s, p), key_for(self.s, p), model_for(self.s, p)
        if not valid_base(base):
            raise BrainError("Add the service's address under Brain. It has to start with https://.")
        if not key and p.id != "custom":
            raise BrainError(f"No {p.name} key yet. Add one under Brain.")
        if not model:
            raise BrainError(f"Choose a {p.name} model under Brain first.")
        chat = [{"role": "system", "content": messages[0]["content"] + ANSWER}, *messages[1:]]
        problem = ""
        for attempt in range(2):
            if problem:
                chat = chat[:-1] + [{"role": "user", "content": messages[-1]["content"] + f"\nYour last answer could not be used: {problem}."}]
            out = self._send(p, base, key, model, chat, shape)
            try:
                return fit(read(out["choices"][0]["message"]["content"] or ""), shape)
            except (KeyError, IndexError, TypeError, ValueError) as e:
                problem = str(e)[:200]
                log.info("%s answer did not fit (try %d): %s", p.name, attempt + 1, type(e).__name__ if isinstance(e, json.JSONDecodeError) else problem[:60])
        raise BrainError(f"{p.name} gave an unreadable answer twice. Please try again, or pick another model.")

    def _send(self, p: Provider, base: str, key: str | None, model: str, chat: list[dict], shape: dict) -> dict:
        options, known = ways(p, shape, self.s.effort in ("medium", "high") or (self.trouble and self.s.effort == "low")), (p.id, base, model)
        while True:
            n = self.way.get(known, 0)
            began = time.monotonic()
            try:
                out = call(p.name, base + "/chat/completions", key, {"model": model, "messages": chat, **options[n]})
            except Refused:
                if n + 1 >= len(options):
                    self.way.pop(known, None)  # it was not the format, so start from the strict one next time
                    raise
                self.way[known] = n + 1
                continue
            log.info("%s (%s) answered in %.1fs, %s", p.name, model, time.monotonic() - began,
                     {k: v for k, v in (out.get("usage") or {}).items() if isinstance(v, int)})
            return out


def check(s: Settings, p: Provider) -> str:
    """One tiny real request. Raises BrainError when it does not work."""
    brain = ApiBrain.__new__(ApiBrain)
    brain.s = s
    shape = {"anyOf": [{"type": "object", "properties": {"why": {"type": "string"}, "action": {"type": "string", "enum": ["done"]},
                                                          "text": {"type": "string"}}, "required": ["why", "action", "text"]}]}
    began = time.monotonic()
    brain._ask([{"role": "system", "content": "This is a connection test."}, {"role": "user", "content": "Use done, with the text ready."}], shape)
    return f"Connected. It answered in {time.monotonic() - began:.1f} seconds."
