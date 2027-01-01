"""Prepare device credentials for Home Assistant Link's native TLS check."""

import base64
import os
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from homeassistant.core import HomeAssistant, callback

from .link_key_profiles import (
    DEFAULT_LINK_KEY_PROFILE,
    LinkPrivateKey,
    generate_link_private_key,
    link_certificate_authority_state,
    link_key_profile_for_private_key,
    parse_link_key_profile,
    read_issuer_key_profile,
    signature_hash_for_private_key,
    write_issuer_key_profile,
)

__all__ = [
    "issue_link_certificate",
    "link_certificate_authority_state",
    "link_certificate_setup_available",
]


@callback
def link_certificate_setup_available(hass: HomeAssistant) -> bool:
    """Require native client certificate support and enabled Link remote access."""
    if "cloud" not in hass.config.components or not hasattr(
        type(hass.http), "remote_ssl_peer_certificate"
    ):
        return False
    from homeassistant.components import cloud

    if not cloud.async_active_subscription(hass):
        return False
    try:
        return bool(cloud.async_remote_ui_url(hass))
    except cloud.CloudNotAvailable:
        return False


def _publish_once(path: Path, contents: bytes) -> None:
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(contents)
            file.flush()
            os.fsync(file.fileno())
            try:
                os.link(temporary, path)
            except FileExistsError:
                pass
        finally:
            temporary.unlink(missing_ok=True)


def _certificate_directory(config_dir: str, namespace: str) -> Path:
    directory = (
        Path(config_dir) / ".storage" / f"ip_ban_manager_{namespace}_certificates"
    )
    directory.parent.mkdir(mode=0o700, exist_ok=True)
    directory.mkdir(mode=0o700, exist_ok=True)
    return directory


def _load_ca_material(identity: Path) -> tuple[x509.Certificate, LinkPrivateKey, str]:
    raw = identity.read_bytes()
    ca = x509.load_pem_x509_certificate(raw)
    loaded_key = serialization.load_pem_private_key(raw, password=None)
    if not isinstance(loaded_key, (rsa.RSAPrivateKey, ec.EllipticCurvePrivateKey)):
        raise ValueError("Unsupported private key type for Link certificates.")
    profile = read_issuer_key_profile(identity.parent)
    if profile is None:
        profile = link_key_profile_for_private_key(loaded_key)
    return ca, loaded_key, profile


def issue_link_certificate(
    config_dir: str,
    namespace: str = "link",
    label: str = "Home Assistant Link",
    key_profile: str | None = None,
) -> dict[str, str]:
    """Create a dedicated CA once and issue a unique device key on demand."""
    directory = _certificate_directory(config_dir, namespace)
    identity = directory / "issuer.pem"
    trust = directory / "client-ca.pem"
    now = datetime.now(UTC)
    if not identity.exists():
        profile = parse_link_key_profile(key_profile)
        key = generate_link_private_key(profile)
        sign_hash = signature_hash_for_private_key(key)
        name = x509.Name(
            [
                x509.NameAttribute(
                    NameOID.COMMON_NAME,
                    (
                        "IP Ban Manager Link CA"
                        if namespace == "link"
                        else f"IP Ban Manager {label} CA"
                    ),
                )
            ]
        )
        ca_cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .sign(key, sign_hash)
        )
        _publish_once(
            identity,
            ca_cert.public_bytes(serialization.Encoding.PEM)
            + key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ),
        )
        identity.chmod(0o600)
        write_issuer_key_profile(directory, profile)
    else:
        ca, key, ca_profile = _load_ca_material(identity)
        if key_profile not in (None, ""):
            requested = parse_link_key_profile(key_profile)
            if requested != ca_profile:
                raise ValueError(
                    "The certificate authority already exists with a different key "
                    f"profile ({ca_profile}). Remove the existing CA files before "
                    "choosing a new key type."
                )
    ca, key, ca_profile = _load_ca_material(identity)
    trust_pem = ca.public_bytes(serialization.Encoding.PEM)
    _publish_once(trust, trust_pem)
    if trust.read_bytes() != trust_pem or key.public_key() != ca.public_key():
        raise ValueError("The existing Link certificate files do not match.")
    expires = min(now + timedelta(days=365), ca.not_valid_after_utc)
    if expires <= now:
        raise ValueError("The Link certificate authority has expired.")
    device_key = generate_link_private_key(ca_profile)
    sign_hash = signature_hash_for_private_key(key)
    device = (
        x509.CertificateBuilder()
        .subject_name(
            x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"{label} device")])
        )
        .issuer_name(ca.subject)
        .public_key(device_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(expires)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False
        )
        .sign(key, sign_hash)
    )
    password = secrets.token_urlsafe(18)
    bundle = pkcs12.serialize_key_and_certificates(
        label.encode("ascii"),
        device_key,
        device,
        [ca],
        serialization.BestAvailableEncryption(password.encode("ascii")),
    )
    return {
        "trust_path": str(trust),
        "password": password,
        "bundle": base64.b64encode(bundle).decode("ascii"),
        "key_profile": ca_profile,
        "default_key_profile": DEFAULT_LINK_KEY_PROFILE,
    }