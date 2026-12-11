"""Metadata contracts for persisted AuthConfiguration defaults."""


def test_moderator_otp_model_server_defaults_match_existing_migration():
    from app.auth.config_model import AuthConfiguration

    expected = {
        "moderator_otp_access_enabled": "false",
        "moderator_otp_allowed_roles": '["super_admin", "owner"]',
        "moderator_otp_audit_retention_days": "90",
        "moderator_otp_max_requests_per_hour": "10",
        "moderator_otp_require_reason": "true",
        "moderator_otp_notify_user": "true",
    }
    for column_name, default_sql in expected.items():
        column = AuthConfiguration.__table__.columns[column_name]
        assert column.server_default is not None, column_name
        assert str(column.server_default.arg) == default_sql, column_name
