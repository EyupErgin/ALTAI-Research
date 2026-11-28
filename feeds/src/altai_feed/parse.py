"""RSS 2.0 / Atom / RDF (feedparser ile) ve Google News sitemap okuma."""
from __future__ import annotations

import calendar
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

import feedparser


class ParseError(Exception):
    pass


@dataclass
class Item:
    title: str
    link: str
    guid: str
    published: datetime | None  # UTC; yoksa None


def _struct_to_utc(st) -> datetime | None:
    if not st:
        return None
    try:
        return datetime.fromtimestamp(calendar.timegm(st), tz=timezone.utc)
    except (OverflowError, ValueError, TypeError):
        return None


def parse_feed(data: bytes) -> list[Item]:
    f = feedparser.parse(data)
    if not f.entries:
        if f.bozo and not f.feed:
            raise ParseError(f"feed okunamadı: {type(f.bozo_exception).__name__}")
        return []
    items = []
    for e in f.entries:
        link = e.get("link") or ""
        if not link:
            for l in e.get("links", []):
                if l.get("href"):
                    link = l["href"]
                    break
        published = _struct_to_utc(e.get("published_parsed")) or _struct_to_utc(e.get("updated_parsed"))
        items.append(Item(
            title=e.get("title") or "",
            link=link,
            guid=(e.get("id") or e.get("guid") or "").strip(),
            published=published,
        ))
    return items


_NS_SM = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
_NS_NEWS = "{http://www.google.com/schemas/sitemap-news/0.9}"


def _parse_iso(text: str, tz: ZoneInfo) -> datetime | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        if len(text) == 10:  # sadece tarih: o günün başı, yerel saatle
            d = date.fromisoformat(text)
            return datetime.combine(d, time(0, 0), tzinfo=tz).astimezone(timezone.utc)
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_news_sitemap(data: bytes, tz: ZoneInfo) -> list[Item]:
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise ParseError(f"sitemap okunamadı: {e}") from e
    tag = root.tag.split("}")[-1]
    if tag == "sitemapindex":
        raise ParseError("bu bir sitemap dizini, haber sitemap'i değil")
    if tag != "urlset":
        raise ParseError(f"beklenmeyen kök etiketi: {tag}")
    items = []
    for u in root.iter(_NS_SM + "url"):
        loc = (u.findtext(_NS_SM + "loc") or "").strip()
        news = u.find(_NS_NEWS + "news")
        if news is None or not loc:
            continue
        items.append(Item(
            title=news.findtext(_NS_NEWS + "title") or "",
            link=loc,
            guid="",
            published=_parse_iso(news.findtext(_NS_NEWS + "publication_date") or "", tz),
        ))
    if not items and root.find(_NS_SM + "url") is not None:
        raise ParseError("sitemap'te haber başlığı (news:title) yok")
    return items
