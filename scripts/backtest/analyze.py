#!/usr/bin/env python3
"""수집한 과거 데이터로 신호 기준을 점검한다. 표준 라이브러리만 쓴다.

  python3 scripts/backtest/analyze.py --start 2026-06-01 --end 2026-11-30
"""
import argparse
import collections
import csv
import datetime as dt
import gzip
import json
import re
from pathlib import Path

D = Path("data/backtest")
CFG = json.loads(Path("config/tracks.json").read_text(encoding="utf-8"))
TRACK_RE = {t: re.compile("|".join(p), re.I) for t, p in CFG["tracks"].items()}
AI_RE = re.compile("|".join(CFG["ai_repo_keywords"]), re.I)


def week_of(d):
    return (d - dt.timedelta(days=d.weekday())).isoformat()  # 월요일 시작


def tracks_of(text):
    return [t for t, r in TRACK_RE.items() if r.search(text or "")]


def load_stars():
    series = collections.defaultdict(dict)
    with gzip.open(D / "stars_daily.csv.gz", "rt", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            series[r["repo"]][dt.date.fromisoformat(r["date"])] = int(r["new_stars"])
    meta = {r["repo"]: r for r in csv.DictReader(open(D / "star_repos.csv", encoding="utf-8"))}
    return series, meta


def first_trigger(days, start, end, threshold, window=7):
    """7일 합이 threshold 이상이 된 첫 날짜와, 기간 안 최대 7일 합."""
    ds = sorted(days)
    best, first = 0, None
    for d in ds:
        if not (start <= d <= end):
            continue
        s = sum(days.get(d - dt.timedelta(days=k), 0) for k in range(window))
        best = max(best, s)
        if first is None and s >= threshold:
            first = d
    return first, best


def stars_report(start, end, thresholds=(500, 1000, 2000)):
    series, meta = load_stars()
    out = {"n_repos": len(series), "by_threshold": {}, "targets": []}
    n_weeks = ((end - start).days + 1) / 7
    for th in thresholds:
        trig = []
        for repo, days in series.items():
            first, best = first_trigger(days, start, end, th)
            if first:
                m = meta.get(repo, {})
                text = " ".join([repo, m.get("description", ""), m.get("topics", "")])
                trig.append((first, repo, best, bool(AI_RE.search(text)), m.get("source", "")))
        ai = [t for t in trig if t[3]]
        out["by_threshold"][th] = {
            "repos": len(trig), "per_week": round(len(trig) / n_weeks, 1),
            "ai_repos": len(ai), "ai_per_week": round(len(ai) / n_weeks, 1),
        }
        if th == thresholds[0]:
            out["triggers_500"] = sorted(trig)
    for repo, m in meta.items():
        if m.get("source") != "target":
            continue
        days = series.get(repo, {})
        first, best = first_trigger(days, start, end, 500)
        nz = sorted(d for d, n in days.items() if n > 0)
        peak = max(days.items(), key=lambda kv: kv[1]) if days else (None, 0)
        out["targets"].append({
            "repo": repo, "first_star_in_data": nz[0].isoformat() if nz else None,
            "first_7d_500": first.isoformat() if first else None, "max_7d": best,
            "peak_day": peak[0].isoformat() if peak[0] else None, "peak_new": peak[1],
        })
    return out


def load_hf():
    rows = []
    with gzip.open(D / "hf_daily.jsonl.gz", "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            r["d"] = dt.date.fromisoformat(r["date"])
            r["tracks"] = tracks_of((r.get("title") or "") + " " + (r.get("summary") or ""))
            rows.append(r)
    return rows


def hf_report(start, end, ds_min_upvotes=10, ai_top=5):
    rows = [r for r in load_hf() if start <= r["d"] <= end]
    by_day = collections.defaultdict(list)
    for r in rows:
        by_day[r["d"]].append(r)
    n_weeks = ((end - start).days + 1) / 7
    ds_trig, ds_in_top5, track_counts = [], 0, collections.Counter()
    ds_papers = 0
    for d, rs in sorted(by_day.items()):
        rs.sort(key=lambda r: -(r["upvotes"] or 0))
        ds = [r for r in rs if r["tracks"]]
        ds_papers += len(ds)
        for r in ds:
            for t in r["tracks"]:
                track_counts[t] += 1
        ds_in_top5 += sum(1 for r in rs[:ai_top] if r["tracks"])
        if ds and (ds[0]["upvotes"] or 0) >= ds_min_upvotes:
            ds_trig.append((d, ds[0]["arxiv_id"], ds[0]["title"], ds[0]["upvotes"], rs.index(ds[0]) + 1,
                            len(rs), "/".join(ds[0]["tracks"])))
    return {
        "days": len(by_day), "papers": len(rows), "papers_per_day": round(len(rows) / max(len(by_day), 1), 1),
        "ds_papers": ds_papers, "ds_share": round(ds_papers / max(len(rows), 1), 3),
        "track_counts": dict(track_counts.most_common()),
        "ds_in_overall_top5": ds_in_top5,
        "ds_triggers": len(ds_trig), "ds_triggers_per_week": round(len(ds_trig) / n_weeks, 1),
        "ds_trigger_list": ds_trig,
        "rows": rows,
    }


def find_papers(rows, ids):
    out = {}
    for r in rows:
        if r["arxiv_id"] in ids:
            same = sorted([x for x in rows if x["date"] == r["date"]], key=lambda x: -(x["upvotes"] or 0))
            ds = [x for x in same if x["tracks"]]
            out[r["arxiv_id"]] = {
                "title": r["title"], "date": r["date"], "upvotes": r["upvotes"],
                "rank_overall": same.index(r) + 1, "n_day": len(same),
                "rank_in_ds": (ds.index(r) + 1) if r in ds else None, "tracks": r["tracks"], "org": r["org"],
            }
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2026-06-01")
    ap.add_argument("--end", default="2026-11-30")
    a = ap.parse_args()
    s, e = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end)
    st = stars_report(s, e)
    print("== GitHub stars ==")
    print("repos with data:", st["n_repos"])
    for th, v in st["by_threshold"].items():
        print(f"  7일 {th}개 이상: {v}")
    for t in st["targets"]:
        print("  ", t)
    hf = hf_report(s, e)
    print("== Hugging Face ==")
    print({k: v for k, v in hf.items() if k not in ("rows", "ds_trigger_list")})
    for t in hf["ds_trigger_list"][:400]:
        print("  ", t)
