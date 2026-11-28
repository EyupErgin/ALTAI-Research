"""state.jsonl (makine dosyası) ve gün dosyalarının üretimi.

state.jsonl pencere içindeki her yazılmış haberi tutar: tekrar kontrolü için temiz URL ve
feed kimliği, sıralama için UTC yayın zamanı. Gün dosyaları her çalışmada buradan üretilir.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path


@dataclass
class Record:
    day: str        # GG.AA.YYYY (Europe/Istanbul)
    utc: str        # ISO 8601, UTC
    source: str
    title: str
    url: str
    keys: list[str]

    def line(self) -> str:
        return f"{self.day} | {self.source} | {self.title} | {self.url}"


def day_str(d: date) -> str:
    return d.strftime("%d.%m.%Y")


def parse_day(s: str) -> date:
    dd, mm, yyyy = s.split(".")
    return date(int(yyyy), int(mm), int(dd))


def load_state(path: Path) -> list[Record]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(Record(**json.loads(line)))
    return out


def save_state(path: Path, records: list[Record]) -> None:
    records = sorted(records, key=lambda r: (r.utc, r.source, r.url), reverse=True)
    text = "".join(json.dumps(asdict(r), ensure_ascii=False) + "\n" for r in records)
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")


def render_days(folder: Path, records: list[Record]) -> list[Path]:
    """Kayıtları olan her gün için dosyayı baştan üretir; içerik değişmediyse dokunmaz."""
    folder.mkdir(parents=True, exist_ok=True)
    by_day: dict[str, list[Record]] = {}
    for r in records:
        by_day.setdefault(r.day, []).append(r)
    changed = []
    for day, recs in by_day.items():
        recs.sort(key=lambda r: (r.utc, r.source, r.title), reverse=True)
        text = "".join(r.line() + "\n" for r in recs)
        path = folder / f"{day}_Report.md"
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
            changed.append(path)
    return changed
