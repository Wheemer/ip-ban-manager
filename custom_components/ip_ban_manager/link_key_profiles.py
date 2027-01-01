"""Key algorithms and sizes for Link and NPM client certificate authorities."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, rsa

LinkPrivateKey = rsa.RSAPrivateKey | ec.EllipticCurvePrivateKey
LinkSignHash = hashes.SHA256 | hashes.SHA384

DEFAULT_LINK_KEY_PROFILE = "rsa_2048"
LINK_KEY_PROFILES: frozenset[str] = frozenset(
    {"rsa_2048", "rsa_3072", "rsa_4096", "ec_p256", "ec_p384"}
)

_ISSUER_META = "issuer.meta.json"
_META_KEY = "key_profile"


def parse_link_key_profile(value: object | None) -> str:
    """Return a supported profile id or raise ValueError."""
    if value is None or value == "":
        return DEFAULT_LINK_KEY_PROFILE
    profile = str(value).strip().lower().replace("-", "_")
    if profile not in LINK_KEY_PROFILES:
        raise ValueError(
            f"Key profile must be one of: {', '.join(sorted(LINK_KEY_PROFILES))}."
        )
    return profile


def generate_link_private_key(profile: str) -> LinkPrivateKey:
    """Generate a private key for the given profile id."""
    profile = parse_link_key_profile(profile)
    if profile == "rsa_2048":
        return rsa.generate_private_key(public_exponent=65537, key_size=2048)
    if profile == "rsa_3072":
        return rsa.generate_private_key(public_exponent=65537, key_size=3072)
    if profile == "rsa_4096":
        return rsa.generate_private_key(public_exponent=65537, key_size=4096)
    if profile == "ec_p256":
        return ec.generate_private_key(ec.SECP256R1())
    return ec.generate_private_key(ec.SECP384R1())


def link_key_profile_for_private_key(key: LinkPrivateKey) -> str:
    """Infer the closest profile id from an existing private key."""
    if isinstance(key, rsa.RSAPrivateKey):
        size = key.key_size
        if size >= 4096:
            return "rsa_4096"
        if size >= 3072:
            return "rsa_3072"
        return "rsa_2048"
    if isinstance(key, ec.EllipticCurvePrivateKey):
        if key.curve.name == "secp384r1":
            return "ec_p384"
        return "ec_p256"
    raise ValueError("Unsupported private key type for Link certificates.")


def signature_hash_for_private_key(key: LinkPrivateKey) -> LinkSignHash:
    """Pick a signature hash appropriate for the signing key."""
    if isinstance(key, ec.EllipticCurvePrivateKey):
        if key.curve.name == "secp384r1":
            return hashes.SHA384()
        return hashes.SHA256()
    return hashes.SHA256()


def read_issuer_key_profile(directory: Path) -> str | None:
    """Read stored profile metadata when present."""
    meta_path = directory / _ISSUER_META
    if not meta_path.is_file():
        return None
    try:
        payload = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    raw = payload.get(_META_KEY)
    if not isinstance(raw, str):
        return None
    try:
        return parse_link_key_profile(raw)
    except ValueError:
        return None


def write_issuer_key_profile(directory: Path, profile: str) -> None:
    """Persist the profile used when the CA was created."""
    meta_path = directory / _ISSUER_META
    contents = (
        json.dumps({_META_KEY: parse_link_key_profile(profile)}, indent=2) + "\n"
    )
    meta_path.write_text(contents, encoding="utf-8")
    meta_path.chmod(0o600)


def link_certificate_authority_state(
    config_dir: str, namespace: str = "link"
) -> dict[str, Any]:
    """Report whether a namespace CA exists and which key profile it uses."""
    directory = (
        Path(config_dir) / ".storage" / f"ip_ban_manager_{namespace}_certificates"
    )
    identity = directory / "issuer.pem"
    if not identity.is_file():
        return {
            "present": False,
            "key_profile": DEFAULT_LINK_KEY_PROFILE,
            "key_profile_selectable": True,
        }
    from cryptography.hazmat.primitives import serialization

    raw = identity.read_bytes()
    loaded = serialization.load_pem_private_key(raw, password=None)
    if not isinstance(loaded, (rsa.RSAPrivateKey, ec.EllipticCurvePrivateKey)):
        raise ValueError("Unsupported private key type for Link certificates.")
    key = loaded
    profile = read_issuer_key_profile(directory) or link_key_profile_for_private_key(
        key
    )
    return {
        "present": True,
        "key_profile": profile,
        "key_profile_selectable": False,
    }