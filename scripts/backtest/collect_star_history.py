#!/usr/bin/env python3
"""GitHub star history API로 레포별 일별 별 증가량을 받아 저장한다. 표준 라이브러리만 쓴다.

대상은 두 가지다.
  1) config/backtest_repos.txt 에 적은 레포 (후보 작품의 공식 저장소)
  2) --discover 를 주면, 기간 안에 만들어지고 지금 별이 많은 레포 (Search API)
기간 전에 만들어져 뒤늦게 급증한 레포는 2)로 찾지 못한다.
"""
import argparse
import csv
import datetime as dt
import gzip
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.github.com"


def gh(path, params=None):
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10",
         "User-Agent": "ds-paper-study-backtest"}
    if os.environ.get("GH_TOKEN"):
        h["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:
            return json.load(r), r.status, dict(r.headers)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:300]
        return {"error": body}, e.code, dict(e.headers)
    except Exception as e:  # noqa: BLE001
        return {"error": repr(e)}, 0, {}


def weeks_to_days(weeks):
    """[{week, total, days[7]}] -> [(date, 그날 새로 붙은 별)]. week는 주의 첫날(일요일) 유닉스 시각."""
    out = []
    for w in weeks:
        start = dt.datetime.fromtimestamp(int(w["week"]), dt.timezone.utc).date()
        for i, n in enumerate(w.get("days") or []):
            out.append((start + dt.timedelta(days=i), int(n)))
    return sorted(out)


def star_history(repo, since):
    weeks, status = [], 200
    for page in range(1, 9):  # 30주 x 8쪽 = 약 4.6년
        data, status, _ = gh(f"/repos/{repo}/stargazers/history", {"per_page": 30, "page": page})
        if status != 200 or not isinstance(data, list):
            return weeks, status, (data.get("error") if isinstance(data, dict) else "unexpected")
        weeks += data
        if len(data) < 30:
            break
        oldest = min(int(w["week"]) for w in data)
        if dt.datetime.fromtimestamp(oldest, dt.timezone.utc).date() < since:
            break
        time.sleep(0.3)
    return weeks, 200, ""


def discover(start, end, min_stars, step_days=10):
    found, d = {}, start
    while d <= end:
        e = min(d + dt.timedelta(days=step_days - 1), end)
        for page in range(1, 11):
            q = f"created:{d.isoformat()}..{e.isoformat()} stars:>={min_stars}"
            data, status, _ = gh("/search/repositories",
                                 {"q": q, "sort": "stars", "order": "desc", "per_page": 100, "page": page})
            time.sleep(2.5)  # 검색 API는 분당 30회
            if status != 200:
                print("search failed", status, q, str(data)[:200])
                break
            items = data.get("items", [])
            for it in items:
                found[it["full_name"]] = {
                    "repo": it["full_name"], "created_at": it["created_at"],
                    "stars_now": it["stargazers_count"], "language": it.get("language") or "",
                    "topics": " ".join(it.get("topics") or []),
                    "description": (it.get("description") or "").replace("\n", " ")[:300],
                }
            if len(items) < 100:
                break
            if page == 10:
                print("search window truncated at 1000 results:", q)
        d = e + dt.timedelta(days=1)
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--repos", default="config/backtest_repos.txt")
    ap.add_argument("--discover", action="store_true")
    ap.add_argument("--min-stars", type=int, default=2000)
    ap.add_argument("--max-repos", type=int, default=700)
    ap.add_argument("--out", default="data/backtest")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    start, end = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end)
    since = start - dt.timedelta(days=14)

    targets = [l.split("#")[0].strip() for l in Path(a.repos).read_text(encoding="utf-8").splitlines()]
    targets = [t for t in targets if t]
    meta = {t: {"repo": t, "source": "target"} for t in targets}
    if a.discover:
        for name, m in sorted(discover(start, end, a.min_stars).items(), key=lambda kv: -kv[1]["stars_now"]):
            meta.setdefault(name, {**m, "source": "search"})
    order = list(meta)[: a.max_repos]
    print(f"targets={len(targets)} total={len(meta)} to_fetch={len(order)}")

    fetched_at = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    sample_saved = False
    with gzip.open(out / "stars_daily.csv.gz", "wt", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["repo", "date", "new_stars"])
        for i, repo in enumerate(order):
            if i % 50 == 0:
                rl, _, _ = gh("/rate_limit")
                remaining = (rl.get("resources", {}).get("core", {}) or {}).get("remaining", 0)
                print(f"[{i}/{len(order)}] core remaining={remaining}")
                if remaining and remaining < 30:
                    print("rate limit 근접, 중단")
                    for r in order[i:]:
                        meta[r]["status"] = "skipped_rate_limit"
                    break
            weeks, status, err = star_history(repo, since)
            meta[repo]["status"] = str(status)
            meta[repo]["error"] = err[:200] if err else ""
            if weeks and not sample_saved:
                (out / "stars_sample_raw.json").write_text(json.dumps(weeks[:3], indent=1), encoding="utf-8")
                sample_saved = True
            days = [(d, n) for d, n in weeks_to_days(weeks) if d >= since]
            meta[repo]["stars_in_window"] = sum(n for d, n in days if start <= d <= end)
            for d, n in days:
                w.writerow([repo, d.isoformat(), n])
            time.sleep(0.2)

    cols = ["repo", "source", "status", "error", "stars_in_window", "stars_now", "created_at",
            "language", "topics", "description"]
    with open(out / "star_repos.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for m in meta.values():
            w.writerow({**m, "fetched_at": fetched_at})
    ok = sum(1 for m in meta.values() if m.get("status") == "200")
    print(f"done ok={ok} of {len(order)} fetched_at={fetched_at}")


if __name__ == "__main__":
    main()
