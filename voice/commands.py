"""Conservative speech aliases. Never infer a wake word, approval or a click target."""

import re

LANGUAGES = ("en", "en-IN", "hi-IN")

# Match entire commands only. Preserve names, dictation, questions and negation.
_ENGLISH = {
    "open a new tap": "open a new tab",
    "open new tap": "open new tab",
    "new tap": "new tab",
    "next tap": "next tab",
    "previous tap": "previous tab",
    "open note pad": "open Notepad",
    "open you tube": "open YouTube",
}
_HINDI = {
    "pilot mode": "Pilot mode", "pilot mode chalu karo": "Pilot mode", "pilot mode on karo": "Pilot mode",
    "pilot mode band karo": "Pilot off", "pilot mode off karo": "Pilot off",
    "naya tab": "new tab", "naya tab kholo": "open a new tab", "new tab kholo": "open a new tab",
    "naya tab open karo": "open a new tab", "new tab open karo": "open a new tab",
    "ye tab band karo": "close this tab", "tab band karo": "close this tab",
    "agla tab": "next tab", "pichla tab": "previous tab",
    "wapas jao": "go back", "peeche jao": "go back",
    "neeche scroll karo": "scroll down", "upar scroll karo": "scroll up",
    "scroll neeche karo": "scroll down", "scroll upar karo": "scroll up",
    "time kya hai": "what time is it", "kitne baje hain": "what time is it",
    "samay kya hai": "what time is it", "abhi kitne baje hain": "what time is it",
    "ruk jao": "stop", "ruko": "stop", "chup ho jao": "stop speaking",
}
_TOKENS = dict(pair.split(":") for pair in """
पायलट:pilot मोड:mode चालू:chalu करो:karo ऑन:on ऑफ:off बंद:band बन्द:band
नया:naya न्यू:new टैब:tab टेब:tab टैब्स:tabs खोलो:kholo खोल:khol ओपन:open
यह:ye ये:ye yeh:ye अगला:agla पिछला:pichla वापस:wapas
जाओ:jao पीछे:peeche नीचे:neeche ऊपर:upar स्क्रॉल:scroll टाइम:time समय:samay
क्या:kya है:hai कितने:kitne बजे:baje हैं:hain अभी:abhi रुको:ruko रुक:ruk चुप:chup हो:ho
क्रोम:chrome नोटपैड:notepad नोटपेड:notepad कैलकुलेटर:calculator यूट्यूब:youtube
सेटिंग्स:settings सेटिंग:settings पर:par पे:pe क्लिक:click
""".split())
# This grammar supplies a second reading only. The unrestricted decoder
# must have heard the same command. Include negation and unknown words so
# the restricted recognizer has alternatives to a positive instruction.
HINDI_GRAMMAR = (
    "मंडे", "पायलट मोड चालू करो", "पायलट मोड बंद करो", "नया टैब खोलो", "अगला टैब",
    "पिछला टैब", "क्रोम खोलो", "टाइम क्या है", "समय क्या है", "ये टैब बंद करो",
    "नीचे स्क्रॉल करो", "ऊपर स्क्रॉल करो", "कैलकुलेटर खोलो", "अभी कितने बजे हैं",
    "सेटिंग्स पर क्लिक करो", "नोटपैड खोलो", "वापस जाओ", "रुक जाओ", "नहीं", "मत", "[unk]",
)

_WAKE = re.compile(r"^(?:(?:hey|hi|hello|okay|ok|हे)[ ,]+)?(?:monday|मंडे|मन्डे)(?=$|[ ,.!?।])[, .!?।]*", re.I)


def normalize(text, language="en"):
    wake = _WAKE.match(text)
    body = text[wake.end():] if wake else text
    words = body.rstrip(" .!?।").lower().split()
    if language == "hi-IN":
        words = [word.strip(",") for word in words]
    key = " ".join(words)
    replacement = _ENGLISH.get(key)
    if language == "hi-IN":
        key = " ".join(_TOKENS.get(word, word) for word in words)
        replacement = _HINDI.get(key, replacement)
        app = re.fullmatch(r"(chrome|notepad|calculator|youtube|settings|edge|file explorer) (?:kholo|open karo)", key)
        if app:
            replacement = "open " + app[1]
        click = re.fullmatch(r"(settings|home|back|next|search|downloads|history) (?:par|pe) click karo", key)
        if click:
            replacement = "click " + click[1]
        if wake and not wake.group().isascii():
            return ("Monday " + (replacement or body)).strip()
    if replacement:
        return ("Monday " if wake else "") + replacement
    return text


# Fast recognition is deliberately limited to low-impact commands. Never use a
# partial, an approval, free text, a close command or a request to enable Pilot.
_FAST = re.compile(
    r"(?:what(?:'s| is) (?:the )?(?:time|date)|what time is it|tell me the time|"
    r"battery(?: percentage| level)?|what(?:'s| is) my battery percentage|"
    r"stop(?: speaking| listening)?|pilot off|open (?:notepad|calculator|chrome|(?:a )?new tab)|"
    r"(?:next|previous|new) tab|go back)"
)


def fast_command(text, pilot=False):
    if text.startswith("monday "):
        text = text[7:]
    elif not pilot:
        return False
    return bool(_FAST.fullmatch(text))


def hindi_consensus(free, constrained):
    """Require two full Hindi readings. Never use grammar alone to select an action."""
    if not constrained or "[unk]" in constrained or not re.search(r"[\u0900-\u097f]", free):
        return ""
    chosen = normalize(constrained, "hi-IN")
    if chosen == constrained or not chosen.isascii() or chosen == "Monday":
        return ""
    first = normalize(free, "hi-IN")
    if first == chosen:
        return first
    # The Hindi acoustic model sometimes spells Monday like the noun mandi.
    # Only accept that variant for an otherwise exact low-impact command.
    if (free.startswith("मंडी ") and constrained.startswith("मंडे ")
            and free.split()[1:] == constrained.split()[1:] and fast_command(chosen.lower())):
        return chosen
    return ""


def hindi_pilot(free, constrained, whisper):
    """Require Whisper support for a Hindi Pilot request, including the wake phrase."""
    request = normalize(free, "hi-IN")
    if free.startswith("मंडी ") and constrained == "मंडे " + free.split(" ", 1)[1]:
        request = normalize(constrained, "hi-IN")
    if request.lower() not in {"monday pilot mode", "pilot mode"}:
        return ""
    wake = r"(?:मंदे|मंडे|Monday)[, ]+" if request.startswith("Monday") else ""
    if re.fullmatch(wake + r"पायलट[, ]+मोड(?:[, ]+(?:चालू|ऑन)[, ]+करो)?[।.]?", whisper, re.I):
        return request
    return ""
