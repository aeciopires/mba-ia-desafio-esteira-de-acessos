"""scripts/toc.py: idempotent, plugin-compatible markers, includes the # title."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("toc", ROOT / "scripts" / "toc.py")
toc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(toc)

DOC = """# Título do documento

Introdução.

## Seção um

```bash
# isto é código, não título
```

### Detalhe técnico: `make up`

## Seção um

# Outro título
"""


def test_inserts_toc_after_title_with_hash_entry():
    out = toc.render(DOC)
    assert out.count("<!-- TOC -->") == 2
    assert "<!-- /TOC -->" not in out
    assert "- [Título do documento](#título-do-documento)" in out
    assert "  - [Seção um](#seção-um)" in out
    assert "  - [Seção um](#seção-um-1)" in out
    assert "    - [Detalhe técnico: `make up`](#detalhe-técnico-make-up)" in out
    assert "isto-é-código" not in out
    assert out.index("<!-- TOC -->") > out.index("# Título do documento")


def test_idempotent():
    once = toc.render(DOC)
    assert toc.render(once) == once
    assert toc.render(toc.render(once)) == once


def test_existing_block_is_replaced_not_duplicated():
    once = toc.render(DOC)
    changed = once.replace("## Seção um\n\n```", "## Seção nova\n\n```", 1)
    updated = toc.render(changed)
    assert updated.count("<!-- TOC -->") == 2
    assert "(#seção-nova)" in updated


def test_task_md_is_already_up_to_date():
    content = (ROOT / "TASK.md").read_text(encoding="utf-8")
    assert toc.render(content) == content
