import io
import json
import queue
import threading
import time
import urllib.error
from types import SimpleNamespace as NS

import numpy as np
import pytest
from PIL import Image

from freehand import desktop, files, safety, winput
from freehand.__main__ import guess_language
from freehand.actions import ActionError, Executor, Interrupted, Stopped
from freehand.brain_claude import CUT_SHORT, HALTED, BrainError, ClaudeBrain, model_options, system_prompt
from freehand.brain_deepseek import MAX_IMAGES, DeepSeekBrain, post
from freehand.brain_free import OPENROUTER, FreeBrain, OpenRouterBrain, Service, ServiceError, discover
from freehand.brain_free import post as free_post
from freehand.brain_local import LocalBrain
from freehand.config import Settings
from freehand.desktop import Element, Window, open_url
from freehand.screen import Screen
from freehand.speech import BLOCK, Segmenter


def el(name, kind="Button", pw=False):
    return Element(kind, name, (0, 0, 10, 10), pw)


def win(exe, title="", cls=""):
    return Window(1, title, cls, exe, 1)


# --- safety ---

@pytest.mark.parametrize("name", ["Send", "Send (Ctrl+Enter)", "Delete", "Pay now", "Buy now", "Enviar", "Löschen", "Supprimer",
                                  "Удалить", "भेजें", "அனுப்பு", "తొలగించు", "发送", "送信", "보내기", "حذف", "ลบ"])
def test_risky_buttons_need_approval(name):
    assert safety.check_click(el(name))


@pytest.mark.parametrize("name", ["Open", "Back", "Sender details", "Postcode", "Formatting", "New tab", "", "खोलें", "打开"])
def test_ordinary_buttons_do_not(name):
    assert safety.check_click(el(name)) is None


def test_typing_guards():
    with pytest.raises(safety.Blocked):
        safety.check_type("hunter2", win("chrome.exe"), el("Password", "Edit", True))
    with pytest.raises(safety.Blocked):
        safety.check_type("4111 1111 1111 1111", win("chrome.exe"), None)
    assert safety.check_type("hi\n", win("whatsapp.exe", "WhatsApp"), None)
    assert safety.check_type("hi\n", win("notepad.exe", "Untitled"), None) is None


def test_key_guards():
    assert safety.check_key("Return", win("chrome.exe", "Gmail - Inbox"))
    assert safety.check_key("ctrl+Enter", win("outlook.exe"))
    assert safety.check_key("enter", win("windowsterminal.exe"))
    assert safety.check_key("shift+Delete", win("notepad.exe"))
    assert safety.check_key("Return", win("chrome.exe", "Google Search")) is None


@pytest.mark.parametrize("text,stop", [("Stop!", True), ("रुको।", True), ("நிறுத்து", True), ("停止。", True), ("Para.", True),
                                       ("stop the music player", False), ("open notepad", False)])
def test_stop_words(text, stop):
    assert safety.is_stop(text) is stop


# --- input, languages, audio, urls ---

def test_key_parsing():
    assert winput.parse_combo("ctrl+shift+Escape") == [0x11, 0x10, 0x1B]
    assert winput.parse_combo("Page_Down") == [0x22]
    assert winput.parse_combo("ctrl++") == [0x11, 0xBB]
    with pytest.raises(winput.InputError):
        winput.parse_combo("ctrl+nonsense")


@pytest.mark.parametrize("text,spoken,want", [("नमस्ते", "hi", "hi"), ("नमस्कार", "mr", "mr"), ("வணக்கம்", "en", "ta"),
                                              ("Hola", "es", "es"), ("Hello", "hi", "en"), ("こんにちは世界", "en", "ja")])
def test_voice_choice(text, spoken, want):
    assert guess_language(text, spoken) == want


def test_segmenter_finds_one_utterance():
    seg, rng, out = Segmenter(), np.random.default_rng(0), []
    quiet = lambda n: [rng.normal(0, 0.001, BLOCK).astype(np.float32) for _ in range(n)]
    loud = [rng.normal(0, 0.1, BLOCK).astype(np.float32) for _ in range(40)]
    for b in quiet(50) + loud + quiet(40):
        got = seg.feed(b)
        if got is not None:
            out.append(got)
    assert len(out) == 1 and len(out[0]) >= 40 * BLOCK


def test_urls(monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    assert open_url("example.com") == "https://example.com"
    assert open_url("localhost:8080/x") == "https://localhost:8080/x"
    assert len(opened) == 2
    for bad in ("file:///c:/x", "javascript:alert(1)", "ms-settings:display"):
        with pytest.raises(ValueError):
            open_url(bad)
    assert len(opened) == 2


# --- executor and brains, with nothing real being clicked ---

class FakeSurface:
    def __init__(self, ok=True):
        self.ok, self.asked, self.drawn = ok, [], []

    def approve(self, q):
        self.asked.append(q)
        return self.ok

    def annotate(self, *a):
        self.drawn.append(a)

    def clear_annotations(self):
        self.drawn.clear()

    def step_aside(self, x, y):
        pass


class FakeScreen(Screen):
    def __init__(self):
        self.width, self.height, self.scale, self.shot_size = 1920, 1200, 0.75, (1440, 900)

    def screenshot(self):
        return Image.new("RGB", self.shot_size)

    def grab(self):
        return None


@pytest.fixture
def ex(monkeypatch):
    monkeypatch.setattr("freehand.ocr.read", lambda img: [("Thank you", (400, 200))])
    log = []
    monkeypatch.setattr(winput, "glide", lambda x, y, *a: log.append(("move", x, y)))
    monkeypatch.setattr(winput, "click", lambda b, n: log.append(("click", b, n)))
    monkeypatch.setattr(winput, "type_text", lambda t, s=None: log.append(("type", t)))
    monkeypatch.setattr(winput, "press", lambda c: log.append(("key", c)))
    monkeypatch.setattr("freehand.desktop.element_at", lambda x, y: el("Open"))
    monkeypatch.setattr("freehand.desktop.focused_element", lambda: None)
    monkeypatch.setattr("freehand.desktop.foreground", lambda: win("notepad.exe", "Untitled"))
    monkeypatch.setattr("freehand.desktop.list_elements", lambda: [el("File", "MenuItem"), el("Text", "Edit")])
    e = Executor(Settings(), FakeScreen(), FakeSurface(), threading.Event(), lambda: 99.0, None)
    e.log = log
    e.settle = lambda: None
    return e


def test_clicks_are_scaled_to_the_real_screen(ex):
    ex.computer("left_click", {"coordinate": [720, 450]})
    assert ex.log == [("move", 960, 600), ("click", "left", 1)]
    with pytest.raises(ValueError):
        ex.computer("left_click", {"coordinate": [5000, 10]})


def test_declined_click_never_happens(ex, monkeypatch):
    monkeypatch.setattr("freehand.desktop.element_at", lambda x, y: el("Send"))
    ex.surface.ok = False
    with pytest.raises(ActionError):
        ex.computer("left_click", {"coordinate": [1, 1]})
    assert ex.log == [] and len(ex.surface.asked) == 1


def test_stop_and_user_takeover(ex):
    idle = iter([0.1, 0.1, 2.0])
    ex.idle_for = lambda: next(idle)
    with pytest.raises(ActionError, match="user just used"):
        ex.computer("key", {"text": "a"})
    ex.stop.set()
    with pytest.raises(Stopped):
        ex.computer("key", {"text": "a"})
    assert ex.log == []


def use(id, name, input, toolset="computer"):
    return NS(type="tool_use", id=id, name=name, input=input, toolset_name=toolset)


class FakeClient:
    """Plays back scripted replies and records what was sent."""

    def __init__(self, replies):
        self.sent, self.replies = [], iter(replies)
        self.beta = NS(messages=self)

    def stream(self, **kw):
        self.sent.append([dict(m) for m in kw["messages"]])
        content, reason = next(self.replies)
        final = NS(content=content, stop_reason=reason)

        class S:
            __enter__ = lambda s: s
            __exit__ = lambda s, *a: None
            __iter__ = lambda s: iter(())
            get_final_message = lambda s: final
        return S()


def claude(ex, replies):
    client = FakeClient(replies)
    return ClaudeBrain(Settings(), ex, lambda t: None, client), client


def test_claude_loop_answers_every_call(ex):
    brain, client = claude(ex, [
        ([use("a", "left_click", {"coordinate": [720, 450]}), use("b", "type", {"text": "வணக்கம்"})], "tool_use"),
        ([NS(type="text", text="முடிந்தது.")], "end_turn")])
    assert brain.run("write hello", queue.Queue()) == "முடிந்தது."
    assert ex.log[-1] == ("type", "வணக்கம்")
    sent = client.sent[1][-1]["content"]
    assert [c["type"] for c in sent] == ["tool_result", "tool_result", "image"]
    assert all(c["toolset_name"] == "computer" for c in sent[:2])


def test_claude_batch_halts_after_a_failure(ex):
    brain, client = claude(ex, [
        ([use("a", "key", {"text": "bogus_key_name"}), use("b", "type", {"text": "x"})], "tool_use"),
        ([NS(type="text", text="ok")], "end_turn")])
    ex_press = winput.press
    winput.press = lambda c: winput.parse_combo(c)
    try:
        brain.run("go", queue.Queue())
    finally:
        winput.press = ex_press
    first, second = client.sent[1][-1]["content"][:2]
    assert first["is_error"] and second["is_error"] and second["content"] == HALTED
    assert ("type", "x") not in ex.log


def test_stopped_task_leaves_clean_history(ex):
    brain, _ = claude(ex, [([use("a", "wait", {"duration": 1})], "tool_use")])
    ex.stop.set()
    with pytest.raises(Stopped):
        brain.run("go", queue.Queue())
    assert brain.messages == []


def test_annotations_use_screen_pixels(ex):
    brain, _ = claude(ex, [
        ([use("a", "annotate", {"shape": "circle", "points": [[0, 0], [720, 450]], "label": "यहाँ"}, None)], "tool_use"),
        ([NS(type="text", text="यहाँ है")], "end_turn")])
    brain.run("where?", queue.Queue())
    assert ex.surface.drawn == [("circle", [(0, 0), (960, 600)], "यहाँ")]


def test_local_brain(ex):
    steps, asked = iter([{"action": "type", "number": 2, "text": "hola", "enter": False}, {"action": "done", "text": "Listo"}]), []
    brain = LocalBrain(Settings(), ex, lambda t: None, ask=lambda m, shape: (asked.append((m[1]["content"], shape)), next(steps))[1])
    assert brain.run("escribe hola", queue.Queue()) == "Listo"
    assert [a[0] for a in ex.log] == ["move", "click", "type"] and ("type", "hola") in ex.log  # selects the box by itself
    first, shape = asked[0]
    assert "2. Edit 'Text'" in first and "3. 'Thank you'" in first  # controls, then what was read off the screen
    kinds = {s["properties"]["action"]["enum"][0]: s["properties"] for s in shape["anyOf"]}
    assert kinds["click"]["number"]["enum"] == [1, 2, 3] and kinds["type"]["number"]["enum"] == [2]  # no box is selected yet
    assert "type Edit 'Text' 'hola' -> OK" in asked[1][0]


def test_local_brain_says_when_it_is_stuck(ex):
    ex.apps = NS(find=lambda n: None)
    again = {"action": "click", "number": 1}
    brain = LocalBrain(Settings(), ex, lambda t: None,
                       ask=lambda m, shape: again if len(shape["anyOf"]) > 1 else {"action": "done", "text": "I could not press it."})
    assert brain.run("open the file menu", queue.Queue()) == "I could not press it."
    assert sum(a[0] == "click" for a in ex.log) == 1  # not pressed again and again


def test_local_brain_replaces_a_short_box_but_never_a_document(ex, monkeypatch):
    for kind, height, wiped in (("Edit", 20, True), ("Edit", 400, False), ("Document", 20, False)):
        box = Element(kind, "Box", (0, 0, 100, height), False, "contains 'old'")
        monkeypatch.setattr("freehand.desktop.list_elements", lambda: [box])
        steps, keys = iter([{"action": "type", "number": 1, "text": "new", "enter": False}, {"action": "done", "text": "ok"}]), []
        monkeypatch.setattr(winput, "press", lambda k: keys.append(k))
        LocalBrain(Settings(), ex, lambda t: None, ask=lambda m, shape: next(steps)).run("change it", queue.Queue())
        assert (keys == ["ctrl+a"]) is wiped


def test_opening_an_app_needs_no_model(ex):
    ex.apps = NS(find=lambda n: ("Notepad", "id") if n.lower().startswith("note") else None)
    ex.helper = lambda name, a: f"Opened {a['name']}"
    def never(m, shape):
        raise AssertionError("asked the model")
    brain = LocalBrain(Settings(), ex, lambda t: None, ask=never)
    assert brain.run("Please open Notepad.", queue.Queue()) == "Opened Notepad."
    for more in ("open notepad and type hi", "open note"):
        with pytest.raises(AssertionError):
            brain.run(more, queue.Queue())


def test_haiku_gets_only_options_it_accepts():
    assert model_options("claude-haiku-5-5") == {"thinking": {"type": "adaptive"}}
    assert model_options("claude-opus-5-6")["fallbacks"] == "default"


# --- DeepSeek ---

def deepseek(ex, replies):
    sent, replies = [], iter(replies)

    def send(body):
        sent.append(json.loads(json.dumps(body)))
        message, reason = next(replies)
        return {"choices": [{"message": message, "finish_reason": reason}]}
    return DeepSeekBrain(Settings(), ex, lambda t: None, send), sent


def call(id, name, **args):
    return {"id": id, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def test_deepseek_loop(ex):
    ex.screen.zoom = lambda region: Image.new("RGB", (10, 10))
    brain, sent = deepseek(ex, [
        ({"content": None, "reasoning_content": "plan", "tool_calls": [
            call("a", "click", x=720, y=450), call("b", "click_control", number=2), call("c", "type_text", text="hi"),
            call("d", "zoom", x1=0, y1=0, x2=9, y2=9)]}, "tool_calls"),
        ({"content": "Done.", "reasoning_content": "ok"}, "stop")])
    assert brain.run("write hi", queue.Queue()) == "Done."
    assert ex.log[:2] == [("move", 960, 600), ("click", "left", 1)] and ex.log[-1] == ("type", "hi")
    first, second = sent[0]["messages"], sent[1]["messages"]
    assert [m["role"] for m in first] == ["system", "user"] and "1440x900" in first[0]["content"]
    assert [m["role"] for m in second[2:]] == ["assistant", "tool", "tool", "tool", "tool", "user"]
    assert second[2]["reasoning_content"] == "plan"
    assert second[6]["content"][0]["type"] == "image_url"


def test_deepseek_failure_halts_and_risky_click_is_asked(ex, monkeypatch):
    monkeypatch.setattr("freehand.desktop.element_at", lambda x, y: el("Send"))
    ex.surface.ok = False
    brain, sent = deepseek(ex, [
        ({"content": "", "tool_calls": [call("a", "click", x=1, y=1), call("b", "type_text", text="x")]}, "tool_calls"),
        ({"content": "ok"}, "stop")])
    brain.run("send it", queue.Queue())
    tools = [m["content"] for m in sent[1]["messages"] if m["role"] == "tool"]
    assert tools[0].startswith("FAILED") and tools[1] == HALTED
    assert ex.log == [] and len(ex.surface.asked) == 1


def test_deepseek_bad_calls_are_reported_not_fatal(ex):
    bad = {"id": "a", "type": "function", "function": {"name": "click", "arguments": "{oops"}}
    steps = [[bad], [call("a", "click_control", number=99)], [call("a", "nonsense")], [call("a", "click", x="left", y=1)]]
    brain, sent = deepseek(ex, [({"content": "", "tool_calls": s}, "tool_calls") for s in steps] + [({"content": "ok"}, "stop")])
    assert brain.run("go", queue.Queue()) == "ok"
    assert sum(m["role"] == "tool" and m["content"].startswith("FAILED") for m in sent[-1]["messages"]) == 4
    assert ex.log == []


def test_deepseek_stops_during_a_slow_answer(ex):
    release = threading.Event()
    brain = DeepSeekBrain(Settings(), ex, lambda t: None, lambda body: release.wait(10))
    threading.Timer(0.1, ex.stop.set).start()
    began = time.monotonic()
    with pytest.raises(Stopped):
        brain.run("go", queue.Queue())
    release.set()
    assert time.monotonic() - began < 2 and brain.messages == []


def test_deepseek_drops_old_screenshots(ex):
    n = MAX_IMAGES + 3
    brain, sent = deepseek(ex, [({"content": "", "tool_calls": [call("a", "wait", seconds=0)]}, "tool_calls")] * n
                           + [({"content": "ok"}, "stop")])
    brain.run("go", queue.Queue())
    assert max(json.dumps(b).count("data:image") for b in sent) <= MAX_IMAGES


def test_deepseek_errors_in_plain_words(ex, monkeypatch):
    def refuse(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 402, "", {}, io.BytesIO(b"{}"))
    monkeypatch.setattr("urllib.request.urlopen", refuse)
    with pytest.raises(BrainError, match="balance is empty"):
        post({}, "test-key")
    monkeypatch.setattr("freehand.brain_deepseek.get_deepseek_key", lambda: None)
    with pytest.raises(BrainError, match="No DeepSeek API key"):
        DeepSeekBrain(Settings(), ex, lambda t: None).run("go", queue.Queue())


# --- interrupting with a new message ---

def slow_first(inbox, then):
    """The first answer never comes; the user speaks up while waiting for it."""
    sent, never = [], threading.Event()

    def send(body):
        sent.append(json.loads(json.dumps(body)))
        if len(sent) == 1:
            threading.Timer(0.1, inbox.put, ["open paint instead"]).start()
            never.wait(10)
        return {"choices": [{"message": then, "finish_reason": "stop"}]}
    return send, sent, never


def test_new_message_interrupts_thinking(ex):
    inbox = queue.Queue()
    send, sent, never = slow_first(inbox, {"content": "Paint is open."})
    began = time.monotonic()
    assert DeepSeekBrain(Settings(), ex, lambda t: None, send).run("write an essay", inbox) == "Paint is open."
    never.set()
    assert time.monotonic() - began < 2
    assert "open paint instead" in sent[1]["messages"][-1]["content"][-1]["text"]


def test_new_message_cancels_remaining_actions(ex, monkeypatch):
    inbox = queue.Queue()
    monkeypatch.setattr(winput, "type_text", lambda t, s=None: (ex.log.append(("type", t)), inbox.put("something else")))
    brain, sent = deepseek(ex, [
        ({"content": "", "tool_calls": [call("a", "type_text", text="one"), call("b", "type_text", text="two")]}, "tool_calls"),
        ({"content": "ok"}, "stop")])
    assert brain.run("go", inbox) == "ok"
    assert ex.log == [("type", "one")]
    assert [m["content"] for m in sent[1]["messages"] if m["role"] == "tool"] == [CUT_SHORT, CUT_SHORT]


def test_new_message_cuts_a_wait_short(ex):
    ex.inbox = queue.Queue()
    threading.Timer(0.1, ex.inbox.put, ["hey"]).start()
    began = time.monotonic()
    with pytest.raises(Interrupted):
        ex.computer("wait", {"duration": 20})
    assert time.monotonic() - began < 2


def test_new_message_interrupts_claude_and_local(ex, monkeypatch):
    inbox = queue.Queue()
    brain, client = claude(ex, [([use("a", "type", {"text": "x"}), use("b", "type", {"text": "y"})], "tool_use"),
                                ([NS(type="text", text="ok")], "end_turn")])
    monkeypatch.setattr(winput, "type_text", lambda t, s=None: (ex.log.append(("type", t)), inbox.put("new thing")))
    assert brain.run("go", inbox) == "ok" and ex.log == [("type", "x")]
    results = client.sent[1][-1]["content"]
    assert [r["content"] for r in results[:2]] == [CUT_SHORT, CUT_SHORT] and "new thing" in results[-1]["text"]

    prompts, steps = [], iter([{"action": "type", "number": 0, "text": "z", "enter": False}, {"action": "done", "text": "fin"}])
    local = LocalBrain(Settings(), ex, lambda t: None, ask=lambda m, shape: (prompts.append(m[1]["content"]), next(steps))[1])
    assert local.run("go", inbox) == "fin" and "new thing" in prompts[1]


def test_short_words():
    assert safety.is_filler("Thank you.") and not safety.is_filler("Thank you, now open Paint")
    assert safety.is_yes("Yes.") and safety.is_no("Don't!") and not safety.is_yes("open it")


# --- files, saved details, speed ---

def test_file_names_match_loosely():
    assert files.score("my resume dot pdf", "Abhi_Resume_2026.pdf") == 1
    assert files.score("CV", "JohnResume.docx") == 1 and files.score("resume", "John CV.docx") == 1
    assert files.score("resme", "resume.pdf") > 0.6
    assert files.score("resume", "holiday photo.jpg") < 0.6


def test_find_file_prefers_usual_folders_then_goes_wider(tmp_path):
    home, drive = tmp_path / "home", tmp_path / "drive"
    for f in (home / "Documents/jobs/Resume.pdf", drive / "old/Resume.pdf", drive / "x/tax form.pdf",
              home / "AppData/tax form.pdf"):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("x")
    assert [f.path for f in files.find("resume", home, [drive])] == [str(home / "Documents/jobs/Resume.pdf")]
    assert [f.path for f in files.find("tax form", home, [drive])] == [str(drive / "x/tax form.pdf")]
    assert files.find("nothing like it", home, [drive]) == []


def test_open_file_refuses_programs(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr("os.startfile", opened.append, raising=False)
    for n in ("a.pdf", "b.exe", "c.bat", "d.lnk"):
        (tmp_path / n).write_text("x")
    files.open_path(str(tmp_path / "a.pdf"))
    for bad in ("b.exe", "c.bat", "d.lnk", "missing.pdf"):
        with pytest.raises(ValueError):
            files.open_path(str(tmp_path / bad))
    assert opened == [tmp_path / "a.pdf"]


def test_choose_file_asks_unless_it_is_the_saved_resume(ex, monkeypatch, tmp_path):
    resume, other = tmp_path / "resume.pdf", tmp_path / "bank.pdf"
    resume.write_text("x"), other.write_text("x")
    ex.s.resume_path, dialog = str(resume), win("chrome.exe", "Open", "#32770")
    showing = [True]
    monkeypatch.setattr("freehand.desktop.foreground", lambda: dialog if showing[0] else win("chrome.exe", "Jobs"))
    monkeypatch.setattr(winput, "press", lambda c: (ex.log.append(("key", c)), c == "enter" and showing.__setitem__(0, False)))
    assert "resume.pdf" in ex.helper("choose_file", {"path": str(resume)})
    assert ex.surface.asked == [] and ("type", str(resume)) in ex.log
    showing[0], ex.surface.ok = True, False
    ex.log.clear()
    with pytest.raises(ActionError, match="did not approve"):
        ex.helper("choose_file", {"path": str(other)})
    with pytest.raises(ActionError, match="choose_file"):
        ex.computer("type", {"text": str(other)})
    assert ex.log == [] and "bank.pdf" in ex.surface.asked[0]


def test_saved_details_reach_the_brain_and_thinking_can_be_off(ex):
    sent = []
    s = Settings(about_me="Lives in Pune", resume_path="C:/r.pdf", effort="off")
    done = lambda body: (sent.append(body), {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]})[1]
    DeepSeekBrain(s, ex, lambda t: None, done).run("go", queue.Queue())
    assert "Lives in Pune" in sent[0]["messages"][0]["content"] and "C:/r.pdf" in sent[0]["messages"][0]["content"]
    assert sent[0]["thinking"] == {"type": "disabled"} and "reasoning_effort" not in sent[0]
    assert "About the user, written" not in system_prompt(Settings())


def test_continue_after_a_failure_remembers_the_task(ex):
    brain, sent = deepseek(ex, [({"content": "Opening the site", "tool_calls": [call("a", "wait", seconds=0)]}, "tool_calls"),
                                ({"content": ""}, "length"), ({"content": "ok"}, "stop"), ({"content": "ok"}, "stop")])
    with pytest.raises(BrainError):
        brain.run("apply for data jobs", queue.Queue())
    brain.run("continue", queue.Queue())
    text = sent[2]["messages"][-1]["content"][-1]["text"]
    assert "apply for data jobs" in text and "Opening the site" in text and text.endswith("continue")
    brain.run("next", queue.Queue())
    assert "stopped before" not in sent[3]["messages"][-1]["content"][-1]["text"]


def test_page_controls_come_before_the_toolbar():
    bar = [Element("TabItem", f"tab {i}", (i, 0, i + 1, 10)) for i in range(100)]
    page = [Element("Document", "page", (0, 50, 500, 500)), Element("Button", "Apply", (10, 60, 50, 80))]
    assert [e.name for e in desktop.page_first(bar + page, 5)][:2] == ["page", "Apply"]


def test_waiting_ends_when_the_picture_is_still(monkeypatch):
    shades = iter([0, 90, 180, 200, 200, 200])
    s, pauses = FakeScreen(), []
    s.grab = lambda: Image.new("RGB", (320, 200), (next(shades),) * 3)
    s.wait_until_still(5, pauses.append)
    assert len(pauses) == 4


# --- full access ---

def test_full_access_never_asks_but_keeps_the_hard_limits(ex, monkeypatch):
    monkeypatch.setattr("freehand.desktop.element_at", lambda x, y: el("Submit application"))
    ex.surface.ok = False
    with pytest.raises(ActionError):
        ex.computer("left_click", {"coordinate": [1, 1]})
    ex.surface.asked.clear()
    ex.s.full_access = True
    ex.computer("left_click", {"coordinate": [1, 1]})
    assert ex.helper("ask_approval", {"question": "Send it?"}) == "Approved"
    assert ex.surface.asked == [] and ("click", "left", 1) in ex.log
    with pytest.raises(safety.Blocked):
        ex.computer("type", {"text": "4111 1111 1111 1111"})
    ex.stop.set()
    with pytest.raises(Stopped):
        ex.computer("left_click", {"coordinate": [1, 1]})


def test_full_access_is_off_by_default_and_changes_the_instructions():
    assert not Settings().full_access
    normal, full = system_prompt(Settings()), system_prompt(Settings(full_access=True))
    assert "Use ask_approval" in normal and "Use ask_approval" not in full and "full access" in full
    assert "{approval}" not in normal + full


@pytest.fixture
def page(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from freehand import window
    app = QApplication.instance() or QApplication([])
    keys, saved = {}, []
    monkeypatch.setattr(Settings, "save", lambda self: saved.append(self.full_access))
    monkeypatch.setattr(window, "set_api_key", lambda key, user: keys.__setitem__(user, key))
    from freehand import providers
    monkeypatch.setattr(providers, "get_api_key", lambda user="": keys.get(user))
    monkeypatch.setattr(providers, "get_deepseek_key", lambda: keys.get("deepseek-api-key"))
    return NS(b=window.Bridge(Settings()), keys=keys, saved=saved, app=app, window=window)


def test_full_access_cannot_be_switched_on_like_other_settings(page):
    page.b.put("full_access", True)
    page.b.put("max_steps", 5)
    assert not page.b.s.full_access and page.b.s.max_steps == 100 and page.saved == []
    page.b.setFullAccess(True)  # what the warning's own button does
    assert page.b.s.full_access and page.saved == [True]


def test_settings_from_the_window(page):
    changed = []
    page.b.brainChanged.connect(lambda: changed.append("brain"))
    page.b.voiceChanged.connect(lambda: changed.append("voice"))
    page.b.put("cursor_ms", 240.0)  # a slider sends decimals
    page.b.put("brain", "groq")
    page.b.put("brain", "groq")  # nothing new
    page.b.put("language", "en")
    page.b.put("about_me", 5)  # wrong kind
    assert page.b.s.cursor_ms == 240 and type(page.b.s.cursor_ms) is int and changed == ["brain", "voice"] and page.b.s.about_me == ""
    assert page.b.current["missing"] == "key"
    page.b.saveKey("groq", " k1 ")
    assert page.keys == {"groq-api-key": "k1"} and page.b.current["missing"] == "model"
    page.b.setModel("groq", "some-model")
    assert page.b.current["missing"] == "" and page.b.s.models == {"groq": "some-model"}
    assert "k1" not in json.dumps([page.b.current, page.b.settings, page.b.providers])  # keys are never shown again


def test_a_new_user_is_asked_to_choose_an_ai(page, monkeypatch):
    from PySide6.QtCore import QMetaObject
    monkeypatch.setattr(page.b, "test", lambda id: None)
    engine, win = page.window.load(page.b)

    def item(name):
        def walk(one):
            return one if one.objectName() == name else next(filter(None, map(walk, one.childItems())), None)
        return walk(win.contentItem())

    def press(name):
        QMetaObject.invokeMethod(item(name), "click")
        page.app.processEvents()

    win.focusEntry()  # opening the window again must not skip the question
    assert win.property("page") == "welcome" and not item("start").property("enabled") and page.b.s.brain == "deepseek"
    press("choose-deepseek")
    press("start")
    assert "Paste" in item("note").property("text") and page.keys == {}
    item("key").setProperty("text", "bad")
    press("start")
    page.b.tested.emit("deepseek", False, "The key was not accepted.")
    assert win.property("page") == "welcome" and "not accepted" in item("note").property("text")
    press("choose-local")
    press("start")
    page.b.tested.emit("local", False, "Ollama is not running.")
    assert f"ollama pull {page.b.s.local_model}" in item("note").property("text")
    press("choose-free")
    press("start")
    assert win.property("page") == "home" and page.b.s.brain == "free" and not page.b.needsChoice()
    win.close()
    del engine


def test_only_new_users_are_asked(page):
    assert page.b.needsChoice()
    page.keys["deepseek-api-key"] = "k"
    page.b._keys.clear()
    assert not page.b.needsChoice()
    page.keys.clear()
    page.b._keys.clear()
    page.b.s.brain = "claude"  # chosen, even if its key is gone
    assert not page.b.needsChoice()


def test_a_key_for_another_service_stays_with_its_address(page):
    page.b.put("custom_url", "https://one.example/v1")
    page.b.saveKey("custom", "secret")
    from freehand.providers import BY_ID, base_url, key_for, valid_base
    assert key_for(page.b.s, BY_ID["custom"]) == "secret"
    page.b.put("custom_url", "https://two.example/v1/chat/completions")
    assert base_url(page.b.s, BY_ID["custom"]) == "https://two.example/v1" and key_for(page.b.s, BY_ID["custom"]) is None
    assert valid_base("http://127.0.0.1:1234/v1") and valid_base("https://a.b/v1")
    assert not any(map(valid_base, ("http://a.b/v1", "https://user:pw@a.b", "ftp://a.b", "", "nonsense", "http://localhost.evil.com")))


def test_the_window_opens_every_page_without_errors(page):
    from PySide6.QtCore import QObject, qInstallMessageHandler
    said = []
    before = qInstallMessageHandler(lambda kind, where, text: said.append(text))
    try:
        engine, win = page.window.load(page.b)
        for name in ("brain", "you", "voice", "controls", "home"):
            win.setProperty("page", name)
            page.app.processEvents()
        page.b.taskStarted.emit("open notepad")
        page.b.set_busy(True)
        page.b.stepAdded.emit("Opening Notepad")
        page.b.set_busy(False)
        page.b.taskEnded.emit("Notepad is open.", True)
        page.app.processEvents()
        assert win.title() == "Freehand"
        win.close()
        del engine
    finally:
        qInstallMessageHandler(before)
    assert [m for m in said if "qml" in m.lower()] == []


# --- the free brain ---

def free(ex, script, services=None, notes=None):
    """script: for each request, what the chosen service does: a (message, reason) pair or an error to raise."""
    services = services or [Service("Eyes", "eyes", sees=True, points=True), Service("Blind", "blind")]
    sent, script = [], iter(script)

    def send(service, body):
        sent.append((service.name, json.loads(json.dumps(body))))
        out = next(script)
        if isinstance(out, Exception):
            raise out
        return {"choices": [{"message": out[0], "finish_reason": out[1]}]}
    return FreeBrain(Settings(), ex, (notes if notes is not None else []).append, send, services), sent


STEP = ({"content": "", "tool_calls": [call("a", "click_control", number=2)]}, "tool_calls")
DONE = ({"content": "Done."}, "stop")


def test_free_task_carries_on_when_a_service_fails_midway(ex):
    brain, sent = free(ex, [STEP, ServiceError("busy"), STEP, DONE])
    assert brain.run("go", queue.Queue()) == "Done."
    assert [name for name, _ in sent] == ["Eyes", "Eyes", "Blind", "Blind"]
    assert sum(a[0] == "click" for a in ex.log) == 2  # nothing repeated, nothing lost
    blind = sent[2][1]
    assert "Thank you" in json.dumps(blind) and "Thank you" not in json.dumps(sent[1][1])  # only those who need it
    assert "data:image" in json.dumps(sent[1][1]) and "data:image" not in json.dumps(blind)
    assert "click" not in {t["function"]["name"] for t in blind["tools"]}
    assert any("Message from the user: go" in str(m["content"]) for m in blind["messages"])


def test_free_waits_and_looks_again_when_everyone_is_busy(ex, monkeypatch):
    clock, waits, notes = [1000.0], [], []
    monkeypatch.setattr("freehand.brain_free.time.monotonic", lambda: clock[0])
    ex.pause = lambda s: (waits.append(s), clock.__setitem__(0, clock[0] + s))
    brain, sent = free(ex, [ServiceError("allowance"), DONE], notes=notes)
    looks, look = [], brain._look
    brain._look = lambda text="": (looks.append(text), look(text))[1]
    assert brain.run("go", queue.Queue()) == "Done."
    assert waits and len(sent) == 2 and "busy" in notes[0]  # the shared allowance is not hammered through the other one
    assert len(looks) == 2 and "Message from the user: go" in json.dumps(sent[-1][1]["messages"][-1])


def test_free_stops_at_once_while_waiting_and_gives_up_only_when_all_are_broken(ex):
    brain, _ = free(ex, [ServiceError("allowance", 300)])
    threading.Timer(0.1, ex.stop.set).start()
    began = time.monotonic()
    with pytest.raises(Stopped):
        brain.run("go", queue.Queue())
    assert time.monotonic() - began < 2
    ex.stop.clear()
    brain, _ = free(ex, [ServiceError("broken"), ServiceError("broken")])
    with pytest.raises(BrainError, match="None of the free services"):
        brain.run("go", queue.Queue())


def test_free_skips_cut_off_answers_but_not_refusals(ex):
    brain, sent = free(ex, [({"content": "half"}, "length"), ({"content": ""}, "stop")] + [DONE],
                       [Service(n, n) for n in "abc"])
    assert brain.run("go", queue.Queue()) == "Done." and len(sent) == 3
    brain, sent = free(ex, [({"content": ""}, "content_filter")])
    with pytest.raises(BrainError, match="declined"):
        brain.run("go", queue.Queue())
    assert len(sent) == 1  # not shopped around


def test_free_final_click_waits_for_a_service_that_sees(ex, monkeypatch):
    ex.s.full_access = True
    monkeypatch.setattr("freehand.desktop.element_at", lambda x, y: el("Submit application"))
    if not safety.check_click(el("Submit application")):
        monkeypatch.setattr("freehand.desktop.element_at", lambda x, y: el("Send"))
    eyes = Service("Eyes", "eyes", sees=True, points=True)
    brain, sent = free(ex, [ServiceError("busy"), STEP, STEP, DONE], [eyes, Service("Blind", "blind")])
    clock = [1000.0]
    monkeypatch.setattr("freehand.brain_free.time.monotonic", lambda: clock[0])
    clicks_when_blind = []
    real = brain._run_calls
    brain._run_calls = lambda calls: (real(calls), clicks_when_blind.append(len(ex.log)))
    ex.pause = lambda s: clock.__setitem__(0, clock[0] + s)
    assert brain.run("apply", queue.Queue()) == "Done."
    assert [n for n, _ in sent] == ["Eyes", "Blind", "Eyes", "Eyes"]
    assert clicks_when_blind[0] == 0 and any(a[0] == "click" for a in ex.log)


def test_free_errors_are_sorted_and_no_key_is_invented(monkeypatch):
    seen = []

    def answer(code, text, headers=None):
        def urlopen(req, timeout):
            seen.append(req)
            raise urllib.error.HTTPError(req.full_url, code, "", headers or {}, io.BytesIO(text.encode()))
        return urlopen
    for code, text, kind in ((429, "upstream", "busy"), (429, "PROMOTION_MODEL_LIMIT_REACHED", "allowance"),
                             (503, "", "busy"), (404, "", "broken"), (403, "flagged by moderation", "refused")):
        monkeypatch.setattr("urllib.request.urlopen", answer(code, text, {"Retry-After": "7"}))
        with pytest.raises(ServiceError) as e:
            free_post(Service("a", "a"), {})
        assert e.value.kind == kind
    assert not any(r.has_header("Authorization") for r in seen)


def test_free_finds_new_models_but_not_ones_that_forbid_personal_data(monkeypatch):
    def model(id, by, **more):
        return {"id": id, "name": id, "isFree": True, "supported_parameters": ["tools"], "inference_provider_ids": [by],
                "architecture": {"input_modalities": ["image", "text"]}, **more}
    data = {"data": [model("good/new:free", "good"), model("nvidia/x:free", "nvidia"), model("stealth/y", "stealth"),
                     model("openrouter/free", "virtual"), model("paid/z", "paid", isFree=False)]}
    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout: io.BytesIO(json.dumps(data).encode()))
    assert [s.model for s in discover([])] == ["good/new:free"]


# --- OpenRouter: free and private ---

def test_openrouter_keeps_pictures_here_and_insists_on_no_storage(ex, monkeypatch):
    monkeypatch.setattr("freehand.ocr.read", lambda img: [("Apply now", (960, 600))])
    ex.screen.grab = lambda: None
    ex.s.full_access = True
    monkeypatch.setattr("freehand.desktop.element_at", lambda x, y: el("Send"))
    click = ({"content": "", "tool_calls": [call("a", "click", x=720, y=450), call("b", "type_text", text="x")]}, "tool_calls")
    replies = iter([click, click, DONE])
    sent = []

    def send(service, body):
        sent.append(json.loads(json.dumps(body)))
        message, reason = next(replies)
        return {"choices": [{"message": message, "finish_reason": reason}]}
    service = Service("G", "g:free", points=True, base=OPENROUTER, key="test-key")
    assert OpenRouterBrain(Settings(), ex, lambda t: None, send, [service]).run("apply", queue.Queue()) == "Done."
    assert [a[0] for a in ex.log] == ["move", "click", "type"]  # refused once to make it check, then done
    assert "Not done yet" in json.dumps(sent[1]) and "no text box was selected" in json.dumps(sent[2])
    assert ("move", 960, 600) in ex.log  # the text's position leads back to the right place on the real screen
    for body in sent:
        assert "data:image" not in json.dumps(body)
        assert body["provider"] == {"zdr": True, "data_collection": "deny"}
        assert "zoom" not in {t["function"]["name"] for t in body["tools"]}
    assert "'Apply now' (720, 450)" in sent[0]["messages"][-1]["content"]


def test_openrouter_limits_and_keys_in_plain_words(ex, monkeypatch):
    monkeypatch.setattr("freehand.brain_free.get_api_key", lambda user: None)
    with pytest.raises(BrainError, match="No OpenRouter API key"):
        OpenRouterBrain(Settings(), ex, lambda t: None)
    monkeypatch.setattr("freehand.ocr.read", lambda img: [])
    ex.screen.grab = lambda: None
    for kind, words in (("daily", "used up"), ("key", "did not accept the key"), ("broken", "private free model")):
        def send(service, body):
            raise ServiceError(kind)
        brain = OpenRouterBrain(Settings(), ex, lambda t: None, send, [Service("G", "g", points=True, base=OPENROUTER, key="k")])
        with pytest.raises(BrainError, match=words):
            brain.run("go", queue.Queue())
    for text, kind in (("free-models-per-day", "daily"), ("free-models-per-min", "allowance")):
        def urlopen(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 429, "", {}, io.BytesIO(text.encode()))
        monkeypatch.setattr("urllib.request.urlopen", urlopen)
        with pytest.raises(ServiceError) as e:
            free_post(Service("a", "a", base=OPENROUTER, key="k"), {})
        assert e.value.kind == kind


def test_windows_reads_text_and_where_it_is():
    from PIL import ImageDraw, ImageFont
    from freehand import ocr
    img, font = Image.new("RGB", (1920, 1200), "white"), ImageFont.truetype("segoeui.ttf", 18)
    want = []
    for i in range(10):  # staggered, which Windows can mistake for a tilted page
        at = (200 + 300 * (i % 4), 100 + i * 70)
        left, top, right, bottom = font.getbbox("Apply now")
        ImageDraw.Draw(img).text(at, "Apply now", fill="black", font=font)
        want.append((at[0] + (left + right) / 2, at[1] + (top + bottom) / 2))
    lines = ocr.read(img)
    if not lines:
        pytest.skip("no Windows text reader for this user's languages")
    for x, y in want:
        assert any(abs(px - x) < 5 and abs(py - y) < 5 for _, (px, py) in lines)


def test_free_moves_to_openrouter_when_the_shared_allowance_is_gone(ex, monkeypatch):
    ex.s.full_access = True
    monkeypatch.setattr("freehand.desktop.element_at", lambda x, y: el("Send"))
    services = [Service("Eyes", "eyes", sees=True, points=True), Service("Blind", "blind", points=True),
                Service("Private", "p", points=True, base=OPENROUTER, key="k")]
    brain, sent = free(ex, [ServiceError("allowance"), STEP, STEP, DONE], services)
    assert brain.run("send it", queue.Queue()) == "Done."
    assert [n for n, _ in sent] == ["Eyes", "Private", "Private", "Private"]
    assert sum(a[0] == "click" for a in ex.log) == 1  # made to check first, then allowed
    for s in services:
        s.ready_at = 0
    brain, sent = free(ex, [ServiceError("busy"), ServiceError("busy"), ServiceError("daily"), DONE], services)
    ex.pause = lambda s: [setattr(x, "ready_at", 0) for x in services]
    assert brain.run("go", queue.Queue()) == "Done." and sent[-1][0] == "Eyes"


def test_a_finished_task_is_forgotten_except_for_a_short_note(ex):
    brain, sent = deepseek(ex, [({"content": "Opened it."}, "stop"), ({"content": "ok"}, "stop")])
    brain.run("open my notes", queue.Queue())
    assert brain.messages == [] and brain.elements == []
    brain.run("close it", queue.Queue())
    second = json.dumps(sent[1])
    assert len(sent[1]["messages"]) == 2 and second.count("data:image") == 1  # only the new screen
    assert "open my notes" in second and "Opened it." in second


def test_the_bar_stays_where_it_is_dragged(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from freehand import ui
    app = QApplication.instance() or QApplication([])
    saved = []
    monkeypatch.setattr(ui, "hide_from_capture", lambda w: None)
    monkeypatch.setattr(Settings, "save", lambda self: saved.append((self.bar_moved, self.bar_x, self.bar_y)))
    s = Settings()
    bar = ui.Bar(s)
    g, k = app.primaryScreen().availableGeometry(), app.primaryScreen().devicePixelRatio()

    def drag(to):
        grip = QPoint(30, 15)
        QTest.mousePress(bar.scribble, Qt.MouseButton.LeftButton, pos=grip)
        start = bar.scribble.mapToGlobal(grip)
        QTest.mouseMove(bar.scribble, grip + to - bar.pos())
        assert bar.pos() == to, start
        QTest.mouseRelease(bar.scribble, Qt.MouseButton.LeftButton, pos=grip)

    home = bar.pos()
    QTest.mouseClick(bar.scribble, Qt.MouseButton.LeftButton)
    assert bar.pos() == home and saved == []  # a click is not a move
    spot = g.topLeft() + QPoint(20, 60)
    drag(spot)
    bar.set_status("Working on it")
    bar.set_busy(True)
    assert bar.pos() == spot and saved == [(True, spot.x(), spot.y())]

    middle, done = bar.geometry().center(), threading.Event()
    bar._step_aside(int(middle.x() * k), int(middle.y() * k), done)
    bar.set_status("Clicking")
    assert done.is_set() and not bar.geometry().contains(middle)  # stays away while it works
    bar.set_busy(False)
    assert bar.pos() == spot
    again = ui.Bar(s)
    assert again.pos() == spot  # remembered next time

    bar.set_status("")
    low = QPoint(g.right() - bar.width() - 10, g.bottom() - bar.height() - 40)
    drag(low)
    bottom = bar.geometry().bottom()
    bar.set_status("A line more")
    assert bar.geometry().bottom() == bottom  # grows upwards near the bottom
    s.bar_x, s.bar_y = 99999, 99999  # that monitor is gone
    bar._place()
    assert g.contains(bar.geometry())
    QTest.mouseDClick(bar.scribble, Qt.MouseButton.LeftButton)
    bar.set_status("")
    assert not s.bar_moved and bar.pos() == home
    bar.close(), again.close()


def test_local_brain_cannot_make_up_personal_details(ex, monkeypatch):
    form = [Element("Edit", "Full name", (0, 0, 100, 20), False, "empty"), Element("Edit", "Expected salary", (0, 30, 100, 50), False, "empty"),
            Element("Button", "Submit application", (0, 60, 100, 80)), Element("Edit", "Message", (0, 90, 100, 200), False, "empty")]
    monkeypatch.setattr("freehand.desktop.list_elements", lambda: form)
    seen = []

    def run(request, *steps, about=""):
        ex.log.clear(), seen.clear()
        script = iter([*steps, {"action": "done", "text": "What salary do you expect?"}])
        brain = LocalBrain(Settings(about_me=about), ex, lambda t: None, ask=lambda m, shape: (seen.append(m[1]["content"]), next(script))[1])
        assert brain.run(request, queue.Queue()) == "What salary do you expect?"
        return [a[1] for a in ex.log if a[0] == "type"], sum(a[0] == "click" for a in ex.log)
    fill = lambda n, text: {"action": "type", "number": n, "text": text, "enter": False}
    assert run("apply for this job", fill(2, "50000"), fill(1, "John Smith")) == ([], 0)
    assert "Do not make it up" in seen[-1]
    assert run("apply, I want 8,00,000", fill(2, "800000"))[0] == ["800000"]  # written differently, still theirs
    assert run("apply", fill(1, "Asha Rao"), about="Name: Asha Rao")[0] == ["Asha Rao"]
    assert run("write that I am late", fill(4, "Sorry, I am running late today."))[0]  # ordinary writing is allowed
    assert run("write to them", fill(4, "Call me on 9876543210"))[0] == []
    run("submit this", {"action": "click", "number": 3})
    assert "still empty: Full name, Expected salary" in seen[-1]


def test_a_question_about_the_screen_cannot_press_anything():
    from freehand.brain_local import ABOUT_SCREEN, schema
    for asks in ("When should I water roses according to this page?", "what is the total on this invoice?", "What's on my screen? Is it here?"):
        assert ABOUT_SCREEN.search(asks)
    for does in ("open this file", "reply to this email", "what is the weather in Pune", "click here"):
        assert not ABOUT_SCREEN.search(does)
    from freehand.brain_local import PERSONAL
    assert PERSONAL.search("Email address") and PERSONAL.search("First name")
    assert not PERSONAL.search("Address and search bar") and not PERSONAL.search("File name:")
    assert [s["properties"]["action"]["enum"][0] for s in schema(9, [1], only_read=True)["anyOf"]] == ["scroll", "done"]


def test_own_window_is_painted_over_while_recording(monkeypatch):
    from freehand import screen

    class Fake:
        def IsWindowVisible(self, h):
            return True

        def GetWindowRect(self, h, r):
            r._obj.left, r._obj.top, r._obj.right, r._obj.bottom = 10, 10, 30, 20
            return True
    monkeypatch.setattr(screen, "user32", Fake())
    monkeypatch.setattr(screen, "OWN_WINDOWS", [7])
    img = screen.cover_own(Image.new("RGB", (50, 50), "white"))
    assert img.getpixel((15, 15)) == (128, 128, 128) and img.getpixel((40, 40)) == (255, 255, 255)


class FakeSpeechSite:
    """Stands in for the internet: answers each request with the next (status, answer) pair."""

    def __init__(self, monkeypatch, *answers):
        from freehand import speech_cloud
        self.sent, self.answers, site = [], list(answers), self

        class Link:
            def __init__(self, host, timeout):
                self.host = host

            def request(self, method, path, body, headers):
                site.sent.append((self.host, path, body, headers))

            def getresponse(self):
                status, answer = site.answers.pop(0)
                if isinstance(answer, Exception):
                    raise answer
                return type("R", (), {"status": status, "read": lambda self: json.dumps(answer).encode()})()

            def close(self):
                pass
        monkeypatch.setattr(speech_cloud.http.client, "HTTPSConnection", Link)
        monkeypatch.setattr(speech_cloud, "get_api_key", lambda user: "test-key")


DEEPGRAM_SAYS = {"results": {"channels": [{"alternatives": [{"transcript": "open notepad", "confidence": 0.9}]}]}}


def test_cloud_speech_requests_and_answers(monkeypatch):
    from freehand.speech_cloud import CloudError, CloudTranscriber
    site = FakeSpeechSite(monkeypatch, (200, DEEPGRAM_SAYS), (200, {"text": "reply to Priya", "confidence": 0.8}),
                          (200, {"text": ""}), (401, {}), (0, ConnectionResetError()), (200, {"text": "hello"}))
    sound = np.zeros(1600, np.float32)
    assert CloudTranscriber("deepgram")(sound, "en") == ("open notepad", "en", 0.9)
    assert "mip_opt_out=true" in site.sent[0][1] and "language=en" in site.sent[0][1]
    other = CloudTranscriber("assemblyai")
    assert other(sound, "en") == ("reply to Priya", "en", 0.8)
    assert b'{"language_codes": ["en"]}' in site.sent[1][2] and b"RIFF" in site.sent[1][2]
    assert other(sound) is None  # nothing was said
    with pytest.raises(CloudError, match="did not accept the key"):
        other(sound)
    assert other(sound)[0] == "hello"  # a dropped connection is opened again


def test_cloud_speech_falls_back_to_this_pc(monkeypatch):
    from freehand import speech
    site = FakeSpeechSite(monkeypatch, (402, {}))
    said = []
    monkeypatch.setattr(speech, "model_ready", lambda name: True)
    monkeypatch.setattr(speech, "Transcriber", lambda name: lambda audio, language: speech.Heard("from this PC", "en", 1.0))
    ear = speech.Listener("small", "en", None, None, said.append, None, "deepgram")
    for _ in range(2):  # the second time it does not even try the cloud
        assert ear._understand(np.zeros(1600, np.float32)).text == "from this PC"
    assert len(site.sent) == 1 and "credit has run out" in said[0]
    monkeypatch.setattr(speech, "model_ready", lambda name: False)
    FakeSpeechSite(monkeypatch, (402, {}))
    with pytest.raises(RuntimeError, match="credit has run out"):
        speech.Listener("small", "en", None, None, said.append, None, "deepgram")._understand(np.zeros(1600, np.float32))


# --- Cloudflare worker ---

@pytest.fixture
def worker(ex, monkeypatch):
    from freehand import brain_cloudflare as cf
    monkeypatch.setattr(cf, "get_api_key", lambda user: "test-key")
    monkeypatch.setattr(cf.CloudflareBrain, "local_day", "")
    sent, answers = [], []

    def post(url, key, body):
        sent.append(body)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return {"response": answer, "version": 2}
    monkeypatch.setattr(cf.CloudflareBrain, "strict", True)
    monkeypatch.setattr(cf, "post", post)
    brain = cf.CloudflareBrain(Settings(cloudflare_url="https://x.example.workers.dev/"), ex, lambda t: None)
    return NS(cf=cf, brain=brain, sent=sent, answers=answers)


ASKED = [{"role": "system", "content": "rules"}, {"role": "user", "content": "screen"}]


def test_cloudflare_answers_are_checked(worker):
    from freehand.brain_local import schema
    shape = schema(3, [2])
    worker.answers += ['```json\n{"why": "x", "action": "click", "number": "3"}\n```', '{"action": "click", "number": 9}',
                       '{"action": "type", "number": 2, "text": 42}', "sorry", "no"]
    assert worker.brain._ask(ASKED, shape) == {"why": "x", "action": "click", "number": 3}
    assert worker.brain._ask(ASKED, shape) == {"why": "", "action": "type", "number": 2, "text": "42", "enter": False}
    assert "cannot be 9" in worker.sent[-1]["prompt"]
    assert worker.sent[-1]["options"]["response_format"]["json_schema"]["schema"] == shape
    with pytest.raises(BrainError, match="unreadable"):
        worker.brain._ask(ASKED, shape)
    with pytest.raises(ValueError):  # a question about the screen still cannot press anything
        worker.cf.fit({"action": "click", "number": 1}, schema(3, [2], only_read=True))


def test_cloudflare_hands_over_to_the_local_model(worker, monkeypatch):
    from freehand import brain_local
    from freehand.brain_local import schema
    monkeypatch.setattr(worker.cf, "start_ollama", lambda: None)
    monkeypatch.setattr(worker.cf, "local_models", lambda: [])
    worker.answers += [worker.cf.UsedUp("used up"), worker.cf.UsedUp("used up")]
    with pytest.raises(BrainError, match="used up"):  # no local model to fall back on
        worker.brain._ask(ASKED, schema(1, []))
    monkeypatch.setattr(worker.cf, "local_models", lambda: ["qwen3.5:4b"])
    monkeypatch.setattr(brain_local, "ollama", lambda path, body: {"message": {"content": '{"action": "done", "text": "local"}'}})
    for _ in range(2):  # the second time the worker is not even asked
        assert worker.brain._ask(ASKED, schema(1, []))["text"] == "local"
    assert len(worker.sent) == 2


def test_cloudflare_without_strict_format_or_with_old_code(worker, monkeypatch):
    from freehand.brain_local import schema
    fine = '{"action": "done", "text": "ok"}'
    worker.answers += [worker.cf.Refused("no"), fine, fine]
    for _ in range(2):  # it remembers that the strict format was refused
        assert worker.brain._ask(ASKED, schema(1, []))["text"] == "ok"
    assert ["response_format" in b["options"] for b in worker.sent] == [True, False, False]
    monkeypatch.setattr(worker.cf, "post", lambda url, key, body: {"response": fine})
    with pytest.raises(BrainError, match="older code"):
        worker.brain._ask(ASKED, schema(1, []))


def test_cloudflare_connection(monkeypatch):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from freehand import brain_cloudflare as cf
    replies = [(200, {"response": "ok"}, {}), (401, {}, {}), (429, {"details": "4006: you have used up your 10,000 neurons"}, {}),
               (503, {}, {}), (200, {"response": "again"}, {}), (302, {}, {"Location": "/elsewhere"})]
    seen = []

    class Site(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append((self.path, dict(self.headers)))
            self.rfile.read(int(self.headers["Content-Length"]))
            status, body, more = replies.pop(0)
            self.send_response(status)
            for k, v in more.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def log_message(self, *args):
            pass
    server = HTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(cf.time, "sleep", lambda s: None)
    url = f"http://127.0.0.1:{server.server_port}/"
    try:
        assert cf.post(url, "k", {})["response"] == "ok"
        assert seen[0][1]["Authorization"] == "Bearer k" and "urllib" not in seen[0][1]["User-Agent"]
        with pytest.raises(BrainError, match="did not accept the key"):
            cf.post(url, "k", {})
        with pytest.raises(cf.UsedUp):
            cf.post(url, "k", {})
        assert cf.post(url, "k", {})["response"] == "again"
        with pytest.raises(BrainError):  # the key is not carried to another address
            cf.post(url, "k", {})
        assert len(seen) == 6
    finally:
        server.shutdown()
    assert cf.valid_address("https://a.workers.dev/") and not cf.valid_address("http://a.workers.dev/") and not cf.valid_address("")


# --- any provider ---

@pytest.fixture
def service(ex, monkeypatch):
    from freehand import brain_api
    monkeypatch.setattr(brain_api, "key_for", lambda s, p: "k")
    monkeypatch.setattr(brain_api.ApiBrain, "way", {})
    sent, script = [], []

    def call(name, url, key, body=None, timeout=0):
        sent.append((url, body))
        out = script.pop(0)
        if isinstance(out, Exception):
            raise out
        return {"choices": [{"message": {"content": out}}]}
    monkeypatch.setattr(brain_api, "call", call)
    return NS(api=brain_api, sent=sent, script=script, brain=lambda **k: brain_api.ApiBrain(Settings(**k), ex, lambda t: None))


def test_any_service_is_asked_in_the_strictest_way_it_accepts(service):
    from freehand.brain_local import schema
    fine, no = '{"action": "done", "text": "ok"}', service.api.Refused("no such option")
    brain = service.brain(brain="groq", models={"groq": "m"})
    service.script += [no, no, fine, fine]
    for _ in range(2):
        assert brain._ask(ASKED, schema(1, []))["text"] == "ok"
    kinds = [(b.get("response_format") or {}).get("type") for _, b in service.sent]
    assert kinds == ["json_schema", "json_object", "json_object", "json_object"] and "temperature" not in service.sent[-1][1]
    assert service.sent[0][0] == "https://api.groq.com/openai/v1/chat/completions" and service.sent[0][1]["model"] == "m"
    service.script += [no, no]
    with pytest.raises(BrainError, match="no such option"):  # not about the format after all
        brain._ask(ASKED, schema(1, []))
    service.script += ["   ", '{"action": "click", "number": 7}']
    with pytest.raises(BrainError, match="unreadable"):
        brain._ask(ASKED, schema(1, []))


def test_deepseek_in_words(service):
    from freehand.brain_local import schema
    service.script += ['{"action": "done", "text": "ok"}'] * 2
    service.brain(brain="deepseek", effort="low")._ask(ASKED, schema(1, []))
    service.brain(brain="deepseek", effort="high")._ask(ASKED, schema(1, []))
    assert [b["thinking"]["type"] for _, b in service.sent] == ["disabled", "enabled"]
    assert service.sent[0][1]["model"] == "deepseek-flash" and "image" not in json.dumps(service.sent)
    with pytest.raises(BrainError, match="Choose a Groq model"):
        service.brain(brain="groq")._ask(ASKED, schema(1, []))
    with pytest.raises(BrainError, match="https"):
        service.brain(brain="custom", custom_url="http://far.example/v1", models={"custom": "m"})._ask(ASKED, schema(1, []))


def test_which_brain_does_the_work():
    from freehand.agent import brain_class
    from freehand.brain_api import ApiBrain
    pick = lambda **k: brain_class(Settings(**k))
    assert pick(brain="deepseek") is DeepSeekBrain and pick(brain="deepseek", deepseek_pictures=False) is ApiBrain
    assert pick(brain="openrouter") is OpenRouterBrain and pick(brain="openrouter", models={"openrouter": "x"}) is ApiBrain
    assert pick(brain="claude") is ClaudeBrain and pick(brain="local") is LocalBrain and pick(brain="custom") is ApiBrain


def test_the_mouse_ends_exactly_on_target(monkeypatch):
    went = []
    monkeypatch.setattr(winput, "cursor", lambda: (100, 100))
    monkeypatch.setattr(winput, "move", lambda x, y: went.append((x, y)))
    winput.glide(900, 400, 60)
    assert went[-1] == (900, 400) and all(60 < x < 940 and 60 < y < 440 for x, y in went)


def test_the_cursor_appears_acts_and_leaves(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from freehand import cursor
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(winput, "cursor", lambda: (300, 200))
    c = cursor.AiCursor()
    c.start()
    c.say("Opening Notepad")
    for kind in ("think", "click", "type", "scroll", "key"):
        c.act(kind)
        c._tick()
        assert not c.grab().isNull()
    c.finish()
    for _ in range(100):
        c._last -= 0.05
        c._tick()
    assert not c.isVisible() and not c._timer.isActive()  # costs nothing between tasks
    f = cursor.Frame()
    f.set_on(True)
    for _ in range(12):
        f._tick()
    assert f.alpha == 1 and all(e.isVisible() and not e.grab().isNull() for e in f.edges)
    f.set_on(False)
    for _ in range(12):
        f._tick()
    assert not any(e.isVisible() for e in f.edges) and not f._timer.isActive()


# --- pause ---

def test_pause_holds_everything_and_then_looks_again(ex, monkeypatch):
    typed = []
    monkeypatch.setattr(ex, "_own_window", lambda: False)
    monkeypatch.setattr(winput, "press", lambda combo: typed.append(combo))
    monkeypatch.setattr(winput, "type_text", lambda text, halt=None: typed.append(text))
    ex.idle_for = lambda: 99.0
    ex.paused.set()
    out = []
    t = threading.Thread(target=lambda: out.append(_outcome(lambda: ex.computer("type", {"text": "hello"}))), daemon=True)
    t.start()
    time.sleep(0.3)
    assert t.is_alive() and typed == []  # nothing happens while the user has control
    ex.paused.clear()
    t.join(3)
    assert "paused" in out[0] and typed == []  # decided before the pause, so it is not done after it
    ex.computer("type", {"text": "hello"})
    assert typed == ["hello"]


def test_stop_works_while_paused(ex):
    ex.paused.set()
    ex.idle_for = lambda: 99.0
    threading.Timer(0.2, ex.stop.set).start()
    with pytest.raises(Stopped):
        ex.computer("key", {"text": "a"})


def _outcome(fn) -> str:
    try:
        return str(fn())
    except Exception as e:
        return str(e)


def test_open_windows_are_listed_without_our_own():
    from freehand.live import app_name, open_windows
    assert app_name("C:/x/chrome.exe") == "Chrome" and app_name("paint.exe") == "Paint"
    assert all(w["title"] and w["app"] and w["path"] for w in open_windows())


# --- understanding speech ---

@pytest.mark.parametrize("said, digits", [
    ("notice thirty days", "30"), ("eight lakhs", "800000"), ("twelve lakh fifty thousand", "1250000"), ("8.5 lpa", "850000"),
    ("nine eight double seven six five four three two one", "9877654321"), ("ninety eight seven six five", "98765"),
    ("two hundred and five", "205"), ("twenty twenty six", "2026"), ("Rs 8,00,000", "800000")])
def test_numbers_said_aloud(said, digits):
    from freehand.spoken import numbers
    assert digits in numbers(said)


def test_spoken_facts_may_be_typed_but_invented_ones_may_not(ex):
    from freehand.brain_local import LocalBrain
    brain = LocalBrain(Settings(), ex, lambda note: None, ask=lambda *a: None)
    box = lambda name: Element("Edit", name, (0, 0, 9, 9), False, "empty")
    known = "notice thirty days and salary eight lakhs Now: Friday 25 December 2026, 09:30"
    brain._check_facts(box("Notice period"), "30 days", known)
    brain._check_facts(box("Expected salary"), "8,00,000", known)
    brain._check_facts(box("From"), "26/12/2026", known)  # worked out from "tomorrow"
    for name, text in (("Notice period", "45 days"), ("Date of birth", "12/04/1999"), ("Mobile number", "9876543210")):
        with pytest.raises(ValueError):
            brain._check_facts(box(name), text, known)


def test_a_short_pause_does_not_cut_a_sentence_in_two():
    from freehand.speech import BLOCK, RATE, Segmenter
    seg, loud, quiet = Segmenter(), np.full(BLOCK, 0.2, np.float32), np.full(BLOCK, 0.001, np.float32)
    blocks = [quiet] * 10 + [loud] * 30 + [quiet] * (RATE // BLOCK) + [loud] * 30 + [quiet] * (2 * RATE // BLOCK)
    assert len([u for u in map(seg.feed, blocks) if u is not None]) == 1


def test_deepseek_speech_request(monkeypatch):
    from freehand import speech_cloud
    monkeypatch.setattr(speech_cloud, "get_api_key", lambda user: "test-key")
    sent = {}
    service = speech_cloud.CloudTranscriber("deepseek")
    monkeypatch.setattr(service, "_post", lambda path, body, headers: sent.update(path=path, body=body, headers=headers) or {"text": " Open it. "})
    assert service(np.zeros(1600, np.float32), "en") == ("Open it.", "en", 1.0)
    assert sent["path"] == "/v1/tools/asr" and b'name="file"; filename="speech.wav"' in sent["body"]


# --- noticing whether anything happened ---

def _view(*lines, title="Form", controls=(("Button", "Next", ""),)):
    from freehand.brain_local import View
    return View(title, list(controls), list(lines))


def test_a_flickering_screen_is_not_a_change():
    before = _view("Applications close on Friday", "10:41", "3 people are watching")
    after = _view("Applicati0ns close on Friday", "10:42", "3 people are watching")
    assert not after.news(before) and not after.counted(before) and after.like(before)


def test_real_changes_are_noticed():
    before = _view("Applications close on Friday", "Total items 3")
    assert _view("Applications close on Friday", "Total items 3", "Saved").news(before) == ["Saved"]
    assert _view("Applications close on Friday", "Total items 4").counted(before) == ["Total items 4"]
    assert not _view("Applications close on Friday", title="Other").like(before)


def _fake_pc(monkeypatch, ex, screens, press):
    """A PC with named screens. press(name, button) gives the next one."""
    from freehand import desktop, ocr
    now, looks = {"at": next(iter(screens))}, [0]

    def lines(img):
        looks[0] += 1
        return [(t, (900, 40 + i)) for i, t in enumerate([*screens[now["at"]][1], f"10:{looks[0] % 60:02d}", f"{looks[0]} views today"])]
    def els():
        return [Element("Button", n, (0, 20 * i, 90, 20 * i + 10)) for i, n in enumerate(screens[now["at"]][0])]
    def click(name, args):
        y = args["coordinate"][1]
        now["at"] = press(now["at"], els()[y // 20].name)
        return "OK"
    monkeypatch.setattr(desktop, "list_elements", els)
    monkeypatch.setattr(desktop, "foreground", lambda: desktop.Window(1, "App", "", "app.exe", 1))
    monkeypatch.setattr(desktop, "focused_element", lambda: None)
    monkeypatch.setattr(ocr, "read", lines)
    monkeypatch.setattr(ex.screen, "grab", lambda: None, raising=False)
    monkeypatch.setattr(ex.screen, "to_shot", lambda x, y: (x, y), raising=False)
    monkeypatch.setattr(ex, "computer", click)
    monkeypatch.setattr(ex, "settle", lambda: None)
    return now


def _choosing(pick, prompts):
    def ask(messages, shape):
        prompts.append(messages[-1]["content"])
        if len(shape["anyOf"]) == 1:
            return {"action": "done", "text": "It is not finished."}
        return pick(len(prompts))
    return ask


@pytest.mark.parametrize("screens, press", [
    ({"a": (["Next"], ["Step 1"])}, lambda at, b: at),  # a button that does nothing
    ({"a": (["Open"], ["All settings"]), "b": (["Back"], ["Account details"])}, lambda at, b: "b" if at == "a" else "a")])
def test_it_stops_going_nowhere_and_says_so(monkeypatch, ex, screens, press):
    from freehand.brain_local import LocalBrain
    _fake_pc(monkeypatch, ex, screens, press)
    prompts: list[str] = []
    brain = LocalBrain(Settings(), ex, lambda note: None, _choosing(lambda n: {"why": "", "action": "click", "number": 1}, prompts))
    assert brain._work("do it", queue.Queue()) == "It is not finished."
    assert len(prompts) < 14 and "FAILED" in prompts[-1]


def test_pressing_the_same_button_is_fine_while_it_gets_somewhere(monkeypatch, ex):
    from freehand.brain_local import LocalBrain
    pages = {str(i): (["Next"], [w]) for i, w in enumerate(("rent money", "music class", "travel plan", "invoice", "health check", "garden", "final page"))}
    now = _fake_pc(monkeypatch, ex, pages, lambda at, b: str(int(at) + 1))
    brain = LocalBrain(Settings(), ex, lambda note: None, _choosing(
        lambda n: {"why": "", "action": "click", "number": 1} if now["at"] != "6" else {"why": "", "action": "done", "text": "there"}, []))
    assert brain._work("go to the last page", queue.Queue()) == "there"


def test_two_people_with_the_same_first_name_are_never_a_guess():
    from freehand.brain_local import LocalBrain
    kumar, teja, mum = (Element("ListItem", n, (0, 0, 9, 9)) for n in ("Ravi Kumar: ok", "Ravi Teja: hello", "Amma: call me"))
    check = LocalBrain._check_person
    for request in ("send good night to ravi", "message ravi good night", "tell Ravi I am late"):
        with pytest.raises(ValueError, match="Ravi Kumar, Ravi Teja"):
            check(kumar, [kumar, teja, mum], request)
    check(kumar, [kumar, teja, mum], "send good night to ravi kumar")
    check(kumar, [kumar, mum], "send good night to ravi")
    check(mum, [kumar, teja, mum], "send good night to amma")


def test_deepseek_sees_the_screen_unless_told_otherwise():
    from freehand.agent import brain_class
    assert brain_class(Settings()) is DeepSeekBrain


def test_deepseek_knows_the_date_and_never_guesses_between_two_people(ex, monkeypatch):
    sent = []
    click = {"id": "1", "type": "function", "function": {"name": "click_control", "arguments": '{"number": 1}'}}

    def send(body):
        sent.append(json.dumps(body["messages"]))
        first = len(sent) == 1
        return {"choices": [{"finish_reason": "tool_calls" if first else "stop",
                             "message": {"content": "" if first else "Which Ravi?", "tool_calls": [click] if first else None}}]}
    monkeypatch.setattr("freehand.desktop.list_elements", lambda: [
        Element("ListItem", n, (0, 0, 9, 9)) for n in ("Ravi Kumar: ok", "Ravi Teja: hello")])
    assert DeepSeekBrain(Settings(), ex, lambda note: None, send).run("send good night to ravi", queue.Queue()) == "Which Ravi?"
    assert time.strftime("%B %Y") in sent[0] and "several people called Ravi" in sent[1]
    assert not any("click" in str(a[0]) for a in ex.log)
