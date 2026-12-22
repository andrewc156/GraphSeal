"""Ed25519 key handling. The verifier always supplies its own trusted key."""

from hashlib import sha256
from pathlib import Path

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization as pem
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey as PrivateKey,
)
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PublicKey as PublicKey,
)

from .io import publish, read_bytes
from .models import Invalid, require


def fingerprint(key: PublicKey) -> str:
    return sha256(key.public_bytes_raw()).hexdigest()


def public_bytes(key: PublicKey) -> bytes:
    return key.public_bytes(pem.Encoding.PEM, pem.PublicFormat.SubjectPublicKeyInfo)


def generate_keys(private: Path, public: Path, password: bytes) -> str:
    require(private.resolve() != public.resolve(), "key paths must differ")
    require(bool(password), "empty passphrase")
    if any(p.exists() or p.is_symlink() for p in (private, public)):
        raise FileExistsError("refusing to replace existing key")
    key = PrivateKey.generate()
    data = key.private_bytes(
        pem.Encoding.PEM, pem.PrivateFormat.PKCS8, pem.BestAvailableEncryption(password)
    )
    publish(private, data)
    publish(public, public_bytes(key.public_key()))
    return fingerprint(key.public_key())


def load_public(path: Path) -> PublicKey:
    data = read_bytes(path, 16_384)
    require(
        data.startswith(b"-----BEGIN PUBLIC KEY-----") and data.count(b"-----BEGIN") == 1,
        "expected a single public key",
    )
    try:
        key = pem.load_pem_public_key(data)
    except (ValueError, UnsupportedAlgorithm) as exc:
        raise Invalid("invalid public key") from exc
    if not isinstance(key, PublicKey):
        raise Invalid("expected Ed25519 public key")
    return key


def load_private(path: Path, password: bytes) -> PrivateKey:
    data = read_bytes(path, 16_384)
    require(
        data.startswith(b"-----BEGIN ENCRYPTED PRIVATE KEY-----")
        and data.count(b"-----BEGIN") == 1,
        "expected encrypted PKCS#8",
    )
    try:
        key = pem.load_pem_private_key(data, password)
    except (ValueError, TypeError, UnsupportedAlgorithm) as exc:
        raise Invalid("invalid key or passphrase") from exc
    if not isinstance(key, PrivateKey):
        raise Invalid("expected Ed25519 private key")
    return key
