"""Authenticated encryption for appointment reasons and clinical notes.

Uses Fernet from the `cryptography` library (AES-128-CBC + HMAC-SHA256,
with a fresh random IV per value). Fernet is authenticated: if stored
bytes are changed, decryption fails instead of returning wrong text.

The key comes from the CLINIC_ENCRYPTION_KEY environment variable.
It is loaded once per app in create_app() and stored on the app object.

Effect of losing the key: every encrypted reason and note becomes
permanently unreadable. There is no recovery and no password reset
for a Fernet key. Back the key up separately from the database files.

Stage note: this helper is written and tested in Stage 1, wired into
appointment reasons in Stage 3, and into clinical notes in Stage 5.
Nothing sensitive is stored unencrypted once a feature uses it.
"""
from cryptography.fernet import Fernet, InvalidToken


def make_fernet(key_text):
    """Build a Fernet object from the environment key, or raise a clear error."""
    if not key_text:
        raise ValueError(
            "CLINIC_ENCRYPTION_KEY is not set. Copy .env.example to .env "
            "and generate a key — see README.md."
        )
    try:
        return Fernet(key_text.encode("utf-8"))
    except Exception as exc:  # bad base64 / wrong length
        raise ValueError(
            "CLINIC_ENCRYPTION_KEY is not a valid Fernet key. Generate one with: "
            "python -c \"from cryptography.fernet import Fernet; "
            "print(Fernet.generate_key().decode())\""
        ) from exc


def encrypt_text(fernet, plaintext):
    """Encrypt short text; returns bytes safe to store in a BLOB column."""
    return fernet.encrypt(plaintext.encode("utf-8"))


def decrypt_text(fernet, token):
    """Decrypt bytes back to text. Raises ValueError if the data was altered."""
    try:
        return fernet.decrypt(token).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Encrypted data could not be decrypted (altered or wrong key).") from exc
