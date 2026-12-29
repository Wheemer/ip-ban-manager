"""Validated public-region lists with a read-only legacy migration path."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .const import (
    ALLOWED_REGION_ANYWHERE,
    ALLOWED_REGION_COUNTRY,
    CONF_PUBLIC_REGION_ENABLED,
    CONF_PUBLIC_REGION_RULES,
    MAX_REGIONAL_LOGIN_THRESHOLDS,
)
from .entry_helpers import (
    entry_allowed_region_country,
    entry_allowed_region_mode,
    entry_allowed_region_subdivision,
    entry_login_threshold,
    entry_regional_login_thresholds,
    normalize_regional_login_thresholds,
)


@lru_cache(maxsize=1)
def _iso_region_codes() -> frozenset[str]:
    """Read the bundled ISO registry once, from an executor rather than the event loop."""
    try:
        data = json.loads(
            (Path(__file__).parent / "data" / "iso3166.json").read_text(
                encoding="utf-8"
            )
        )
        return frozenset([*data["countries"], *data["subdivisions"]])
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise HomeAssistantError(
            "The ISO region registry could not be loaded. No regions were changed."
        ) from err


def normalize_service_regions(value: object) -> list[str]:
    """Validate the entire automation input against assigned ISO country/subdivision codes."""
    if not isinstance(value, list) or len(value) > MAX_REGIONAL_LOGIN_THRESHOLDS:
        raise HomeAssistantError(
            f"Regions must be a list of at most {MAX_REGIONAL_LOGIN_THRESHOLDS} ISO codes."
        )
    valid = _iso_region_codes()
    result = []
    for raw in value:
        if (
            not isinstance(raw, str)
            or not raw.isascii()
            or (code := raw.strip().upper()) not in valid
        ):
            raise HomeAssistantError(
                "Use assigned ISO region codes such as NL, DE, or CA-NL. No regions were changed."
            )
        if code in result:
            raise HomeAssistantError("Duplicate region codes are not allowed.")
        result.append(code)
    return result


def merge_service_regions(
    settings: dict[str, Any], codes: list[str], mode: str, default_threshold: int
) -> dict[str, Any]:
    """Keep thresholds and the enabled flag while refusing ambiguous country/subdivision lists."""
    previous = settings[CONF_PUBLIC_REGION_RULES]
    if mode == "replace":
        rules = {code: previous.get(code, default_threshold) for code in codes}
    elif mode == "add":
        rules = {
            **previous,
            **{code: previous.get(code, default_threshold) for code in codes},
        }
    elif mode == "remove":
        rules = {
            code: threshold for code, threshold in previous.items() if code not in codes
        }
    else:
        raise HomeAssistantError("Region mode must be replace, add, or remove.")
    for code in rules:
        if "-" in code and code.split("-", 1)[0] in rules:
            raise HomeAssistantError(
                "A country and its subdivisions cannot both be listed. "
                "Use replace to select the intended regions together."
            )
    return normalize_public_region_settings(settings[CONF_PUBLIC_REGION_ENABLED], rules)


def normalize_public_region_settings(enabled: object, rules: object) -> dict[str, Any]:
    """Reject invalid counts and empty enabled lists before any mutation."""
    if type(enabled) is not bool:
        raise HomeAssistantError("Public Region Lock enabled must be true or false.")
    if not isinstance(rules, dict) or any(
        type(value) is not int or not 0 <= value <= 100 for value in rules.values()
    ):
        raise HomeAssistantError(
            "Region thresholds must be whole numbers from 0 to 100."
        )
    if any(not isinstance(key, str) or not key.isascii() for key in rules):
        raise HomeAssistantError("Use ISO region codes such as CA or CA-NL.")
    normalized = normalize_regional_login_thresholds(rules)
    if len(normalized) != len(rules):
        raise HomeAssistantError("Duplicate region codes are not allowed.")
    if enabled and not normalized:
        raise HomeAssistantError(
            "Add at least one region before enabling Public Region Lock."
        )
    return {CONF_PUBLIC_REGION_ENABLED: enabled, CONF_PUBLIC_REGION_RULES: normalized}


def has_public_region_settings(entry: ConfigEntry) -> bool:
    """Identify entries that use the new list format."""
    return (
        CONF_PUBLIC_REGION_RULES in entry.options
        or CONF_PUBLIC_REGION_RULES in entry.data
    )


def entry_public_region_settings(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Keep the old access boundary when displaying a legacy single-region rule."""
    if has_public_region_settings(entry):
        return normalize_public_region_settings(
            entry.options.get(
                CONF_PUBLIC_REGION_ENABLED,
                entry.data.get(CONF_PUBLIC_REGION_ENABLED, False),
            ),
            entry.options.get(
                CONF_PUBLIC_REGION_RULES, entry.data.get(CONF_PUBLIC_REGION_RULES, {})
            ),
        )
    mode = entry_allowed_region_mode(entry)
    country = entry_allowed_region_country(entry)
    return legacy_public_region_settings(
        mode,
        country,
        entry_allowed_region_subdivision(entry),
        entry_regional_login_thresholds(entry),
        entry_login_threshold(entry, hass),
    )


def legacy_public_region_settings(
    mode: str, country: str, subdivision: str, thresholds: dict[str, int], default: int
) -> dict[str, Any]:
    """Convert one old access boundary without widening it."""
    code = country if mode == ALLOWED_REGION_COUNTRY else subdivision
    rules = {}
    if mode != ALLOWED_REGION_ANYWHERE and code:
        rules[code] = thresholds.get(code, thresholds.get(country, default))
        # Keep narrower overrides without allowing any additional country.
        if mode == ALLOWED_REGION_COUNTRY:
            rules.update(
                {
                    key: value
                    for key, value in thresholds.items()
                    if key.startswith(country + "-")
                }
            )
    elif mode == ALLOWED_REGION_ANYWHERE:
        rules = thresholds
    return normalize_public_region_settings(mode != ALLOWED_REGION_ANYWHERE, rules)
