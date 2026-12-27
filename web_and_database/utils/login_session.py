'''
the one place that knows how a login is stored in the session cookie:
starting it, checking it, keeping it alive

author: shahar nitzan
'''

from datetime import datetime, timezone
from flask import session


def start_login_session(user_id, email, username, remember):
    """Log a user in. remember=True keeps them logged in across browser restarts."""
    session.permanent = remember
    session['user_email'] = email
    session['user_id'] = user_id
    session['username'] = username
    session['renewed_on'] = _today()


def is_logged_in():
    """True if this request carries a login. Also renews a remembered login."""
    if 'user_email' not in session:
        return False

    _renew()
    return True


def _renew():
    """Restart the cookie's lifetime, at most once a day.

    Done here rather than with SESSION_REFRESH_EACH_REQUEST, which would attach
    the login cookie to every response, including publicly cached ones.
    """
    if session.permanent and session.get('renewed_on') != _today():
        session['renewed_on'] = _today()  # any write makes Flask reissue the cookie


def _today():
    return datetime.now(timezone.utc).date().isoformat()
