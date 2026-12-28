#!/usr/bin/env python3
"""최근 며칠의 후보를 신호 수 순으로 정리해 보여 준다. 이미 발행한 항목은 뺀다.

  python3 scripts/weekly/candidates.py --days 7          # 지난 7일
  python3 scripts/weekly/candidates.py --days 28 --json  # 4주치, JSON
"""
import argparse
import collections
import datetime as dt
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def read_jsonl(folder):
    rows = []
    for p in sorted((ROOT / folder).glob("*.jsonl")):
        rows += [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--until", default=dt.datetime.now(dt.timezone.utc).date().isoformat())
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    until = dt.date.fromisoformat(a.until)
    since = until - dt.timedelta(days=a.days)
    pub = ROOT / "data/published.jsonl"
    done = {json.loads(l)["id"] for l in pub.read_text(encoding="utf-8").splitlines() if l.strip()} if pub.exists() else set()
    items = collections.OrderedDict()
    for e in read_jsonl("data/candidates"):
        if e["id"] in done:
            continue
        it = items.setdefault(e["id"], {"id": e["id"], "title": e["title"], "field": e["field"], "tracks": e.get("tracks", []),
                                        "signals": {}, "first": e["date"], "url": e.get("url"), "repo": e.get("repo"), "org": e.get("org")})
        it["signals"][e["signal"]] = {k: e[k] for k in ("date", "list_date", "upvotes", "rank", "n_in_list", "new_7d") if k in e}
        if e["field"] == "DS":
            it["field"], it["tracks"] = "DS", e.get("tracks") or it["tracks"]
    recent = [it for it in items.values() if any(since < dt.date.fromisoformat(s["date"]) <= until for s in it["signals"].values())]
    recent.sort(key=lambda it: (it["field"] != "DS", -len(it["signals"]),
                                -max((s.get("upvotes") or 0) for s in it["signals"].values())))
    if a.json:
        print(json.dumps(recent, ensure_ascii=False, indent=1))
        return
    print(f"{since + dt.timedelta(days=1)} ~ {until} 후보 {len(recent)}건 (DS {sum(1 for i in recent if i['field'] == 'DS')}건)")
    for it in recent:
        sig = ", ".join(f"{k}({v.get('upvotes', v.get('new_7d', ''))})" for k, v in it["signals"].items())
        print(f"[{it['field']}] {len(it['signals'])}신호  {it['title'][:80]}  | {'·'.join(it['tracks'])} | {sig} | {it['url']}")


if __name__ == "__main__":
    main()
