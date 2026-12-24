"""Local checks that run before an action, whatever the model decided.

They return a short reason when the person must approve first, None when the
action is fine, and raise Blocked for things Freehand never does.
"""
from __future__ import annotations

import re
import unicodedata

from .desktop import Element, Window


class Blocked(RuntimeError):
    pass


# Button labels that send, delete, pay or publish. Extend freely.
RISKY = """
send|submit|post|publish|tweet|share|reply|delete|remove|erase|discard|format|reset|uninstall|empty recycle bin
buy|buy now|pay|pay now|purchase|place order|order now|checkout|transfer|subscribe|confirm|accept|agree|i agree|sign out|shut down|restart
enviar|publicar|eliminar|borrar|pagar|comprar|confirmar|aceptar|excluir|apagar|aceitar
envoyer|publier|supprimer|effacer|payer|acheter|confirmer|accepter|commander
senden|absenden|veröffentlichen|löschen|entfernen|bezahlen|kaufen|bestätigen|akzeptieren
invia|pubblica|elimina|cancella|paga|acquista|conferma|accetta
verzenden|verwijderen|betalen|kopen|wyślij|usuń|zapłać|kup|gönder|sil|öde|satın al|gửi|xóa|thanh toán|kirim|hapus|bayar
отправить|удалить|оплатить|купить|опубликовать|подтвердить|надіслати|видалити
إرسال|حذف|دفع|شراء|نشر|تأكيد|ارسال|پرداخت
भेजें|हटाएं|हटाएँ|मिटाएं|भुगतान करें|खरीदें|पोस्ट करें|पुष्टि करें
அனுப்பு|நீக்கு|பணம் செலுத்து|வாங்கு|కొనండి|పంపు|తొలగించు|చెల్లించు|ಕಳುಹಿಸಿ|ಅಳಿಸಿ|ಪಾವತಿಸಿ|അയയ്ക്കുക|ഇല്ലാതാക്കുക|പണമടയ്ക്കുക
পাঠান|মুছুন|পেমেন্ট করুন|पाठवा|हटवा|મોકલો|કાઢી નાખો|ਭੇਜੋ|ਮਿਟਾਓ
发送|傳送|删除|刪除|付款|支付|购买|購買|发布|發佈|确认|確認|送信|削除|支払う|購入|投稿|보내기|전송|삭제|결제|구매|게시|확인
ส่ง|ลบ|ชำระเงิน|ซื้อ
"""
RISKY_WORDS = [p.strip() for p in RISKY.replace("\n", "|").split("|") if p.strip()]


def _norm(s: str) -> str:
    return unicodedata.normalize("NFC", s).casefold().strip()


def _spaced(word: str) -> bool:
    """Scripts written with spaces need whole-word matches; CJK and Thai do not."""
    return not re.search(r"[\u0e00-\u0e7f\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", word)


_WORDS = sorted({_norm(p) for p in RISKY_WORDS}, key=len, reverse=True)
_PATTERN = re.compile("|".join(
    rf"(?:^|[\s\W])(?:{re.escape(p)})(?=$|[\s.,!…(:&/-])" if _spaced(p) else re.escape(p) for p in _WORDS))
CLICKABLE = {"Button", "SplitButton", "MenuItem", "Hyperlink", "ListItem", "Text", "Image", "Custom", "Group"}

CHAT_EXES = {"whatsapp.exe", "whatsapp.root.exe", "slack.exe", "discord.exe", "telegram.exe", "ms-teams.exe",
             "teams.exe", "outlook.exe", "olk.exe", "signal.exe", "messenger.exe", "zoom.exe", "skype.exe"}
CHAT_TITLES = ("whatsapp", "slack", "discord", "telegram", "messenger", "teams", "gmail", "outlook",
               "instagram", "linkedin", "google chat", "signal")
BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe", "arc.exe"}
SHELLS = {"cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "conhost.exe", "openconsole.exe",
          "wsl.exe", "mintty.exe", "regedit.exe"}


def check_click(element: Element | None) -> str | None:
    if element is None or element.kind not in CLICKABLE:
        return None
    name = _norm(element.name)
    if name and len(name) <= 48 and _PATTERN.search(name):
        return f"Click “{element.name}”?"
    return None


def _submits(win: Window) -> str | None:
    title = win.title.lower()
    if win.exe in CHAT_EXES or (win.exe in BROWSERS and any(t in title for t in CHAT_TITLES)):
        return f"Press Enter in “{win.title[:60]}”? This may send a message."
    if win.exe in SHELLS:
        return f"Run the command typed in “{win.title[:60] or win.exe}”?"
    if win.exe == "explorer.exe" and win.cls == "#32770":
        return "Run what is typed in the Run box?"
    return None


def check_key(combo: str, win: Window) -> str | None:
    parts = {p.strip().lower() for p in combo.split("+")}
    if parts & {"return", "enter"}:
        return _submits(win)
    if parts & {"delete", "del"}:
        if "shift" in parts:
            return "Permanently delete the selected item?"
        if win.exe == "explorer.exe":
            return "Delete the selected item?"
    return None


def check_type(text: str, win: Window, focus: Element | None) -> str | None:
    if focus is not None and focus.is_password:
        raise Blocked("This is a password field. Ask the user to type it themselves.")
    digits = re.sub(r"[ -]", "", text)
    if re.search(r"(?<!\d)\d{13,19}(?!\d)", digits) and _luhn(re.search(r"\d{13,19}", digits)[0]):
        raise Blocked("That looks like a payment card number. Ask the user to type it themselves.")
    return _submits(win) if "\n" in text else None


def _luhn(number: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(number)):
        d = int(ch) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


# Said on their own, these stop work at once without waiting for the model.
STOP_WORDS = {_norm(x) for x in (
    "stop|stop it|stop stop|cancel|halt|para|detente|alto|arrête|arrete|stopp|halt an|ferma|fermati|pare|"
    "रुको|रुक जाओ|बंद करो|ruko|நிறுத்து|ఆపు|ನಿಲ್ಲಿಸು|നിർത്തൂ|നിർത്തുക|থামো|থামুন|थांबा|રોકો|ਰੁਕੋ|"
    "стоп|остановись|توقف|قف|بس|dur|停|停止|停下|止まって|止めて|ストップ|멈춰|그만|หยุด|dừng lại|berhenti"
).split("|")}


# Short sounds and thanks that should not break into a running task (Whisper also invents these from noise).
FILLER = {_norm(x) for x in "thank you|thanks|thanks for watching|you|ok|okay|okie|hmm|uh|um|bye|yeah|great|good".split("|")}
YES = {_norm(x) for x in "yes|yeah|yep|ok|okay|okie|sure|allow|approve|do it|go ahead|yes please".split("|")}
NO = {_norm(x) for x in "no|nope|don't|don't allow|do not|no thanks".split("|")}


def _plain(text: str) -> str:
    return _norm(re.sub(r"[.!?,]+", " ", text))


def is_filler(text: str) -> bool:
    return _plain(text) in FILLER


def is_yes(text: str) -> bool:
    return _plain(text) in YES


def is_no(text: str) -> bool:
    return _plain(text) in NO


def is_stop(text: str) -> bool:
    return _norm(re.sub(r"[.!?,。！？،।…]+", " ", text)) in STOP_WORDS
