"""Public Region Lock switch for IP Ban Manager."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .audit import mutation_source
from .const import CONF_PUBLIC_REGION_ENABLED, SOURCE_SERVICE
from .region_rules import entry_public_region_settings
from .runtime_lifecycle import runtime_operation


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Public Region Lock switch."""
    async_add_entities([PublicRegionLockSwitch(hass, entry)])


class PublicRegionLockSwitch(SwitchEntity):
    """Turn Public Region Lock on or off without changing saved regions."""

    _attr_name = "IP Ban Manager Public Region Lock"
    _attr_translation_key = "public_region_lock"
    _attr_icon = "mdi:earth-lock"
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the switch."""
        self.hass = hass
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_public_region_lock"

    async def async_added_to_hass(self) -> None:
        """Refresh when panel or automation changes rewrite the config entry."""
        self.async_on_remove(self._entry.add_update_listener(self._async_entry_updated))

    async def _async_entry_updated(
        self, hass: HomeAssistant, entry: ConfigEntry
    ) -> None:
        """Write the latest lock state after a settings change."""
        self.async_write_ha_state()

    async def _async_require_admin(self) -> None:
        """Keep signed-in non-admin users from changing the lock."""
        context = self._context
        if context is None or context.user_id is None:
            return
        user = await self.hass.auth.async_get_user(context.user_id)
        if user is None or not user.is_admin:
            raise Unauthorized()

    @property
    def is_on(self) -> bool:
        """Return whether Public Region Lock is enabled."""
        return bool(
            entry_public_region_settings(self.hass, self._entry)[
                CONF_PUBLIC_REGION_ENABLED
            ]
        )

    async def _async_set_enabled(self, enabled: bool) -> None:
        """Apply the same validated lock change as the existing action."""
        from .panel import async_panel_set_options

        await self._async_require_admin()
        async with runtime_operation(self.hass):
            with mutation_source(SOURCE_SERVICE):
                await async_panel_set_options(
                    self.hass,
                    {"public_region_enabled": enabled, "confirmed": True},
                )
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable Public Region Lock using the saved regions."""
        await self._async_set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable Public Region Lock and keep the saved regions."""
        await self._async_set_enabled(False)
