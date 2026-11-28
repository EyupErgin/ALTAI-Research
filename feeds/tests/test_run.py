import sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from altai_feed import main as M
from altai_feed.config import Front, Source
from altai_feed.parse import Item

SETTINGS = {
    "timezone": "Europe/Istanbul", "window_days": 8, "timeout_seconds": 5, "delay_seconds": 0,
    "user_agent": "test", "respect_robots": False, "future_tolerance_minutes": 10,
    "strip_params": ["utm_*"],
}


class RunFront(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "kw.txt").write_text("Iran\nGaza\n", encoding="utf-8")
        self.front = Front("OD", self.tmp / "out", [
            Source("gulf news", "rss", "u1", True, "en", "aktif", ""),
            Source("Iran International", "rss", "u2", False, "en", "aktif", ""),
            Source("Belki", "rss", "u3", False, "en", "belki", ""),
        ], self.tmp / "kw.txt", self.tmp / "state.jsonl")
        self.ctx = M.make_ctx(SETTINGS)
        # Sabit "şimdi": 28.11.2026 12:00 UTC (15:00 İstanbul)
        self.ctx.now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
        self.ctx.window_start = (self.ctx.now.astimezone(self.ctx.tz).date() - timedelta(days=7))
        self.feeds = {}
        M.fetch_items = lambda ctx, src: self.feeds.get(src.url, [])

    def lines(self, day):
        p = self.tmp / "out" / f"{day}_Report.md"
        return p.read_text(encoding="utf-8").splitlines() if p.exists() else []

    def test_full_cycle(self):
        now = self.ctx.now
        self.feeds = {
            "u1": [
                Item("iran talks resume", "https://g.com/a?utm_source=rss", "g1", now - timedelta(hours=1)),
                Item("Weather in Dubai", "https://g.com/b", "g2", now - timedelta(hours=2)),       # süzgeç dışı
                Item("Gaza aid | update", "https://g.com/c", "g3", datetime(2026, 11, 27, 21, 30, tzinfo=timezone.utc)),  # İst 28.11 00:30
                Item("Iran old story", "https://g.com/old", "g4", now - timedelta(days=9)),         # pencere dışı
                Item("Iran future story", "https://g.com/f", "g5", now + timedelta(days=3)),        # ileri tarihli
            ],
            "u2": [
                Item("Exclusive: sources say", "https://ii.com/x", "x1", datetime(2026, 11, 25, 8, 0, tzinfo=timezone.utc)),
                Item("Undated story", "https://ii.com/y", "y1", None),
                Item("iran talks resume", "https://g.com/a", "", now - timedelta(hours=3)),          # aynı URL → tekrar
            ],
            "u3": [Item("belki kaynağı", "https://b.com/1", "b1", now)],
        }
        self.assertTrue(M.run_front(self.ctx, self.front))
        today = self.lines("28.11.2026")
        self.assertEqual(today, [
            "28.11.2026 | Iran International | Undated Story | https://ii.com/y",
            "28.11.2026 | Gulf News | Iran Future Story | https://g.com/f",
            "28.11.2026 | Gulf News | Iran Talks Resume | https://g.com/a",
            "28.11.2026 | Gulf News | Gaza Aid / Update | https://g.com/c",
        ])
        self.assertEqual(self.lines("25.11.2026"),
                         ["25.11.2026 | Iran International | Exclusive: Sources Say | https://ii.com/x"])
        self.assertFalse(any("old" in l for l in today))
        # İkinci çalışma: aynı feed'ler → değişiklik yok
        self.assertFalse(M.run_front(self.ctx, self.front))
        # Aynı guid, farklı URL → tekrar sayılır
        self.feeds["u1"] = [Item("Iran talks resume (updated)", "https://g.com/a2", "g1", now)]
        self.assertFalse(M.run_front(self.ctx, self.front))


if __name__ == "__main__":
    unittest.main()
