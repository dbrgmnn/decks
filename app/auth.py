import hashlib
import hmac
import os
import re
import secrets
import time
from datetime import datetime, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException, Request

from . import db
from .i18n import error


POPULAR_TZ = [
    "UTC", "Pacific/Honolulu", "America/Anchorage", "America/Los_Angeles", "America/Denver", "America/Chicago",
    "America/New_York", "America/Toronto", "America/Mexico_City", "America/Bogota", "America/Sao_Paulo",
    "America/Argentina/Buenos_Aires", "Atlantic/Reykjavik", "Europe/London", "Europe/Dublin", "Europe/Lisbon",
    "Europe/Madrid", "Europe/Paris", "Europe/Berlin", "Europe/Amsterdam", "Europe/Rome", "Europe/Zurich",
    "Europe/Vienna", "Europe/Warsaw", "Europe/Prague", "Europe/Stockholm", "Europe/Athens", "Europe/Kyiv",
    "Europe/Istanbul", "Europe/Minsk", "Europe/Moscow", "Africa/Cairo", "Africa/Lagos", "Africa/Johannesburg",
    "Asia/Jerusalem", "Asia/Dubai", "Asia/Tbilisi", "Asia/Yerevan", "Asia/Baku", "Asia/Tashkent", "Asia/Karachi",
    "Asia/Almaty", "Asia/Kolkata", "Asia/Dhaka", "Asia/Bangkok", "Asia/Shanghai", "Asia/Singapore",
    "Asia/Hong_Kong", "Asia/Tokyo", "Asia/Seoul", "Australia/Perth", "Australia/Sydney", "Pacific/Auckland",
]
HTTPS_ONLY = os.environ.get("HTTPS_ONLY") == "1"

# Argon2id with the OWASP minimum parameters (light enough for a Raspberry Pi)
_ph = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
_DUMMY = None

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ALLOW_SIGNUP = os.environ.get("ALLOW_SIGNUP", "1") != "0"
SIGNUP_EMAILS = {
    value.strip().casefold()
    for value in os.environ.get("SIGNUP_EMAILS", "").split(",")
    if value.strip()
}
COMMON = {
    "password", "password1", "12345678", "123456789", "1234567890", "qwertyui", "qwerty123",
    "iloveyou", "11111111", "00000000", "abcd1234", "admin123", "letmein1", "welcome1",
}

# Tiny in-memory rate limiter (resets on restart, fine for a home server)
_fails = {}
_last_prune = 0.0
MAX_WINDOW = 3600


def _prune(now):
    # Drop stale buckets so an attacker cannot grow _fails without bound by
    # cycling through random emails.
    global _last_prune
    if now - _last_prune < 300:
        return
    _last_prune = now
    for key in list(_fails):
        kept = [t for t in _fails[key] if now - t < MAX_WINDOW]
        if kept:
            _fails[key] = kept
        else:
            del _fails[key]


def tz_options(current):
    """[(zone, label)] sorted by current UTC offset; the user's own zone is always included."""
    # Offsets change only a couple of times a year, so cache a day's labels
    # instead of rebuilding 50+ ZoneInfo objects on every home page render.
    return _tz_options(current, datetime.now(timezone.utc).strftime("%Y-%m-%d"))


@lru_cache(maxsize=64)
def _tz_options(current, _day):
    zones = POPULAR_TZ + (
        [current] if current and current not in POPULAR_TZ and valid_tz(current) else []
    )
    out = []
    for z in zones:
        mins = int(datetime.now(ZoneInfo(z)).utcoffset().total_seconds() // 60)
        h, m = divmod(abs(mins), 60)
        city = z.split("/")[-1].replace("_", " ")
        out.append((mins, z, f"(UTC{'+' if mins >= 0 else '-'}{h:02d}:{m:02d}) {city}"))
    return [(z, label) for _, z, label in sorted(out, key=lambda t: (t[0], t[2]))]


def secret_key():
    if os.environ.get("SESSION_SECRET"):
        return os.environ["SESSION_SECRET"]
    f = db.DATA_DIR / ".session_secret"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(secrets.token_hex(32))
        f.chmod(0o600)
    return f.read_text().strip()


def hash_pw(pw):
    return _ph.hash(pw)


def dummy_hash():
    """Hash for unknown emails, computed once on first failed login.

    Keeping it lazy removes Argon2 from the import path, which is noticeable on
    a Raspberry Pi and does not change the timing-equalization behaviour.
    """
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = _ph.hash("dummy-password")
    return _DUMMY


def valid_tz(tz):
    try:
        ZoneInfo(tz)
        return True
    except (ZoneInfoNotFoundError, ValueError):
        return False


def generate_api_token():
    return f"dlk_{secrets.token_urlsafe(32)}"


def hash_api_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_api_token(hashed, token):
    if not hashed or len(token) > 256:
        return False
    if hashed.startswith("$argon2"):
        try:
            return _ph.verify(hashed, token)
        except (VerificationError, InvalidHashError):
            return False
    try:
        return hmac.compare_digest(hashed, hash_api_token(token))
    except (TypeError, ValueError):
        return False


def _user_dict(row):
    if row is None:
        return None
    return {"id": row["id"], "email": row["email"], "name": row["name"], "tz": row["tz"], "lang": row["lang"]}


def _remember_lang(request, user):
    """Let error handlers answer in the account language without another query."""
    if user and user.get("lang"):
        request.state.lang = user["lang"]
    return user


def verify(hashed, pw):
    if len(pw) > 128:
        return False
    try:
        return _ph.verify(hashed, pw)
    except (VerificationError, InvalidHashError):
        return False


def clean_email(email):
    email = email.strip().lower()
    if len(email) > 254 or not EMAIL_RE.match(email):
        raise error(400, "error.invalid_email")
    return email


def signup_allowed(email):
    """An allowlist takes priority over the all-or-nothing signup switch."""
    if SIGNUP_EMAILS:
        return email.casefold() in SIGNUP_EMAILS
    return ALLOW_SIGNUP


def signup_available():
    return bool(SIGNUP_EMAILS) or ALLOW_SIGNUP


def check_password(pw):
    if len(pw) < 8:
        raise error(400, "error.password_short")
    if len(pw) > 128:
        raise error(400, "error.password_long")
    if pw.lower() in COMMON or len(set(pw)) < 4:
        raise error(400, "error.password_weak")


def blocked(key, limit=5, window=600):
    now = time.time()
    _prune(now)
    _fails[key] = [t for t in _fails.get(key, []) if now - t < window]
    return len(_fails[key]) >= limit


def fail(key):
    _fails.setdefault(key, []).append(time.time())


def clear(key):
    _fails.pop(key, None)


def ip(request: Request):
    return request.client.host if request.client else "?"


def current_user(request: Request):
    uid = request.session.get("uid")
    row = None
    if uid:
        with db.conn() as c:
            row = c.execute(
                "SELECT id, email, name, tz, lang, token_version FROM users WHERE id=?", (uid,)
            ).fetchone()
        # A stale cookie (after sign-out or a password change) carries an older
        # token_version than the database and is treated as no session at all.
        if row and row["token_version"] != request.session.get("tv"):
            row = None
    if row:
        return _remember_lang(request, _user_dict(row))
    request.session.clear()
    if request.url.path.startswith("/api/"):
        raise error(401, "error.sign_in_required")
    raise HTTPException(303, headers={"Location": "/login"})


def current_user_or_token(request: Request):
    uid = request.session.get("uid")
    if uid:
        with db.conn() as c:
            row = c.execute(
                "SELECT id, email, name, tz, lang, token_version FROM users WHERE id=?", (uid,)
            ).fetchone()
        if row and row["token_version"] == request.session.get("tv"):
            return _remember_lang(request, _user_dict(row))
        request.session.clear()

    auth_header = request.headers.get('Authorization', '')
    token = ''
    if auth_header.lower().startswith('bearer '):
        token = auth_header[7:].strip()
    if not token:
        token = request.headers.get('X-API-Token', '').strip()

    if token and len(token) <= 256:
        digest = hash_api_token(token)
        with db.conn() as c:
            row = c.execute(
                'SELECT id, email, name, tz, lang, api_token_hash FROM users WHERE api_token_hash=?',
                (digest,),
            ).fetchone()
            if row:
                return _remember_lang(request, _user_dict(row))
            legacy = c.execute(
                'SELECT id, email, name, tz, lang, api_token_hash FROM users WHERE api_token_hash LIKE "$argon2%"',
            ).fetchall()
            for candidate in legacy:
                if not verify_api_token(candidate['api_token_hash'], token):
                    continue
                c.execute('UPDATE users SET api_token_hash=? WHERE id=?', (digest, candidate['id']))
                return _remember_lang(request, _user_dict(candidate))

    if request.url.path.startswith('/api/'):
        raise error(401, 'error.sign_in_required')
    raise HTTPException(303, headers={'Location': '/login'})
