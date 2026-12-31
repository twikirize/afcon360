"""Owner deployment record and GitHub drift tracker tests."""

from app.extensions import db


def _create_user_with_global_role(db_session, role_name: str, username: str, email: str) -> str:
    from app.identity.models.roles_permission import Role, get_or_create_role
    from app.identity.models.user import User, UserRole

    role = Role.query.filter_by(name=role_name, scope="global").first()
    if role is None:
        role = get_or_create_role(role_name, level=1 if role_name == "owner" else 3)

    user = User(
        username=username,
        email=email,
        is_verified=True,
        is_active=True,
    )
    user.set_password("TestPassword123!")
    db_session.add(user)
    db_session.flush()
    db_session.add(UserRole(user_id=user.id, role_id=role.id))
    db_session.commit()
    return str(user.public_id)


def _login(client, public_id: str) -> None:
    with client.session_transaction() as sess:
        sess["_user_id"] = public_id
        sess["_fresh"] = True


def _valid_record_form(**overrides):
    values = {
        "environment": "production",
        "release_label": "production-2026-12-31",
        "branch": "main",
        "commit_sha": "a" * 40,
        "commit_date": "2026-12-30",
        "deployed_date": "2026-12-31",
        "compare_branch": "main",
        "notes": "Recorded after the approved production deployment.",
    }
    values.update(overrides)
    return values


def test_deployment_tracker_branch_validation_and_comparison_direction():
    from app.admin.owner.deployment_status_routes import (
        _comparison_summary,
        _valid_branch_name,
    )

    assert _valid_branch_name("main")
    assert _valid_branch_name("feature/release-check")
    assert _valid_branch_name("work/deploy_2026-12-31")
    assert not _valid_branch_name("../main")
    assert not _valid_branch_name("main..other")
    assert not _valid_branch_name("-main")
    assert not _valid_branch_name("main/")
    assert not _valid_branch_name("main//release")

    status, message = _comparison_summary(7, 0)
    assert status == "behind"
    assert "7 commit(s) behind" in message

    status, message = _comparison_summary(0, 3)
    assert status == "ahead"
    assert "3 commit(s) ahead" in message

    status, message = _comparison_summary(4, 2)
    assert status == "diverged"
    assert "4 reference commits" in message
    assert "2 deployed-only commits" in message

    status, message = _comparison_summary(0, 0)
    assert status == "aligned"
    assert "matches the reference branch" in message


def test_deployment_tracker_page_requires_owner_login(client):
    response = client.get("/admin/owner/deployment-status/")
    assert response.status_code in (302, 401, 403)


def test_deployment_tracker_page_is_not_available_to_super_admin(
    app, client, db_session
):
    super_admin_public_id = _create_user_with_global_role(
        db_session, "super_admin", "deploy_tracker_super", "deploy-tracker-super@example.test"
    )
    _login(client, super_admin_public_id)

    response = client.get(
        "/admin/owner/deployment-status/",
        follow_redirects=False,
    )
    # The parent admin blueprint converts a 403 into the Super Admin's safe
    # landing page; the Owner-only deployment page itself must not render.
    assert response.status_code == 302
    assert response.location == "/admin/super"


def test_owner_can_save_deployment_record_and_invalid_sha_is_rejected(
    app, client, db_session
):
    from app.models.system_config import SystemConfig

    owner_public_id = _create_user_with_global_role(
        db_session, "owner", "deploy_tracker_owner", "deploy-tracker-owner@example.test"
    )
    _login(client, owner_public_id)

    response = client.get("/admin/owner/deployment-status/")
    assert response.status_code == 200
    assert b"Deployment & Git Version" in response.data
    assert b"Refresh GitHub comparison" in response.data

    invalid = client.post(
        "/admin/owner/deployment-status/record",
        data=_valid_record_form(commit_sha="abc123"),
        follow_redirects=False,
    )
    assert invalid.status_code == 302
    with app.app_context():
        assert SystemConfig.get("DEPLOYED_GIT_SHA", "") == ""

    saved = client.post(
        "/admin/owner/deployment-status/record",
        data=_valid_record_form(branch="release/production"),
        follow_redirects=False,
    )
    assert saved.status_code == 302

    with app.app_context():
        assert SystemConfig.get("DEPLOYMENT_ENVIRONMENT") == "production"
        assert SystemConfig.get("DEPLOYED_GIT_BRANCH") == "release/production"
        assert SystemConfig.get("DEPLOYED_GIT_SHA") == "a" * 40
        assert SystemConfig.get("DEPLOYED_GIT_COMMIT_DATE") == "2026-12-30"
        assert SystemConfig.get("DEPLOYMENT_DEPLOYED_DATE") == "2026-12-31"
        assert SystemConfig.get("DEPLOYMENT_COMPARE_BRANCH") == "main"
        assert SystemConfig.get("DEPLOYMENT_GITHUB_COMPARISON", {}) == {}


def test_only_owner_can_change_the_deployment_record(app, client, db_session):
    from app.models.system_config import SystemConfig

    user_public_id = _create_user_with_global_role(
        db_session, "user", "deploy_tracker_user", "deploy-tracker-user@example.test"
    )
    _login(client, user_public_id)

    response = client.post(
        "/admin/owner/deployment-status/record",
        data=_valid_record_form(),
        follow_redirects=False,
    )
    # Non-admin users are redirected to the public landing page by the
    # parent admin blueprint's established 403 handler.
    assert response.status_code == 302
    assert response.location == "/"
    with app.app_context():
        assert SystemConfig.get("DEPLOYED_GIT_SHA", "") == ""


def test_owner_comparison_persists_github_ahead_behind_counts(
    app, client, db_session, monkeypatch
):
    from app.admin.owner import deployment_status_routes as routes
    from app.models.system_config import SystemConfig

    owner_public_id = _create_user_with_global_role(
        db_session, "owner", "deploy_compare_owner", "deploy-compare-owner@example.test"
    )
    _login(client, owner_public_id)
    saved = client.post(
        "/admin/owner/deployment-status/record",
        data=_valid_record_form(compare_branch="main"),
        follow_redirects=False,
    )
    assert saved.status_code == 302

    target_commit = {
        "sha": "b" * 40,
        "commit": {
            "committer": {"date": "2026-12-31T08:00:00Z"},
            "message": "latest main commit\n\nbody",
        },
    }
    comparison = {
        "ahead_by": 6,
        "behind_by": 2,
        "merge_base_commit": {"sha": "c" * 40},
    }
    requested = []

    def fake_github_get(path):
        requested.append(path)
        if path == "commits/main":
            return target_commit
        if path == f"compare/{'a' * 40}...main":
            return comparison
        raise AssertionError(f"Unexpected GitHub API path: {path}")

    monkeypatch.setattr(routes, "_github_api_get", fake_github_get)
    refreshed = client.post(
        "/admin/owner/deployment-status/compare",
        follow_redirects=False,
    )
    assert refreshed.status_code == 302
    assert requested == ["commits/main", f"compare/{'a' * 40}...main"]

    with app.app_context():
        result = SystemConfig.get("DEPLOYMENT_GITHUB_COMPARISON", {})
        assert result["status"] == "diverged"
        assert result["reference_ahead_by"] == 6
        assert result["deployed_ahead_by"] == 2
        assert result["reference_sha"] == "b" * 40
        assert result["reference_commit_date"] == "2026-12-31"
        assert result["merge_base_sha"] == "c" * 40
        assert result["deployed_sha"] == "a" * 40
        assert "checked_at" in result


def test_compare_requires_a_saved_full_commit_sha(client, db_session):
    owner_public_id = _create_user_with_global_role(
        db_session, "owner", "deploy_compare_empty", "deploy-compare-empty@example.test"
    )
    _login(client, owner_public_id)

    response = client.post(
        "/admin/owner/deployment-status/compare",
        follow_redirects=False,
    )
    assert response.status_code == 302
