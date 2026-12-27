"""Identify certificate enrollments from normal Companion app traffic."""

from collections.abc import Callable

from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.http import current_request

from .const import CONF_NPM
from .npm_device_registry import NPM_DEVICE_SERIAL, rename_npm_device
from .npm_mtls import KEY_NPM_MTLS, npm_request_has_verified_client


def companion_name_observer(
    hass: HomeAssistant, entry: ConfigEntry
) -> Callable[[], None]:
    """Observe verified Companion requests without changing their outcome."""
    cache_key = "ip_ban_manager_companion_name_observer"
    existing = hass.data.get(cache_key)
    if existing is not None:
        return existing
    seen: dict[tuple[str, str], str] = {}
    registrations: dict[str, str] = {}
    dirty = True

    @callback
    def changed(_change: ConfigEntryChange, registration: ConfigEntry) -> None:
        nonlocal dirty
        if registration.domain == "mobile_app":
            dirty = True

    async def save(serial: str, setup_id: str, name: str, key: tuple[str, str]) -> None:
        try:
            if not await hass.async_add_executor_job(
                rename_npm_device, hass.config.config_dir, setup_id, serial, name
            ):
                seen.pop(key, None)
        except OSError:
            seen.pop(key, None)

    def observe() -> None:
        nonlocal dirty
        request = current_request.get()
        if request is None or request.method != "POST":
            return
        prefix = "/api/webhook/"
        if not request.path.startswith(prefix) or not npm_request_has_verified_client(
            request
        ):
            return
        config = entry.options.get(CONF_NPM, entry.data.get(CONF_NPM, {}))
        setup_id = config.get(KEY_NPM_MTLS, {}).get("listener_probe")
        serial = request.headers.get(NPM_DEVICE_SERIAL, "").lower().lstrip("0")
        if not isinstance(setup_id, str) or not serial:
            return
        webhook = request.path.removeprefix(prefix)
        if dirty:
            registrations.clear()
            for item in hass.config_entries.async_entries("mobile_app"):
                token = item.data.get("webhook_id")
                name = item.data.get("device_name")
                if isinstance(token, str) and isinstance(name, str) and name.strip():
                    registrations[token] = name[:64]
            dirty = False
        name = registrations.get(webhook)
        if name is not None:
            key = (setup_id, serial)
            if seen.get(key) != name:
                if len(seen) >= 256:
                    seen.clear()
                seen[key] = name
                hass.async_create_task(save(serial, setup_id, name, key))

    hass.data[cache_key] = observe
    entry.async_on_unload(
        async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, changed)
    )

    @callback
    def clear() -> None:
        hass.data.pop(cache_key, None)

    entry.async_on_unload(clear)
    return observe
