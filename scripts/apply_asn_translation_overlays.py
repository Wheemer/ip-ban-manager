"""Merge blocked-ASN overlay strings into every translation overlay and rebuild locales."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OVERLAY_DIR = ROOT / "scripts" / "translation_overlays"
PATCH_PATH = ROOT / "scripts" / "asn_translation_patch.json"

SUPPORTED = (
    "de",
    "fr",
    "nl",
    "es",
    "it",
    "pl",
    "pt",
    "pt-BR",
    "sv",
    "cs",
    "ru",
    "uk",
    "tr",
    "zh-Hans",
    "zh-Hant",
    "ja",
    "ko",
    "nb",
    "da",
    "fi",
    "ca",
    "hu",
    "sk",
    "ro",
    "el",
)


def deep_merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of base with overlay merged recursively."""
    result = copy.deepcopy(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def main() -> int:
    """Apply ASN translation patch files and rebuild locale JSON."""
    patch = json.loads(PATCH_PATH.read_text(encoding="utf-8"))
    for language in SUPPORTED:
        if language not in patch:
            print(f"missing patch for {language}", file=sys.stderr)
            return 1
        path = OVERLAY_DIR / f"{language}.json"
        overlay = json.loads(path.read_text(encoding="utf-8"))
        overlay = deep_merge(overlay, patch[language])
        path.write_text(
            json.dumps(overlay, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    subprocess.check_call(
        [sys.executable, str(ROOT / "scripts" / "build_translations.py")]
    )
    # Keep translations/en.json aligned with strings.json for new exception + entity keys.
    strings = json.loads(
        (ROOT / "custom_components" / "ip_ban_manager" / "strings.json").read_text(
            encoding="utf-8"
        )
    )
    en_ha = json.loads(
        (
            ROOT / "custom_components" / "ip_ban_manager" / "translations" / "en.json"
        ).read_text(encoding="utf-8")
    )
    en_ha["exceptions"] = strings["exceptions"]
    en_ha.setdefault("entity", {}).setdefault("sensor", {}).update(
        strings.get("entity", {}).get("sensor", {})
    )
    (
        ROOT / "custom_components" / "ip_ban_manager" / "translations" / "en.json"
    ).write_text(
        json.dumps(en_ha, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    subprocess.check_call(
        [sys.executable, str(ROOT / "scripts" / "build_translations.py")]
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
