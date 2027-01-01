"""Classify diffs for GitHub Actions: skip docs-only, fast-path locale work, else full runtime."""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Iterable
from pathlib import PurePosixPath

_ROOT_DOCS = frozenset(
    {
        "README.md",
        "CHANGELOG.md",
        "RELEASES.md",
        "SECURITY.md",
        "CONTRIBUTING.md",
        "CODE_OF_CONDUCT.md",
        "LICENSE",
    }
)
_IMAGES = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"})
_LOCALE_FILES = frozenset(
    {
        "custom_components/ip_ban_manager/strings.json",
        "scripts/build_translations.py",
        "scripts/extract_translation_overlays.py",
        "scripts/split_panel_translations.py",
        "scripts/asn_locale_strings.json",
        "scripts/asn_translation_patch.json",
        "scripts/ban_file_health_translations.json",
    }
)
_LOCALE_TESTS = frozenset(
    {
        "tests/ip_ban_manager/test_locale_parity.py",
        "tests/ip_ban_manager/test_i18n.py",
    }
)


def documentation_only(paths: Iterable[str]) -> bool:
    """Recognize only documentation paths; empty or uncertain changes run tests."""
    changed = list(paths)
    if not changed:
        return False
    for value in changed:
        path = PurePosixPath(value)
        if path.is_absolute() or ".." in path.parts:
            return False
        if value in _ROOT_DOCS:
            continue
        if (
            len(path.parts) > 1
            and path.parts[0] == "docs"
            and path.suffix.lower() == ".md"
        ):
            continue
        if path.parts[:2] == ("docs", "images") and path.suffix.lower() in _IMAGES:
            continue
        return False
    return True


def _is_locale_path(value: str, path: PurePosixPath) -> bool:
    if value in _LOCALE_FILES or value in _LOCALE_TESTS:
        return True
    if value.startswith("custom_components/ip_ban_manager/translations/"):
        return True
    if value.startswith("custom_components/ip_ban_manager/panel_translations/"):
        return True
    if value.startswith("scripts/translation_overlays/"):
        return True
    if path.parts and path.parts[0] == "scripts":
        name = path.name
        if "translation" in value:
            return True
        if name.startswith(("apply_asn", "generate_asn", "sync_link_cert")):
            return True
    return False


def locale_only(paths: Iterable[str]) -> bool:
    """Recognize translation overlay and locale JSON changes that need a narrow test set."""
    changed = list(paths)
    if not changed:
        return False
    for value in changed:
        path = PurePosixPath(value)
        if path.is_absolute() or ".." in path.parts:
            return False
        if _is_locale_path(value, path):
            continue
        return False
    return True


def _git_changed_paths(event: str, base: str, head: str) -> list[str] | None:
    """Return changed paths, or None when history is missing and the full suite must run."""
    if event not in {"pull_request", "push"}:
        return None
    if any(
        not re.fullmatch(r"[0-9a-f]{40,64}", sha) or not sha.strip("0")
        for sha in (base, head)
    ):
        return None
    try:
        result = subprocess.run(
            ["git", "diff", "--no-renames", "--name-only", "-z", base, head, "--"],
            check=True,
            capture_output=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return [path for path in os.fsdecode(result.stdout).split("\0") if path]


def runtime_required(event: str, base: str, head: str) -> bool:
    """Run tests by default, including schedules, missing history, and renames."""
    paths = _git_changed_paths(event, base, head)
    if paths is None:
        return True
    return not documentation_only(paths)


def change_profile(event: str, base: str, head: str) -> str:
    """Return docs, locale, or full for pytest/cjs selection in CI."""
    paths = _git_changed_paths(event, base, head)
    if paths is None:
        return "full"
    if documentation_only(paths):
        return "docs"
    if locale_only(paths):
        return "locale"
    return "full"


def main() -> None:
    """Emit GitHub Actions outputs; unknown inputs cannot skip runtime checks."""
    event = os.getenv("GITHUB_EVENT_NAME", "")
    base = os.getenv("CI_BASE_SHA", "")
    head = os.getenv("CI_HEAD_SHA", "")
    required = runtime_required(event, base, head)
    profile = change_profile(event, base, head)
    print(f"runtime={str(required).lower()}")
    print(f"test_profile={profile}")


if __name__ == "__main__":
    main()
