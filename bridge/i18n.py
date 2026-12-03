"""Texts in more languages: the same files the panel uses (dash/lang-<code>.json).

A file is one flat JSON object, key → text. English (lang-en.json) is the source: a key another
language does not have shows in English. Placeholders:

    {name}      a value; a number without decimals ("1,234" in English, "1.234" in Dutch)
    {name:1}    a number with one decimal
    {name:3s}   a number with three significant digits
    a key ending in .one / .other is chosen by count (tn)

The bridge sends the panel messages ({"k": key, "p": {...}}) instead of finished sentences, so every
device shows them in its own language; a value in "p" can be a message itself. render() makes the
English text for the log and for logs/deaths.jsonl.
"""
from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

log = logging.getLogger("bridge.i18n")

LANG_DIR = Path(__file__).resolve().parent.parent / "dash"
LANGS = ("en", "nl", "de", "fr")
PLACEHOLDER = re.compile(r"\{(\w+)(?::(\d)(s?))?\}")

Message = dict[str, Any]          # {"k": key, "p": params}


@lru_cache(maxsize=None)
def catalog(lang: str) -> dict[str, str]:
    path = LANG_DIR / f"lang-{lang}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        if lang == "en":
            log.warning("%s not readable: %s", path.name, err)
        return {}
    return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}


def msg(key: str, **params: Any) -> Message:
    """A message for the panel: translated there, in the language of each device."""
    return {"k": key, "p": params} if params else {"k": key}


def plural(lang: str, n: float) -> str:
    """CLDR plural category for the languages we have: French counts 0 as 'one' too."""
    if lang == "fr":
        return "one" if 0 <= n < 2 else "other"
    return "one" if n == 1 else "other"


def _number(value: float, digits: str, sig: str) -> str:
    if sig:
        return f"{value:.{int(digits)}g}"
    return f"{value:,.{int(digits or 0)}f}"


def text(key: str, lang: str = "en", **params: Any) -> str:
    """The text for a key, with the placeholders filled in. Unknown key: the key itself."""
    s = catalog(lang).get(key) or catalog("en").get(key) or key

    def fill(m: re.Match) -> str:
        name, digits, sig = m.group(1), m.group(2), m.group(3)
        if name not in params:
            return m.group(0)
        v = params[name]
        if isinstance(v, dict) and "k" in v:
            return render(v, lang)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return str(v)
        return _number(float(v), digits or "", sig)

    return PLACEHOLDER.sub(fill, s)


def render(m: Message | str | None, lang: str = "en") -> str:
    """A message (or a plain string) as text."""
    if m is None:
        return ""
    if isinstance(m, str):
        return m
    params = dict(m.get("p") or {})
    key = m["k"]
    if "n" in params and f"{key}.one" in catalog("en"):
        key = f"{key}.{plural(lang, float(params['n']))}"
    return text(key, lang, **params)


def keys_used_in(source: str) -> set[str]:
    """msg("...") keys in a piece of Python (for the tests)."""
    return set(re.findall(r'\bmsg\(\s*"([a-z][a-z0-9_.]*)"', source))
