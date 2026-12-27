#!/usr/bin/env python3
"""Fails when a Markdown file links to a repository path that does not exist."""

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
SKIP = {"node_modules", ".venv", ".git", ".pytest_cache"}


def broken_links():
    for page in ROOT.rglob("*.md"):
        if SKIP & set(page.parts):
            continue
        for target in LINK.findall(page.read_text(encoding="utf-8")):
            path = target.split("#")[0]
            if not path or re.match(r"[a-z]+:", path):
                continue
            if not (page.parent / path).exists():
                yield f"{page.relative_to(ROOT)}: {target}"


if __name__ == "__main__":
    failures = list(broken_links())
    print("\n".join(failures) or "All relative links resolve")
    sys.exit(1 if failures else 0)
