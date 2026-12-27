'''
the one place that knows how a login is stored in the session cookie:
starting it, checking it, keeping it alive, ending it when the password changes

author: shahar nitzan
'''

import hashlib
import hmac
from datetime import datetime, timezone
from flask import current_app, session
from data_base import SessionLocal, User

LOGIN_KEYS = ('user_email', 'user_id', 'username', 'user_location', 'renewed_on', 'password_fingerprint')


def start_login_session(user_id, email, username, password_hash, remember):
    """Log a user in. remember=True keeps them logged in across browser restarts."""
    session.permanent = remember
    session['user_email'] = email
    session['user_id'] = user_id
    session['username'] = username
    session['renewed_on'] = _today()
    session['password_fingerprint'] = password_fingerprint(password_hash)


def is_logged_in():
    """True if this request carries a login made with the user's current password.

    Also renews a remembered login, and drops one that is no longer valid.
    """
    if 'user_email' not in session:
        return False

    password_hash = _current_password_hash(session.get('user_id'))
    if password_hash is None or not _matches_password(password_hash):
        _drop_login()
        return False

    _renew()
    return True


def password_fingerprint(password_hash):
    """Stand-in for the password hash that is safe to put in a readable cookie."""
    key = current_app.config['SECRET_KEY'].encode()
    return hmac.new(key, password_hash.encode(), hashlib.sha256).hexdigest()


def _current_password_hash(user_id):
    db = SessionLocal()
    try:
        return db.query(User.password_hash).filter(User.user_id == user_id).scalar()
    finally:
        db.close()


def _matches_password(password_hash):
    expected = password_fingerprint(password_hash)
    # Logins from before fingerprints existed get one on their next visit.
    # Remove this once those cookies have expired, 30 days after deploy.
    actual = session.setdefault('password_fingerprint', expected)
    return hmac.compare_digest(actual, expected)


def _drop_login():
    """Remove the login but keep pending flash messages."""
    for key in LOGIN_KEYS:
        session.pop(key, None)
    session.permanent = False


def _renew():
    """Restart the cookie's lifetime, at most once a day.

    Done here rather than with SESSION_REFRESH_EACH_REQUEST, which would attach
    the login cookie to every response, including publicly cached ones.
    """
    if session.permanent and session.get('renewed_on') != _today():
        session['renewed_on'] = _today()  # any write makes Flask reissue the cookie


def _today():
    return datetime.now(timezone.utc).date().isoformat()
