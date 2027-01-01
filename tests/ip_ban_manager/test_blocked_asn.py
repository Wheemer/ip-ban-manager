"""Tests for blocked ASN policy."""

from ipaddress import IPv4Address
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import Mock

import pytest
from homeassistant.helpers.http import current_request

from custom_components.ip_ban_manager.ban_lookup import NetworkAwareBanLookup
from custom_components.ip_ban_manager.blocked_asn import (
    normalize_blocked_asn,
    parse_blocked_asns,
)
from custom_components.ip_ban_manager.blocked_request_log import BLOCK_REASON_ASN


class _AsnStub:
    def __init__(self, mapping: dict[str, int | None]) -> None:
        self._mapping = mapping

    def lookup(self, remote_addr: object) -> int | None:
        return self._mapping.get(str(remote_addr))


def test_normalize_blocked_asn_accepts_as_prefix() -> None:
    assert normalize_blocked_asn("AS13335") == "13335"
    assert normalize_blocked_asn("8075") == "8075"


def test_parse_blocked_asns() -> None:
    assert parse_blocked_asns(["AS13335", "8075"]) == frozenset({13335, 8075})


def test_blocked_asn_fails_open_without_resolver() -> None:
    remote = IPv4Address("1.2.3.4")
    lookup = NetworkAwareBanLookup({}, (), (), False, blocked_asns=frozenset({13335}))
    token = current_request.set(cast(Any, SimpleNamespace(path="/api/")))
    try:
        assert remote not in lookup
    finally:
        current_request.reset(token)


def test_blocked_asn_blocks_listed_asn() -> None:
    remote = IPv4Address("1.2.3.4")
    resolver = _AsnStub({"1.2.3.4": 13335})
    lookup = NetworkAwareBanLookup(
        {},
        (),
        (),
        False,
        blocked_asns=frozenset({13335}),
        asn_resolver=resolver,
    )
    token = current_request.set(cast(Any, SimpleNamespace(path="/api/")))
    try:
        assert remote in lookup
    finally:
        current_request.reset(token)


def test_blocked_asn_allows_allowlisted_ip() -> None:
    from ipaddress import IPv4Network

    remote = IPv4Address("1.2.3.4")
    resolver = _AsnStub({"1.2.3.4": 13335})
    lookup = NetworkAwareBanLookup(
        {},
        (),
        (IPv4Network("1.2.3.4/32"),),
        False,
        blocked_asns=frozenset({13335}),
        asn_resolver=resolver,
    )
    token = current_request.set(cast(Any, SimpleNamespace(path="/api/")))
    try:
        assert remote not in lookup
    finally:
        current_request.reset(token)