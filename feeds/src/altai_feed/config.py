"""Ayarları, kaynak listesini ve anahtar kelimeleri repo'daki dosyalardan okur."""
from __future__ import annotations

import csv
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FEEDS = ROOT / "feeds"

STATUSES = {"aktif", "belki", "alternatif", "kapali"}


@dataclass
class Source:
    name: str
    type: str       # rss | sitemap
    url: str
    filter: bool    # True: sadece anahtar kelimeye takılan başlıklar girer
    lang: str       # en | tr
    status: str     # aktif | belki | alternatif | kapali
    note: str


@dataclass
class Front:
    code: str
    folder: Path
    sources: list[Source]
    keywords_path: Path
    state_path: Path


def load_settings() -> dict:
    with open(FEEDS / "settings.toml", "rb") as f:
        return tomllib.load(f)


def _yes(value: str) -> bool:
    v = (value or "").strip().casefold()
    if v in ("evet", "yes", "true", "1"):
        return True
    if v in ("hayır", "hayir", "no", "false", "0", ""):
        return False
    raise ValueError(f"süzgeç alanı 'evet' ya da 'hayır' olmalı: {value!r}")


def load_sources(path: Path) -> list[Source]:
    out = []
    with open(path, encoding="utf-8", newline="") as f:
        for n, row in enumerate(csv.DictReader(f), start=2):
            status = (row.get("status") or "").strip().casefold()
            if status not in STATUSES:
                raise ValueError(f"{path.name} satır {n}: geçersiz status {status!r}")
            typ = (row.get("type") or "rss").strip().casefold()
            if typ not in ("rss", "sitemap"):
                raise ValueError(f"{path.name} satır {n}: geçersiz type {typ!r}")
            out.append(Source(
                name=row["name"].strip(),
                type=typ,
                url=(row.get("url") or "").strip(),
                filter=_yes(row.get("filter", "")),
                lang=(row.get("lang") or "en").strip().casefold(),
                status=status,
                note=(row.get("note") or "").strip(),
            ))
    return out


def load_front(code: str, settings: dict) -> Front:
    conf = settings["fronts"][code]
    base = FEEDS / "fronts" / code
    return Front(
        code=code,
        folder=ROOT / conf["folder"],
        sources=load_sources(base / "sources.csv"),
        keywords_path=base / "keywords.txt",
        state_path=base / "state.jsonl",
    )
