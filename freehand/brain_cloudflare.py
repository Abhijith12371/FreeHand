"""Freehand's step-by-step local mode, with the thinking done by the user's own Cloudflare worker (cloudflare/worker.js).

Only words are sent: the request, the text and controls on the screen, and About me. No pictures.
"""
from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from .brain_claude import BrainError
from .brain_local import LocalBrain, local_models, start_ollama
from .config import CLOUDFLARE_USER, get_api_key

log = logging.getLogger("freehand")
TIMEOUT = 30
WORKER_VERSION = 2
MODEL = "@cf/google/gemma-4-26b-a4b-it"  # did best of the three we tried
ANSWER = """
Knowing when to stop: pages often change after the last action, for example to "Page 2" or "Saved". If "Done so far"
already covers every part of the request and nothing FAILED, the task is finished: use done. Never start it again, and never
search the web for a page you have already dealt with.
Requests are often spoken, so some words may be misheard or missing. Work out what was most likely meant from how the words
sound and from what is on the screen or on this PC, and act on that: "note bad" is Notepad, "sand it" is send it. If two people,
files or things fit equally well, or you can't tell what to send, ask with done. Say in the final answer how you understood a doubtful word.
Answer with the JSON object only, no other words. For example:
{"why": "the name box is empty", "action": "type", "number": 3, "text": "Asha", "enter": false}
{"why": "everything is filled in", "action": "done", "text": "The form is filled in."}"""


class UsedUp(BrainError):
    """Today's free Cloudflare allowance is gone. It starts again at midnight UTC."""


class Refused(BrainError):
    """The model did not accept the request, for example its strict answer format."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):  # the key must never follow a redirect to another site
        return None


def valid_address(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and bool(parts.hostname) and not parts.username


def post(url: str, key: str, body: dict) -> dict:
    # Cloudflare turns away Python's usual User-Agent
    req = urllib.request.Request(url, json.dumps(body).encode(), {
        "Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "desktop-client/1.0"})
    for attempt in range(3):
        try:
            with urllib.request.build_opener(_NoRedirect).open(req, timeout=TIMEOUT) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            said = e.read().decode(errors="replace")
            log.info("Cloudflare worker: HTTP %d", e.code)
            if "neurons" in said.lower() or "4006" in said:
                raise UsedUp("Today's free Cloudflare allowance is used up. It starts again at 5:30 am India time "
                             "(midnight UTC). Until then, choose another under Brain.") from e
            if e.code == 401:
                raise BrainError("Your Cloudflare worker did not accept the key. Check it under Brain.") from e
            if e.code in (404, 405):
                raise BrainError("That Cloudflare worker address did not answer properly. Check it under Brain.") from e
            if e.code == 500 and "response_format" in body.get("options", {}):
                raise Refused(f"Your Cloudflare worker had a problem: {said[:200]}") from e
            if attempt == 2 or e.code not in (429, 500, 502, 503, 504):
                raise BrainError(f"Your Cloudflare worker had a problem ({e.code}): {said[:200]}") from e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if attempt == 2:
                raise BrainError("Can't reach your Cloudflare worker. Check the internet and the address under Brain.") from e
        except ValueError as e:
            raise BrainError("Your Cloudflare worker sent an answer Freehand can't read.") from e
        time.sleep(1 + attempt)
    raise AssertionError("unreachable")


def fit(step, shape: dict) -> dict:
    """The answer, checked against what is possible right now, since the service may not hold the model to it."""
    if not isinstance(step, dict):
        raise ValueError("answer with one JSON object")
    options = {s["properties"]["action"]["enum"][0]: s["properties"] for s in shape["anyOf"]}
    if step.get("action") not in options:
        raise ValueError(f"action must be one of: {', '.join(options)}")
    out = {"why": str(step.get("why") or "")[:80], "action": step["action"]}
    for name, rule in options[step["action"]].items():
        if name in out:
            continue
        value = step.get(name, False if name == "enter" else None)
        if rule["type"] == "integer" and isinstance(value, str) and value.strip().isdigit():
            value = int(value)
        if rule["type"] == "string" and isinstance(value, (int, float)) and not isinstance(value, bool):
            value = str(value)
        kind = {"integer": int, "string": str, "boolean": bool}[rule["type"]]
        if type(value) is not kind:
            raise ValueError(f"{step['action']} needs {name!r}")
        if "enum" in rule and value not in rule["enum"]:
            raise ValueError(f"{name} cannot be {value!r} here. Use an item from the newest list")
        out[name] = value
    return out


def read(answer) -> object:
    if isinstance(answer, dict):  # some models send the object itself
        return answer
    text = str(answer)
    start, end = text.find("{"), text.rfind("}")  # some wrap it in ``` or a sentence
    return json.loads(text[start:end + 1] if start >= 0 else text)


class CloudflareBrain(LocalBrain):
    strict = True  # until the model refuses the strict answer format
    local_day = ""  # the UTC day on which the allowance ran out, shared by every task

    def _ask(self, messages: list[dict], shape: dict) -> dict:
        today = time.strftime("%Y-%m-%d", time.gmtime())
        if CloudflareBrain.local_day == today:
            return super()._ask(messages, shape)
        key = get_api_key(CLOUDFLARE_USER)
        if not key or not valid_address(self.s.cloudflare_url):
            raise BrainError("Add your Cloudflare worker's address (starting with https://) and key under Brain.")
        body = {"systemPrompt": messages[0]["content"] + ANSWER, "prompt": messages[1]["content"], "model": MODEL}
        think = self.s.effort in ("medium", "high")
        options = {"temperature": 0, "max_completion_tokens": 4000 if think else 700,
                   "chat_template_kwargs": {"enable_thinking": think}}
        strict = {"response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": shape}}}
        for attempt in range(2):
            began = time.monotonic()
            try:
                try:
                    got = post(self.s.cloudflare_url, key, {**body, "options": {**options, **(strict if CloudflareBrain.strict else {})}})
                except Refused as e:
                    log.info("Cloudflare model refused the strict format: %s", e)
                    CloudflareBrain.strict = False
                    got = post(self.s.cloudflare_url, key, {**body, "options": options})
            except UsedUp:
                start_ollama()
                if self.s.local_model not in local_models():
                    raise
                CloudflareBrain.local_day = today
                self.on_note("Cloudflare's free allowance is used up. Using the model on this PC")
                return super()._ask(messages, shape)
            log.info("Cloudflare worker answered in %.1fs", time.monotonic() - began)
            if not isinstance(got, dict) or got.get("version") != WORKER_VERSION:
                raise BrainError("Your Cloudflare worker is running older code. Paste the newest cloudflare/worker.js into it "
                                 "and click Deploy.")
            try:
                return fit(read(got["response"]), shape)
            except (KeyError, ValueError) as e:
                log.info("Cloudflare answer did not fit (try %d)", attempt + 1)
                body = {**body, "prompt": messages[1]["content"] + f"\nYour last answer could not be used: {e}."}
        raise BrainError("The Cloudflare model gave an unreadable answer twice. Please try again.")
