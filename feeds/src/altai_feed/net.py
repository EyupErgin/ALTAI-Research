"""HTTP çekme ve robots.txt kontrolü. Sadece standart kütüphane."""
from __future__ import annotations

import gzip
import time
import urllib.error
import urllib.request
import zlib
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser


class FetchError(Exception):
    pass


class Fetcher:
    def __init__(self, user_agent: str, timeout: float, delay: float, respect_robots: bool):
        self.ua = user_agent
        self.timeout = timeout
        self.delay = delay
        self.respect_robots = respect_robots
        self._robots: dict = {}
        self._last = 0.0

    def _wait(self):
        gap = time.monotonic() - self._last
        if gap < self.delay:
            time.sleep(self.delay - gap)
        self._last = time.monotonic()

    def _raw_get(self, url: str) -> tuple[int, bytes]:
        self._wait()
        req = urllib.request.Request(url, headers={
            "User-Agent": self.ua,
            "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.9, */*;q=0.5",
            "Accept-Encoding": "gzip, deflate",
        })
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = resp.read()
                enc = (resp.headers.get("Content-Encoding") or "").lower()
                status = resp.status
        except urllib.error.HTTPError as e:
            return e.code, b""
        except Exception as e:  # zaman aşımı, DNS, bağlantı
            raise FetchError(f"{type(e).__name__}: {e}") from e
        if enc == "gzip" or data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        elif enc == "deflate":
            try:
                data = zlib.decompress(data)
            except zlib.error:
                data = zlib.decompress(data, -zlib.MAX_WBITS)
        return status, data

    def allowed(self, url: str) -> bool:
        """robots.txt bu adrese izin veriyor mu. RFC 9309: 4xx → izinli, 5xx/hata → izinsiz."""
        if not self.respect_robots:
            return True
        p = urlsplit(url)
        origin = f"{p.scheme}://{p.netloc}"
        if origin not in self._robots:
            rp: RobotFileParser | None
            try:
                status, body = self._raw_get(origin + "/robots.txt")
            except FetchError:
                status, body = 599, b""
            if 200 <= status < 300:
                rp = RobotFileParser()
                rp.parse(body.decode("utf-8", "replace").splitlines())
            elif 400 <= status < 500:
                rp = None  # robots.txt yok: her şey serbest
            else:
                rp = "unreachable"  # type: ignore[assignment]
            self._robots[origin] = rp
        rp = self._robots[origin]
        if rp == "unreachable":
            raise FetchError("robots.txt alınamadı (sunucu hatası ya da bağlantı yok)")
        return True if rp is None else rp.can_fetch(self.ua, url)

    def get(self, url: str) -> bytes:
        if not self.allowed(url):
            raise FetchError("robots.txt bu adresi kapatıyor")
        status, data = self._raw_get(url)
        if status != 200:
            raise FetchError(f"HTTP {status}")
        return data
