#!/usr/bin/env python3
"""Keeps code references in the Markdown docs pointing at code that exists.

A code reference is a Markdown link whose text ends with `› symbol` and whose
target has a line anchor, for example:

    [engine.py › compute_access_plan](access_pipeline/policy/engine.py#L98)

For each one, this script finds the line where `symbol` is defined in the target
file (`def symbol`, `async def symbol`, `class symbol` or `SYMBOL =`) and fixes
the `#L` anchor. With --check it only reports, and exits 1 when a reference is
stale or the symbol/file no longer exists. Also checks plain relative links.

Usage: python scripts/doc_refs.py [--check] [FILES...]
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXCLUDED_DIRS = {".git", ".venv", "var", "dados", "nimbus", "testes", ".pytest_cache", ".ruff_cache", ".mermaid-out", "node_modules"}
CODE_REF = re.compile(r"\[([^\]]*?)›\s*`?([A-Za-z_][\w.]*)`?\]\(([^)#\s]+)#L(\d+)\)")
LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)\)")


sys.path.insert(0, str(Path(__file__).resolve().parent))
from toc import headings, slugify, split_toc  # noqa: E402


def anchors_of(md: Path) -> set[str]:
    lines = md.read_text(encoding="utf-8").split("\n")
    seen: dict[str, int] = {}
    result = set()
    for _, text in headings(lines, split_toc(lines)):
        slug = slugify(text)
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        result.add(f"{slug}-{count}" if count else slug)
    return result


def definition_line(path: Path, symbol: str) -> int | None:
    name = symbol.split(".")[-1]
    pattern = re.compile(rf"^\s*(?:(?:async\s+)?def|class)\s+{re.escape(name)}\b|^\s*{re.escape(name)}\s*[:=]")
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if pattern.search(line):
            return number
    return None


def process(md: Path, check: bool) -> list[str]:
    problems: list[str] = []
    content = md.read_text(encoding="utf-8")

    def fix(match: re.Match) -> str:
        symbol, target, line = match.group(2), match.group(3), int(match.group(4))
        path = (md.parent / target).resolve()
        if not path.exists():
            problems.append(f"{md.relative_to(ROOT)}: arquivo inexistente em referência: {target}")
            return match.group(0)
        actual = definition_line(path, symbol)
        if actual is None:
            problems.append(f"{md.relative_to(ROOT)}: símbolo `{symbol}` não existe em {target}")
            return match.group(0)
        if actual != line:
            problems.append(f"{md.relative_to(ROOT)}: `{symbol}` mudou de L{line} para L{actual} em {target}")
        return match.group(0).replace(f"#L{line})", f"#L{actual})")

    updated = CODE_REF.sub(fix, content)

    in_code = False
    for raw in updated.splitlines():
        if raw.lstrip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        for target in LINK.findall(re.sub(r"`[^`]*`", "", raw)):
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            file_part, _, anchor = target.partition("#")
            path = (md.parent / file_part) if file_part else md
            if not path.exists():
                problems.append(f"{md.relative_to(ROOT)}: link quebrado: {target}")
            elif anchor and path.suffix == ".md" and anchor not in anchors_of(path):
                problems.append(f"{md.relative_to(ROOT)}: âncora inexistente: {target}")

    if not check and updated != content:
        md.write_text(updated, encoding="utf-8")
    return problems


def default_files() -> list[Path]:
    return [p for p in sorted(ROOT.rglob("*.md")) if not any(part in EXCLUDED_DIRS for part in p.relative_to(ROOT).parts)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("files", nargs="*", type=Path)
    args = parser.parse_args(argv)
    problems: list[str] = []
    for md in [p.resolve() for p in args.files] or default_files():
        problems.extend(process(md, args.check))
    if args.check:
        blocking = problems
    else:  # after fixing, only missing files/symbols and broken links remain errors
        blocking = [p for p in problems if "mudou de" not in p]
        for p in problems:
            if "mudou de" in p:
                print("corrigido: " + p)
    for p in blocking:
        print("[ERRO] " + p, file=sys.stderr)
    if blocking:
        print("Rode `make doc-refs` para corrigir as linhas; símbolos/arquivos inexistentes exigem editar o texto.", file=sys.stderr)
        return 1
    print("[OK] referências de código e links da documentação válidos")
    return 0


if __name__ == "__main__":
    sys.exit(main())
