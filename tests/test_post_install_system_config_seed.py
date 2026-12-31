"""PostgreSQL regression coverage for the post-install SystemConfig seeder."""
from __future__ import annotations

import uuid

from app.auth import post_install_seed
from app.models.system_config import SystemConfig


def test_seed_system_configs_sets_required_soft_delete_flag_and_is_idempotent(
    db_session, monkeypatch
):
    key = f"ci_seed_contract_{uuid.uuid4().hex}"
    monkeypatch.setattr(
        post_install_seed,
        "SYSTEM_CONFIG_DEFAULTS",
        [(key, "true", "CI seed soft-delete regression")],
    )

    first_count = post_install_seed.seed_system_configs(verbose=False)
    db_session.expire_all()

    row = SystemConfig.query.filter_by(key=key).one()
    assert first_count == 1
    assert row.value == "true"
    assert row.is_deleted is False

    second_count = post_install_seed.seed_system_configs(verbose=False)
    db_session.expire_all()

    row = SystemConfig.query.filter_by(key=key).one()
    assert second_count == 1
    assert row.value == "true"
    assert row.is_deleted is False
