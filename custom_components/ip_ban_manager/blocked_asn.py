"""Blocked autonomous system (ASN) helpers for IP Ban Manager."""

from __future__ import annotations

from .storage_keys import IPAddress

MAX_ASN = 4_294_967_295


def normalize_blocked_asn(value: str) -> str:
    """Return a canonical decimal ASN string from user input."""
    text = value.strip()
    if not text:
        raise ValueError("ASN is required")
    upper = text.upper()
    if upper.startswith("AS"):
        upper = upper[2:].strip()
    if not upper.isdigit():
        raise ValueError("ASN must be a positive number")
    asn = int(upper)
    if asn <= 0 or asn > MAX_ASN:
        raise ValueError("ASN is out of range")
    return str(asn)


def parse_blocked_asn(value: str) -> int:
    """Parse one managed blocked ASN."""
    return int(normalize_blocked_asn(value))


def parse_blocked_asns(values: list[str]) -> frozenset[int]:
    """Parse configured blocked ASNs."""
    return frozenset(parse_blocked_asn(value) for value in values)


def blocked_asn_strings(values: list[str]) -> list[str]:
    """Normalize a list of blocked ASN strings for config storage."""
    return [normalize_blocked_asn(value) for value in values]


def validate_blocked_asns(values: list[str]) -> list[str]:
    """Validate and normalize blocked ASN values from backup or YAML."""
    return blocked_asn_strings(values)


def ip_asn_is_blocked(
    remote_addr: IPAddress,
    blocked_asns: frozenset[int],
    resolver: object | None,
) -> bool:
    """Return whether the IP's ASN is known and listed (fail open on lookup miss)."""
    if not blocked_asns or resolver is None:
        return False
    lookup = getattr(resolver, "lookup", None)
    if not callable(lookup):
        return False
    asn = lookup(remote_addr)
    return asn is not None and asn in blocked_asns
