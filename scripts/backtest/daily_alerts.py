#!/usr/bin/env python3
"""현재 신호 기준을 날짜별로 되돌려 적용해, 하루에 후보가 몇 건 뜨는지 센다.

  python3 scripts/backtest/daily_alerts.py --start 2026-06-01 --end 2026-11-30

되돌릴 수 있는 신호만 쓴다.
  hf_ai    Hugging Face 일간 목록, DS 트랙에 걸리지 않은 논문 중 그날 업보트 상위 5위
  hf_ds    같은 목록, 트랙별 그날 1위이면서 업보트 10개 이상
  star_ai  AI 관련 레포의 7일 별 증가 5,000개 이상 (처음 넘은 날)
  star_ds  DS 트랙 표현이 있는 레포의 7일 별 증가 500개 이상 (처음 넘은 날)
  org      Hugging Face에 기관 표시가 감시 목록과 일치 (기관 발표 신호의 일부만 근사)
기관 블로그, 제품 채널, 매체 보도, 학회 신호는 수집 데이터에 없어 빠진다.
업보트는 수집일까지 누적된 값이다.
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
SG = json.loads(Path("config/signals.json").read_text(encoding="utf-8"))
ORG_RE = re.compile("|".join(SG["orgs"]), re.I)
REPO_TRACKS = {k: v for k, v in CFG.get("repo_tracks", {}).items() if not k.startswith("_")}
AI_TOP_N, DS_MIN_UPVOTES = SG["hf_ai_top_n"], SG["hf_ds_min_upvotes"]
STAR_AI, STAR_DS = SG["star_ai_7d"], SG["star_ds_7d"]


def tracks_of(text):
    return [t for t, r in TRACK_RE.items() if r.search(text or "")]


def repo_key(url):
    m = re.search(r"github\.com/([^/\s]+/[^/\s#?]+)", url or "")
    return m.group(1).removesuffix(".git").lower() if m else None


def load_hf(start, end):
    by_day = collections.defaultdict(list)
    seen = set()
    with gzip.open(D / "hf_daily.jsonl.gz", "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            d = dt.date.fromisoformat(r["date"])
            if not (start <= d <= end) or (r["date"], r["arxiv_id"]) in seen:
                continue
            seen.add((r["date"], r["arxiv_id"]))
            r["_d"], r["_up"] = d, int(r.get("upvotes") or 0)
            r["_tracks"] = tracks_of(r["title"])  # 제목만 본다 (초록까지 보면 오분류가 늘어남)
            by_day[d].append(r)
    return by_day


def hf_signals(by_day):
    """(날짜, 항목 id) -> 신호 집합. 항목 id는 arXiv 번호."""
    sig = collections.defaultdict(set)
    info = {}
    for d, rows in by_day.items():
        ai = sorted([r for r in rows if not r["_tracks"]], key=lambda r: -r["_up"])
        for r in ai[:AI_TOP_N]:
            sig[(d, r["arxiv_id"])].add("hf_ai")
        for t in TRACK_RE:
            tr = sorted([r for r in rows if t in r["_tracks"]], key=lambda r: -r["_up"])
            if tr and tr[0]["_up"] >= DS_MIN_UPVOTES:
                sig[(d, tr[0]["arxiv_id"])].add("hf_ds")
        for r in rows:
            info[r["arxiv_id"]] = r
            if ORG_RE.search(r.get("org") or "") and (d, r["arxiv_id"]) in sig:
                sig[(d, r["arxiv_id"])].add("org")
    return sig, info


def star_signals(start, end):
    series = collections.defaultdict(dict)
    with gzip.open(D / "stars_daily.csv.gz", "rt", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            series[r["repo"]][dt.date.fromisoformat(r["date"])] = int(r["new_stars"])
    meta = {r["repo"]: r for r in csv.DictReader(open(D / "star_repos.csv", encoding="utf-8"))}
    out = {}
    for repo, days in series.items():
        m = meta.get(repo, {})
        text = " ".join([repo, m.get("description", ""), m.get("topics", "")])
        fixed = REPO_TRACKS.get(repo.lower())
        ds = bool(tracks_of(text)) if fixed is None else fixed != "AI"
        if fixed is None and not ds and not AI_RE.search(text):
            continue
        th = STAR_DS if ds else STAR_AI
        for d in sorted(days):
            if start <= d <= end and sum(days.get(d - dt.timedelta(days=k), 0) for k in range(7)) >= th:
                out[repo.lower()] = (d, "star_ds" if ds else "star_ai", m.get("description", ""))
                break
    return out


def build(start, end):
    by_day = load_hf(start, end)
    sig, info = hf_signals(by_day)
    stars = star_signals(start, end)
    # 후보 = 처음 신호가 뜬 날 기준으로 한 번만 센다
    cands = {}
    for (d, aid), s in sorted(sig.items()):
        c = cands.setdefault(aid, {"id": aid, "first": d, "signals": set(), "title": info[aid]["title"],
                                   "tracks": info[aid]["_tracks"], "upvotes": info[aid]["_up"],
                                   "repo": repo_key(info[aid].get("github_repo"))})
        c["signals"] |= s
    paper_by_repo = {c["repo"]: c for c in cands.values() if c["repo"]}
    for repo, (d, kind, desc) in stars.items():
        if repo in paper_by_repo:  # 논문과 레포가 같은 작품이면 합친다
            c = paper_by_repo[repo]
            c["signals"].add(kind)
            c["first"] = min(c["first"], d)
        else:
            cands["gh:" + repo] = {"id": "gh:" + repo, "first": d, "signals": {kind}, "title": repo + " — " + desc[:80],
                                   "tracks": [REPO_TRACKS[repo]] if REPO_TRACKS.get(repo, "AI") != "AI" else tracks_of(repo + " " + desc),
                                   "upvotes": 0, "repo": repo}
    return by_day, cands


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2026-06-01")
    ap.add_argument("--end", default="2026-11-30")
    ap.add_argument("--out", default=str(D / "daily_alerts.csv"))
    a = ap.parse_args()
    start, end = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end)
    by_day, cands = build(start, end)

    n_days = (end - start).days + 1
    per_day = collections.defaultdict(list)
    for c in cands.values():
        per_day[c["first"]].append(c)
    rows = []
    for i in range(n_days):
        d = start + dt.timedelta(days=i)
        cs = per_day.get(d, [])
        rows.append({
            "date": d.isoformat(), "weekday": "월화수목금토일"[d.weekday()], "hf_papers": len(by_day.get(d, [])),
            "candidates": len(cs),
            "ai": sum(1 for c in cs if not c["tracks"]), "ds": sum(1 for c in cs if c["tracks"]),
            "two_plus_signals": sum(1 for c in cs if len(c["signals"]) >= 2),
            "star": sum(1 for c in cs if c["signals"] & {"star_ai", "star_ds"}),
        })
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with open(D / "candidates.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["first_date", "id", "field", "tracks", "signals", "upvotes_at_fetch", "repo", "title"])
        for c in sorted(cands.values(), key=lambda c: (c["first"], c["id"])):
            w.writerow([c["first"], c["id"], "DS" if c["tracks"] else "AI", "|".join(c["tracks"]),
                        "|".join(sorted(c["signals"])), c["upvotes"], c["repo"] or "", c["title"]])

    def stat(key, pred=lambda r: True):
        v = sorted(r[key] for r in rows if pred(r))
        return {"days": len(v), "mean": round(sum(v) / len(v), 2), "median": v[len(v) // 2], "max": v[-1],
                "zero_days": sum(1 for x in v if x == 0)}

    weekday = lambda r: r["weekday"] in "월화수목금"
    summary = {
        "period": [a.start, a.end], "days": n_days, "candidates_total": len(cands),
        "per_week": round(len(cands) / (n_days / 7), 1),
        "by_field": dict(collections.Counter("DS" if c["tracks"] else "AI" for c in cands.values())),
        "by_signal": dict(collections.Counter(s for c in cands.values() for s in c["signals"])),
        "by_signal_count": dict(collections.Counter(len(c["signals"]) for c in cands.values())),
        "all_days": stat("candidates"), "weekdays": stat("candidates", weekday),
        "ds_per_day_weekdays": stat("ds", weekday), "two_plus_weekdays": stat("two_plus_signals", weekday),
        "days_with_any": sum(1 for r in rows if r["candidates"]),
        "days_with_ds": sum(1 for r in rows if r["ds"]),
        "days_with_two_plus": sum(1 for r in rows if r["two_plus_signals"]),
        "days_with_ds_or_two_plus": sum(1 for r in rows if r["ds"] or r["two_plus_signals"]),
        "days_with_star": sum(1 for r in rows if r["star"]),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
