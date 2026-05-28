"""Password hashing utilities (stdlib only — PBKDF2-SHA256)."""
import hashlib
import os
import secrets

_ITERATIONS = int(os.environ.get('CHORE_PBKDF2_ITERATIONS', '260000'))
_SALT_BYTES = 16


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, _ITERATIONS)
    return f'pbkdf2_sha256${_ITERATIONS}${salt.hex()}${digest.hex()}'


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations_str, salt_hex, digest_hex = stored.split('$', 3)
        if scheme != 'pbkdf2_sha256':
            return False
        iterations = int(iterations_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
    return secrets.compare_digest(actual, expected)
