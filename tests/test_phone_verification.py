from datetime import datetime, timezone
import inspect
from types import SimpleNamespace

from flask import Flask

from app.auth import routes as auth_routes
from app.auth.config_model import AuthConfiguration
from app.auth.otp_service import OTPService
from app.auth.phone_verification import PhoneVerificationService


def _request_app():
    app = Flask("phone-verification-tests")
    app.secret_key = "phone-verification-test-secret"
    app.add_url_rule("/", endpoint="index", view_func=lambda: "ok")
    app.add_url_rule(
        "/account",
        endpoint="profile.account_overview",
        view_func=lambda: "account",
    )
    app.add_url_rule(
        "/verify-phone",
        endpoint="auth.verify_phone",
        view_func=lambda: "ok",
    )
    app.add_url_rule(
        "/verify-email",
        endpoint="auth.verify_email_code",
        view_func=lambda: "ok",
    )
    return app


def _user():
    return SimpleNamespace(
        id=7,
        public_id="user-public-id",
        email="person@example.com",
        email_verified=True,
        email_verified_at=datetime.now(timezone.utc),
        is_verified=True,
        phone="+256700000001",
        phone_verified=False,
        phone_verified_at=None,
        activated_at=None,
    )


def _profile():
    return SimpleNamespace(
        phone_number="+256700000000",
        phone_verified=False,
    )


def test_phone_verification_updates_user_and_profile(monkeypatch):
    user = _user()
    profile = _profile()
    app = _request_app()

    monkeypatch.setattr(auth_routes, "current_user", user)
    monkeypatch.setattr(
        "app.profile.models.get_profile_by_user",
        lambda _: profile,
    )
    monkeypatch.setattr(
        OTPService,
        "verify_otp",
        staticmethod(lambda **_: (True, "OTP verified successfully")),
    )
    monkeypatch.setattr(auth_routes.db.session, "commit", lambda: None)

    with app.test_request_context("/verify-phone", method="POST", data={"code": "123456"}):
        response = inspect.unwrap(auth_routes.verify_phone)()

    assert response.status_code == 302
    assert user.phone_verified is True
    assert isinstance(user.phone_verified_at, datetime)
    assert profile.phone_verified is True
    assert response.headers["Location"] == "/account"


def test_invalid_phone_code_keeps_both_identity_layers_unverified(monkeypatch):
    user = _user()
    profile = _profile()
    app = _request_app()

    monkeypatch.setattr(auth_routes, "current_user", user)
    monkeypatch.setattr(
        "app.profile.models.get_profile_by_user",
        lambda _: profile,
    )
    monkeypatch.setattr(
        OTPService,
        "verify_otp",
        staticmethod(lambda **_: (False, "Invalid OTP")),
    )

    with app.test_request_context("/verify-phone", method="POST", data={"code": "000000"}):
        response = inspect.unwrap(auth_routes.verify_phone)()

    assert response.status_code == 302
    assert user.phone_verified is False
    assert user.phone_verified_at is None
    assert profile.phone_verified is False


def test_request_code_uses_account_email_as_temporary_transport(monkeypatch):
    user = _user()
    profile = _profile()
    sent = {}

    monkeypatch.setattr(OTPService, "generate_otp", staticmethod(lambda length=6: "654321"))
    monkeypatch.setattr(
        OTPService,
        "store_otp",
        staticmethod(lambda **kwargs: sent.update(stored=kwargs) or True),
    )
    monkeypatch.setattr(
        OTPService,
        "send_email_otp_checked",
        staticmethod(lambda **kwargs: sent.update(delivery=kwargs) or {"success": True}),
    )

    result = PhoneVerificationService.request_code(user, profile, "+256701111111")

    assert result["success"] is True
    assert sent["stored"]["identifier"] == user.email
    assert sent["stored"]["purpose"] == "phone_verification"
    assert sent["delivery"]["email"] == user.email
    assert user.phone == "+256701111111"
    assert profile.phone_number == "+256701111111"
    assert user.phone_verified is False


def test_failed_email_delivery_invalidates_stored_phone_code(monkeypatch):
    user = _user()
    profile = _profile()
    invalidated = []

    monkeypatch.setattr(OTPService, "generate_otp", staticmethod(lambda length=6: "654321"))
    monkeypatch.setattr(OTPService, "store_otp", staticmethod(lambda **_: True))
    monkeypatch.setattr(
        OTPService,
        "send_email_otp_checked",
        staticmethod(lambda **_: {"success": False, "message": "delivery failed"}),
    )
    monkeypatch.setattr(
        OTPService,
        "invalidate_otp",
        staticmethod(lambda identifier, purpose: invalidated.append((identifier, purpose)) or True),
    )

    result = PhoneVerificationService.request_code(user, profile, profile.phone_number)

    assert result["success"] is False
    assert invalidated == [(user.email, "phone_verification")]


def test_phone_verification_transport_defaults_to_email():
    config = AuthConfiguration(otp_channels={"email": {"enabled": True}})

    assert config.get_phone_verification_transport() == "email"


def test_owner_selected_sms_transport_delivers_using_configured_provider(app, monkeypatch):
    user = _user()
    profile = _profile()
    delivered = {}
    config = AuthConfiguration(
        otp_channels={"phone_verification": {"transport": "sms"}},
        twilio_enabled=True,
        twilio_account_sid="AC123",
        twilio_auth_token="secret",
        twilio_phone_number="+123456789",
        sms_provider_preference="twilio",
    )

    monkeypatch.setattr(AuthConfiguration, "get_config", classmethod(lambda cls: config))
    monkeypatch.setattr(OTPService, "generate_otp", staticmethod(lambda length=6: "654321"))
    monkeypatch.setattr(OTPService, "store_otp", staticmethod(lambda **_: True))
    monkeypatch.setattr(
        "app.auth.phone_verification.SMSService",
        lambda **kwargs: delivered.update(service=kwargs) or SimpleNamespace(
            send_message=lambda phone_number, message: delivered.update(
                phone=phone_number, message=message
            ) or {"success": True, "provider": "twilio"}
        ),
    )

    app.config["SMS_DELIVERY_ENABLED"] = True
    with app.app_context():
        result = PhoneVerificationService.request_code(user, profile, "+256701111111")

    assert result["success"] is True
    assert result["transport"] == "sms"
    assert delivered["service"]["provider"] == "twilio"
    assert delivered["phone"] == "+256701111111"
    assert user.phone_verified is False


def test_sms_transport_fails_closed_when_no_provider_is_configured(app, monkeypatch):
    user = _user()
    profile = _profile()
    invalidated = []
    config = AuthConfiguration(
        otp_channels={"phone_verification": {"transport": "sms"}},
        twilio_enabled=False,
        africa_talking_enabled=False,
    )

    monkeypatch.setattr(AuthConfiguration, "get_config", classmethod(lambda cls: config))
    monkeypatch.setattr(OTPService, "generate_otp", staticmethod(lambda length=6: "654321"))
    monkeypatch.setattr(OTPService, "store_otp", staticmethod(lambda **_: True))
    monkeypatch.setattr(
        OTPService,
        "invalidate_otp",
        staticmethod(lambda identifier, purpose: invalidated.append((identifier, purpose)) or True),
    )

    app.config["SMS_DELIVERY_ENABLED"] = True
    with app.app_context():
        result = PhoneVerificationService.request_code(user, profile, "+256701111111")

    assert result["success"] is False
    assert result["code"] == "sms_unavailable"
    assert invalidated == [(user.email, "phone_verification")]



def test_saved_sms_choice_routes_to_email_while_global_sms_switch_is_off(app, monkeypatch):
    user = _user()
    profile = _profile()
    config = AuthConfiguration(
        otp_channels={"phone_verification": {"transport": "sms"}},
        twilio_enabled=True,
        africa_talking_enabled=True,
    )
    delivered = {}

    monkeypatch.setattr(AuthConfiguration, "get_config", classmethod(lambda cls: config))
    monkeypatch.setattr(OTPService, "generate_otp", staticmethod(lambda length=6: "654321"))
    monkeypatch.setattr(OTPService, "store_otp", staticmethod(lambda **_: True))
    monkeypatch.setattr(
        OTPService,
        "send_email_otp_checked",
        staticmethod(lambda **kwargs: delivered.update(kwargs) or {"success": True}),
    )
    monkeypatch.setattr(
        PhoneVerificationService,
        "_send_sms_code",
        staticmethod(lambda **kwargs: (_ for _ in ()).throw(AssertionError("SMS must not be attempted"))),
    )

    app.config["SMS_DELIVERY_ENABLED"] = False
    with app.app_context():
        result = PhoneVerificationService.request_code(user, profile, profile.phone_number)

    assert result["success"] is True
    assert result["transport"] == "email"
    assert delivered["email"] == user.email
    assert delivered["purpose"] == "phone_verification"



def test_phone_verification_is_blocked_until_email_is_verified(monkeypatch):
    user = _user()
    user.email_verified = False
    user.is_verified = False
    profile = _profile()

    monkeypatch.setattr(
        OTPService,
        "store_otp",
        staticmethod(lambda **_: (_ for _ in ()).throw(AssertionError("OTP must not be stored"))),
    )
    monkeypatch.setattr(
        OTPService,
        "send_email_otp_checked",
        staticmethod(lambda **_: (_ for _ in ()).throw(AssertionError("Phone code must not be sent"))),
    )

    result = PhoneVerificationService.request_code(user, profile, profile.phone_number)

    assert result["success"] is False
    assert result["code"] == "email_not_verified"
    assert user.phone_verified is False


def test_legacy_phone_channel_sends_code_to_verified_email_and_then_verifies_phone(monkeypatch):
    from app.auth.pending_registration import start_channel_verification, verify_channel_otp
    from app.identity.models.user import User

    user = _user()
    stored = {}
    delivered = {}

    monkeypatch.setattr(
        User,
        "query",
        SimpleNamespace(get=lambda user_id: user if user_id == user.id else None),
    )
    monkeypatch.setattr(OTPService, "generate_otp", staticmethod(lambda length=6: "732915"))
    monkeypatch.setattr(
        OTPService,
        "generate_sms_otp",
        staticmethod(lambda **_: (_ for _ in ()).throw(AssertionError("SMS OTP generator must not be used"))),
    )
    monkeypatch.setattr(
        OTPService,
        "store_otp",
        staticmethod(lambda **kwargs: stored.update(kwargs) or True),
    )
    monkeypatch.setattr(
        OTPService,
        "send_sms_otp",
        staticmethod(lambda **_: (_ for _ in ()).throw(AssertionError("SMS delivery must not be attempted"))),
    )
    monkeypatch.setattr(
        OTPService,
        "send_email_otp_checked",
        staticmethod(lambda **kwargs: delivered.update(kwargs) or {"success": True}),
    )
    monkeypatch.setattr(
        OTPService,
        "verify_sms_otp",
        staticmethod(lambda **kwargs: kwargs.get("otp") == "732915"),
    )
    app = _request_app()
    with app.app_context():
        monkeypatch.setattr("app.extensions.db.session.commit", lambda: None)
        started, message, debug_otp = start_channel_verification(user.id, "sms")
        verified, _ = verify_channel_otp(user.id, "sms", "732915")

    assert started is True
    assert "person@example.com" in message
    assert debug_otp is None
    assert stored == {
        "identifier": str(user.id),
        "otp": "732915",
        "purpose": "sms_verification",
        "ttl": 300,
    }
    assert delivered["email"] == user.email
    assert delivered["otp"] == "732915"
    assert delivered["purpose"] == "sms_verification"
    assert verified is True
    assert user.phone_verified is True
    assert user.phone_verified_at is not None

def test_legacy_phone_channel_uses_sms_after_global_switch_is_enabled(app, monkeypatch):
    from app.auth.pending_registration import start_channel_verification
    from app.identity.models.user import User

    user = _user()
    sent = {}

    monkeypatch.setattr(
        User,
        "query",
        SimpleNamespace(get=lambda user_id: user if user_id == user.id else None),
    )
    monkeypatch.setattr(
        OTPService,
        "generate_sms_otp",
        staticmethod(lambda length=6: "319572"),
    )
    monkeypatch.setattr(
        OTPService,
        "send_sms_otp",
        staticmethod(lambda **kwargs: sent.update(kwargs) or (True, kwargs["otp"])),
    )
    monkeypatch.setattr(
        OTPService,
        "send_email_otp_checked",
        staticmethod(lambda **_: (_ for _ in ()).throw(AssertionError("Email is not the active delivery channel"))),
    )

    app.config["SMS_DELIVERY_ENABLED"] = True
    with app.app_context():
        started, message, debug_otp = start_channel_verification(user.id, "sms")

    assert started is True
    assert "SMS" in message
    assert sent == {
        "phone": user.phone,
        "otp": "319572",
        "internal_user_id": user.id,
    }
    assert debug_otp == "319572"


def test_verify_phone_prefills_signup_number_from_user_when_profile_copy_is_missing(monkeypatch):
    user = _user()
    profile = _profile()
    profile.phone_number = ""
    app = _request_app()

    monkeypatch.setattr(auth_routes, "current_user", user)
    monkeypatch.setattr(
        "app.profile.models.get_profile_by_user",
        lambda _: profile,
    )
    monkeypatch.setattr(
        AuthConfiguration,
        "get_config",
        classmethod(lambda cls: None),
    )
    monkeypatch.setattr(
        auth_routes,
        "render_template",
        lambda template, **context: context,
    )

    with app.test_request_context("/verify-phone", method="GET"):
        context = inspect.unwrap(auth_routes.verify_phone)()

    assert context["phone_number"] == user.phone
    assert context["email_verified"] is True
    assert context["phone_verified"] is False
    assert context["phone_code_sent"] is False


def test_resend_email_from_phone_gate_opens_email_code_page_and_resumes_phone(monkeypatch):
    user = _user()
    user.is_authenticated = True
    user.is_verified = False
    user.email_verified = False
    user.email_verified_at = None
    app = _request_app()

    monkeypatch.setattr(auth_routes, "current_user", user)
    monkeypatch.setattr(
        "app.auth.email.send_verification_email",
        lambda _: True,
    )

    with app.test_request_context(
        "/resend-verification",
        method="GET",
        headers={"Referer": "http://localhost/verify-phone"},
    ):
        response = inspect.unwrap(auth_routes.resend_verification)()
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/verify-email")
        assert auth_routes.session.get("post_email_verification_redirect") == "/verify-phone"


def test_successful_email_code_returns_to_phone_gate_when_requested(monkeypatch):
    user = _user()
    app = _request_app()

    monkeypatch.setattr(auth_routes, "current_user", user)
    monkeypatch.setattr(
        "app.auth.email.verify_email_code",
        lambda user_id, code: (True, "Email verified"),
    )

    with app.test_request_context(
        "/verify-email",
        method="POST",
        data={"code": "123456"},
    ):
        auth_routes.session["post_email_verification_redirect"] = "/verify-phone"
        response = inspect.unwrap(auth_routes.verify_email_code)()

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/verify-phone")
