"""Copy link_certificate strings from panel en.json into every panel locale."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PANEL_DIR = ROOT / "custom_components" / "ip_ban_manager" / "panel_translations"
EN = json.loads((PANEL_DIR / "en.json").read_text(encoding="utf-8"))
BLOCK = EN.get("link_certificate")
if not isinstance(BLOCK, dict):
    raise SystemExit("panel_translations/en.json missing link_certificate")

for path in sorted(PANEL_DIR.glob("*.json")):
    if path.name == "en.json":
        continue
    locale = json.loads(path.read_text(encoding="utf-8"))
    locale["link_certificate"] = json.loads(json.dumps(BLOCK))
    path.write_text(
        json.dumps(locale, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"updated {path.name}")
