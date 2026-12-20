"""Backup encryption (Level 2 J, DESIGN_DECISIONS 5.4): AES-256-GCM from the
`cryptography` library (no home-made crypto).

GCM is authenticated: decryption fails if even one byte of the file was
changed, so a tampered or corrupted backup is never restored. The file name
is bound in as associated data, so one backup cannot be passed off as
another. A fresh random 12-byte nonce is stored in front of each file.
"""

import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NONCE_BYTES = 12


def encrypt(data: bytes, key: bytes, label: str) -> bytes:
    nonce = os.urandom(NONCE_BYTES)
    return nonce + AESGCM(key).encrypt(nonce, data, label.encode())


def decrypt(blob: bytes, key: bytes, label: str) -> bytes:
    """Raises cryptography.exceptions.InvalidTag if the file was altered."""
    return AESGCM(key).decrypt(blob[:NONCE_BYTES], blob[NONCE_BYTES:], label.encode())
