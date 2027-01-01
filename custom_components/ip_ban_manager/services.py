"""Home Assistant service registration for IP Ban Manager."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from functools import wraps
from typing import Any

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.http import current_request
from homeassistant.helpers.service import async_register_admin_service
from voluptuous.schema_builder import Optional as vol_optional
from voluptuous.validators import In, Length

from .audit import mutation_source, record_geoip_updated
from .backup import async_export_config, async_import_config
from .ban_ops import (async_add_ip_ban, async_remove_all_ip_bans,
                      async_remove_ip_ban)
from .configuration_transaction import configuration_transaction
from .const import (ATTR_ASN, ATTR_CONFIRM, ATTR_IP_ADDRESS, ATTR_NETWORK,
                    CONF_PUBLIC_REGION_ENABLED, CONF_PUBLIC_REGION_RULES,
                    DOMAIN, EVENT_PUBLIC_REGION_LOCK_REGIONS_UPDATED,
                    MAX_REGIONAL_LOGIN_THRESHOLDS,
                    SERVICE_ADD_ALLOWLIST_NETWORK, SERVICE_ADD_BLOCKED_ASN,
                    SERVICE_ADD_BLOCKED_NETWORK, SERVICE_ADD_IP_BAN,
                    SERVICE_EXPORT_CONFIG, SERVICE_IMPORT_CONFIG,
                    SERVICE_REMOVE_ALL_IP_BANS,
                    SERVICE_REMOVE_ALLOWLIST_NETWORK,
                    SERVICE_REMOVE_BLOCKED_ASN, SERVICE_REMOVE_BLOCKED_NETWORK,
                    SERVICE_REMOVE_IP_BAN, SERVICE_UPDATE_GEOIP,
                    SOURCE_SERVICE)
from .entry_helpers import entry_login_threshold
from .geoip import async_download_geoip_database
from .live_settings import async_require_saved_settings
from .network_policy import (async_add_allowlist_network,
                             async_add_blocked_asn, async_add_blocked_network,
                             async_remove_allowlist_network,
                             async_remove_blocked_asn,
                             async_remove_blocked_network)
from .region_rules import (entry_public_region_settings, merge_service_regions,
                           normalize_service_regions)
from .runtime_lifecycle import runtime_operation
from .storage_keys import KEY_CONFIG_ENTRY

IP_ADDRESS_SCHEMA = vol.Schema({vol.Required(ATTR_IP_ADDRESS): cv.string})
NETWORK_SCHEMA = vol.Schema({vol.Required(ATTR_NETWORK): cv.string})
ASN_SCHEMA = vol.Schema({vol.Required(ATTR_ASN): cv.string})
SERVICE_SET_PUBLIC_REGION_LOCK = "set_public_region_lock"
PUBLIC_REGION_LOCK_SCHEMA = vol.Schema({vol.Required("enabled"): cv.boolean})
SERVICE_SET_PUBLIC_REGION_LOCK_REGIONS = "set_public_region_lock_regions"
PUBLIC_REGION_LOCK_REGIONS_SCHEMA = vol.Schema(
    {
        vol.Required("regions"): vol.All(
            list, [cv.string], Length(max=MAX_REGIONAL_LOGIN_THRESHOLDS)
        ),
        vol_optional("mode", default="replace"): In(("replace", "add", "remove")),
    }
)
REMOVE_ALL_IP_BANS_SCHEMA = vol.Schema(
    {vol.Required(ATTR_CONFIRM, default=False): cv.boolean}
)

REGISTERED_SERVICES = (
    SERVICE_ADD_IP_BAN,
    SERVICE_REMOVE_IP_BAN,
    SERVICE_REMOVE_ALL_IP_BANS,
    SERVICE_ADD_ALLOWLIST_NETWORK,
    SERVICE_REMOVE_ALLOWLIST_NETWORK,
    SERVICE_ADD_BLOCKED_ASN,
    SERVICE_ADD_BLOCKED_NETWORK,
    SERVICE_REMOVE_BLOCKED_ASN,
    SERVICE_REMOVE_BLOCKED_NETWORK,
    SERVICE_EXPORT_CONFIG,
    SERVICE_IMPORT_CONFIG,
    SERVICE_UPDATE_GEOIP,
    SERVICE_SET_PUBLIC_REGION_LOCK,
    SERVICE_SET_PUBLIC_REGION_LOCK_REGIONS,
)


def _region_status(hass: HomeAssistant) -> dict[str, Any]:
    """Return the saved lock flag, ISO regions, and retry thresholds."""
    settings = entry_public_region_settings(hass, hass.http.app[KEY_CONFIG_ENTRY])
    rules = dict(sorted(settings[CONF_PUBLIC_REGION_RULES].items()))
    return {
        "enabled": settings[CONF_PUBLIC_REGION_ENABLED],
        "regions": list(rules),
        "rules": rules,
    }


def register_services(hass: HomeAssistant) -> None:  # noqa: D202
    """Register live ban and allowlist management services."""

    def owned(
        handler: Callable[[ServiceCall], Coroutine[Any, Any, Any]],
    ) -> Callable[[ServiceCall], Coroutine[Any, Any, Any]]:
        @wraps(handler)
        async def run(call: ServiceCall) -> Any:
            async with runtime_operation(hass):
                result = await handler(call)
                await async_require_saved_settings(hass)
                return result

        return run

    @owned
    async def add_ip_ban(call: ServiceCall) -> None:
        with mutation_source(SOURCE_SERVICE):
            await async_add_ip_ban(hass, call.data[ATTR_IP_ADDRESS])

    @owned
    async def remove_ip_ban(call: ServiceCall) -> None:
        await async_remove_ip_ban(hass, call.data[ATTR_IP_ADDRESS])

    @owned
    async def remove_all_ip_bans(call: ServiceCall) -> None:
        if not call.data[ATTR_CONFIRM]:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="clear_all_ip_bans_confirmation_required",
            )
        await async_remove_all_ip_bans(hass)

    @owned
    async def add_allowlist_network(call: ServiceCall) -> None:
        await async_add_allowlist_network(hass, call.data[ATTR_NETWORK])

    @owned
    async def remove_allowlist_network(call: ServiceCall) -> None:
        await async_remove_allowlist_network(hass, call.data[ATTR_NETWORK])

    @owned
    async def add_blocked_network(call: ServiceCall) -> None:
        await async_add_blocked_network(hass, call.data[ATTR_NETWORK])

    @owned
    async def remove_blocked_network(call: ServiceCall) -> None:
        await async_remove_blocked_network(hass, call.data[ATTR_NETWORK])

    @owned
    async def add_blocked_asn(call: ServiceCall) -> None:
        await async_add_blocked_asn(hass, call.data[ATTR_ASN])

    @owned
    async def remove_blocked_asn(call: ServiceCall) -> None:
        await async_remove_blocked_asn(hass, call.data[ATTR_ASN])

    @owned
    async def export_config(call: ServiceCall) -> None:
        await async_export_config(hass)

    @owned
    async def import_config(call: ServiceCall) -> None:
        await async_import_config(hass)

    @owned
    async def update_geoip(call: ServiceCall) -> None:
        await async_download_geoip_database(hass)
        record_geoip_updated(hass, SOURCE_SERVICE)

    @owned
    async def set_public_region_lock(call: ServiceCall) -> dict[str, Any]:
        from .panel import async_panel_set_options

        previous = _region_status(hass)
        with mutation_source(SOURCE_SERVICE):
            await async_panel_set_options(
                hass,
                {"public_region_enabled": call.data["enabled"], "confirmed": True},
            )
        status = _region_status(hass)
        status["changed"] = status["enabled"] != previous["enabled"]
        return status

    @owned
    async def set_public_region_lock_regions(call: ServiceCall) -> dict[str, Any]:
        from .panel import _async_panel_set_options

        codes = await hass.async_add_executor_job(
            normalize_service_regions, call.data["regions"]
        )
        mode = call.data["mode"]
        request = current_request.get()
        client_address = (
            request.remote if request is not None and call.context.user_id else None
        )
        with mutation_source(SOURCE_SERVICE):
            async with configuration_transaction(hass):
                entry = hass.http.app[KEY_CONFIG_ENTRY]
                previous = entry_public_region_settings(hass, entry)
                updated = merge_service_regions(
                    previous, codes, mode, entry_login_threshold(entry, hass)
                )
                changed = updated != previous
                if changed:
                    await _async_panel_set_options(
                        hass,
                        {**updated, "confirmed": True},
                        client_address=client_address,
                    )
        hass.bus.async_fire(
            EVENT_PUBLIC_REGION_LOCK_REGIONS_UPDATED,
            {
                "regions": sorted(updated["public_region_rules"]),
                "enabled": updated["public_region_enabled"],
                "mode": mode,
                "changed": changed,
                "source": SOURCE_SERVICE,
            },
            context=call.context,
        )
        status = _region_status(hass)
        status["mode"] = mode
        status["changed"] = changed
        return status

    async_register_admin_service(
        hass, DOMAIN, SERVICE_ADD_IP_BAN, add_ip_ban, schema=IP_ADDRESS_SCHEMA
    )
    async_register_admin_service(
        hass, DOMAIN, SERVICE_REMOVE_IP_BAN, remove_ip_ban, schema=IP_ADDRESS_SCHEMA
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_REMOVE_ALL_IP_BANS,
        remove_all_ip_bans,
        schema=REMOVE_ALL_IP_BANS_SCHEMA,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_ADD_ALLOWLIST_NETWORK,
        add_allowlist_network,
        schema=NETWORK_SCHEMA,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_REMOVE_ALLOWLIST_NETWORK,
        remove_allowlist_network,
        schema=NETWORK_SCHEMA,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_ADD_BLOCKED_NETWORK,
        add_blocked_network,
        schema=NETWORK_SCHEMA,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_REMOVE_BLOCKED_NETWORK,
        remove_blocked_network,
        schema=NETWORK_SCHEMA,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_ADD_BLOCKED_ASN,
        add_blocked_asn,
        schema=ASN_SCHEMA,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_REMOVE_BLOCKED_ASN,
        remove_blocked_asn,
        schema=ASN_SCHEMA,
    )
    async_register_admin_service(hass, DOMAIN, SERVICE_EXPORT_CONFIG, export_config)
    async_register_admin_service(hass, DOMAIN, SERVICE_IMPORT_CONFIG, import_config)
    async_register_admin_service(hass, DOMAIN, SERVICE_UPDATE_GEOIP, update_geoip)
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_SET_PUBLIC_REGION_LOCK,
        set_public_region_lock,
        schema=PUBLIC_REGION_LOCK_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_SET_PUBLIC_REGION_LOCK_REGIONS,
        set_public_region_lock_regions,
        schema=PUBLIC_REGION_LOCK_REGIONS_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
