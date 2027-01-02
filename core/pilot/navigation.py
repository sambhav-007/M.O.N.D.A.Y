# Adapted from OpenUltron server/pilot_mode.py (_POSITION, _IN_A_LIST)
# and server/desktop_control.py (switch_to_tab). Copyright 2026 Nitish.
# Apache-2.0. See LICENSE and NOTICE. MONDAY confines input to a verified browser.
"""Direct, local parsing for requests about a browser or a visible list."""
from __future__ import annotations

import re
import time
from urllib.parse import quote_plus, urlsplit

from core.providers import switch
from . import tabs, targets

_SITES = {"youtube": "www.youtube.com", "google": "www.google.com", "github": "github.com",
          "gmail": "mail.google.com", "wikipedia": "www.wikipedia.org", "reddit": "www.reddit.com",
          "google maps": "maps.google.com", "google drive": "drive.google.com",
          "whatsapp web": "web.whatsapp.com", "stack overflow": "stackoverflow.com"}
_SEARCH = {"google": "www.google.com/search?q=", "youtube": "www.youtube.com/results?search_query=",
           "github": "github.com/search?q=", "wikipedia": "en.wikipedia.org/wiki/Special:Search?search=",
           "bing": "www.bing.com/search?q=", "duckduckgo": "duckduckgo.com/?q="}
_ENGINE = "|".join(_SEARCH)
_APPS = re.compile(r" (?:in|on) (?:google |microsoft |mozilla )?(chrome|edge|firefox)$", re.I)
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", re.I)
_TAB = re.compile(r"(?:(?:switch|go|move) to (?:the )?(.+?) tab|(?:switch to |go to )?(next|previous|last|first) tab)", re.I)
_KEYS = {"go back": "alt+left", "go forward": "alt+right", "reload page": "f5",
         "refresh page": "f5", "refresh this page": "f5", "reload this page": "f5",
         "reopen closed tab": "ctrl+shift+t", "reopen last closed tab": "ctrl+shift+t",
         "restore last tab": "ctrl+shift+t", "undo close tab": "ctrl+shift+t",
         "show downloads": "ctrl+j", "open downloads": "ctrl+j", "show history": "ctrl+h",
         "open history": "ctrl+h", "zoom in": "ctrl+plus", "zoom out": "ctrl+minus",
         "reset zoom": "ctrl+0"}
_ORDER = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
_POSITION = re.compile(r"^(?:the )?(\d{1,2}(?:st|nd|rd|th)|" + "|".join(_ORDER) +
                       r"|last) (?:visible )?(link|result|item|file|entry)(?: (?:in|on) (?:the )?(?:list|page))?$", re.I)


def position(items, target):
    """Use accessible reading order. A position is a proposal, never a screen ID."""
    m = _POSITION.fullmatch(target.lower())
    if not m:
        return None
    roles = {"Hyperlink"} if m[2] in {"link", "result"} else {"ListItem", "TreeItem"}
    candidates = [e for e in items if e.type in roles and not e.password and e.name.strip()]
    if m[2] == "result":
        # Results follow the search heading when the site provides one.
        results = [i for i, e in enumerate(items) if e.type == "Heading"
                   and targets.key(e.name) in {"results", "search results", "web results"}]
        if results:
            candidates = [e for e in items[results[0]+1:] if e in candidates]
    index = _ORDER.index(m[1]) if m[1] in _ORDER else len(candidates)-1 if m[1] == "last" else int(m[1][:-2])-1
    if not 0 <= index < len(candidates):
        raise ValueError(f"I couldn't see the requested {m[2]}. Try scrolling first.")
    return targets.Match((candidates[index],), review=True)


def parse(text):
    text = text.strip()
    app = _APPS.search(text)
    if app:
        text = text[:app.start()]
    browser = app[1].lower() if app else ""
    low = text.casefold().removesuffix(" please")
    if low in _KEYS:
        return "key", low, browser
    if m := _TAB.fullmatch(low):
        return "tab", m[1] or m[2], browser
    text, new_tab = re.subn(r" in (?:a )?new tab$", "", text, flags=re.I)
    if m := re.fullmatch(rf"(?:search|look up) ({_ENGINE}) (?:for )?(.+)", text, re.I):
        engine, query = m[1].lower(), m[2]
    elif m := re.fullmatch(rf"(?:search(?: for)?|look up|find) (.+?) (?:on|using|in) ({_ENGINE})", text, re.I):
        engine, query = m[2].lower(), m[1]
    elif m := re.fullmatch(r"(?:google|search (?:the web |online )?for) (.+)", text, re.I):
        engine, query = "google", m[1]
    elif m := re.fullmatch(r"(?:open|visit|go to|browse to|navigate to) (.+)", text, re.I):
        site = re.sub(r"\s+dot\s+", ".", m[1], flags=re.I)
        if re.fullmatch(r"[^/]+\.(?:py|md|rs|sh|zip|exe|pdf|docx?|xlsx?|pptx?|txt|csv|json)", site, re.I):
            return None
        normalized = site.lower().replace("you tube", "youtube").replace("git hub", "github")
        if normalized in _SITES:
            site = _SITES[normalized]
        elif not (re.match(r"^https?://|^[^ ]+\.[a-z]{2,}(?:/|$)", site, re.I)):
            return None
        return "visit_new" if new_tab else "visit", site if "://" in site else "https://" + site, browser
    else:
        return None
    return "search_new" if new_tab else "search", (engine, query), browser


def url_for(kind, value):
    if not switch("MONDAY_WEB", True):
        raise ValueError("Web access is off. Enable MONDAY_WEB to open a website.")
    if kind == "search":
        engine, query = value
        if (not query.isprintable() or len(query) > 350 or
                re.search(r"\b(?:my password|passcode|api key|credit card number|secret key)\b", query, re.I)):
            raise ValueError("Use a short public search phrase and leave out secrets.")
        return "https://" + _SEARCH[engine] + quote_plus(query)
    parts = urlsplit(value)
    if (not value.isascii() or len(value) > 700 or not value.isprintable() or " " in value or "\\" in value
            or parts.scheme not in {"https", "http"} or not _HOST.fullmatch(parts.netloc)
            or parts.netloc.lower().endswith((".local", ".localhost", ".internal"))):
        raise ValueError("Give me a public website address without credentials or a port.")
    return value


def _select(desktop, name):
    strip = desktop.tab_strip()
    entries = strip.entries
    if not entries or strip.selected not in entries:
        raise ValueError("I couldn't identify the active browser tab.")
    ordered = list(entries)
    if name in {"next", "previous", "first", "last"}:
        relative = ordered.index(strip.selected) + (1 if name == "next" else -1)
        tab = ordered[0 if name == "first" else -1 if name == "last" else relative % len(ordered)]
    else:
        key = targets.key(name)
        matches = [i for i, (title, _) in entries.items() if targets.key(title) == key]
        if not matches:
            matches = [i for i, (title, _) in entries.items() if f" {key} " in f" {targets.key(title)} "]
        if len(matches) != 1:
            raise ValueError("Several tabs match. Say more of the title." if matches else
                             f"I couldn't find a tab called {name[:60]}.")
        tab = matches[0]
    title, control = entries[tab]
    if strip.selected != tab:
        desktop.select_tab(control)
        for _ in range(12):
            time.sleep(.07)
            if desktop.tab_strip().selected == tab:
                break
        else:
            raise ValueError("I couldn't verify the tab switch.")
    return f"Selected {title[:90] or 'the requested tab'}.", "browser tab verified"


def run(desktop, state, request, attach):
    kind, value, browser = request
    new_tab = kind.endswith("_new")
    kind = kind.removesuffix("_new")
    url = url_for(kind, value) if kind in {"visit", "search"} else None
    if url and not browser and hasattr(desktop, "use_default_browser") and desktop.use_default_browser(url):
        state.controls.clear()
        state.window, state.title = None, ""
        return f"Sent {urlsplit(url).netloc} to your default browser.", "default browser request"
    attach(desktop, state, browser, launch=bool(url and browser))
    if state.window[-1] not in tabs._BROWSERS:
        raise ValueError("Bring your browser to the front or name it, for example “open YouTube in Chrome”.")
    state.controls.clear()
    if kind == "tab":
        return _select(desktop, value)
    if url:
        if new_tab:
            tabs.act(desktop, state, "open")
        desktop.visit(url)
        message = f"Sent the search to {value[0]}." if kind == "search" else f"Requested {urlsplit(url).netloc}."
        return message, "browser address verified and submitted"
    desktop.press(_KEYS[value])
    return f"Requested {value} in the browser.", "browser shortcut"
