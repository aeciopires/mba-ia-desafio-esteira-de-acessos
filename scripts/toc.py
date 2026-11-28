#!/usr/bin/env python3
"""Idempotent Table of Contents generator for Markdown files.

- The TOC lives between two identical `<!-- TOC -->` markers (compatible with
  Markdown TOC plugins; `<!-- /TOC -->` is NOT used because it conflicts with them).
- Lists every heading level, including the `#` title, like the plugins do.
- Re-running never duplicates the TOC: an existing block is replaced in place;
  a missing block is inserted right after the first `#` heading.
- Anchors follow GitHub: lowercase, accents kept, punctuation dropped, spaces
  become hyphens, repeated headings get -1, -2...
- Headings inside fenced code blocks are ignored.

Usage:
    python scripts/toc.py [--check] [FILES...]   # default: every tracked-style .md in the repo
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

MARKER = "<!-- TOC -->"
ROOT = Path(__file__).resolve().parent.parent
EXCLUDED_DIRS = {".git", ".venv", "node_modules", "var", "dados", "nimbus", "testes", ".pytest_cache", ".ruff_cache", ".mermaid-out"}
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")


def slugify(text: str) -> str:
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)  # links/images -> their text
    text = re.sub(r"<[^>]+>", "", text)  # inline HTML
    text = text.strip().lower()
    text = "".join(c for c in text if c.isalnum() or c in " -_")
    return text.replace(" ", "-")


def display(text: str) -> str:
    return re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text).strip()


def split_toc(lines: list[str]) -> tuple[int | None, int | None]:
    """Indexes of the opening and closing markers, if a TOC block exists."""
    marks = [i for i, line in enumerate(lines) if line.strip() == MARKER]
    if len(marks) >= 2:
        return marks[0], marks[1]
    return None, None


def headings(lines: list[str], skip: tuple[int | None, int | None]) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    in_code = False
    start, end = skip
    for index, line in enumerate(lines):
        if start is not None and end is not None and start <= index <= end:
            continue
        if FENCE.match(line):
            in_code = not in_code
            continue
        if in_code:
            continue
        match = HEADING.match(line)
        if match:
            found.append((len(match.group(1)), match.group(2)))
    return found


def build_toc(items: list[tuple[int, str]]) -> list[str]:
    seen: dict[str, int] = {}
    min_level = min((level for level, _ in items), default=1)
    out = [MARKER, ""]
    for level, text in items:
        anchor = slugify(text)
        count = seen.get(anchor, 0)
        seen[anchor] = count + 1
        if count:
            anchor = f"{anchor}-{count}"
        out.append(f"{'  ' * (level - min_level)}- [{display(text)}](#{anchor})")
    out.extend(["", MARKER])
    return out


def render(content: str) -> str:
    lines = content.split("\n")
    start, end = split_toc(lines)
    items = headings(lines, (start, end))
    if not items:
        return content
    toc = build_toc(items)
    if start is not None and end is not None:
        new_lines = lines[:start] + toc + lines[end + 1 :]
    else:
        title = next((i for i, line in enumerate(lines) if HEADING.match(line)), None)
        insert_at = 0 if title is None else title + 1
        new_lines = lines[:insert_at] + [""] + toc + lines[insert_at:]
    result = "\n".join(new_lines)
    # Normalize blank lines around the block so repeated runs are byte-identical.
    result = re.sub(r"\n{3,}" + re.escape(MARKER), "\n\n" + MARKER, result)
    result = re.sub(re.escape(MARKER) + r"\n{3,}", MARKER + "\n\n", result)
    return result


def default_files() -> list[Path]:
    files = []
    for path in sorted(ROOT.rglob("*.md")):
        if any(part in EXCLUDED_DIRS for part in path.relative_to(ROOT).parts):
            continue
        files.append(path)
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="only report files whose TOC is missing or outdated")
    parser.add_argument("files", nargs="*", type=Path)
    args = parser.parse_args(argv)
    files = args.files or default_files()
    outdated = []
    for path in files:
        if not path.exists():
            print(f"[ERRO] arquivo não encontrado: {path}", file=sys.stderr)
            return 2
        content = path.read_text(encoding="utf-8")
        updated = render(content)
        if updated != content:
            outdated.append(path)
            if not args.check:
                path.write_text(updated, encoding="utf-8")
    for path in outdated:
        rel = path.relative_to(ROOT) if path.is_absolute() and ROOT in path.parents else path
        print(("[ERRO] TOC desatualizado: " if args.check else "TOC atualizado: ") + str(rel))
    if args.check and outdated:
        print("Rode `make toc` para corrigir.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
