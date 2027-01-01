"""Sensors for the IP Ban Manager integration."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from functools import partial
from typing import Any

from homeassistant.components.sensor import (
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
)

from .const import (
    ATTR_BANNED_IPS,
    ATTR_BLOCKED_ASNS,
    ATTR_BLOCKED_NETWORKS,
    ATTR_FAILED_LOGIN_ATTEMPTS,
    ATTR_NETWORKS,
    CONF_NPM,
    CONF_PUBLIC_REGION_RULES,
)
from .npm_device_registry import npm_device_inventory
from .npm_mtls import KEY_NPM_MTLS
from .region_rules import entry_public_region_settings
from .status import async_diagnostic_counts

_LOGGER = logging.getLogger(__name__)
_MAX_STATE_LENGTH = 255


@dataclass(frozen=True, kw_only=True)
class IPBanManagerSensorDescription(SensorEntityDescription):
    """Describe an IP Ban Manager diagnostic sensor."""

    key: str
    name: str
    icon: str
    value_fn: Callable[[dict[str, Any]], int]


SENSOR_DESCRIPTIONS = (
    IPBanManagerSensorDescription(
        key="active_bans",
        name="IP Ban Manager Active Bans",
        icon="mdi:shield-lock-outline",
        value_fn=lambda status: status[ATTR_BANNED_IPS],
    ),
    IPBanManagerSensorDescription(
        key="allowlisted_networks",
        name="IP Ban Manager Allowlisted Networks",
        icon="mdi:shield-check-outline",
        value_fn=lambda status: status[ATTR_NETWORKS],
    ),
    IPBanManagerSensorDescription(
        key="blocked_networks",
        name="IP Ban Manager Blocked Networks",
        icon="mdi:shield-alert-outline",
        value_fn=lambda status: status[ATTR_BLOCKED_NETWORKS],
    ),
    IPBanManagerSensorDescription(
        key="blocked_asns",
        name="IP Ban Manager Blocked ASNs",
        icon="mdi:transit-connection-variant",
        value_fn=lambda status: status[ATTR_BLOCKED_ASNS],
    ),
    IPBanManagerSensorDescription(
        key="failed_login_sources",
        name="IP Ban Manager Failed Login Sources",
        icon="mdi:account-alert-outline",
        value_fn=lambda status: status[ATTR_FAILED_LOGIN_ATTEMPTS],
    ),
)


def _initial_status() -> dict[str, Any]:
    """Return a complete zero-value status payload for pre-update sensor reads."""
    return {
        ATTR_BANNED_IPS: 0,
        ATTR_NETWORKS: 0,
        ATTR_BLOCKED_NETWORKS: 0,
        ATTR_BLOCKED_ASNS: 0,
        ATTR_FAILED_LOGIN_ATTEMPTS: 0,
        "public_region_lock_regions": [],
        "enrolled_certificate_devices": [],
    }


def sensor_list_state(items: list[str]) -> str:
    """Join names for a sensor state without exceeding Home Assistant's limit."""
    text = ", ".join(items)
    if len(text) <= _MAX_STATE_LENGTH:
        return text
    trimmed = text[: _MAX_STATE_LENGTH - 1]
    if ", " in trimmed:
        trimmed = trimmed.rsplit(", ", 1)[0]
    return f"{trimmed}…"


def public_region_lock_region_codes(
    hass: HomeAssistant, entry: ConfigEntry
) -> list[str]:
    """Return the saved Public Region Lock codes in a stable order."""
    settings = entry_public_region_settings(hass, entry)
    return sorted(settings[CONF_PUBLIC_REGION_RULES])


def enrolled_certificate_device_names(
    hass: HomeAssistant, entry: ConfigEntry
) -> list[str]:
    """Return enrolled phone names, preferring the Companion display name."""
    config = entry.options.get(CONF_NPM, entry.data.get(CONF_NPM, {}))
    if not isinstance(config, Mapping):
        return []
    settings = config.get(KEY_NPM_MTLS)
    setup_id = settings.get("listener_probe") if isinstance(settings, Mapping) else None
    if not isinstance(setup_id, str):
        return []
    names: list[str] = []
    for device in npm_device_inventory(hass.config.config_dir, setup_id):
        name = (
            device.get("display_name")
            or device.get("model")
            or device.get("label")
            or "Unconfirmed device"
        )
        names.append(str(name))
    return names


async def _async_sensor_status(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Collect diagnostic counts plus the saved regions and enrolled phones."""
    status: dict[str, Any] = dict(await async_diagnostic_counts(hass))
    status["public_region_lock_regions"] = public_region_lock_region_codes(hass, entry)
    status["enrolled_certificate_devices"] = await hass.async_add_executor_job(
        enrolled_certificate_device_names, hass, entry
    )
    return status


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up IP Ban Manager sensors."""
    coordinator = DataUpdateCoordinator[dict[str, Any]](
        hass,
        _LOGGER,
        name="IP Ban Manager diagnostics",
        config_entry=entry,
        update_method=partial(_async_sensor_status, hass, entry),
        update_interval=timedelta(seconds=30),
    )
    await coordinator.async_refresh()

    async def _async_entry_updated(_hass: HomeAssistant, _entry: ConfigEntry) -> None:
        await coordinator.async_refresh()

    entry.async_on_unload(entry.add_update_listener(_async_entry_updated))
    async_add_entities(
        [
            IPBanManagerSensor(hass, entry, description, coordinator)
            for description in SENSOR_DESCRIPTIONS
        ]
        + [
            IPBanManagerListSensor(
                hass,
                entry,
                coordinator,
                key="public_region_lock_regions",
                name="IP Ban Manager Public Region Lock regions",
                icon="mdi:earth",
            ),
            IPBanManagerListSensor(
                hass,
                entry,
                coordinator,
                key="enrolled_certificate_devices",
                name="IP Ban Manager Enrolled certificate devices",
                icon="mdi:cellphone-key",
            ),
        ],
        update_before_add=False,
    )


class IPBanManagerSensor(
    CoordinatorEntity[DataUpdateCoordinator[dict[str, Any]]], SensorEntity
):
    """Expose one live IP Ban Manager diagnostic count."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        description: IPBanManagerSensorDescription,
        coordinator: DataUpdateCoordinator[dict[str, Any]],
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.hass = hass
        self._description = description
        self.entity_description = description
        self._attr_icon = description.icon
        self._attr_translation_key = description.key
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"

    @property
    def native_value(self) -> int:
        """Return the diagnostic count."""
        return self._description.value_fn(self.coordinator.data or _initial_status())


class IPBanManagerListSensor(
    CoordinatorEntity[DataUpdateCoordinator[dict[str, Any]]], SensorEntity
):
    """Expose saved region codes or enrolled certificate device names."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        coordinator: DataUpdateCoordinator[dict[str, Any]],
        *,
        key: str,
        name: str,
        icon: str,
    ) -> None:
        """Initialize the list sensor."""
        super().__init__(coordinator)
        self.hass = hass
        self._key = key
        self._attr_name = name
        self._attr_icon = icon
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"

    def _items(self) -> list[str]:
        data = self.coordinator.data or _initial_status()
        items = data.get(self._key, [])
        return [str(item) for item in items] if isinstance(items, list) else []

    @property
    def native_value(self) -> str:
        """Return the saved countries or phone names."""
        return sensor_list_state(self._items())

    @property
    def extra_state_attributes(self) -> dict[str, list[str]]:
        """Return the complete list when the state has to be shortened."""
        return {self._key: self._items()}
