#!/usr/bin/env python3
"""매일 한 번, 그날의 신호 값을 저장하고 새로 뜬 후보를 기록한다. 표준 라이브러리만 쓴다.

  python3 scripts/collect/daily.py            # 오늘(UTC) 기준
  python3 scripts/collect/daily.py --date 2026-12-28 --max-repos 50

남기는 파일
  data/daily/YYYY-MM-DD.json     그날 본 값. 최근 7일 Hugging Face 목록의 업보트·순위, 추적 레포의 별 증가량
  data/papers/YYYY-MM.jsonl      처음 본 논문의 제목·초록·기관·레포 (한 번만 적음)
  data/candidates/YYYY-MM.jsonl  신호가 처음 뜬 기록. (항목, 신호)마다 한 줄

업보트와 별 수는 계속 바뀌므로 수집한 날의 값을 그대로 남긴다.
기관 블로그, 제품 채널, 매체 보도, 학회 신호는 여기서 모으지 않는다 (월요일 선별 단계에서 확인).
"""
import argparse
import collections
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backtest"))
from collect_hf_daily import fetch as hf_fetch, flatten as hf_flatten  # noqa: E402
from collect_star_history import gh, weeks_to_days  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TR = json.loads((ROOT / "config/tracks.json").read_text(encoding="utf-8"))
SG = json.loads((ROOT / "config/signals.json").read_text(encoding="utf-8"))
TRACK_RE = {t: re.compile("|".join(p), re.I) for t, p in TR["tracks"].items()}
AI_RE = re.compile("|".join(TR["ai_repo_keywords"]), re.I)
ORG_RE = re.compile("|".join(SG["orgs"]), re.I)
REPO_TRACKS = {k: v for k, v in TR.get("repo_tracks", {}).items() if not k.startswith("_")}


def tracks_of(text):
    return [t for t, r in TRACK_RE.items() if r.search(text or "")]


def repo_key(url):
    m = re.search(r"github\.com/([^/\s]+/[^/\s#?]+)", url or "")
    return m.group(1).removesuffix(".git").lower() if m else None


def read_jsonl(folder):
    rows = []
    for p in sorted((ROOT / folder).glob("*.jsonl")):
        rows += [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    return rows


def append_jsonl(folder, day, rows):
    if not rows:
        return
    p = ROOT / folder / f"{day.isoformat()[:7]}.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def collect_hf(day, fetched_at):
    """최근 7일 목록을 다시 받아, 날짜별 순위를 지금 업보트로 매긴다."""
    lists, errors = {}, []
    for k in range(7):
        d = (day - dt.timedelta(days=k)).isoformat()
        items, err = hf_fetch(d)
        if isinstance(items, list):
            lists[d] = hf_flatten(d, items, fetched_at)
        else:
            errors.append(f"{d}: {err}")
        time.sleep(1.0)
    return lists, errors


def discover(day):
    since = (day - dt.timedelta(days=SG["discover_created_within_days"])).isoformat()
    found = {}
    for page in range(1, 6):
        q = f"created:>={since} stars:>={SG['discover_min_stars']}"
        data, status, _ = gh("/search/repositories", {"q": q, "sort": "stars", "order": "desc", "per_page": 100, "page": page})
        time.sleep(2.5)
        if status != 200:
            print("search failed", status, str(data)[:200])
            break
        for it in data.get("items", []):
            found[it["full_name"].lower()] = {
                "stars_now": it["stargazers_count"], "created_at": it["created_at"][:10],
                "topics": " ".join(it.get("topics") or []),
                "description": (it.get("description") or "").replace("\n", " ")[:300],
            }
        if len(data.get("items", [])) < 100:
            break
    return found


def star_window(repo, day):
    """최근 14일의 일별 증가량과 7일 합."""
    data, status, _ = gh(f"/repos/{repo}/stargazers/history", {"per_page": 3, "page": 1})
    if status != 200 or not isinstance(data, list):
        return None, status
    days = {d: n for d, n in weeks_to_days(data) if day - dt.timedelta(days=13) <= d <= day}
    new_7d = sum(n for d, n in days.items() if d > day - dt.timedelta(days=7))
    return {"new_7d": new_7d, "days": {d.isoformat(): n for d, n in sorted(days.items()) if n}}, 200


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=dt.datetime.now(dt.timezone.utc).date().isoformat())
    ap.add_argument("--max-repos", type=int, default=900)
    ap.add_argument("--no-discover", action="store_true")
    a = ap.parse_args()
    day = dt.date.fromisoformat(a.date)
    fetched_at = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    log = {"date": day.isoformat(), "fetched_at": fetched_at, "errors": []}

    # 1. Hugging Face
    lists, errs = collect_hf(day, fetched_at)
    log["errors"] += errs
    known = {p["arxiv_id"] for p in read_jsonl("data/papers")}
    new_papers, paper = [], {}
    for d, rows in sorted(lists.items()):
        for r in rows:
            r["tracks"] = tracks_of(r["title"])
            paper[r["arxiv_id"]] = r
            if r["arxiv_id"] not in known:
                known.add(r["arxiv_id"])
                new_papers.append({k: r[k] for k in ("arxiv_id", "date", "title", "summary", "org", "github_repo", "published_at", "tracks")})
    append_jsonl("data/papers", day, new_papers)

    # 2. 별 증가량: 계보 레포 + 최근 목록 논문의 레포 + 새로 뜬 레포
    watch = [l.split("#")[0].strip().lower() for l in (ROOT / "config/watch_repos.txt").read_text(encoding="utf-8").splitlines()]
    meta = collections.OrderedDict((r, {"source": "watch"}) for r in watch if r)
    paper_repo = {}
    for r in paper.values():
        k = repo_key(r.get("github_repo"))
        if k:
            paper_repo[k] = r["arxiv_id"]
            meta.setdefault(k, {"source": "paper"})
    if not a.no_discover:
        for k, m in discover(day).items():
            meta.setdefault(k, {"source": "search"}).update(m)
    stars = {}
    for i, repo in enumerate(list(meta)[: a.max_repos]):
        w, status = star_window(repo, day)
        if w is None:
            if status in (403, 429):
                log["errors"].append(f"star history stopped at {i}: HTTP {status}")
                break
            continue
        m = meta[repo]
        text = " ".join([repo, m.get("description", ""), m.get("topics", "")])
        fixed = REPO_TRACKS.get(repo)
        tr = ([fixed] if fixed and fixed != "AI" else []) or tracks_of(text)
        if not tr and repo in paper_repo:
            tr = paper[paper_repo[repo]]["tracks"]
        is_ai = bool(fixed == "AI" or repo in paper_repo or AI_RE.search(text))
        stars[repo] = {**w, "source": m["source"], "tracks": tr, "ai": is_ai,
                       "stars_now": m.get("stars_now"), "description": m.get("description", "")}
        time.sleep(0.15)

    # 3. 새로 뜬 신호
    fired = {(e["id"], e["signal"]) for e in read_jsonl("data/candidates")}
    events = []

    def fire(id_, signal, **kw):
        if (id_, signal) not in fired:
            fired.add((id_, signal))
            events.append({"date": day.isoformat(), "id": id_, "signal": signal, **kw})

    for d, rows in sorted(lists.items()):
        def ev(r, signal, rank):
            fire(r["arxiv_id"], signal, kind="paper", title=r["title"], field="DS" if r["tracks"] else "AI",
                 tracks=r["tracks"], list_date=d, upvotes=r["upvotes"] or 0, rank=rank, n_in_list=len(rows),
                 org=r.get("org"), repo=repo_key(r.get("github_repo")), url=f"https://huggingface.co/papers/{r['arxiv_id']}")
        ai = sorted([r for r in rows if not r["tracks"]], key=lambda r: -(r["upvotes"] or 0))
        for i, r in enumerate(ai[: SG["hf_ai_top_n"]], 1):
            ev(r, "hf_ai", i)
        for t in TRACK_RE:
            tr = sorted([r for r in rows if t in r["tracks"]], key=lambda r: -(r["upvotes"] or 0))
            if tr and (tr[0]["upvotes"] or 0) >= SG["hf_ds_min_upvotes"]:
                ev(tr[0], "hf_ds", 1)
        for r in rows:
            if ORG_RE.search(r.get("org") or ""):
                ev(r, "org_hf", r["rank_in_day"])
    for repo, s in stars.items():
        ds = bool(s["tracks"])
        if (ds and s["new_7d"] >= SG["star_ds_7d"]) or (not ds and s["ai"] and s["new_7d"] >= SG["star_ai_7d"]):
            pid = paper_repo.get(repo)
            fire(pid or "gh:" + repo, "star_ds" if ds else "star_ai", kind="paper" if pid else "repo",
                 title=paper[pid]["title"] if pid else repo, field="DS" if ds else "AI", tracks=s["tracks"],
                 new_7d=s["new_7d"], repo=repo, description=s["description"], url=f"https://github.com/{repo}")
    append_jsonl("data/candidates", day, events)

    # 4. 그날 본 값
    snap = {
        **log,
        "hf": {d: [{"id": r["arxiv_id"], "upvotes": r["upvotes"] or 0, "rank": r["rank_in_day"], "comments": r["num_comments"]}
                   for r in rows] for d, rows in sorted(lists.items())},
        # 일별 값은 계보 레포와 7일 증가 50개 이상인 레포만 남긴다 (파일 크기)
        "stars": {k: {x: v[x] for x in (("new_7d", "days", "source", "stars_now") if v["source"] == "watch" or v["new_7d"] >= 50
                                        else ("new_7d", "source")) if v[x] is not None}
                  for k, v in sorted(stars.items())},
        "new_events": len(events),
    }
    out = ROOT / "data/daily" / f"{day.isoformat()}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(snap, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"date={day} hf_lists={len(lists)} hf_papers={sum(len(v) for v in lists.values())} new_papers={len(new_papers)} "
          f"repos={len(stars)} events={len(events)} errors={len(log['errors'])}")
    for e in log["errors"]:
        print("  error:", e)
    for e in events:
        print(" ", e["signal"], e["field"], e["title"][:70])


if __name__ == "__main__":
    main()
