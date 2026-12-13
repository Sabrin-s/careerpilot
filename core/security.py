"""Passwords (salted PBKDF2 hashes) and encryption of stored Gmail App Passwords."""
import base64
import hashlib
import hmac
import secrets

from cryptography.fernet import Fernet, InvalidToken

from .config import ROOT, env

_KEY = None


def _key() -> bytes:
    """Secret key from APP_SECRET_KEY (.env / Streamlit secrets), or a local key file
    that is created automatically on first run."""
    global _KEY
    if _KEY:
        return _KEY
    k = env("APP_SECRET_KEY")
    if not k:
        f = ROOT / ".secret.key"
        if not f.exists():
            f.write_text(Fernet.generate_key().decode())
        k = f.read_text().strip()
    try:
        Fernet(k.encode())
        _KEY = k.encode()
    except (ValueError, TypeError):
        _KEY = base64.urlsafe_b64encode(hashlib.sha256(k.encode()).digest())
    return _KEY


def hash_password(pw: str) -> str:
    salt = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 200_000).hex()
    return f"pbkdf2${salt}${h}"


def verify_password(pw: str, stored: str | None) -> bool:
    try:
        _, salt, h = (stored or "").split("$")
    except ValueError:
        return False
    test = hashlib.pbkdf2_hmac("sha256", (pw or "").encode(), salt.encode(), 200_000).hex()
    return hmac.compare_digest(test, h)


def encrypt(text: str) -> str:
    return Fernet(_key()).encrypt(text.encode()).decode()


def decrypt(token: str | None) -> str:
    if not token:
        return ""
    try:
        return Fernet(_key()).decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return ""
