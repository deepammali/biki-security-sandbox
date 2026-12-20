"""Password hashing with Argon2id via argon2-cffi (DESIGN_DECISIONS 1.29 C5).

Argon2id generates a random salt for every password and stores it inside
the hash string, so no separate salt column is needed.
"""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()

# Checked when the email is unknown, so a wrong email takes as long as a
# wrong password and response time does not reveal which accounts exist.
_DUMMY_HASH = _hasher.hash("not-a-real-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False
