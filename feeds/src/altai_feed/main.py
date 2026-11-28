"""ALTAI feed katmanı.

    python feeds/src/altai_feed/main.py run      [--front OD]   # çek, süz, yaz
    python feeds/src/altai_feed/main.py measure  [--front OD]   # tek seferlik ölçüm, dosya yazmaz
"""
from __future__ import annotations

import argparse
import os
import sys
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from altai_feed.config import FEEDS, Front, Source, load_front, load_settings  # noqa: E402
from altai_feed.net import FetchError, Fetcher  # noqa: E402
from altai_feed.parse import Item, ParseError, parse_feed, parse_news_sitemap  # noqa: E402
from altai_feed.store import Record, day_str, load_state, parse_day, render_days, save_state  # noqa: E402
from altai_feed.text import Exceptions, KeywordFilter, clean_title, title_case  # noqa: E402
from altai_feed.urls import clean_url  # noqa: E402


@dataclass
class Ctx:
    settings: dict
    tz: ZoneInfo
    now: datetime
    window_start: object  # date
    kw: KeywordFilter
    exc: Exceptions
    fetcher: Fetcher


@dataclass
class Prepared:
    title: str
    url: str
    when: datetime         # UTC, gün hesabında kullanılan zaman
    dated: bool            # feed tarih verdi mi
    future: bool           # ileri tarihliydi, çekim anına çekildi
    day: object            # date
    matched: str | None
    keys: list[str]


def make_ctx(settings: dict) -> Ctx:
    tz = ZoneInfo(settings["timezone"])
    now = datetime.now(timezone.utc)
    today = now.astimezone(tz).date()
    return Ctx(
        settings=settings,
        tz=tz,
        now=now,
        window_start=today - timedelta(days=int(settings["window_days"]) - 1),
        kw=None,  # type: ignore[arg-type]
        exc=Exceptions.load(FEEDS / "titlecase_exceptions.txt"),
        fetcher=Fetcher(
            user_agent=settings["user_agent"],
            timeout=float(settings["timeout_seconds"]),
            delay=float(settings["delay_seconds"]),
            respect_robots=bool(settings.get("respect_robots", True)),
        ),
    )


def fetch_items(ctx: Ctx, src: Source) -> list[Item]:
    if not src.url:
        raise FetchError("adres yok")
    data = ctx.fetcher.get(src.url)
    if src.type == "sitemap":
        return parse_news_sitemap(data, ctx.tz)
    return parse_feed(data)


def prepare(ctx: Ctx, src: Source, it: Item) -> Prepared | None:
    title = clean_title(it.title)
    url = clean_url(it.link, ctx.settings["strip_params"])
    if not title or not url:
        return None
    tol = timedelta(minutes=int(ctx.settings.get("future_tolerance_minutes", 10)))
    when, dated, future = it.published, it.published is not None, False
    if when is None:
        when = ctx.now
    elif when > ctx.now + tol:
        when, future = ctx.now, True
    day = when.astimezone(ctx.tz).date()
    keys = ["url:" + url]
    if it.guid:
        keys.append(f"id:{src.name}|{it.guid}")
    return Prepared(
        title=title_case(title, src.lang, ctx.exc),
        url=url,
        when=when,
        dated=dated,
        future=future,
        day=day,
        matched=ctx.kw.match(title),
        keys=keys,
    )


def summary(text: str) -> None:
    print(text)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n")


# --- run --------------------------------------------------------------------

def run_front(ctx: Ctx, front: Front) -> bool:
    ctx.kw = KeywordFilter.load(front.keywords_path)
    records = [r for r in load_state(front.state_path) if parse_day(r.day) >= ctx.window_start]
    seen = {k for r in records for k in r.keys}
    lines = [f"## {front.code} · çalışma {ctx.now:%Y-%m-%d %H:%M} UTC", "",
             "| Kaynak | Okunan | Yeni | Tekrar | Süzgeç dışı | Pencere dışı | Hata |",
             "|---|---|---|---|---|---|---|"]
    errors = 0
    for src in front.sources:
        if src.status != "aktif":
            continue
        name = title_case(src.name, "en", ctx.exc)
        stats = dict(read=0, new=0, dup=0, filt=0, old=0)
        err = ""
        try:
            items = fetch_items(ctx, src)
        except (FetchError, ParseError) as e:
            items, err = [], str(e)
        except Exception as e:  # beklenmeyen hata da çalışmayı düşürmez
            items, err = [], f"{type(e).__name__}: {e}"
            traceback.print_exc()
        for it in items:
            stats["read"] += 1
            p = prepare(ctx, src, it)
            if p is None:
                continue
            if p.day < ctx.window_start:
                stats["old"] += 1
                continue
            if src.filter and not p.matched:
                stats["filt"] += 1
                continue
            if any(k in seen for k in p.keys):
                stats["dup"] += 1
                continue
            seen.update(p.keys)
            records.append(Record(
                day=day_str(p.day),
                utc=p.when.strftime("%Y-%m-%dT%H:%M:%SZ"),
                source=name,
                title=p.title,
                url=p.url,
                keys=p.keys,
            ))
            stats["new"] += 1
        if err:
            errors += 1
            print(f"HATA {name} ({src.url}): {err}", file=sys.stderr)
        lines.append(f"| {name} | {stats['read']} | {stats['new']} | {stats['dup']} | {stats['filt']} | {stats['old']} | {err} |")
    save_state(front.state_path, records)
    changed = render_days(front.folder, records)
    lines += ["", f"Değişen gün dosyası: {len(changed)} · hatalı kaynak: {errors}"]
    summary("\n".join(lines))
    return bool(changed)


# --- measure ----------------------------------------------------------------

def _hours(a: datetime, b: datetime) -> float:
    return (a - b).total_seconds() / 3600


def measure_front(ctx: Ctx, front: Front) -> None:
    ctx.kw = KeywordFilter.load(front.keywords_path)
    rows, samples, unreachable = [], [], []
    total_daily = 0.0
    order = {"aktif": 0, "alternatif": 1, "belki": 2}
    for src in sorted((s for s in front.sources if s.status in order), key=lambda s: order[s.status]):
        name = title_case(src.name, "en", ctx.exc)
        try:
            items = fetch_items(ctx, src)
            err = ""
        except (FetchError, ParseError) as e:
            items, err = [], str(e)
        except Exception as e:
            items, err = [], f"{type(e).__name__}: {e}"
        preps = [p for p in (prepare(ctx, src, it) for it in items) if p]
        dated = [p.when for p in preps if p.dated and not p.future]
        span = _hours(max(dated), min(dated)) if len(dated) >= 2 else None
        matched = [p for p in preps if p.matched]
        pct = f"%{100 * len(matched) / len(preps):.0f}" if preps else "–"
        kept = matched if src.filter else preps
        # Günlük tahmin: süzgeçten kalan, son 7 günün tarihli haberleri ÷ kapsadıkları gün.
        recent = [p.when for p in kept if p.dated and not p.future and p.when >= ctx.now - timedelta(days=7)]
        rspan = _hours(ctx.now, min(recent)) if recent else None
        daily = len(recent) / (rspan / 24) if rspan and rspan >= 1 else None
        if src.status == "aktif" and daily:
            total_daily += daily
        notes = []
        if span is not None and span < 6:
            notes.append("⚠ 6 saatten kısa")
        elif span is not None and span < 9:
            notes.append("sınırda: 9 saatten kısa")
        undated = sum(1 for p in preps if not p.dated)
        future = sum(1 for p in preps if p.future)
        if undated:
            notes.append(f"{undated} tarihsiz")
        if future:
            notes.append(f"{future} ileri tarihli")
        if dated:
            notes.append(f"en yeni {max(dated).astimezone(ctx.tz):%d.%m %H:%M}")
        if err:
            notes.append("HATA: " + err)
            unreachable.append((name, src.url, err))
        span_s = f"{span:.1f}" if span is not None else "–"
        daily_s = f"{daily:.1f}" if daily is not None else "–"
        rows.append(f"| {name} | {src.type} | {src.status} | {'evet' if src.filter else 'hayır'} | "
                    f"{len(preps)} | {span_s} | {pct} | {daily_s} | {'; '.join(notes)} |")
        if kept:
            sample = sorted(kept, key=lambda p: p.when, reverse=True)[:3]
            samples.append(f"**{name}** ({src.url})")
            samples += [f"    {day_str(p.day)} | {name} | {p.title} | {p.url}" for p in sample]
            samples.append("")
    closed = [s for s in front.sources if s.status == "kapali"]
    out = [
        f"# Ölçüm · {front.code} · {ctx.now.astimezone(ctx.tz):%d.%m.%Y %H:%M} (İstanbul)",
        "",
        "Kapsam: en yeni ile en eski tarihli haber arası (saat). Eşleşme: başlıkların anahtar kelimeye takılan payı "
        "(süzgeç kapalı kaynaklarda da bilgi için hesaplandı). Tahmini satır/gün: süzgeçten sonra kalan, son 7 güne ait "
        "haber sayısı ÷ bu haberlerin kapsadığı gün.",
        "",
        "| Kaynak | Tür | Durum | Süzgeç | Haber | Kapsam (saat) | Eşleşme | Tahmini satır/gün | Not |",
        "|---|---|---|---|---|---|---|---|---|",
        *rows,
        "",
        f"**Aktif kaynakların tahmini toplamı: ~{total_daily:.0f} satır/gün** (kaynaklar arası tekrar düşülmeden).",
        "",
        "## Erişilemeyen kaynaklar",
        *([f"- {n} · {u} · {e}" for n, u, e in unreachable] or ["- yok"]),
        "",
        "## Kapalı kaynaklar (listede, çekilmiyor)",
        *[f"- {title_case(s.name, 'en', ctx.exc)} · {s.note}" for s in closed],
        "",
        "## Örnek satırlar (süzgeçten sonra, en yeni 3)",
        "",
        *samples,
    ]
    summary("\n".join(out))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["run", "measure"])
    ap.add_argument("--front", action="append", help="cephe kodu; verilmezse hepsi")
    args = ap.parse_args()
    settings = load_settings()
    codes = args.front or list(settings["fronts"])
    ctx = make_ctx(settings)
    for code in codes:
        front = load_front(code, settings)
        if args.command == "run":
            run_front(ctx, front)
        else:
            measure_front(ctx, front)
    return 0


if __name__ == "__main__":
    sys.exit(main())
