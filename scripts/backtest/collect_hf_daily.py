#!/usr/bin/env python3
"""Hugging Face Daily Papers를 날짜별로 받아 저장한다. 표준 라이브러리만 쓴다.

업보트는 수집 시점까지 누적된 값이다. 그날의 순위가 아니라
'그날 목록 안에서의 현재 순위'라는 점을 결과 해석 때 감안한다.
"""
import argparse
import datetime as dt
import gzip
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://huggingface.co/api/daily_papers?date={d}"
UA = {"User-Agent": "ds-paper-study-backtest (+https://github.com/hyejinhahihong/ds-paper-study)"}


def fetch(d):
    err = None
    for url in (API.format(d=d) + "&limit=100", API.format(d=d)):
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, headers=UA)
                with urllib.request.urlopen(req, timeout=30) as r:
                    return json.load(r), None
            except urllib.error.HTTPError as e:
                err = f"HTTP {e.code}"
                if e.code in (429, 500, 502, 503, 504):
                    time.sleep(5 * (attempt + 1))
                    continue
                break  # 400 등은 다음 URL 형태로
            except Exception as e:  # noqa: BLE001
                err = repr(e)
                time.sleep(5 * (attempt + 1))
    return None, err


def flatten(d, items, fetched_at):
    rows = []
    for it in items:
        p = it.get("paper") or {}
        org = it.get("organization") or p.get("organization") or {}
        rows.append({
            "date": d,
            "arxiv_id": p.get("id"),
            "title": it.get("title") or p.get("title"),
            "upvotes": p.get("upvotes"),
            "num_comments": it.get("numComments"),
            "published_at": p.get("publishedAt"),
            "listed_at": it.get("publishedAt"),
            "org": (org.get("fullname") or org.get("name")) if isinstance(org, dict) else None,
            "github_repo": p.get("githubRepo"),
            "github_stars": p.get("githubStars"),
            "summary": p.get("summary") or it.get("summary"),
            "fetched_at": fetched_at,
        })
    rows.sort(key=lambda r: -(r["upvotes"] or 0))
    for i, r in enumerate(rows, 1):
        r["rank_in_day"] = i
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--out", default="data/backtest")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    d, end = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end)
    status, sample_saved, n_total = [], False, 0
    with gzip.open(out / "hf_daily.jsonl.gz", "wt", encoding="utf-8") as f:
        while d <= end:
            ds = d.isoformat()
            fetched_at = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
            items, err = fetch(ds)
            if isinstance(items, list):
                if items and not sample_saved:
                    (out / "hf_sample_raw.json").write_text(
                        json.dumps(items[:2], ensure_ascii=False, indent=1), encoding="utf-8")
                    sample_saved = True
                rows = flatten(ds, items, fetched_at)
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
                n_total += len(rows)
                status.append(f"{ds},{len(rows)},")
            else:
                status.append(f"{ds},0,{err or 'unexpected response'}")
            d += dt.timedelta(days=1)
            time.sleep(1.0)
    (out / "hf_daily_status.csv").write_text("date,n,error\n" + "\n".join(status) + "\n", encoding="utf-8")
    print(f"days={len(status)} papers={n_total} errors={sum(1 for s in status if not s.endswith(','))}")


if __name__ == "__main__":
    main()
