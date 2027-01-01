"""Tests for Link client-certificate key profiles."""

from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from custom_components.ip_ban_manager.link_certificates import issue_link_certificate
from custom_components.ip_ban_manager.link_key_profiles import (
    DEFAULT_LINK_KEY_PROFILE,
    generate_link_private_key,
    link_certificate_authority_state,
    link_key_profile_for_private_key,
    parse_link_key_profile,
    read_issuer_key_profile,
)


def test_parse_link_key_profile_defaults_and_rejects() -> None:
    """Default profile and invalid ids."""
    assert parse_link_key_profile(None) == DEFAULT_LINK_KEY_PROFILE
    assert parse_link_key_profile("RSA-4096") == "rsa_4096"
    with pytest.raises(ValueError, match="Key profile"):
        parse_link_key_profile("ed25519")


def test_generate_link_private_key_sizes() -> None:
    """RSA and EC keys match profile sizes."""
    rsa_key = generate_link_private_key("rsa_4096")
    assert isinstance(rsa_key, rsa.RSAPrivateKey)
    assert rsa_key.key_size == 4096
    ec_key = generate_link_private_key("ec_p384")
    assert isinstance(ec_key, ec.EllipticCurvePrivateKey)
    assert ec_key.curve.name == "secp384r1"


def test_issue_link_certificate_ec_p384_authority(tmp_path: Path) -> None:
    """CA metadata and device issuance use the chosen EC profile."""
    result = issue_link_certificate(
        str(tmp_path),
        namespace="link_test",
        label="Test Link",
        key_profile="ec_p384",
    )
    assert result["key_profile"] == "ec_p384"
    directory = tmp_path / ".storage" / "ip_ban_manager_link_test_certificates"
    assert read_issuer_key_profile(directory) == "ec_p384"
    state = link_certificate_authority_state(str(tmp_path), "link_test")
    assert state["present"] is True
    assert state["key_profile"] == "ec_p384"
    assert state["key_profile_selectable"] is False

    raw = (directory / "issuer.pem").read_bytes()
    ca_key = serialization.load_pem_private_key(raw, password=None)
    assert isinstance(ca_key, ec.EllipticCurvePrivateKey)
    assert link_key_profile_for_private_key(ca_key) == "ec_p384"


def test_issue_link_certificate_rejects_changing_profile(tmp_path: Path) -> None:
    """Existing CA cannot be recreated with a different profile."""
    issue_link_certificate(
        str(tmp_path), namespace="locked", key_profile="rsa_3072"
    )
    with pytest.raises(ValueError, match="different key profile"):
        issue_link_certificate(
            str(tmp_path), namespace="locked", key_profile="rsa_4096"
        )