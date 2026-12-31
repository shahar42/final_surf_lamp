"""
Integration tests for the auth blueprint: QR-gated registration, login,
logout, and the password reset token lifecycle.
"""

from datetime import timedelta

import pytest
from freezegun import freeze_time

from ..conftest import PASSWORD, flashes

MAX_LEGACY_ID = 99999999
MAC_PRINTED = "A4:CF:12:34:56:78"
MAC_STORED = "a4cf12345678"


def registration_form(arduino_id=14, **overrides):
    data = {
        "name": "Surf Fan",
        "email": "fan@example.com",
        "password": PASSWORD,
        "arduino_id": str(arduino_id),
        "mac_address": "",
        "location": "Sdot Yam",
        "sport_type": "surfing",
        "units": "meters",
    }
    data.update(overrides)
    return data


@pytest.mark.integration
class TestRegister:
    def test_register_without_qr_shows_the_mac_field(self, client):
        """No QR needed: the page offers the MAC field instead of blocking."""
        resp = client.get("/register")
        assert resp.status_code == 200
        assert b'name="mac_address"' in resp.data
        assert not flashes(client)

    def test_register_with_mac_creates_user_and_lamp(self, client, db_session):
        from data_base import Arduino, User

        resp = client.post("/register", data=registration_form(arduino_id="", mac_address=MAC_PRINTED))

        assert resp.status_code == 302 and resp.headers["Location"].endswith("/dashboard")
        user = db_session.query(User).filter_by(email="fan@example.com").one()
        ard = db_session.query(Arduino).filter_by(user_id=user.user_id).one()
        assert ard.arduino_id == MAC_STORED  # stored exactly as pasted, normalized

    def test_register_rejects_malformed_mac(self, client, db_session):
        from data_base import User
        resp = client.post("/register", data=registration_form(arduino_id="", mac_address="A4:CF:12:34:56"))
        assert resp.status_code == 200
        assert db_session.query(User).count() == 0

    def test_register_rejects_no_mac_and_no_id(self, client, db_session):
        from data_base import User
        resp = client.post("/register", data=registration_form(arduino_id="", mac_address=""))
        assert resp.status_code == 200
        assert db_session.query(User).count() == 0

    def test_register_get_with_qr_prefills_id(self, client):
        resp = client.get("/register?id=6689108")
        assert resp.status_code == 200
        assert b'value="6689108"' in resp.data
        assert not flashes(client)

    def test_register_creates_user_arduino_location(self, client, db_session):
        from data_base import Arduino, Location, User

        resp = client.post("/register", data=registration_form(), follow_redirects=False)

        assert resp.status_code == 302 and resp.headers["Location"].endswith("/dashboard")
        user = db_session.query(User).filter_by(email="fan@example.com").one()
        assert user.username == "Surf Fan"
        assert user.location == "Sdot Yam"
        assert user.password_hash != PASSWORD
        ard = db_session.query(Arduino).filter_by(arduino_id="14").one()
        assert ard.user_id == user.user_id and ard.location == "Sdot Yam"
        loc = db_session.query(Location).filter_by(location="Sdot Yam").one()
        assert "marine-api.open-meteo.com" in loc.wave_api_url
        with client.session_transaction() as s:
            assert s["user_email"] == "fan@example.com"  # auto-login
            assert s.permanent is True

    def test_register_duplicate_arduino_id_rejected(self, client, lamp, db_session):
        from data_base import User
        before = db_session.query(User).count()
        resp = client.post("/register", data=registration_form(arduino_id="14", email="second@example.com"))
        assert resp.status_code == 200  # re-rendered with error
        assert b"This lamp is already registered" in resp.data
        assert db_session.query(User).count() == before

    def test_register_duplicate_email_rejected(self, client, lamp, db_session):
        from data_base import Arduino
        resp = client.post("/register", data=registration_form(arduino_id=77, email=lamp[1].email))
        assert resp.status_code == 200
        assert b"This email already has an account" in resp.data
        assert db_session.query(Arduino).filter_by(arduino_id="77").first() is None

    def test_register_accepts_max_legacy_id(self, client, db_session):
        from data_base import Arduino
        client.post("/register", data=registration_form(arduino_id=MAX_LEGACY_ID))
        assert db_session.query(Arduino).filter_by(arduino_id=str(MAX_LEGACY_ID)).one()

    def test_register_rejects_legacy_id_over_max(self, client, db_session):
        from data_base import User
        client.post("/register", data=registration_form(arduino_id=MAX_LEGACY_ID + 1))
        assert db_session.query(User).count() == 0

    def test_register_mac_is_stored_canonically_whatever_the_notation(self, client, db_session):
        """Every notation the user might paste lands on one stored row."""
        from data_base import Arduino
        client.post("/register", data=registration_form(arduino_id="", mac_address="a4-cf-12-34-56-78"))
        assert db_session.query(Arduino).filter_by(arduino_id=MAC_STORED).one()

    def test_register_rejects_unknown_location(self, client, db_session):
        from data_base import User
        client.post("/register", data=registration_form(location="Atlantis"))
        assert db_session.query(User).count() == 0

    def test_register_redirects_logged_in_user(self, client, lamp, login):
        login(lamp[1])
        resp = client.get("/register?id=5")
        assert resp.status_code == 302 and resp.headers["Location"].endswith("/dashboard")


@pytest.mark.integration
class TestLogin:
    def test_login_success_sets_session(self, client, lamp):
        user = lamp[1]
        resp = client.post("/login", data={"email": user.email, "password": PASSWORD})
        assert resp.status_code == 302 and resp.headers["Location"].endswith("/dashboard")
        with client.session_transaction() as s:
            assert s["user_id"] == user.user_id
            assert s.permanent is False

    def test_login_is_case_insensitive_on_email(self, client, lamp):
        resp = client.post("/login", data={"email": lamp[1].email.upper(), "password": PASSWORD})
        assert resp.headers["Location"].endswith("/dashboard")

    def test_login_remember_me_makes_session_permanent(self, client, lamp):
        client.post("/login", data={"email": lamp[1].email, "password": PASSWORD, "remember_me": "y"})
        with client.session_transaction() as s:
            assert s.permanent is True

    def test_remembered_login_is_renewed_by_visits(self, client, lamp):
        """Two visits 300 days apart: the second is past the first cookie's 400 days."""
        with freeze_time("2026-01-15 10:00:00") as clock:
            client.post("/login", data={"email": lamp[1].email, "password": PASSWORD, "remember_me": "y"})
            assert "Set-Cookie" not in client.get("/dashboard").headers  # already renewed today
            for _ in range(2):
                clock.tick(timedelta(days=300))
                resp = client.get("/dashboard")
                assert resp.status_code == 200
                assert "Expires=" in resp.headers["Set-Cookie"]

    def test_remembered_login_ends_after_400_days_unused(self, client, lamp):
        with freeze_time("2026-01-15 10:00:00") as clock:
            client.post("/login", data={"email": lamp[1].email, "password": PASSWORD, "remember_me": "y"})
            clock.tick(timedelta(days=401))
            assert client.get("/dashboard").headers["Location"].endswith("/login")

    def test_public_endpoint_never_carries_the_login_cookie(self, client, lamp):
        with freeze_time("2026-01-15 10:00:00") as clock:
            client.post("/login", data={"email": lamp[1].email, "password": PASSWORD, "remember_me": "y"})
            clock.tick(timedelta(days=2))
            resp = client.get("/api/locations/Sdot Yam/conditions")
            assert "Set-Cookie" not in resp.headers

    def test_login_wrong_password(self, client, lamp):
        resp = client.post("/login", data={"email": lamp[1].email, "password": "nope-nope-nope"})
        assert resp.status_code == 302 and resp.headers["Location"].endswith("/login")
        with client.session_transaction() as s:
            assert "user_email" not in s
        assert any("Invalid email or password" in m for m in flashes(client))

    def test_login_unknown_email_same_message(self, client):
        """No account enumeration: unknown email and wrong password read the same."""
        client.post("/login", data={"email": "ghost@example.com", "password": PASSWORD})
        assert any("Invalid email or password" in m for m in flashes(client))

    def test_logout_clears_session(self, client, lamp, login):
        login(lamp[1])
        resp = client.get("/logout")
        assert resp.headers["Location"].endswith("/login")
        with client.session_transaction() as s:
            assert "user_email" not in s


@pytest.mark.integration
class TestPasswordReset:
    @pytest.fixture
    def sent(self, monkeypatch):
        """Capture the raw token instead of sending mail."""
        calls = []
        import blueprints.auth as auth_bp
        monkeypatch.setattr(auth_bp, "send_reset_email", lambda email, username, token: calls.append((email, token)))
        return calls

    def test_forgot_password_generic_message_for_unknown_email(self, client, sent, db_session):
        from data_base import PasswordResetToken
        resp = client.post("/forgot-password", data={"email": "ghost@example.com"})
        assert resp.headers["Location"].endswith("/login")
        assert any("If an account exists" in m for m in flashes(client))
        assert sent == []
        assert db_session.query(PasswordResetToken).count() == 0

    def test_forgot_password_ignores_capitals(self, client, make_location, make_user, sent):
        make_location()
        make_user(email="Dana@Example.com")
        client.post("/forgot-password", data={"email": "dana@example.com"})
        client.post("/forgot-password", data={"email": "DANA@example.com"})
        assert [email for email, _ in sent] == ["Dana@Example.com"] * 2

    def test_forgot_password_known_email_creates_hashed_token(self, client, lamp, sent, db_session):
        import hashlib
        from data_base import PasswordResetToken

        client.post("/forgot-password", data={"email": lamp[1].email})

        assert len(sent) == 1
        email, token = sent[0]
        assert email == lamp[1].email
        row = db_session.query(PasswordResetToken).one()
        assert row.token_hash == hashlib.sha256(token.encode()).hexdigest()
        assert row.token_hash != token  # never stored raw

    def test_new_reset_request_invalidates_old_token(self, client, lamp, sent, db_session):
        import hashlib
        from data_base import PasswordResetToken
        client.post("/forgot-password", data={"email": lamp[1].email})
        client.post("/forgot-password", data={"email": lamp[1].email})
        assert len(sent) == 2
        db_session.expire_all()
        by_hash = {r.token_hash: r for r in db_session.query(PasswordResetToken).all()}
        assert len(by_hash) == 2
        first = by_hash[hashlib.sha256(sent[0][1].encode()).hexdigest()]
        second = by_hash[hashlib.sha256(sent[1][1].encode()).hexdigest()]
        assert first.is_invalidated is True
        assert second.is_invalidated is False

    def test_reset_changes_password_and_consumes_token(self, client, lamp, sent, db_session):
        from config import bcrypt
        from data_base import PasswordResetToken, User

        client.post("/forgot-password", data={"email": lamp[1].email})
        _, token = sent[0]

        resp = client.post(f"/reset-password/{token}", data={"new_password": "brand-new-password-1", "confirm_password": "brand-new-password-1"})
        assert resp.headers["Location"].endswith("/login")

        db_session.expire_all()  # drop the identity-map copy loaded by make_user
        user = db_session.query(User).filter_by(user_id=lamp[1].user_id).one()
        assert bcrypt.check_password_hash(user.password_hash, "brand-new-password-1")
        assert db_session.query(PasswordResetToken).one().used_at is not None

    def test_reset_logs_out_other_devices(self, client, flask_app, lamp, sent):
        creds = {"email": lamp[1].email, "password": PASSWORD, "remember_me": "y"}
        other_device = flask_app.test_client()
        other_device.post("/login", data=creds)
        assert other_device.get("/dashboard").status_code == 200

        client.post("/forgot-password", data={"email": lamp[1].email})
        new_password = "brand-new-password-1"
        client.post(f"/reset-password/{sent[0][1]}", data={"new_password": new_password, "confirm_password": new_password})

        assert other_device.get("/dashboard").headers["Location"].endswith("/login")
        assert other_device.get("/login").status_code == 200  # login form, no redirect loop
        client.post("/login", data={**creds, "password": new_password})
        assert client.get("/dashboard").status_code == 200

    def test_reset_from_logged_in_browser_keeps_success_message(self, client, lamp, sent, login):
        login(lamp[1])
        client.post("/forgot-password", data={"email": lamp[1].email})
        new_password = "brand-new-password-1"
        resp = client.post(f"/reset-password/{sent[0][1]}", data={"new_password": new_password, "confirm_password": new_password},
                           follow_redirects=True)
        assert resp.request.path == "/login"
        assert b"Password reset successfully" in resp.data

    def test_login_from_before_fingerprints_is_adopted(self, client, lamp, login):
        login(lamp[1])
        with client.session_transaction() as s:
            del s["password_fingerprint"]
        assert client.get("/dashboard").status_code == 200
        with client.session_transaction() as s:
            assert s["password_fingerprint"]

    def test_reset_token_single_use(self, client, lamp, sent):
        client.post("/forgot-password", data={"email": lamp[1].email})
        _, token = sent[0]
        form = {"new_password": "brand-new-password-1", "confirm_password": "brand-new-password-1"}
        client.post(f"/reset-password/{token}", data=form)
        resp = client.post(f"/reset-password/{token}", data=form)
        assert resp.headers["Location"].endswith("/forgot-password")
        assert any("Invalid or expired" in m for m in flashes(client))

    def test_reset_token_expires_after_20_minutes(self, client, lamp, sent):
        with freeze_time("2026-01-15 10:00:00") as clock:
            client.post("/forgot-password", data={"email": lamp[1].email})
            _, token = sent[0]
            clock.tick(timedelta(minutes=21))
            resp = client.post(f"/reset-password/{token}", data={"new_password": "brand-new-password-1", "confirm_password": "brand-new-password-1"})
        assert resp.headers["Location"].endswith("/forgot-password")

    def test_reset_mismatched_confirmation_rejected(self, client, lamp, sent, db_session):
        from data_base import PasswordResetToken
        client.post("/forgot-password", data={"email": lamp[1].email})
        _, token = sent[0]
        resp = client.post(f"/reset-password/{token}", data={"new_password": "brand-new-password-1", "confirm_password": "different"})
        assert resp.status_code == 200  # form re-rendered
        assert db_session.query(PasswordResetToken).one().used_at is None

    def test_bogus_token_rejected(self, client):
        resp = client.post("/reset-password/not-a-real-token", data={"new_password": "brand-new-password-1", "confirm_password": "brand-new-password-1"})
        assert resp.headers["Location"].endswith("/forgot-password")


@pytest.mark.integration
class TestLoginRateLimit:
    def test_login_rate_limit_10_per_minute(self, client, flask_app):
        from config import limiter
        limiter.enabled = True
        limiter.reset()
        try:
            codes = [client.post("/login", data={"email": "x@example.com", "password": "bad-bad-bad"}).status_code for _ in range(11)]
        finally:
            limiter.enabled = False
            limiter.reset()
        assert codes[:10] == [302] * 10
        assert codes[10] == 429

    def test_login_limit_is_per_visitor(self, client, flask_app):
        """In production X-Forwarded-For is "<visitor>, <Cloudflare>"."""
        from config import limiter

        def attempt(forwarded_for):
            return client.post("/login", data={"email": "x@example.com", "password": "bad-bad-bad"},
                               headers={"X-Forwarded-For": forwarded_for}).status_code

        limiter.enabled = True
        limiter.reset()
        try:
            for i in range(10):
                attempt(f"203.0.113.5, 104.22.160.{i}")
            assert attempt("203.0.113.5, 104.22.160.99") == 429    # same visitor, other Cloudflare address
            assert attempt("1.2.3.4, 203.0.113.5, 104.22.160.1") == 429    # forged first entry
            assert attempt("203.0.113.6, 104.22.160.1") == 302    # other visitor, same Cloudflare address
        finally:
            limiter.enabled = False
            limiter.reset()


@pytest.mark.integration
class TestMessages:
    def test_opening_the_site_logged_out_shows_no_error(self, client):
        resp = client.get("/dashboard", follow_redirects=True)
        assert b"Welcome Back" in resp.data
        assert b'role="alert"' not in resp.data

    def test_wrong_password_is_explained(self, client):
        resp = client.post("/login", data={"email": "ghost@example.com", "password": "wrong-one"}, follow_redirects=True)
        assert b"form-alert-error" in resp.data
        assert b"Invalid email or password" in resp.data
