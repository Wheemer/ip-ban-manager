"""Generate asn_translation_patch.json from English panel strings and overlay titles."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVERLAY_DIR = ROOT / "scripts" / "translation_overlays"
EN_PANEL = json.loads(
    (ROOT / "custom_components/ip_ban_manager/panel_translations/en.json").read_text(
        encoding="utf-8"
    )
)
EN_HA = json.loads(
    (ROOT / "custom_components/ip_ban_manager/translations/en.json").read_text(
        encoding="utf-8"
    )
)
LOCALE_STRINGS = json.loads(
    (ROOT / "scripts/asn_locale_strings.json").read_text(encoding="utf-8")
)

LOCALES = (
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

TITLE_SUBS = [
    ("Netzwerke", "ASNs"),
    ("Netzwerk", "ASN"),
    ("networks", "ASNs"),
    ("Networks", "ASNs"),
    ("réseaux", "ASNs"),
    ("Réseaux", "ASNs"),
    ("redes", "ASNs"),
    ("Redes", "ASNs"),
    ("reti", "ASN"),
    ("Reti", "ASN"),
    ("ネットワーク", "ASN"),
    ("网络", "ASN"),
    ("網路", "ASN"),
    ("сети", "ASN"),
    ("сетей", "ASN"),
    ("Сети", "ASN"),
    ("ağ", "ASN"),
    ("Ağ", "ASN"),
    ("síť", "ASN"),
    ("sítí", "ASN"),
    ("rețele", "ASN"),
    ("Rețele", "ASN"),
    ("δίκτυα", "ASN"),
    ("verkot", "ASN"),
    ("Verkot", "ASN"),
    ("netværk", "ASN"),
    ("Nettverk", "ASN"),
    ("nettverk", "ASN"),
    ("hálózat", "ASN"),
    ("Hálózat", "ASN"),
    ("xarxes", "ASN"),
    ("Xarxes", "ASN"),
    ("sieti", "ASN"),
    ("Sieti", "ASN"),
]

HINT_ALLOWED_REPLACERS = [
    (
        "blocked networks, Public Region Lock",
        "blocked networks, blocked ASNs, Public Region Lock",
    ),
    (
        "blockierte Netzwerke, Public Region Lock",
        "blockierte Netzwerke, blockierte ASNs, Public Region Lock",
    ),
    (
        "blocages de réseaux, de régions",
        "blocages de réseaux, d'ASN, de régions",
    ),
    ("Netzwerk-, Regions-", "Netzwerk-, ASN-, Regions-"),
    (
        "rede bloqueada, bloqueio de região",
        "rede bloqueada, ASN bloqueado, bloqueio de região",
    ),
    (
        "redes bloqueadas, el bloqueo regional",
        "redes bloqueadas, ASN bloqueados, el bloqueo regional",
    ),
    (
        "reti bloccate, il blocco regionale",
        "reti bloccate, ASN bloccati, il blocco regionale",
    ),
    (
        "geblokkeerde netwerken, regioblocking",
        "geblokkeerde netwerken, geblokkeerde ASN, regioblocking",
    ),
    (
        "ブロックされたネットワーク",
        "ブロックされたネットワークとブロックされたASN",
    ),
    ("被阻止的网络", "被阻止的网络和被阻止的 ASN"),
    ("被阻擋的網路", "被阻擋的網路與被阻擋的 ASN"),
    ("차단된 네트워크", "차단된 네트워크 및 차단된 ASN"),
]


def asn_title(network_title: str) -> str:
    """Derive a localized blocked-ASN section title from the network title."""
    title = network_title
    for old, new in TITLE_SUBS:
        if old in title:
            return title.replace(old, new, 1)
    if "ASN" in title:
        return title
    return f"{title} (ASN)"


def main() -> None:
    """Generate scripts/asn_translation_patch.json from overlay files."""
    patch: dict[str, object] = {}
    for lang in LOCALES:
        overlay = json.loads((OVERLAY_DIR / f"{lang}.json").read_text(encoding="utf-8"))
        panel = overlay.get("panel", {})
        bn = panel.get("blocked_networks", {})
        title = asn_title(bn.get("title", "Blocked ASNs"))
        allowed = panel.get("allowed_ips", {})
        hint = allowed.get("hint", EN_PANEL["allowed_ips"]["hint"])
        for old, new in HINT_ALLOWED_REPLACERS:
            if old in hint:
                hint = hint.replace(old, new, 1)
                break
        else:
            if "ASN" not in hint and "asn" not in hint.lower():
                if "default-deny" in hint:
                    hint = hint.replace(
                        " and default-deny", ", blocked ASNs, and default-deny"
                    )
                elif "refus par défaut" in hint:
                    hint = hint.replace(
                        " et le refus par défaut",
                        ", les ASN bloqués et le refus par défaut",
                    )
        strings = LOCALE_STRINGS[lang]
        patch[lang] = {
            "exceptions": {"invalid_asn": {"message": strings["invalid_asn"]}},
            "entity": {"sensor": {"blocked_asns": {"name": title}}},
            "panel": {
                "blocked_asns": {
                    "title": title,
                    "hint": strings["blocked_asns_hint"],
                    "placeholder": strings["blocked_asns_placeholder"],
                },
                "geoip": {
                    "asn_installed": strings["geoip_asn_installed"],
                    "asn_not_installed": strings["geoip_asn_not_installed"],
                    "auto_update_hint": strings["geoip_auto_update_hint"],
                },
                "allowed_ips": {"hint": hint},
            },
        }
    out = ROOT / "scripts" / "asn_translation_patch.json"
    out.write_text(
        json.dumps(patch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"wrote {out} ({len(patch)} locales)")


if __name__ == "__main__":
    main()
