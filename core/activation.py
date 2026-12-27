"""Public offline verification of Oly Ed25519 activation codes."""
import base64
import binascii
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from core.license_public_key import PUBLIC_KEY_HEX

SERIAL_LENGTH = 86
_CONTEXT = b"Oly-activation-ed25519-v1:"
_SERIAL_RE = re.compile(r"[A-Za-z0-9_-]{86}", re.ASCII)


def activation_message(hwid: str) -> bytes:
    """Sign the existing displayed HWID (16 hex characters, case-insensitive)."""
    if not isinstance(hwid, str) or not re.fullmatch(
        r"(?:[0-9a-fA-F]{16}|(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{4})", hwid.strip()
    ):
        raise ValueError("Invalid HWID")
    return _CONTEXT + hwid.strip().replace("-", "").lower().encode("ascii")


def has_serial_format(serial: str) -> bool:
    return isinstance(serial, str) and _SERIAL_RE.fullmatch(serial.strip()) is not None


def verify_serial(hwid: str, serial: str) -> bool:
    """Reject invalid signatures, malformed/noncanonical codes and missing issuer key."""
    if not has_serial_format(serial):
        return False
    try:
        text = serial.strip()
        signature = base64.b64decode(text + "==", altchars=b"-_", validate=True)
        if len(signature) != 64 or base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=") != text:
            return False
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC_KEY_HEX))
        key.verify(signature, activation_message(hwid))
        return True
    except (InvalidSignature, ValueError, TypeError, binascii.Error):
        return False
