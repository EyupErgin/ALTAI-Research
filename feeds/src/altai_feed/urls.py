"""URL temizliği: takip parametreleri ve #parça atılır, şema ve alan adı küçük harfe iner."""
from __future__ import annotations

from fnmatch import fnmatchcase
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def clean_url(url: str, strip_params: list[str]) -> str:
    url = (url or "").strip()
    if not url:
        return url
    parts = urlsplit(url)
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not any(fnmatchcase(k.lower(), p.lower()) for p in strip_params)
    ]
    return urlunsplit((
        parts.scheme.lower(),
        parts.netloc.lower(),
        parts.path,
        urlencode(query, doseq=True),
        "",
    ))
