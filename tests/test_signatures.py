import os

import pytest

from graphseal import Invalid
from graphseal.signatures import PrivateKey, fingerprint, generate_keys, load_private, load_public


@pytest.mark.parametrize(
    "seed,public,msg,sig",
    [
        (
            "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
            "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
            "",
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
            "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b",
        ),
        (
            "4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
            "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
            "72",
            "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
            "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00",
        ),
    ],
)
def test_rfc8032_7_1_public_vectors_only(seed, public, msg, sig):
    key = PrivateKey.from_private_bytes(bytes.fromhex(seed))
    assert key.public_key().public_bytes_raw().hex() == public
    assert key.sign(bytes.fromhex(msg)).hex() == sig
    key.public_key().verify(bytes.fromhex(sig), bytes.fromhex(msg))


def test_key_storage(tmp_path):
    priv, pub = tmp_path / "priv", tmp_path / "pub"
    password = os.urandom(32).hex().encode()
    kid = generate_keys(priv, pub, password)
    assert (
        kid
        == fingerprint(load_public(pub))
        == fingerprint(load_private(priv, password).public_key())
    )
    assert priv.read_bytes().startswith(b"-----BEGIN ENCRYPTED PRIVATE KEY")
    if os.name == "posix":
        assert priv.stat().st_mode & 0o077 == 0
    with pytest.raises(FileExistsError):
        generate_keys(priv, pub, password)
    with pytest.raises(Invalid):
        load_private(priv, b"error")
    with pytest.raises(Invalid):
        load_public(priv)
    with pytest.raises(Invalid):
        load_private(pub, password)


def test_wrong_pem_type(tmp_path):
    from cryptography.hazmat.primitives import serialization as pem
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

    key = X25519PrivateKey.generate()
    path = tmp_path / "key.pem"
    path.write_bytes(b"-----BEGIN PUBLIC KEY-----\ninvalid\n-----END PUBLIC KEY-----")
    with pytest.raises(Invalid, match="invalid public key"):
        load_public(path)
    path.write_bytes(
        key.public_key().public_bytes(pem.Encoding.PEM, pem.PublicFormat.SubjectPublicKeyInfo)
    )
    with pytest.raises(Invalid, match="Ed25519 public"):
        load_public(path)
    path.write_bytes(
        key.private_bytes(
            pem.Encoding.PEM, pem.PrivateFormat.PKCS8, pem.BestAvailableEncryption(b"ephemeral")
        )
    )
    with pytest.raises(Invalid, match="Ed25519 private"):
        load_private(path, b"ephemeral")
