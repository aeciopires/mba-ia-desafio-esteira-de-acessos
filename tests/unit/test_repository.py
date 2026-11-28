"""Delivery rules checked on the repository itself (evaluator step 12)."""

import re
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE_COMMIT = "9acdff9"


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def test_adk_pinned_exactly_in_series_2():
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
    adk = [d for d in deps if d.startswith("google-adk")]
    assert len(adk) == 1
    match = re.fullmatch(r"google-adk==(\d+)\.(\d+)\.(\d+)", adk[0])
    assert match, adk[0]
    major, minor, _ = map(int, match.groups())
    assert major == 2 and minor >= 2


def test_protected_folders_unchanged():
    if git("cat-file", "-e", BASE_COMMIT).returncode != 0:
        return  # shallow clone without the base commit
    diff = git("diff", "--stat", BASE_COMMIT, "--", "dados", "nimbus", "testes")
    assert diff.stdout.strip() == "", diff.stdout
    untracked = git("ls-files", "--others", "--exclude-standard", "--", "dados", "nimbus", "testes")
    assert untracked.stdout.strip() == ""


def test_solution_does_not_import_nimbus():
    for path in (ROOT / "access_pipeline").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(from|import)\s+nimbus\b", text, re.MULTILINE), path


def test_directory_file_is_not_read_by_the_solution():
    for path in (ROOT / "access_pipeline").rglob("*.py"):
        assert "diretorio.json" not in path.read_text(encoding="utf-8"), path


def test_no_secrets_versioned():
    tracked = git("ls-files").stdout.split()
    assert ".env" not in tracked
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    for line in example.splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            name, _, value = line.partition("=")
            assert value.strip() == "", f"{name} tem valor no .env.example"
    assert "GOOGLE_API_KEY=" in example


def test_version_file_matches_pyproject_and_package():
    from access_pipeline import __version__

    version = (ROOT / "VERSION").read_text().strip()
    assert version == __version__
    assert tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"] == version
