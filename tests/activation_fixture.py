"""Ephemeral test issuer; only usable inside the isolated baseline subprocess."""
from pathlib import Path
import base64
import sys
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from core import activation

root = Path.cwd()
if (not sys.flags.isolated or not (root / ".oly-test-sandbox").is_file()
        or not root.name.startswith("oly-baseline-") or root.parent.name != "test_output"
        or root.parent.parent.name != "tests" or (root / "_ADMIN_STUFF").exists()):
    raise RuntimeError("Test issuer requires isolated baseline")
ORIGINAL_PUBLIC_KEY = activation.PUBLIC_KEY_HEX
_key = Ed25519PrivateKey.generate()
TEST_PUBLIC_KEY = _key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
# Only this temporary subprocess trusts the ephemeral issuer. No file is changed.
activation.PUBLIC_KEY_HEX = TEST_PUBLIC_KEY


def fixture_key(hwid):
    normalized = hwid.strip().replace("-", "").lower()
    sig = _key.sign(b"Oly-activation-ed25519-v1:" + normalized.encode("ascii"))
    return base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
