"""Config-entry option helpers for IP Ban Manager."""

from __future__ import annotations

from typing import Any

from homeassistant.components.http.ban import KEY_BAN_MANAGER, KEY_LOGIN_THRESHOLD
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .const import (
    ALLOWED_REGION_ANYWHERE,
    ALLOWED_REGION_COUNTRY,
    ALLOWED_REGION_MODES,
    ALLOWED_REGION_SUBDIVISION,
    CONF_ACTIVITY_HISTORY_HOURS,
    CONF_ALLOWED_IPS,
    CONF_ALLOWED_REGION_COUNTRY,
    CONF_ALLOWED_REGION_MODE,
    CONF_ALLOWED_REGION_SUBDIVISION,
    CONF_ALLOWLISTED_LOGIN_NOTIFICATIONS_ENABLED,
    CONF_ALLOWLISTED_LOGINS_CAN_BAN,
    CONF_AUTO_BAN_ENABLED,
    CONF_BAN_NOTIFICATIONS_ENABLED,
    CONF_BLOCKED_ASNS,
    CONF_BLOCKED_NETWORKS,
    CONF_BLOCKED_REQUEST_LOGGING_ENABLED,
    CONF_CALLBACK_ROUTE_PROTECTION_ENABLED,
    CONF_DEFAULT_DENY_ENABLED,
    CONF_GEOIP_ENABLED,
    CONF_IP_ADDRESSES,
    CONF_LOGIN_ATTEMPTS_THRESHOLD,
    CONF_REGIONAL_LOGIN_THRESHOLDS,
    CONF_SIDEBAR_PANEL_ENABLED,
    DEFAULT_ALLOWED_REGION_COUNTRY,
    DEFAULT_ALLOWED_REGION_MODE,
    DEFAULT_ALLOWED_REGION_SUBDIVISION,
    DEFAULT_LOGIN_ATTEMPTS_THRESHOLD,
    MAX_LOGIN_ATTEMPTS_THRESHOLD,
    MAX_REGIONAL_LOGIN_THRESHOLDS,
)
from .ip_utils import is_allowlist_hostname, parse_allowlist_network
from .metrics import mark_config_write
from .storage_keys import KEY_CONFIG_ENTRY, IPNetwork

DEFAULT_SIDEBAR_PANEL_ENABLED = True
DEFAULT_ACTIVITY_HISTORY_HOURS = 24
MAX_ACTIVITY_HISTORY_HOURS = 168


def normalize_activity_history_hours(value: object) -> int:
    """Require a bounded whole-hour history retention value."""
    if isinstance(value, bool):
        raise HomeAssistantError(
            "History retention must be a whole number of hours (1-168)."
        )
    if isinstance(value, float):
        if not value.is_integer():
            raise HomeAssistantError(
                "History retention must be a whole number of hours (1-168)."
            )
        hours = int(value)
    else:
        text = str(value).strip()
        if not text.isascii() or not text.isdigit():
            raise HomeAssistantError(
                "History retention must be a whole number of hours (1-168)."
            )
        hours = int(text)
    if not 1 <= hours <= MAX_ACTIVITY_HISTORY_HOURS:
        raise HomeAssistantError("History retention must be between 1 and 168 hours.")
    return hours


def entry_activity_history_hours(entry: ConfigEntry | None) -> int:
    """Return bounded retention, retaining the existing default for old entries."""
    if entry is None:
        return DEFAULT_ACTIVITY_HISTORY_HOURS
    try:
        return normalize_activity_history_hours(
            entry.options.get(
                CONF_ACTIVITY_HISTORY_HOURS,
                entry.data.get(
                    CONF_ACTIVITY_HISTORY_HOURS, DEFAULT_ACTIVITY_HISTORY_HOURS
                ),
            )
        )
    except HomeAssistantError:
        return DEFAULT_ACTIVITY_HISTORY_HOURS


def parse_allowlist(ip_addresses: list[str]) -> tuple[IPNetwork, ...]:
    """Parse configured IP addresses and networks."""
    return tuple(
        parse_allowlist_network(ip)
        for ip in ip_addresses
        if not is_allowlist_hostname(ip)
    )


def parse_blocked_networks(networks: list[str]) -> tuple[IPNetwork, ...]:
    """Parse configured blocked networks."""
    return tuple(parse_allowlist_network(network) for network in networks)


def entry_ip_addresses(entry: ConfigEntry) -> list[str]:
    """Return the configured allowlist for a config entry."""
    return entry.options.get(
        CONF_IP_ADDRESSES,
        entry.options.get(CONF_ALLOWED_IPS, entry.data.get(CONF_IP_ADDRESSES, [])),
    )


def entry_blocked_networks(entry: ConfigEntry) -> list[str]:
    """Return configured blocked network strings for a config entry."""
    return entry.options.get(
        CONF_BLOCKED_NETWORKS,
        entry.data.get(CONF_BLOCKED_NETWORKS, []),
    )


def entry_blocked_asns(entry: ConfigEntry) -> list[str]:
    """Return configured blocked ASN strings for a config entry."""
    return entry.options.get(
        CONF_BLOCKED_ASNS,
        entry.data.get(CONF_BLOCKED_ASNS, []),
    )


def entry_default_deny_enabled(entry: ConfigEntry) -> bool:
    """Return whether addresses outside the allowlist should be blocked."""
    return bool(
        entry.options.get(
            CONF_DEFAULT_DENY_ENABLED,
            entry.data.get(CONF_DEFAULT_DENY_ENABLED, False),
        )
    )


def native_ip_banning_enabled(hass: HomeAssistant) -> bool:
    """Return whether Home Assistant loaded its native IP ban manager."""
    return hass.http is not None and KEY_BAN_MANAGER in hass.http.app


def entry_auto_ban_enabled(entry: ConfigEntry) -> bool:
    """Return whether automatic IP bans should be active when HA supports them."""
    return bool(
        entry.options.get(
            CONF_AUTO_BAN_ENABLED,
            entry.data.get(CONF_AUTO_BAN_ENABLED, True),
        )
    )


def entry_ban_notifications_enabled(entry: ConfigEntry) -> bool:
    """Return whether automatic IP ban/login notifications should remain."""
    return bool(
        entry.options.get(
            CONF_BAN_NOTIFICATIONS_ENABLED,
            entry.data.get(CONF_BAN_NOTIFICATIONS_ENABLED, True),
        )
    )


def entry_blocked_request_logging_enabled(entry: ConfigEntry) -> bool:
    """Return whether blocked HTTP requests should be logged for diagnostics."""
    return bool(
        entry.options.get(
            CONF_BLOCKED_REQUEST_LOGGING_ENABLED,
            entry.data.get(CONF_BLOCKED_REQUEST_LOGGING_ENABLED, False),
        )
    )


def entry_callback_route_protection_enabled(entry: ConfigEntry) -> bool:
    """Return whether managed rules should protect HA callback routes."""
    return bool(
        entry.options.get(
            CONF_CALLBACK_ROUTE_PROTECTION_ENABLED,
            entry.data.get(CONF_CALLBACK_ROUTE_PROTECTION_ENABLED, True),
        )
    )


def entry_allowlisted_login_notifications_enabled(entry: ConfigEntry) -> bool:
    """Return whether allowlisted failed logins should notify immediately."""
    return bool(
        entry.options.get(
            CONF_ALLOWLISTED_LOGIN_NOTIFICATIONS_ENABLED,
            entry.data.get(CONF_ALLOWLISTED_LOGIN_NOTIFICATIONS_ENABLED, True),
        )
    )


def entry_allowlisted_logins_can_ban(entry: ConfigEntry) -> bool:
    """Return whether failed logins from allowlisted sources can become exact bans."""
    return bool(
        entry.options.get(
            CONF_ALLOWLISTED_LOGINS_CAN_BAN,
            entry.data.get(CONF_ALLOWLISTED_LOGINS_CAN_BAN, False),
        )
    )


def entry_sidebar_panel_enabled(entry: ConfigEntry) -> bool:
    """Return whether the IP Ban Manager sidebar panel should be registered."""
    return bool(
        entry.options.get(
            CONF_SIDEBAR_PANEL_ENABLED,
            entry.data.get(CONF_SIDEBAR_PANEL_ENABLED, DEFAULT_SIDEBAR_PANEL_ENABLED),
        )
    )


def entry_geoip_enabled(entry: ConfigEntry) -> bool:
    """Return whether local GeoIP labels should be shown when a database exists."""
    return bool(
        entry.options.get(
            CONF_GEOIP_ENABLED,
            entry.data.get(CONF_GEOIP_ENABLED, False),
        )
    )


def normalize_allowed_region_mode(value: object) -> str:
    """Return a supported GeoIP access-control mode."""
    mode = str(value or DEFAULT_ALLOWED_REGION_MODE).strip().lower()
    return mode if mode in ALLOWED_REGION_MODES else ALLOWED_REGION_ANYWHERE


def normalize_allowed_region_code(value: object) -> str:
    """Return a normalized GeoIP country or subdivision code."""
    return str(value or "").strip().upper()


def normalize_allowed_region_subdivision_code(value: object, country_code: str) -> str:
    """Return a normalized ISO 3166-2 subdivision code."""
    subdivision = normalize_allowed_region_code(value)
    country = normalize_allowed_region_code(country_code)
    if not subdivision or not country:
        return subdivision
    if "-" in subdivision:
        return subdivision
    return f"{country}-{subdivision}"


def _valid_region_code(value: str) -> bool:
    """Return whether a GeoIP region code is plausibly ISO-shaped."""
    return bool(value) and value.replace("-", "").isalnum()


def coerce_allowed_region_options(options: dict[object, object]) -> dict[str, str]:
    """Parse and validate GeoIP allowed-region options."""
    mode = normalize_allowed_region_mode(
        options.get(CONF_ALLOWED_REGION_MODE, ALLOWED_REGION_ANYWHERE)
    )
    country = normalize_allowed_region_code(
        options.get(CONF_ALLOWED_REGION_COUNTRY, "")
    )
    subdivision = normalize_allowed_region_subdivision_code(
        options.get(CONF_ALLOWED_REGION_SUBDIVISION, ""),
        country,
    )

    if mode in (ALLOWED_REGION_COUNTRY, ALLOWED_REGION_SUBDIVISION):
        if len(country) != 2 or not country.isalpha():
            raise HomeAssistantError(
                "Allowed region country must be an ISO code like CA."
            )

    if mode == ALLOWED_REGION_SUBDIVISION:
        if not subdivision.startswith(f"{country}-") or not _valid_region_code(
            subdivision
        ):
            raise HomeAssistantError(
                "Allowed region province/state must be an ISO code like CA-NL."
            )

    return {
        CONF_ALLOWED_REGION_MODE: mode,
        CONF_ALLOWED_REGION_COUNTRY: country,
        CONF_ALLOWED_REGION_SUBDIVISION: subdivision,
    }


def entry_allowed_region_mode(entry: ConfigEntry) -> str:
    """Return the configured GeoIP access-control mode."""
    return normalize_allowed_region_mode(
        entry.options.get(
            CONF_ALLOWED_REGION_MODE,
            entry.data.get(CONF_ALLOWED_REGION_MODE, DEFAULT_ALLOWED_REGION_MODE),
        )
    )


def entry_allowed_region_country(entry: ConfigEntry) -> str:
    """Return the configured allowed GeoIP country code."""
    return normalize_allowed_region_code(
        entry.options.get(
            CONF_ALLOWED_REGION_COUNTRY,
            entry.data.get(CONF_ALLOWED_REGION_COUNTRY, DEFAULT_ALLOWED_REGION_COUNTRY),
        )
    )


def entry_allowed_region_subdivision(entry: ConfigEntry) -> str:
    """Return the configured allowed GeoIP subdivision code."""
    return normalize_allowed_region_subdivision_code(
        entry.options.get(
            CONF_ALLOWED_REGION_SUBDIVISION,
            entry.data.get(
                CONF_ALLOWED_REGION_SUBDIVISION,
                DEFAULT_ALLOWED_REGION_SUBDIVISION,
            ),
        ),
        entry_allowed_region_country(entry),
    )


def allowlisted_logins_can_ban(hass: HomeAssistant) -> bool:
    """Return whether the current entry allows exact bans inside the allowlist."""
    entry = hass.http.app.get(KEY_CONFIG_ENTRY)
    return entry_allowlisted_logins_can_ban(entry) if entry else False


def current_login_threshold(hass: HomeAssistant) -> int:
    """Return Home Assistant's current live login-attempt threshold."""
    if hass.http is None:
        return DEFAULT_LOGIN_ATTEMPTS_THRESHOLD
    return normalize_login_attempts_threshold(
        hass.http.app.get(KEY_LOGIN_THRESHOLD, DEFAULT_LOGIN_ATTEMPTS_THRESHOLD)
    )


def normalize_login_attempts_threshold(value: Any) -> int:
    """Return a login-attempt threshold inside the supported backend range."""
    try:
        if isinstance(value, bool) or (
            isinstance(value, float) and not value.is_integer()
        ):
            raise ValueError
        threshold = int(value)
    except (TypeError, ValueError, OverflowError) as err:
        raise HomeAssistantError(
            "Login attempts threshold must be a whole number."
        ) from err
    return min(MAX_LOGIN_ATTEMPTS_THRESHOLD, max(0, threshold))


def entry_requires_geoip(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Return whether configured access or retry rules require location data."""
    from .region_rules import entry_public_region_settings

    return bool(
        entry_allowed_region_mode(entry) != ALLOWED_REGION_ANYWHERE
        or entry_regional_login_thresholds(entry)
        or entry_public_region_settings(hass, entry)["public_region_enabled"]
    )


def normalize_regional_login_thresholds(value: object) -> dict[str, int]:
    """Return validated ISO country/subdivision threshold overrides."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise HomeAssistantError("Regional login thresholds must be a JSON object.")
    if len(value) > MAX_REGIONAL_LOGIN_THRESHOLDS:
        raise HomeAssistantError(
            f"No more than {MAX_REGIONAL_LOGIN_THRESHOLDS} regional thresholds are allowed."
        )

    normalized: dict[str, int] = {}
    for raw_region, raw_threshold in value.items():
        region = normalize_allowed_region_code(raw_region)
        parts = region.split("-", 1)
        valid_country = len(parts[0]) == 2 and parts[0].isalpha()
        valid_subdivision = (
            len(parts) == 2
            and bool(parts[1])
            and len(parts[1]) <= 6
            and parts[1].isalnum()
        )
        if not valid_country or (len(parts) == 2 and not valid_subdivision):
            raise HomeAssistantError(
                "Regional threshold codes must look like CA or CA-NL."
            )
        try:
            normalized[region] = normalize_login_attempts_threshold(raw_threshold)
        except (TypeError, ValueError) as err:
            raise HomeAssistantError(
                f"Regional threshold for {region} must be a number."
            ) from err

    return dict(sorted(normalized.items()))


def entry_regional_login_thresholds(entry: ConfigEntry) -> dict[str, int]:
    """Return configured per-country and per-subdivision thresholds."""
    return normalize_regional_login_thresholds(
        entry.options.get(
            CONF_REGIONAL_LOGIN_THRESHOLDS,
            entry.data.get(CONF_REGIONAL_LOGIN_THRESHOLDS, {}),
        )
    )


def entry_login_threshold(entry: ConfigEntry, hass: HomeAssistant) -> int:
    """Return the configured login-attempt threshold for a config entry."""
    return normalize_login_attempts_threshold(
        entry.options.get(
            CONF_LOGIN_ATTEMPTS_THRESHOLD,
            entry.data.get(
                CONF_LOGIN_ATTEMPTS_THRESHOLD, current_login_threshold(hass)
            ),
        )
    )


def effective_login_threshold(entry: ConfigEntry, hass: HomeAssistant) -> int:
    """Return the live threshold to apply to Home Assistant."""
    if not entry_auto_ban_enabled(entry):
        return 0
    return entry_login_threshold(entry, hass)


def update_entry_options(hass: HomeAssistant, **updates: object) -> ConfigEntry:
    """Persist config-entry options without dropping unrelated settings."""
    entry = hass.http.app[KEY_CONFIG_ENTRY]
    options = {**entry.options, **updates}
    if options == entry.options:
        return entry

    hass.config_entries.async_update_entry(entry, options=options)
    mark_config_write(hass)
    return entry
