"""ALTAI Feed Katmanı · Türkiye ve Ortadoğu (OD)

Kaynakların RSS feed'lerini ve Google News sitemap'lerini okur, yeni başlıkları Koordinatör'e
(coordinator.md) sınıflandırtır ve her İstanbul günü için bölümlere ayrılmış, olay başına tek
satırlık bir gün dosyası yazar. Sadece başlık ve link tutulur: haber metni, özet, görsel yok.

    python Turkiye-and-Middle-East/feed.py

Gerekenler: Python 3.11+, feedparser, ANTHROPIC_API_KEY ortam değişkeni.
"""
from __future__ import annotations

import calendar
import gzip
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from datetime import date, datetime, timedelta, timezone
from fnmatch import fnmatchcase
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser
from zoneinfo import ZoneInfo

import feedparser

# =============================================================================
# Ayarlar
# =============================================================================

TIMEZONE = "Europe/Istanbul"
WINDOW_DAYS = 8                   # bugün dahil; tekrar kontrolü ve gün dosyaları bu pencerede
TIMEOUT_SECONDS = 20
DELAY_SECONDS = 1.5               # iki istek arası bekleme
USER_AGENT = "ALTAI-Feed/1.0 (+https://github.com/EyupErgin/ALTAI-Research)"
RESPECT_ROBOTS = True
FUTURE_TOLERANCE_MINUTES = 10     # bundan ileri tarihli haber çekildiği güne yazılır
START_FROM = "2026-11-28T12:00"   # İstanbul saati. Bu andan önce yayımlanan haber hiçbir zaman alınmaz.
# FEED_UNTIL ortam değişkeni (İstanbul saati, örn. 2026-11-28T18:00) verilirse o andan sonra yayımlananlar
# bu çalışmada alınmaz ve görülmüş sayılmaz; sonraki çalışmada gelir. Normal çalışmada boştur.

STRIP_PARAMS = [
    "utm_*", "fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid",
    "mc_cid", "mc_eid", "cmpid", "ito", "at_*", "_ga", "_gl", "ref_src",
    "igshid", "ncid", "sr_share", "smid", "ocid", "taid", "mkt_tok", "traffic_source",
]

# Koordinatör
ANTHROPIC_URL = "https://api.anthropic.com/v1"
ANTHROPIC_VERSION = "2023-06-01"
MODEL = "claude-sonnet-5-5"       # yoksa en güncel Sonnet seçilir
MODEL_FAMILY = "sonnet"
EFFORT = "high"                   # 28.11.2026 testinde high ilk denemede geçti
MAX_TOKENS = 32000                # Sonnet 5.5'te düşünme kapatılamıyor; düşünme + cevap bu sınırın içinde
BATCH_SIZE = 80                   # Koordinatör'e bir çağrıda giden başlık sayısı
EXISTING_EVENT_DAYS = 2           # existing_events: son kaç günde haber almış olaylar
API_TIMEOUT_SECONDS = 300

HERE = Path(__file__).resolve().parent
COORDINATOR_PATH = HERE / "coordinator.md"
STATE_PATH = HERE / ".state.json"
OUT_OF_SCOPE_DIR = HERE / "Out-Of-Scope"
FRONT_CODE = "OD"
FRONT_TITLE = "Turkiye and Middle East"

SECTIONS = [
    "Türkiye",
    "İran Savaşı ve Hürmüz",
    "İran Nükleer Programı",
    "İsrail'in Cepheleri",
    "Suriye ve Irak",
    "Yemen ve Kızıldeniz",
    "Körfez Ülkeleri",
    "Enerji ve Petrol",
    "Emin Değilim",
]
IRRELEVANT = "Alakasız"
UNCLASSIFIED = "Sınıflandırılmamış"
VALID_SECTIONS = set(SECTIONS) | {IRRELEVANT}
FILE_ORDER = SECTIONS + [UNCLASSIFIED]

# =============================================================================
# Kaynaklar
#   (ad, tür, adres, süzgeç, dil, aktif, not)
#   tür: "rss" (RSS 2.0, Atom, RDF) ya da "sitemap" (Google News sitemap)
#   süzgeç: True ise Koordinatör çalışmadığında sadece anahtar kelimeye takılanlar
#           "Sınıflandırılmamış" bölümüne girer
#   dil: "en" ya da "tr" (Title Case kuralı)
# =============================================================================

SOURCES = [
    ("Al Jazeera", "rss", "https://www.aljazeera.com/xml/rss/all.xml", True, "en", True, ""),
    ("Gulf News", "rss", "https://gulfnews.com/stories.rss", True, "en", True, ""),
    ("The National", "rss", "https://www.thenationalnews.com/arc/outboundfeeds/rss/?outputType=xml", True, "en", True, ""),
    ("The Times of Israel", "sitemap", "https://www.timesofisrael.com/news-sitemap.xml", True, "en", True, "robots.txt /feed/ yolunu kapatıyor"),
    ("The Jerusalem Post", "rss", "https://www.jpost.com/rss/rssfeedsmiddleeastnews.aspx", True, "en", True, "Middle East"),
    ("The Jerusalem Post", "rss", "https://www.jpost.com/rss/rssfeedsisraelnews.aspx", True, "en", True, "Israel News"),
    ("Anadolu Agency", "rss", "https://www.aa.com.tr/en/rss/default?cat=middle-east", True, "en", True, "Middle East"),
    ("Anadolu Agency", "rss", "https://www.aa.com.tr/en/rss/default?cat=turkiye", True, "en", True, "Türkiye"),
    ("Hürriyet Daily News", "sitemap", "https://www.hurriyetdailynews.com/sitemaps/newssitemap.xml", True, "en", True, "RSS boş"),
    ("gCaptain", "rss", "https://gcaptain.com/feed/", True, "en", True, ""),
    ("USNI News", "rss", "https://news.usni.org/feed", True, "en", True, ""),
    ("Windward", "rss", "https://windward.ai/feed/", True, "en", True, ""),
    ("Daily Sabah", "rss", "https://www.dailysabah.com/rss/world/mid-east", True, "en", True, "Mid-East"),
    ("Iran International", "rss", "https://www.iranintl.com/en/feed", False, "en", True, ""),
    ("Al-Monitor", "rss", "https://www.al-monitor.com/rss", False, "en", True, ""),
    ("Middle East Eye", "rss", "https://www.middleeasteye.net/rss", False, "en", True, ""),
    ("Kurdistan24", "sitemap", "https://www.kurdistan24.net/en/sitemap.xml", False, "en", True, ""),
    ("Alhurra", "rss", "https://alhurra.com/en/feed", False, "en", True, "başlık iki boşlukta kesilir"),
    ("Tehran Times", "rss", "https://www.tehrantimes.com/rss", False, "en", True, ""),
    ("The New Arab", "sitemap", "https://www.newarab.com/news-sitemap.xml", False, "en", True, "RSS 403"),
    ("Enab Baladi", "rss", "https://english.enabbaladi.net/feed/", False, "en", True, ""),
    ("Israeli Presidency", "rss", "https://www.president.gov.il/en/feed/", False, "en", True, ""),
    ("House of Saud", "rss", "https://houseofsaud.com/feed/", False, "en", True, ""),
    ("Red Sea Futures", "rss", "https://redseafutures.substack.com/feed", False, "en", True, ""),
    # Kapalı
    ("Arab News", "rss", "https://www.arabnews.com/rss.xml", True, "en", False, "GitHub Actions'ta da HTTP 403"),
    ("AGBI", "rss", "", False, "en", False, "kullanım koşulları otomatik çekimi yazılı izne bağlıyor"),
    ("Critical Threats (AEI/ISW)", "rss", "", False, "en", False, "RSS ve başlıklı sitemap yok"),
    ("964 Media", "rss", "", False, "en", False, "RSS yok, sitemap başlıksız"),
    ("Rudaw", "rss", "", False, "en", False, "RSS yok, sitemap başlıksız"),
    ("Iraq Business Desk", "rss", "", False, "en", False, "RSS ve sitemap yok"),
]

# Başlığı iki (ya da daha fazla) boşluğun olduğu yerden kesilecek kaynaklar.
CUT_AT_DOUBLE_SPACE = {"Alhurra"}

# =============================================================================
# Anahtar kelimeler (tam kelime, büyük/küçük harf duyarsız; -s, 's ve ’s de eşleşir)
# =============================================================================

KEYWORDS = [
    "Türkiye", "Turkey", "Turkish", "Ankara", "Erdogan", "Erdoğan", "Fidan", "Iran", "Iranian",
    "Tehran", "IRGC", "Hormuz", "Khamenei", "Israel", "Israeli", "IDF", "Netanyahu", "Gaza",
    "West Bank", "Lebanon", "Lebanese", "Hezbollah", "Beirut", "Syria", "Syrian", "Damascus",
    "Aleppo", "SDF", "Druze", "Iraq", "Iraqi", "Baghdad", "Erbil", "Kirkuk", "Kurdish", "Basra",
    "Yemen", "Houthi", "Houthis", "Sanaa", "Hodeidah", "Red Sea", "Bab el-Mandeb", "Saudi",
    "Riyadh", "Jeddah", "Yanbu", "UAE", "Emirates", "Abu Dhabi", "Qatar", "Doha", "Oman",
    "Muscat", "Kuwait", "Bahrain", "Gulf", "Cyprus", "Aegean", "Eastern Mediterranean",
    "Azerbaijan", "Armenia", "Baku", "Yerevan", "Tbilisi", "CENTCOM",
]

# =============================================================================
# Title Case
# =============================================================================

EN_MINOR = {
    "a", "an", "the", "and", "but", "or", "nor", "for", "so", "yet", "as", "if",
    "at", "by", "in", "of", "on", "to", "via", "per",
}
TR_MINOR = {"ve", "ile", "veya", "de", "da", "ki", "mı", "mi", "mu", "mü"}  # + "ya da" içindeki "ya"

# Olduğu gibi kalan kelimeler (büyük/küçük harf duyarlı).
TITLECASE_EXCEPTIONS = {"iPhone", "iPad", "iOS", "eBay", "gCaptain", "i24NEWS", "e-mail"}

# Arapça önekler: "al-Zaidi" gibi kelimelerde tireden sonraki parça değiştirilmez;
# önek küçük harfle yazılmışsa kelimeye hiç dokunulmaz.
ARABIC_PREFIXES = {"al", "el", "ad", "an", "ar", "as", "ash", "at", "az", "bin"}

# =============================================================================
# Metin
# =============================================================================

_WS = re.compile(r"\s+")
_TAG = re.compile(r"<[^>]+>")
_LEAD = "\"'“”‘’«»„‚([{¿¡—–-…*#"
_TRAIL = "\"'“”‘’«»)]}.,;:!?…*"


def clean_title(raw: str, source: str) -> str:
    t = html.unescape(raw or "")
    t = _TAG.sub("", t)
    if source in CUT_AT_DOUBLE_SPACE:
        t = re.split(r"\s{2,}", t.strip(), maxsplit=1)[0]
    t = t.replace("|", "/")
    return _WS.sub(" ", t).strip()


def _upper_first(word: str, lang: str) -> str:
    c = word[0]
    up = {"i": "İ", "ı": "I"}.get(c, c.upper()) if lang == "tr" else c.upper()
    return word if len(up) != 1 else up + word[1:]


def _lower_first(word: str, lang: str) -> str:
    c = word[0]
    low = {"I": "ı", "İ": "i"}.get(c, c.lower()) if lang == "tr" else c.lower()
    return word if len(low) != 1 else low + word[1:]


def _capitalized_only(core: str) -> bool:
    return core[0].isupper() and (len(core) == 1 or core[1:] == core[1:].lower())


def _split_core(token: str) -> tuple[str, str, str]:
    i, j = 0, len(token)
    while i < j and token[i] in _LEAD:
        i += 1
    while j > i and token[j - 1] in _TRAIL:
        j -= 1
    return token[:i], token[i:j], token[j:]


def _protected(core: str) -> bool:
    if core in TITLECASE_EXCEPTIONS:
        return True
    head, _, rest = core.partition("-")
    return bool(rest) and head in ARABIC_PREFIXES  # küçük harfli önek: "al-Zaidi"


def _hyphen_parts(core: str, lang: str) -> str:
    """Tireden sonra küçük harfle başlayan parçayı büyütür (Arapça önek sonrası hariç)."""
    parts = core.split("-")
    for i in range(1, len(parts)):
        p = parts[i]
        if p and p[0].isalpha() and p[0].islower() and parts[i - 1].lower() not in ARABIC_PREFIXES:
            parts[i] = _upper_first(p, lang)
    return "-".join(parts)


def _next_is(tokens: list[str], k: int, word: str) -> bool:
    return k + 1 < len(tokens) and _split_core(tokens[k + 1])[1].lower() == word


def title_case(text: str, lang: str) -> str:
    """- Zaten büyük olan harf küçültülmez; tek istisna, küçük kalması gereken bir kelimenin
         sadece baş harfi büyükse ("And" → "and"). Tamamı büyükse ("OR") dokunulmaz.
       - İngilizcede ilk ve son kelime, Türkçede ilk kelime, ve iki noktadan sonraki ilk kelime büyük başlar.
       - Tireden sonra küçük harfle başlayan parça büyür ("US-led" → "US-Led"), Arapça önekler hariç.
       - Kesme işaretinden sonrası değişmez; istisna listesindeki kelimelere dokunulmaz."""
    minor = TR_MINOR if lang == "tr" else EN_MINOR
    tokens = text.split(" ")
    words = [k for k, t in enumerate(tokens) if any(ch.isalpha() for ch in t)]
    if not words:
        return text
    last = words[-1]
    out, force = [], True
    for k, tok in enumerate(tokens):
        lead, core, trail = _split_core(tok)
        if not core:
            out.append(tok)
            if tok.endswith(":"):
                force = True
            continue
        if not core[0].isalpha():  # "5-year", "2026"
            new = core if _protected(core) else _hyphen_parts(core, lang)
            out.append(lead + new + trail)
            if any(ch.isalpha() for ch in tok):
                force = False
            if tok.endswith(":"):
                force = True
            continue
        forced = force or (lang != "tr" and k == last)
        force = tok.endswith(":")
        low = core.lower() if lang != "tr" else core.replace("I", "ı").replace("İ", "i").lower()
        is_minor = low in minor or (lang == "tr" and low == "ya" and _next_is(tokens, k, "da"))
        if _protected(core):
            new = core
        elif is_minor and not forced:
            new = _lower_first(core, lang) if _capitalized_only(core) else core
        else:
            new = _upper_first(core, lang) if core[0].islower() else core
            new = _hyphen_parts(new, lang)
        out.append(lead + new + trail)
    return " ".join(out)


def _fold(s: str) -> str:
    return s.casefold().replace("ı", "i").replace("̇", "")


_KW_RX = re.compile(
    r"(?<!\w)(?:" + "|".join(sorted({re.escape(_fold(k)) for k in KEYWORDS}, key=len, reverse=True))
    + r")(?:s|'s|’s)?(?!\w)"
)


def keyword_match(title: str) -> bool:
    return bool(_KW_RX.search(_fold(title)))


def clean_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return url
    p = urlsplit(url)
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
         if not any(fnmatchcase(k.lower(), pat) for pat in STRIP_PARAMS)]
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path, urlencode(q, doseq=True), ""))


# =============================================================================
# Ağ
# =============================================================================

class FetchError(Exception):
    pass


_last_request = 0.0
_robots: dict = {}


def _http(url: str, headers: dict | None = None, data: bytes | None = None,
          timeout: float = TIMEOUT_SECONDS, polite: bool = True) -> tuple[int, bytes]:
    global _last_request
    if polite:
        gap = time.monotonic() - _last_request
        if gap < DELAY_SECONDS:
            time.sleep(DELAY_SECONDS - gap)
        _last_request = time.monotonic()
    h = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate"}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h, data=data, method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body, enc, status = r.read(), (r.headers.get("Content-Encoding") or "").lower(), r.status
    except urllib.error.HTTPError as e:
        try:
            body = e.read()
        except Exception:
            body = b""
        return e.code, body
    except Exception as e:
        raise FetchError(f"{type(e).__name__}: {e}") from e
    if enc == "gzip" or body[:2] == b"\x1f\x8b":
        body = gzip.decompress(body)
    elif enc == "deflate":
        try:
            body = zlib.decompress(body)
        except zlib.error:
            body = zlib.decompress(body, -zlib.MAX_WBITS)
    return status, body


def robots_allowed(url: str) -> bool:
    """RFC 9309: robots.txt 4xx → serbest, 5xx ya da bağlantı hatası → çekme."""
    if not RESPECT_ROBOTS:
        return True
    p = urlsplit(url)
    origin = f"{p.scheme}://{p.netloc}"
    if origin not in _robots:
        try:
            status, body = _http(origin + "/robots.txt")
        except FetchError:
            status, body = 599, b""
        if 200 <= status < 300:
            rp = RobotFileParser()
            rp.parse(body.decode("utf-8", "replace").splitlines())
            _robots[origin] = rp
        elif 400 <= status < 500:
            _robots[origin] = None
        else:
            _robots[origin] = "unreachable"
    rp = _robots[origin]
    if rp == "unreachable":
        raise FetchError("robots.txt alınamadı")
    return True if rp is None else rp.can_fetch(USER_AGENT, url)


def fetch(url: str) -> bytes:
    if not robots_allowed(url):
        raise FetchError("robots.txt bu adresi kapatıyor")
    status, body = _http(url, {"Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.5"})
    if status != 200:
        raise FetchError(f"HTTP {status}")
    return body


# =============================================================================
# Okuma
# =============================================================================

def _struct_utc(st) -> datetime | None:
    try:
        return datetime.fromtimestamp(calendar.timegm(st), tz=timezone.utc) if st else None
    except (OverflowError, ValueError, TypeError):
        return None


def parse_rss(data: bytes) -> list[dict]:
    f = feedparser.parse(data)
    if not f.entries and f.bozo and not f.feed:
        raise FetchError(f"feed okunamadı: {type(f.bozo_exception).__name__}")
    out = []
    for e in f.entries:
        link = e.get("link") or next((l.get("href") for l in e.get("links", []) if l.get("href")), "")
        out.append({
            "title": e.get("title") or "",
            "link": link or "",
            "guid": (e.get("id") or e.get("guid") or "").strip(),
            "published": _struct_utc(e.get("published_parsed")) or _struct_utc(e.get("updated_parsed")),
        })
    return out


_SM = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
_NEWS = "{http://www.google.com/schemas/sitemap-news/0.9}"


def _iso_utc(text: str, tz: ZoneInfo) -> tuple[datetime | None, bool]:
    """(UTC zaman, saat var mı). Sadece tarih verilmişse o günün başı döner ve saat yok sayılır."""
    text = (text or "").strip()
    if not text:
        return None, False
    try:
        if len(text) == 10:
            d = datetime.combine(date.fromisoformat(text), datetime.min.time(), tzinfo=tz)
            return d.astimezone(timezone.utc), False
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None, False
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc), True


def parse_sitemap(data: bytes, tz: ZoneInfo) -> list[dict]:
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise FetchError(f"sitemap okunamadı: {e}") from e
    if root.tag.split("}")[-1] != "urlset":
        raise FetchError("haber sitemap'i değil")
    out = []
    for u in root.iter(_SM + "url"):
        loc, news = (u.findtext(_SM + "loc") or "").strip(), u.find(_NEWS + "news")
        if loc and news is not None:
            published, has_time = _iso_utc(news.findtext(_NEWS + "publication_date") or "", tz)
            out.append({
                "title": news.findtext(_NEWS + "title") or "",
                "link": loc,
                "guid": "",
                "published": published,
                "date_only": published is not None and not has_time,
            })
    return out


# =============================================================================
# Koordinatör
# =============================================================================

class CoordinatorError(Exception):
    pass


_model_cache: str | None = None
usage = {"calls": 0, "input_tokens": 0, "output_tokens": 0}


def _api(path: str, payload: dict | None = None) -> dict:
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not key:
        raise CoordinatorError("ANTHROPIC_API_KEY yok")
    headers = {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION, "content-type": "application/json"}
    data = json.dumps(payload).encode() if payload is not None else None
    for attempt in range(3):
        try:
            status, body = _http(ANTHROPIC_URL + path, headers, data, timeout=API_TIMEOUT_SECONDS, polite=False)
        except FetchError as e:
            err = str(e)
        else:
            if status == 200:
                return json.loads(body)
            err = f"HTTP {status}: {body[:300].decode('utf-8', 'replace')}"
            if status not in (429, 500, 502, 503, 504, 529):
                raise CoordinatorError(err)
        time.sleep(5 * (attempt + 1))
    raise CoordinatorError(err)


def _model() -> str:
    global _model_cache
    if _model_cache:
        return _model_cache
    try:
        _api("/models/" + MODEL)
        _model_cache = MODEL
    except CoordinatorError as e:
        if "HTTP 404" not in str(e):
            raise
        models = _api("/models?limit=100").get("data", [])
        family = [m["id"] for m in models if MODEL_FAMILY in m["id"]]  # liste en yeniden eskiye
        if not family:
            raise CoordinatorError(f"{MODEL} yok ve başka {MODEL_FAMILY} modeli bulunamadı")
        _model_cache = family[0]
        print(f"Uyarı: {MODEL} bulunamadı, {_model_cache} kullanılıyor.", file=sys.stderr)
    return _model_cache


def _extract_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("JSON yok")
    return json.loads(text[start:end + 1])


def validate(resp: dict, ids: list[int], existing: dict[str, str]) -> list[str]:
    """Hataların listesi; boşsa cevap geçerli."""
    try:
        return _validate(resp, ids, existing)
    except Exception as e:  # beklenmeyen biçim
        return [f"cevap biçimi bozuk: {type(e).__name__}: {e}"]


def _validate(resp: dict, ids: list[int], existing: dict[str, str]) -> list[str]:
    errs = []
    if not isinstance(resp, dict):
        return ["cevap bir JSON nesnesi değil"]
    items = resp.get("items")
    new_events = resp.get("new_events", {})
    if not isinstance(items, list):
        return ["items listesi yok"]
    if not isinstance(new_events, dict):
        return ["new_events sözlük değil"]
    seen: dict[int, dict] = {}
    for it in items:
        if not isinstance(it, dict) or not isinstance(it.get("id"), int):
            errs.append(f"geçersiz satır: {it!r}")
            continue
        if it["id"] in seen:
            errs.append(f"id {it['id']} birden fazla")
        seen[it["id"]] = it
    missing = set(ids) - set(seen)
    extra = set(seen) - set(ids)
    if missing:
        errs.append(f"eksik id: {sorted(missing)}")
    if extra:
        errs.append(f"fazla id: {sorted(extra)}")
    event_sections: dict[str, str] = {}
    for it in seen.values():
        sec, ev = it.get("section"), it.get("event")
        if sec not in VALID_SECTIONS:
            errs.append(f"id {it['id']}: geçersiz bölüm {sec!r}")
            continue
        if sec == IRRELEVANT:
            if ev is not None:
                errs.append(f"id {it['id']}: Alakasız ama olay {ev!r}")
            continue
        if not isinstance(ev, str):
            errs.append(f"id {it['id']}: olay yok")
            it["event"] = None
            continue
        if ev in existing:
            want = existing[ev]
        elif ev in new_events:
            want = event_sections.setdefault(ev, sec)
        else:
            errs.append(f"id {it['id']}: bilinmeyen olay {ev!r}")
            continue
        if want != sec:
            errs.append(f"id {it['id']}: olay {ev} bölümü {want!r}, satır {sec!r}")
    for key, rep in new_events.items():
        if not re.fullmatch(r"n\d+", str(key)):
            errs.append(f"geçersiz yeni olay anahtarı {key!r}")
        rep_item = seen.get(rep) if isinstance(rep, int) else None
        if rep_item is None or rep_item.get("event") != key:
            errs.append(f"new_events {key}: temsilci {rep!r} bu olaya ait değil")
    used_new = {it.get("event") for it in seen.values() if it.get("event") not in existing and it.get("event")}
    for key in used_new - set(new_events):
        errs.append(f"olay {key} new_events'te yok")
    return errs


def classify(batch: list[dict], existing_events: list[dict], system: str) -> dict:
    """batch: [{"id", "source", "title"}]. Geçerli cevabı döndürür ya da CoordinatorError."""
    payload_in = {"existing_events": existing_events, "items": batch}
    existing = {e["event"]: e["section"] for e in existing_events}
    ids = [b["id"] for b in batch]
    messages = [{"role": "user", "content": json.dumps(payload_in, ensure_ascii=False)}]
    last_err = ""
    for attempt in range(2):
        resp = _api("/messages", {
            "model": _model(),
            "max_tokens": MAX_TOKENS,
            "output_config": {"effort": EFFORT},
            "system": system,
            "messages": messages,
        })
        usage["calls"] += 1
        usage["input_tokens"] += resp.get("usage", {}).get("input_tokens", 0)
        usage["output_tokens"] += resp.get("usage", {}).get("output_tokens", 0)
        text = "".join(c.get("text", "") for c in resp.get("content", []) if c.get("type") == "text")
        try:
            parsed = _extract_json(text)
            errs = validate(parsed, ids, existing)
        except (ValueError, json.JSONDecodeError) as e:
            errs = [f"JSON okunamadı: {e}"]
        if resp.get("stop_reason") == "max_tokens":
            errs.append("cevap max_tokens sınırında kesildi")
        if not errs:
            return parsed
        last_err = "; ".join(errs[:5]) + f" · çıktı {resp.get('usage', {}).get('output_tokens', 0)} token, metin başı: {text[:120]!r}"
        print(f"Koordinatör cevabı denetimden geçmedi (deneme {attempt + 1}): {last_err}", file=sys.stderr)
    raise CoordinatorError("denetimden geçmedi: " + last_err)


# =============================================================================
# Durum ve gün dosyaları
# =============================================================================

def day_str(d: date) -> str:
    return d.strftime("%d.%m.%Y")


def parse_day(s: str) -> date:
    dd, mm, yy = s.split(".")
    return date(int(yy), int(mm), int(dd))


def load_state() -> dict:
    if STATE_PATH.exists():
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    return {"next_event": 1, "items": [], "events": {}}


def save_state(state: dict) -> None:
    state["items"].sort(key=lambda r: (r["utc"], r["source"], r["url"]), reverse=True)
    lines = ['{', f' "next_event": {state["next_event"]},', ' "events": {']
    ev = sorted(state["events"].items(), key=lambda kv: int(kv[0][1:]))
    lines += [f'  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}' + ("," if i < len(ev) - 1 else "")
              for i, (k, v) in enumerate(ev)]
    lines += [' },', ' "items": [']
    lines += ['  ' + json.dumps(r, ensure_ascii=False) + ("," if i < len(state["items"]) - 1 else "")
              for i, r in enumerate(state["items"])]
    lines += [' ]', '}']
    text = "\n".join(lines) + "\n"
    if not STATE_PATH.exists() or STATE_PATH.read_text(encoding="utf-8") != text:
        STATE_PATH.write_text(text, encoding="utf-8")


def prune(state: dict, window_start: date) -> None:
    """Penceredeki ya da penceredeki bir olaya ait haberler kalır."""
    live_events = {r["event"] for r in state["items"]
                   if r.get("event") and parse_day(r["day"]) >= window_start}
    state["items"] = [r for r in state["items"]
                      if parse_day(r["day"]) >= window_start or r.get("event") in live_events]
    used = {r.get("event") for r in state["items"]}
    state["events"] = {k: v for k, v in state["events"].items() if k in used}


def _cell(text: str) -> str:
    return text.replace("|", "/").replace("\n", " ")


def _table(rows: list[tuple[str, list[str]]]) -> str:
    """rows: (sıralama anahtarı, [tarih, saat, kaynak, başlık, url]) — en yeniden en eskiye."""
    lines = ["| Tarih | Saat | Kaynak | Başlık | URL |", "|---|---|---|---|---|"]
    for _, cols in sorted(rows, key=lambda x: x[0], reverse=True):
        lines.append("| " + " | ".join(_cell(c) for c in cols) + " |")
    return "\n".join(lines) + "\n"


def _write(path: Path, text: str, changed: list[Path]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")
        changed.append(path)


def render(state: dict, window_start: date, today: date, tz: ZoneInfo) -> list[Path]:
    def hhmm(r: dict) -> str:
        return datetime.fromisoformat(r["utc"].replace("Z", "+00:00")).astimezone(tz).strftime("%H:%M")

    by_uid = {r["uid"]: r for r in state["items"]}
    members: dict[str, list[dict]] = {}
    for r in state["items"]:
        if r.get("event"):
            members.setdefault(r["event"], []).append(r)
    days: dict[str, dict[str, list]] = {}
    oos: dict[str, list] = {}
    for ev, recs in members.items():
        info = state["events"][ev]
        rep = by_uid.get(info["rep"]) or min(recs, key=lambda r: r["utc"])
        first = min(recs, key=lambda r: r["utc"])
        others = sorted({r["source"] for r in recs} - {rep["source"]})
        sources = " · ".join([rep["source"]] + others)
        cols = [first["day"], hhmm(first), sources, rep["title"], rep["url"]]
        days.setdefault(first["day"], {}).setdefault(info["section"], []).append((first["utc"], cols))
    for r in state["items"]:
        cols = [r["day"], hhmm(r), r["source"], r["title"], r["url"]]
        if r["status"] == "unclassified" and (not r["filter"] or r["kw"]):
            days.setdefault(r["day"], {}).setdefault(UNCLASSIFIED, []).append((r["utc"], cols))
        elif r["status"] == "classified" and r["section"] == IRRELEVANT:
            oos.setdefault(r["day"], []).append((r["utc"], cols))

    def in_window(day: str) -> bool:
        try:
            return parse_day(day) >= window_start
        except ValueError:
            return False

    # Pencerede olup artık hiç satırı kalmayan günler de yeniden yazılır.
    for path in HERE.glob("*_Report.md"):
        d = path.name.split("_")[0]
        if in_window(d):
            days.setdefault(d, {})
    for path in OUT_OF_SCOPE_DIR.glob("*_Out-Of-Scope.md"):
        d = path.name.split("_")[0]
        if in_window(d):
            oos.setdefault(d, [])

    changed: list[Path] = []
    for day, secs in days.items():
        if not in_window(day):
            continue
        stage = "Devam Ediyor" if parse_day(day) >= today else "Çalışma Tamamlandı"
        parts = [
            f"# {day} - {FRONT_TITLE} Reports\n",
            "| | |\n|---|---|\n"
            f"| **Çalışma Kodu** | {FRONT_CODE}-{day} |\n"
            f"| **Çalışma Aşaması** | {stage} |\n",
            "---\n",
        ]
        for sec in FILE_ORDER:
            if secs.get(sec):
                parts.append(f"## {sec}\n\n" + _table(secs[sec]))
        _write(HERE / f"{day}_Report.md", "\n".join(parts), changed)
    for day, rows in oos.items():
        if not in_window(day):
            continue
        text = f"# {day} - {FRONT_TITLE} Out-Of-Scope\n\n" + (_table(rows) if rows else "")
        _write(OUT_OF_SCOPE_DIR / f"{day}_Out-Of-Scope.md", text, changed)
    return changed


# =============================================================================
# Çalışma
# =============================================================================

def main() -> int:
    tz = ZoneInfo(TIMEZONE)
    now = datetime.now(timezone.utc)
    today = now.astimezone(tz).date()
    window_start = today - timedelta(days=WINDOW_DAYS - 1)
    tol = timedelta(minutes=FUTURE_TOLERANCE_MINUTES)
    start_utc = datetime.fromisoformat(START_FROM).replace(tzinfo=tz).astimezone(timezone.utc)
    until_env = os.environ.get("FEED_UNTIL", "").strip()
    until_utc = datetime.fromisoformat(until_env).replace(tzinfo=tz).astimezone(timezone.utc) if until_env else None
    later = 0

    state = load_state()
    prune(state, window_start)
    seen = {k for r in state["items"] for k in r["keys"]}
    uid_n = max((int(r["uid"]) for r in state["items"]), default=0)

    report = [f"## Türkiye ve Ortadoğu · {now.astimezone(tz):%d.%m.%Y %H:%M} (İstanbul)", "",
              "| Kaynak | Okunan | Yeni | Tekrar | Pencere dışı | Hata |", "|---|---|---|---|---|---|"]
    new_items: list[dict] = []
    for name, kind, url, filt, lang, active, _note in SOURCES:
        if not active:
            continue
        stats = {"read": 0, "new": 0, "dup": 0, "old": 0}
        err = ""
        try:
            data = fetch(url)
            entries = parse_sitemap(data, tz) if kind == "sitemap" else parse_rss(data)
        except Exception as e:  # bir kaynağın hatası çalışmayı düşürmez
            entries, err = [], str(e)
            print(f"HATA {name} ({url}): {err}", file=sys.stderr)
        for e in entries:
            stats["read"] += 1
            title = clean_title(e["title"], name)
            link = clean_url(e["link"])
            if not title or not link:
                continue
            when = e["published"] or now
            if e.get("date_only"):
                # Sadece tarih var: tarih korunur, saat olarak tarama saati kullanılır.
                local = datetime.combine(when.astimezone(tz).date(), now.astimezone(tz).time(), tzinfo=tz)
                when = local.astimezone(timezone.utc)
            if when > now + tol:
                when = now
            day = when.astimezone(tz).date()
            if day < window_start or when < start_utc:
                stats["old"] += 1
                continue
            if until_utc and when >= until_utc:
                later += 1
                continue
            keys = ["url:" + link] + ([f"id:{name}|{e['guid']}"] if e["guid"] else [])
            if any(k in seen for k in keys):
                stats["dup"] += 1
                continue
            seen.update(keys)
            uid_n += 1
            rec = {
                "uid": str(uid_n), "day": day_str(day), "utc": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "source": name, "title": title_case(title, lang), "url": link, "keys": keys,
                "filter": filt, "kw": keyword_match(title),
                "status": "unclassified", "section": None, "event": None,
            }
            state["items"].append(rec)
            new_items.append(rec)
            stats["new"] += 1
        report.append(f"| {name} | {stats['read']} | {stats['new']} | {stats['dup']} | {stats['old']} | {err} |")

    # Koordinatör: yeni haberler + önceki çalışmalardan sınıflandırılmamış kalanlar
    pending = sorted((r for r in state["items"] if r["status"] == "unclassified"), key=lambda r: r["utc"])
    system = COORDINATOR_PATH.read_text(encoding="utf-8")
    coord_errors = []
    for b in range(0, len(pending), BATCH_SIZE):
        chunk = pending[b:b + BATCH_SIZE]
        # existing_events: bu parçanın günlerinde ya da öncesindeki EXISTING_EVENT_DAYS günde haber almış olaylar
        since = parse_day(chunk[0]["day"]) - timedelta(days=EXISTING_EVENT_DAYS - 1)
        until = parse_day(chunk[-1]["day"])
        active_events = {r["event"] for r in state["items"]
                         if r.get("event") and since <= parse_day(r["day"]) <= until}
        by_uid = {r["uid"]: r for r in state["items"]}
        existing_events = [
            {"event": ev, "section": state["events"][ev]["section"],
             "title": by_uid[state["events"][ev]["rep"]]["title"]}
            for ev in sorted(active_events, key=lambda e: int(e[1:]))
            if ev in state["events"] and state["events"][ev]["rep"] in by_uid
        ]
        batch = [{"id": i + 1, "source": r["source"], "title": r["title"]} for i, r in enumerate(chunk)]
        try:
            resp = classify(batch, existing_events, system)
        except CoordinatorError as e:
            coord_errors.append(str(e))
            print(f"Koordinatör hatası: {e}", file=sys.stderr)
            continue
        key_map: dict[str, str] = {}
        for key in resp["new_events"]:
            key_map[key] = f"E{state['next_event']}"
            state["next_event"] += 1
        for it in resp["items"]:
            r = chunk[it["id"] - 1]
            r["status"], r["section"] = "classified", it["section"]
            if it["section"] == IRRELEVANT:
                r["event"] = None
                continue
            ev = key_map.get(it["event"], it["event"])
            r["event"] = ev
            if ev not in state["events"]:
                rep = chunk[resp["new_events"][it["event"]] - 1]
                state["events"][ev] = {"section": it["section"], "rep": rep["uid"]}

    save_state(state)
    changed = render(state, window_start, today, tz)

    dist: dict[str, int] = {}
    for r in pending:
        k = r["section"] if r["status"] == "classified" else UNCLASSIFIED
        dist[k] = dist.get(k, 0) + 1
    report += ["", (f"Sonraki çalışmaya bırakılan (FEED_UNTIL {until_env} sonrası): {later}" if until_utc else ""),
               f"Yeni haber: {len(new_items)} · Koordinatör'e giden: {len(pending)} · "
               f"çağrı: {usage['calls']} · token: {usage['input_tokens']} girdi, {usage['output_tokens']} çıktı"
               + (f" · model: {_model_cache}" if _model_cache else "")]
    if dist:
        report.append("Bölümler: " + " · ".join(f"{k} {dist[k]}" for k in FILE_ORDER + [IRRELEVANT] if k in dist))
    if coord_errors:
        report.append("Koordinatör hataları: " + " | ".join(coord_errors[:3]))
    report.append(f"Değişen gün dosyası: {len(changed)}")
    text = "\n".join(report)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
