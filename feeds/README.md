# ALTAI Feed Katmanı

Research'ün kaynakçalarında kullandığı sitelerin feed'lerini okuyup her cephe için günlük,
tarihli, tekrarsız bir başlık + link listesi yazar. Liste yönlendirmedir, kaynak değildir:
haber metni, özet ve görsel tutulmaz.

## Dosyalar

- `settings.toml` · saat dilimi, pencere, zaman aşımı, User-Agent, temizlenecek URL parametreleri, cephe → klasör eşlemesi
- `fronts/<KOD>/sources.csv` · kaynaklar: `name,type,url,filter,lang,status,note`
  - `type`: `rss` (RSS 2.0, Atom, RDF) ya da `sitemap` (Google News sitemap)
  - `filter`: `evet` → sadece anahtar kelimeye takılan başlıklar, `hayır` → hepsi
  - `lang`: `en` ya da `tr` (Title Case kuralını seçer)
  - `status`: `aktif` (çekilir), `belki` ve `alternatif` (sadece ölçülür), `kapali` (çekilmez)
- `fronts/<KOD>/keywords.txt` · anahtar kelimeler (tam kelime, büyük/küçük harf duyarsız; -s, 's, ’s ekleri de eşleşir)
- `fronts/<KOD>/state.jsonl` · makine dosyası (tekrar kontrolü ve sıralama). Elle düzenlenmez.
- `titlecase_exceptions.txt` · olduğu gibi kalacak kelimeler ve önekler

## Çalıştırma

    python feeds/src/altai_feed/main.py run --front OD
    python feeds/src/altai_feed/main.py measure --front OD
    python -m unittest discover -s feeds/tests

GitHub Actions: `ALTAI Feeds` workflow'u (`workflow_dispatch` ile `run` ya da `measure`).

## Yeni cephe

1. `settings.toml` içine `[fronts.<KOD>]` ve `folder = "..."`
2. `fronts/<KOD>/sources.csv` ve `fronts/<KOD>/keywords.txt`
