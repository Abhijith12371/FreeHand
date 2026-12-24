"""A free brain that needs no key or account: it moves between free online models, so a busy one does not end the task.

Free models get busy, change and disappear. Each step goes to the best one that is ready; when none is, Freehand waits
and carries on by itself. Some of them only read text. Those get the words Windows reads off the screen, and with full
access on they may not do the final send, submit or delete, because they cannot check what is on screen.
"""
from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from typing import Callable

from . import desktop, ocr
from .actions import Executor
from .brain_claude import BrainError
from .brain_deepseek import FUNCTIONS, DeepSeekBrain
from .config import OPENROUTER_USER, ZAI_USER, Settings, get_api_key

KILO = "https://api.kilo.ai/api/gateway"  # allows its free models without an account, limited per internet connection
ZAI = "https://api.z.ai/api/paas/v4"
OPENROUTER = "https://openrouter.ai/api/v1"
GIVE_UP_AFTER = 3600  # seconds with no answer from anyone
RECENT_LOOKS = 2  # older screens are left out of what is sent
log = logging.getLogger("freehand")

NEEDS_POINTS = {"click", "move_mouse", "drag", "zoom", "annotate"}
NO_POINTS = "\n\nFor this step you can only click with click_control. Positions in the picture are not available."
NO_PICTURE = (" You also cannot see the screenshot, only the window title and the list of controls. Never guess what "
              "else is on screen or say something worked unless the list shows it.")
READ_FOR_YOU = ("\n\nYou cannot see the screenshot. Its text was read for you and is listed with the centre of each line, "
                "so you can click those points too. Reading is not perfect, and pictures, icons and ticks in boxes are "
                "missing from it. The controls list says what each box contains: trust that over the text. Click a box before "
                "typing in it, and check its value afterwards. If the "
                "text shows the job is done, finish; never send or submit twice. Never guess what is there or say something worked unless the text or controls show it.")
SCROLL = {"type": "function", "function": {
    "name": "scroll", "description": "Scroll the middle of the screen.", "parameters": {
        "type": "object", "required": ["direction"], "properties": {
            "direction": {"type": "string", "enum": ["up", "down", "left", "right"]},
            "amount": {"type": "number", "description": "Wheel steps, default 5"}}}}}
READING = [f for f in FUNCTIONS if f["function"]["name"] != "zoom"]
READ = "Text on the screen:"
LIMITED = [SCROLL if f["function"]["name"] == "scroll" else f for f in FUNCTIONS
           if f["function"]["name"] not in NEEDS_POINTS]


@dataclass(eq=False)
class Service:
    name: str
    model: str
    sees: bool = False  # accepts pictures
    points: bool = False  # known to give positions in screenshot pixels
    base: str = KILO
    key: str | None = None
    ready_at: float = 0.0
    failures: int = 0
    broken: bool = False

    @property
    def careful(self) -> bool:
        """Good enough for a final send or submit: it sees the screen, or is made to check the page first."""
        return self.sees or self.base == OPENROUTER


class ServiceError(Exception):
    def __init__(self, kind: str, wait: float = 0.0):
        super().__init__(kind)
        self.kind, self.wait = kind, wait  # "busy", "allowance" (shared by all on that site), "daily", "key", "broken" or "refused"


def default_services() -> list[Service]:
    """Best first. NVIDIA's free models are left out: their terms forbid sending personal data."""
    out = [Service("Particle-1", "particle-ai/particle-1:free", sees=True, points=True)]
    key = get_api_key(ZAI_USER)
    if key:
        out.append(Service("Z.ai", "glm-4.6v-flash", sees=True, base=ZAI, key=key))
    return out + [Service("Solar", "upstage/solar-mini-4-5-free", points=True),  # answers in 1-3 s; the next two often take 30
                  Service("Beam", "reflection/beam-contributor", points=True),
                  Service("Flint", "recursive/flint-v1.1:free", points=True),
                  *private_services()]  # with an OpenRouter key: a separate allowance for when Kilo's runs out


def private_services() -> list[Service]:
    """OpenRouter's free models that keep nothing. They read text only, so the screen is read on this PC first."""
    key = get_api_key(OPENROUTER_USER)
    return [Service(name, model, points=True, base=OPENROUTER, key=key) for name, model in
            (("GLM-5.3", "z-ai/glm-5.3:free"), ("Toolcall", "scaledown/toolcall:free"))] if key else []


def discover(known: list[Service]) -> list[Service]:
    """Free models that accept pictures and were added after this was written."""
    try:
        with urllib.request.urlopen(urllib.request.Request(KILO + "/models", headers={"User-Agent": "Mozilla/5.0"}),
                                    timeout=6) as r:
            models = json.loads(r.read())["data"]
        have = {s.model for s in known}
        return [Service(m["name"], m["id"], sees=True) for m in models
                if m.get("isFree") and m["id"] not in have and "tools" in (m.get("supported_parameters") or [])
                and "image" in ((m.get("architecture") or {}).get("input_modalities") or [])
                and m.get("inference_provider_ids") and "nvidia" not in json.dumps(m).lower()
                and not m["id"].startswith(("openrouter/", "kilo-auto/", "stealth/"))]  # unclear who gets the data
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def post(service: Service, body: dict) -> dict:
    headers = {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"}
    if service.key:
        headers["Authorization"] = f"Bearer {service.key}"
    req = urllib.request.Request(service.base + "/chat/completions", data=json.dumps(body).encode(), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=75) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace")
        try:
            wait = float(e.headers.get("Retry-After") or 0)
        except (ValueError, AttributeError):
            wait = 0.0
        if e.code == 401:
            raise ServiceError("key") from e
        if e.code == 429 and "per-day" in text:
            raise ServiceError("daily") from e
        if e.code == 429 and ("per-min" in text or "PROMOTION_MODEL_LIMIT_REACHED" in text or "rate_limit_exceeded" in text):
            raise ServiceError("allowance", wait) from e
        if e.code in (408, 409, 425, 429) or e.code >= 500:
            raise ServiceError("busy", wait) from e
        raise ServiceError("refused" if e.code == 403 and "moderation" in text.lower() else "broken") from e
    except (OSError, ValueError) as e:  # no connection, too slow, or not JSON
        raise ServiceError("busy") from e


class FreeBrain(DeepSeekBrain):
    label = "The free service"
    none_left = ("None of the free services is working right now. Say “continue” to try again, or choose another brain "
                 "under Brain.")

    def __init__(self, settings: Settings, ex: Executor, on_note: Callable[[str], None], send=None,
                 services: list[Service] | None = None):
        super().__init__(settings, ex, on_note, send=send or post)
        self.services = default_services() if services is None else services
        self.discovered = services is not None
        self.current = self.services[0]
        self.must_see = False

    def run(self, request, inbox) -> str:
        for s in self.services:
            s.broken = False
        self.must_see = self.ex.blind = self.ex.wants_sight = False
        return super().run(request, inbox)

    # --- choosing who answers ---

    def _ask(self) -> tuple[dict, str]:
        self._drop_old_images()
        if not self.discovered:
            new = self.ex.wait_for(lambda abandoned: discover(self.services))
            at = next((i for i, s in enumerate(self.services) if not s.sees), len(self.services))
            self.services[at:at] = new
            self.discovered = True
        began, waited = time.monotonic(), False
        while True:
            usable = [s for s in self.services if not s.broken and (s.careful or not self.must_see)]
            if not usable:
                raise BrainError(self.none_left)
            now = time.monotonic()
            service = next((s for s in usable if s.ready_at <= now), None)
            if service is None:
                if now - began > GIVE_UP_AFTER:
                    raise BrainError("The free services have been busy for an hour. Say “continue” to carry on.")
                wait = min(s.ready_at for s in usable) - now
                self.on_note(f"The free services are busy. Carrying on by itself in {round(wait) or 1} s")
                self.ex.pause(min(max(wait, 0.05), 15))
                waited = True
                continue
            if waited:  # the screen may have changed in the meantime
                self._look_again()
                waited = False
            try:
                answer = self._try(service)
            except ServiceError as e:
                self._set_aside(service, e)
                continue
            service.failures = 0
            self.current, self.ex.blind = service, not service.careful
            self.ex.double_check = service.careful and not service.sees
            self.must_see = self.must_see and not service.careful
            return answer

    def _try(self, service: Service) -> tuple[dict, str]:
        body = self._body(service)
        began = time.monotonic()
        out = self.ex.wait_for(lambda abandoned: self.send(service, body))
        log.info("%s answered in %.1fs", service.name, time.monotonic() - began)
        try:
            choice = out["choices"][0]
            message, reason = choice["message"], choice["finish_reason"]
            text = message.get("content") or ""
            calls = [{"id": c.get("id") or uuid.uuid4().hex, "type": "function", "function": {
                "name": c["function"]["name"], "arguments": c["function"].get("arguments") or "{}"}}
                for c in message.get("tool_calls") or []]
        except (KeyError, IndexError, TypeError, AttributeError) as e:
            raise ServiceError("busy") from e
        if reason in ("content_filter", "sensitive"):
            return {"content": ""}, "content_filter"
        if reason not in ("stop", "tool_calls") or not isinstance(text, str) or not (text.strip() or calls):
            raise ServiceError("busy")  # cut off or empty: let another one answer
        return {"content": text, "tool_calls": calls}, reason

    def _set_aside(self, service: Service, e: ServiceError) -> None:
        log.info("%s: %s", service.name, e.kind)
        if e.kind == "refused":
            raise BrainError("The free service declined this request.") from e
        if e.kind == "daily" and any(s.base != service.base and not s.broken for s in self.services):
            for s in self.services:
                s.broken = s.broken or s.base == service.base
            return
        if e.kind == "daily":
            raise BrainError("Today's free requests are used up. They come back at midnight UTC (5:30 am in India). "
                             "Say “continue” then, or choose another under Brain.") from e
        if e.kind in ("broken", "key"):
            service.broken = True
            if e.kind == "key":
                self.on_note(f"{service.name} did not accept the API key. Check it under Brain")
            return
        service.failures += 1
        first = 60 if e.kind == "allowance" else 8  # an empty allowance does not come back in seconds
        until = time.monotonic() + min(900, max(e.wait, first * 2 ** min(service.failures - 1, 4)))
        for s in self.services if e.kind == "allowance" else [service]:
            if s.base == service.base:
                s.ready_at = max(s.ready_at, until)

    # --- what is sent ---

    def _body(self, service: Service) -> dict:
        body = {"model": service.model, "messages": self._messages_for(service), "max_tokens": 8000,
                "tools": (FUNCTIONS if service.sees else READING) if service.points else LIMITED}
        off = self.s.effort == "off"
        if service.base == ZAI:
            body["thinking"] = {"type": "disabled" if off else "enabled"}
        else:
            body["reasoning"] = {"effort": "low" if off else self.s.effort}  # some reject turning it off
        if service.base == OPENROUTER:  # refuse to run at all rather than reach a company that keeps the data
            body["provider"] = {"zdr": True, "data_collection": "deny"}
        return body

    def _messages_for(self, service: Service) -> list[dict]:
        """The conversation in the plainest form, since these models each accept slightly different things."""
        rules = ("" if service.sees else READ_FOR_YOU) if service.points else NO_POINTS + ("" if service.sees else NO_PICTURE)
        out = [{"role": "system", "content": self.system["content"] + rules}]
        looks = [i for i, m in enumerate(self.messages) if m["role"] == "user"]
        recent, zoomed = set(looks[-RECENT_LOOKS:]), []
        for i, m in enumerate(self.messages):
            if m["role"] == "assistant":
                out.append({k: m[k] for k in ("role", "content", "tool_calls") if k in m})
            elif m["role"] == "tool":
                content = m["content"]
                if isinstance(content, list):
                    zoomed = content
                    content = "The enlarged picture is in the next message."
                out.append({**m, "content": content})
            else:
                texts = [p["text"] for p in m["content"] if p["type"] == "text"]
                if service.sees or i not in recent:  # the picture already shows it, or it is out of date
                    texts = [t for t in texts if not t.startswith(READ)]
                if i not in recent:
                    texts = [t.split("\nControls:")[0] if t.startswith("Window in front:") else t for t in texts]
                pictures = [p for p in zoomed + m["content"] if p["type"] == "image_url"]
                zoomed = []
                if service.sees and i in recent:
                    out.append({"role": "user", "content": pictures + [{"type": "text", "text": t} for t in texts]})
                else:
                    out.append({"role": "user", "content": "\n\n".join(texts)})
        return out

    def _look(self, text: str = "") -> dict:
        look = super()._look(text)
        lines = self.ex.wait_for(lambda abandoned: ocr.read(self.ex.screen.grab()))
        shown = "\n".join(f"{t[:160]!r} {self.ex.screen.to_shot(*at)}" for t, at in lines[:250])
        look["content"].insert(2, {"type": "text", "text": f"{READ}\n" + (shown or "(none could be read)")})
        return look

    def _look_again(self) -> None:
        said = [p for p in self.messages[-1]["content"]
                if p["type"] == "text" and not p["text"].startswith(("Window in front:", READ))]
        fresh = self._look()
        fresh["content"] += said
        self.messages[-1] = fresh

    # --- acting ---

    def _run_calls(self, calls: list[dict]) -> None:
        self.ex.wants_sight = False
        super()._run_calls(calls)
        self.must_see = self.must_see or self.ex.wants_sight

    def _do(self, name: str, a: dict):
        if not self.current.points:
            if name in NEEDS_POINTS:
                raise ValueError("positions are not available in this step; use click_control")
            if name == "scroll":
                w, h = self.ex.screen.shot_size
                a = {**a, "x": w // 2, "y": h // 2}
        focus = desktop.focused_element() if name == "type_text" else None
        out = super()._do(name, a)
        if name == "type_text" and (focus is None or focus.kind not in ("Edit", "ComboBox", "Document")):
            return "WARNING: no text box was selected, so the text may have gone nowhere. Check, click the box and retry."
        return out


class OpenRouterBrain(FreeBrain):
    """Free and private: pictures of the screen stay on this PC, and only models that keep nothing get the text."""

    label = "OpenRouter"
    none_left = ("OpenRouter has no private free model working right now, or did not accept the key. Check the key in "
                 "Settings, or say “continue” to try again.")

    def __init__(self, settings: Settings, ex: Executor, on_note: Callable[[str], None], send=None,
                 services: list[Service] | None = None):
        services = private_services() if services is None else services
        if not services:
            raise BrainError("No OpenRouter API key yet. Add one under Brain.")
        super().__init__(settings, ex, on_note, send, services)

    def _look(self, text: str = "") -> dict:
        look = super()._look(text)
        look["content"] = [p for p in look["content"] if p["type"] != "image_url"]
        return look
