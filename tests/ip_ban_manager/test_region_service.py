"""Exercise region-list automation against the real Home Assistant service registry."""

import asyncio
import json
import threading
from copy import deepcopy
from ipaddress import ip_address
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import voluptuous as vol
from homeassistant.components.http.ban import KEY_BAN_MANAGER
from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers.http import current_request

from custom_components.ip_ban_manager import (
    live_settings,
    network_policy,
    panel,
    region_rules,
    services,
)
from custom_components.ip_ban_manager.const import (
    DOMAIN,
    EVENT_PUBLIC_REGION_LOCK_REGIONS_UPDATED,
)
from custom_components.ip_ban_manager.region_rules import (
    entry_public_region_settings,
    normalize_service_regions,
)

from .test_setup import MockAdminUser, MockNonAdminUser, setup_ip_ban_manager

SERVICE = services.SERVICE_SET_PUBLIC_REGION_LOCK_REGIONS


async def configured(hass, monkeypatch, *, enabled=False, rules=None):
    """Configure a real entry without downloading a database in tests."""
    await setup_ip_ban_manager(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    monkeypatch.setattr(panel, "path_is_file", lambda _: True)
    monkeypatch.setattr(panel, "geoip_reader", lambda _: object())
    await panel.async_panel_set_options(
        hass,
        {
            "public_region_enabled": enabled,
            "public_region_rules": rules or {"NL": 2},
            "confirmed": True,
        },
    )
    return entry


async def call(hass, regions, mode="replace", **kwargs):
    """Invoke the same action endpoint automations use."""
    return await hass.services.async_call(
        DOMAIN, SERVICE, {"regions": regions, "mode": mode}, blocking=True, **kwargs
    )


@pytest.mark.asyncio
async def test_all_modes_thresholds_persistence_and_event(hass, monkeypatch):
    """Add/remove/replace preserve enablement and publish the durable result."""
    entry = await configured(hass, monkeypatch, enabled=True, rules={"NL": 2, "BE": 4})
    events = []
    hass.bus.async_listen(
        EVENT_PUBLIC_REGION_LOCK_REGIONS_UPDATED, lambda e: events.append(e)
    )
    # Read the actual configured global default, rather than assuming five.
    from custom_components.ip_ban_manager.entry_helpers import entry_login_threshold

    default = entry_login_threshold(entry, hass)
    await call(hass, [" de "], "add")
    assert entry_public_region_settings(hass, entry) == {
        "public_region_enabled": True,
        "public_region_rules": {"NL": 2, "BE": 4, "DE": default},
    }
    await call(hass, ["BE", "FR"], "remove")
    assert entry_public_region_settings(hass, entry)["public_region_rules"] == {
        "NL": 2,
        "DE": default,
    }
    await call(hass, ["DE", "FR"])
    expected = {"DE": default, "FR": default}
    assert entry_public_region_settings(hass, entry)["public_region_rules"] == expected
    saved = json.loads(
        Path(hass.config.path(".storage", "ip_ban_manager.settings")).read_text()
    )
    assert saved["options"]["public_region_rules"] == expected
    assert saved["options"]["public_region_enabled"] is True
    await hass.async_block_till_done()
    assert len(events) == 3
    assert events[-1].data == {
        "regions": ["DE", "FR"],
        "enabled": True,
        "mode": "replace",
        "changed": True,
        "source": "service",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "regions",
    [
        ["ZZ"],
        ["NL", "XX"],
        ["CA-FAKE"],
        ["United Kingdom"],
        ["UK"],
        ["DE", 5],
        ["ＮＬ"],
        ["NL", "nl"],
        "NL",
        None,
    ],
)
async def test_invalid_input_is_atomic(hass, monkeypatch, regions):
    """The complete call fails without partially accepting valid-looking entries."""
    entry = await configured(hass, monkeypatch)
    before = deepcopy(dict(entry.options))
    with pytest.raises((HomeAssistantError, vol.Invalid)):
        await call(hass, regions, "add")
    assert dict(entry.options) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["remove", "replace"])
async def test_enabled_lock_cannot_be_emptied(hass, monkeypatch, mode):
    """An enabled lock must retain at least one allowed region."""
    entry = await configured(hass, monkeypatch, enabled=True)
    before = deepcopy(dict(entry.options))
    with pytest.raises(HomeAssistantError, match="at least one region"):
        await call(hass, ["NL"] if mode == "remove" else [], mode)
    assert dict(entry.options) == before


@pytest.mark.asyncio
async def test_disabled_list_can_be_cleared_without_enabling_it(hass, monkeypatch):
    """Saved rules can be prepared while the lock is off."""
    entry = await configured(hass, monkeypatch)
    await call(hass, [])
    assert entry_public_region_settings(hass, entry) == {
        "public_region_enabled": False,
        "public_region_rules": {},
    }
    await call(hass, ["CA-NL", "CA-ON"], "add")
    assert not entry_public_region_settings(hass, entry)["public_region_enabled"]


@pytest.mark.asyncio
async def test_overlaps_rejected_and_atomic_country_to_province_replace_allowed(
    hass, monkeypatch
):
    """Adding a subdivision cannot silently coexist with its whole country."""
    entry = await configured(hass, monkeypatch, enabled=True, rules={"CA": 3})
    with pytest.raises(HomeAssistantError, match="cannot both be listed"):
        await call(hass, ["CA-NL"], "add")
    await call(hass, ["CA-NL", "CA-ON"])
    assert set(entry_public_region_settings(hass, entry)["public_region_rules"]) == {
        "CA-NL",
        "CA-ON",
    }
    with pytest.raises(HomeAssistantError, match="cannot both be listed"):
        await call(hass, ["CA"], "add")


@pytest.mark.asyncio
async def test_idempotent_calls_do_not_reapply_but_report_outcome(hass, monkeypatch):
    """Repeated actions preserve thresholds and report changed=false."""
    await configured(hass, monkeypatch)
    apply = AsyncMock(wraps=panel._async_panel_set_options)
    monkeypatch.setattr(panel, "_async_panel_set_options", apply)
    events = []
    hass.bus.async_listen(
        EVENT_PUBLIC_REGION_LOCK_REGIONS_UPDATED, lambda e: events.append(e)
    )
    await call(hass, ["NL"], "add")
    await call(hass, ["BE"], "remove")
    await hass.async_block_till_done()
    apply.assert_not_called()
    assert [e.data["changed"] for e in events] == [False, False]


@pytest.mark.asyncio
async def test_concurrent_additions_do_not_lose_rules(hass, monkeypatch):
    """Read-modify-write is serialized with panel and other service changes."""
    entry = await configured(hass, monkeypatch)
    await asyncio.gather(call(hass, ["BE"], "add"), call(hass, ["DE"], "add"))
    assert set(entry_public_region_settings(hass, entry)["public_region_rules"]) == {
        "NL",
        "BE",
        "DE",
    }


@pytest.mark.asyncio
async def test_failed_save_rolls_back_and_does_not_publish_success(hass, monkeypatch):
    """A persistence failure cannot leave a changed live policy or success event."""
    entry = await configured(hass, monkeypatch, enabled=True)
    before = deepcopy(dict(entry.options))
    events = []
    hass.bus.async_listen(
        EVENT_PUBLIC_REGION_LOCK_REGIONS_UPDATED, lambda e: events.append(e)
    )

    def fail(*_args):
        raise OSError("disk unavailable")

    monkeypatch.setattr(live_settings, "atomic_write_text", fail)
    with pytest.raises(HomeAssistantError, match="Could not save"):
        await call(hass, ["DE"])
    await hass.async_block_till_done()
    assert dict(entry.options) == before
    assert not events


@pytest.mark.asyncio
async def test_admin_required_and_automation_allowed(hass, monkeypatch):
    """Non-admin callers cannot change security policy; automations can."""
    await configured(hass, monkeypatch)
    hass.auth.async_get_user = AsyncMock(return_value=MockNonAdminUser())
    with pytest.raises(Unauthorized):
        await call(hass, ["BE"], "add", context=Context(user_id="non-admin-user"))
    await call(hass, ["BE"], "add", context=Context())


@pytest.mark.asyncio
async def test_current_remote_admin_is_not_locked_out(hass, monkeypatch):
    """Use the panel's current-client guard when a service has request context."""
    entry = await configured(hass, monkeypatch, enabled=True, rules={"NL": 2, "DE": 4})
    hass.auth.async_get_user = AsyncMock(return_value=MockAdminUser())
    monkeypatch.setattr(
        panel, "geoip_regions_allow_ip", lambda _hass, _ip, regions: "NL" in regions
    )
    token = current_request.set(SimpleNamespace(remote="198.51.100.7"))
    try:
        with pytest.raises(HomeAssistantError, match="block your current connection"):
            await call(hass, ["DE"], context=Context(user_id="admin-user"))
    finally:
        current_request.reset(token)
    assert set(entry_public_region_settings(hass, entry)["public_region_rules"]) == {
        "NL",
        "DE",
    }


@pytest.mark.asyncio
async def test_unload_removes_and_reload_restores_action(hass, monkeypatch):
    """The new action follows the integration's normal reload lifecycle."""
    entry = await configured(hass, monkeypatch)
    assert hass.services.has_service(DOMAIN, SERVICE)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not hass.services.has_service(DOMAIN, SERVICE)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert hass.services.has_service(DOMAIN, SERVICE)


def test_registry_accepts_numeric_subdivision_codes():
    """Subdivision codes are not limited to North American abbreviations."""
    assert normalize_service_regions(["gb-eng", "jp-13", "de-by", "ca-nl"]) == [
        "GB-ENG",
        "JP-13",
        "DE-BY",
        "CA-NL",
    ]


@pytest.mark.asyncio
async def test_live_policy_changes_and_local_allowance_survives(hass, monkeypatch):
    """Calls change the actual ban lookup without disturbing trusted local access."""

    def allowed(_hass, address, regions):
        country = "NL" if str(address) == "1.1.1.1" else "DE"
        return country in regions

    entry = await configured(hass, monkeypatch, enabled=True)
    monkeypatch.setattr(network_policy, "geoip_regions_allow_ip", allowed)
    network_policy.apply_ban_settings(hass, entry)
    lookup = hass.http.app[KEY_BAN_MANAGER].ip_bans_lookup
    nl, de = ip_address("1.1.1.1"), ip_address("8.8.8.8")
    assert not lookup.is_blocked(nl)
    assert lookup.is_blocked(de)
    await call(hass, ["DE"], "add")
    assert not lookup.is_blocked(nl)
    assert not lookup.is_blocked(de)
    await call(hass, ["NL"], "remove")
    assert lookup.is_blocked(nl)
    assert not lookup.is_blocked(de)
    assert not lookup.is_blocked(ip_address("192.168.1.1"))


@pytest.mark.asyncio
async def test_geoip_unavailable_does_not_weaken_lock(hass, monkeypatch):
    """An active policy cannot be replaced without a working GeoIP database."""
    entry = await configured(hass, monkeypatch, enabled=True)
    before = deepcopy(dict(entry.options))
    monkeypatch.setattr(panel, "path_is_file", lambda _: False)
    with pytest.raises(HomeAssistantError, match="Download the GeoIP database"):
        await call(hass, ["DE"])
    assert dict(entry.options) == before


@pytest.mark.asyncio
async def test_apply_failure_restores_saved_and_live_policy(hass, monkeypatch):
    """Failure after live mutation rolls back both options and enforcement."""
    entry = await configured(hass, monkeypatch, enabled=True)
    monkeypatch.setattr(
        network_policy,
        "geoip_regions_allow_ip",
        lambda _hass, _ip, regions: "NL" in regions,
    )
    network_policy.apply_ban_settings(hass, entry)
    before = deepcopy(dict(entry.options))

    def fail(_hass):
        assert hass.http.app[KEY_BAN_MANAGER].ip_bans_lookup.is_blocked(
            ip_address("1.1.1.1")
        )
        raise HomeAssistantError("sync scheduling failed")

    monkeypatch.setattr(panel, "schedule_npm_sync", fail)
    with pytest.raises(HomeAssistantError, match="sync scheduling failed"):
        await call(hass, ["DE"])
    assert dict(entry.options) == before
    assert not hass.http.app[KEY_BAN_MANAGER].ip_bans_lookup.is_blocked(
        ip_address("1.1.1.1")
    )


@pytest.mark.asyncio
async def test_default_mode_and_context(hass, monkeypatch):
    """Omitted mode replaces the list and the event preserves call correlation."""
    entry = await configured(hass, monkeypatch)
    events = []
    hass.bus.async_listen(
        EVENT_PUBLIC_REGION_LOCK_REGIONS_UPDATED, lambda e: events.append(e)
    )
    context = Context()
    await hass.services.async_call(
        DOMAIN, SERVICE, {"regions": ["DE"]}, blocking=True, context=context
    )
    await hass.async_block_till_done()
    assert set(entry_public_region_settings(hass, entry)["public_region_rules"]) == {
        "DE"
    }
    assert events[0].context.id == context.id


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "data",
    [{"regions": ["DE"], "mode": "wrong"}, {"mode": "add"}, {"regions": ["DE"] * 65}],
)
async def test_schema_rejects_invalid_modes_missing_and_oversized_lists(
    hass, monkeypatch, data
):
    """Bad action structure is rejected before any policy mutation."""
    entry = await configured(hass, monkeypatch)
    before = deepcopy(dict(entry.options))
    with pytest.raises((HomeAssistantError, vol.Invalid)):
        await hass.services.async_call(DOMAIN, SERVICE, data, blocking=True)
    assert dict(entry.options) == before


@pytest.mark.asyncio
async def test_registry_io_is_cached_and_off_loop(hass, monkeypatch):
    """The first action performs registry I/O off-loop; later calls reuse it."""
    await configured(hass, monkeypatch)
    region_rules._iso_region_codes.cache_clear()
    original = Path.read_text
    loop_thread = threading.get_ident()
    reads = []

    def read(path, *args, **kwargs):
        if path.name == "iso3166.json":
            assert threading.get_ident() != loop_thread
            reads.append(str(path))
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read)
    await call(hass, ["BE"], "add")
    await call(hass, ["DE"], "add")
    assert len(reads) == 1


def test_combined_result_respects_rule_limit():
    """A small add request cannot grow an existing list past the limit."""
    codes = sorted(code for code in region_rules._iso_region_codes() if "-" not in code)
    state = {
        "public_region_enabled": False,
        "public_region_rules": dict.fromkeys(codes[:64], 5),
    }
    with pytest.raises(HomeAssistantError, match="No more than 64"):
        region_rules.merge_service_regions(state, [codes[64]], "add", 5)
    assert len(state["public_region_rules"]) == 64
