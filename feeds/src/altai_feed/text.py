"""Başlık temizliği, Title Case ve anahtar kelime süzgeci.

Hepsi belirlenebilir: aynı girdi her zaman aynı çıktıyı verir, dil modeli yok.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

# --- Başlık temizliği -------------------------------------------------------

_WS = re.compile(r"\s+")
_TAG = re.compile(r"<[^>]+>")


def clean_title(raw: str) -> str:
    """HTML karakter kodlarını çöz, etiketleri ve fazla boşluğu at, '|' yerine '/' koy.

    Kelimelere dokunmaz.
    """
    t = html.unescape(raw or "")
    t = _TAG.sub("", t)
    t = t.replace("|", "/")
    return _WS.sub(" ", t).strip()


# --- Title Case ---------------------------------------------------------------

EN_MINOR = {
    "a", "an", "the", "and", "but", "or", "nor", "for", "so", "yet", "as", "if",
    "at", "by", "in", "of", "on", "to", "up", "via", "off", "out", "per",
}
TR_MINOR = {"ve", "ile", "veya", "de", "da", "ki", "mı", "mi", "mu", "mü"}

# Kelimenin başında ve sonunda harf sayılmayan karakterler.
_LEAD = "\"'“”‘’«»„‚([{¿¡—–-…*#"
_TRAIL = "\"'“”‘’«»)]}.,;:!?…*"


@dataclass
class Exceptions:
    words: set[str] = field(default_factory=set)
    prefixes: tuple[str, ...] = ()

    @classmethod
    def load(cls, path) -> "Exceptions":
        words, prefixes = set(), []
        try:
            lines = open(path, encoding="utf-8").read().splitlines()
        except FileNotFoundError:
            return cls()
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("prefix:"):
                prefixes.append(line[len("prefix:"):].strip())
            else:
                words.add(line)
        return cls(words, tuple(prefixes))

    def protects(self, core: str) -> bool:
        if core in self.words:
            return True
        return any(core.startswith(p) and len(core) > len(p) for p in self.prefixes)


def _upper_first(word: str, lang: str) -> str:
    c = word[0]
    if lang == "tr":
        up = {"i": "İ", "ı": "I"}.get(c, c.upper())
    else:
        up = c.upper()
    # 'ß'.upper() gibi birden fazla harfe dönen durumlarda dokunma.
    if len(up) != 1:
        return word
    return up + word[1:]


def _lower_first(word: str, lang: str) -> str:
    c = word[0]
    if lang == "tr":
        low = {"I": "ı", "İ": "i"}.get(c, c.lower())
    else:
        low = c.lower()
    if len(low) != 1:
        return word
    return low + word[1:]


def _is_capitalized_only(core: str) -> bool:
    """Sadece baş harfi büyük, gerisi küçük mü ("And", "A")."""
    return core[0].isupper() and (len(core) == 1 or core[1:] == core[1:].lower())


def _split_core(token: str) -> tuple[str, str, str]:
    i = 0
    while i < len(token) and token[i] in _LEAD:
        i += 1
    j = len(token)
    while j > i and token[j - 1] in _TRAIL:
        j -= 1
    return token[:i], token[i:j], token[j:]


def title_case(text: str, lang: str, exc: Exceptions | None = None) -> str:
    """Kurallar:
    - Zaten büyük olan harf küçültülmez; tek istisna, küçük kalması gereken bir kelimenin
      sadece baş harfi büyükse ("And" → "and"). Tamamı büyükse ("OR") dokunulmaz.
    - İngilizcede ilk ve son kelime, Türkçede ilk kelime her zaman büyük başlar.
      İki noktadan sonraki ilk kelime de büyük başlar.
    - Sadece kelimenin ilk harfine bakılır: tire ve kesme işaretinden sonrası değişmez.
    - İstisna listesindeki kelimelere ve öneklere (al-, el-) dokunulmaz.
    """
    exc = exc or Exceptions()
    minor = TR_MINOR if lang == "tr" else EN_MINOR
    tokens = text.split(" ")
    # Harf içeren kelimelerin konumları (ilk/son kelimeyi bulmak için).
    word_idx = [k for k, t in enumerate(tokens) if any(ch.isalpha() for ch in t)]
    if not word_idx:
        return text
    last = word_idx[-1]
    out = []
    force_next = True  # başlığın ilk kelimesi
    for k, tok in enumerate(tokens):
        lead, core, trail = _split_core(tok)
        if not core or not core[0].isalpha():
            # Sayıyla ya da işaretle başlayan kelime ("5-year", "2026", "—") değişmez.
            out.append(tok)
            if any(ch.isalpha() for ch in tok):
                force_next = False
            if tok.endswith(":"):
                force_next = True
            continue
        forced = force_next or (lang != "tr" and k == last)
        force_next = tok.endswith(":")
        low = core.lower() if lang != "tr" else core.replace("I", "ı").replace("İ", "i").lower()
        is_minor = low in minor or (lang == "tr" and low == "ya" and _next_word_is(tokens, k, "da"))
        if exc.protects(core):
            new = core
        elif is_minor and not forced:
            new = _lower_first(core, lang) if _is_capitalized_only(core) else core
        elif core[0].islower():
            new = _upper_first(core, lang)
        else:
            new = core
        out.append(lead + new + trail)
    return " ".join(out)


def _next_word_is(tokens: list[str], k: int, word: str) -> bool:
    if k + 1 >= len(tokens):
        return False
    _, core, _ = _split_core(tokens[k + 1])
    return core.lower() == word


# --- Anahtar kelime süzgeci ---------------------------------------------------

def _fold(s: str) -> str:
    """Büyük/küçük harf duyarsız karşılaştırma için: casefold, ı→i, birleşik nokta at."""
    return s.casefold().replace("ı", "i").replace("̇", "")


class KeywordFilter:
    def __init__(self, keywords: list[str]):
        self.keywords = [k for k in keywords if k]
        parts = sorted({re.escape(_fold(k)) for k in self.keywords}, key=len, reverse=True)
        if parts:
            self._rx = re.compile(r"(?<!\w)(?:" + "|".join(parts) + r")(?:s|'s|’s)?(?!\w)")
        else:
            self._rx = None

    @classmethod
    def load(cls, path) -> "KeywordFilter":
        words = []
        for line in open(path, encoding="utf-8").read().splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                words.append(line)
        return cls(words)

    def match(self, title: str) -> str | None:
        """Eşleşen ilk anahtar kelimeyi (katlanmış biçimde) döndürür, yoksa None."""
        if not self._rx:
            return None
        m = self._rx.search(_fold(title))
        return m.group(0) if m else None
