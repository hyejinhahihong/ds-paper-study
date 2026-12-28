#!/usr/bin/env python3
"""HTML 파일의 태그 짝과 내부 링크를 확인한다.  python3 scripts/check_html.py docs"""
import sys
from html.parser import HTMLParser
from pathlib import Path

VOID = {"meta", "link", "br", "line", "rect", "path", "img", "hr", "circle", "input"}


class Check(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.errors, self.links, self.ids = [], [], [], set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        if tag not in VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"line {self.getpos()[0]}: </{tag}> 짝이 맞지 않음")
        else:
            self.stack.pop()


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "docs")
    bad = 0
    for f in sorted(root.rglob("*.html")):
        c = Check()
        c.feed(f.read_text(encoding="utf-8"))
        errs = c.errors + [f"닫히지 않은 태그 <{t}>" for t in c.stack]
        for href in c.links:
            if href.startswith(("http://", "https://", "mailto:")):
                continue
            path, _, frag = href.partition("#")
            target = (f.parent / path).resolve() if path else f
            if target.is_dir():
                target = target / "index.html"
            if not target.exists():
                errs.append(f"없는 파일로 가는 링크 {href}")
            elif frag and not path and frag not in c.ids:
                errs.append(f"없는 위치로 가는 링크 #{frag}")
        print(("FAIL " if errs else "ok   ") + str(f))
        for e in errs:
            print("   ", e)
        bad += bool(errs)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
