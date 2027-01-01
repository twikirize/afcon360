"""Read-only inventory, approved legacy transition and one-way TTL seal CLI."""
from __future__ import annotations

import json

import click
from app.extensions import db


@click.group(name="transport-override")
def override_group():
    """Inspect and safely transition legacy Transport admin overrides."""


def _actor_or_fail(actor_user_id: int):
    from app.identity.models.user import User

    actor = (
        User.query
        .filter_by(id=int(actor_user_id))
        .populate_existing()
        .first()
    )
    if actor is None:
        raise click.ClickException("Actor user ID was not found.")
    return actor


@override_group.command("inventory")
@click.option(
    "--actor-user-id",
    type=click.IntRange(min=1),
    required=True,
    help="Authenticated global administrator performing the read-only inventory.",
)
def inventory(actor_user_id: int):
    """Produce a read-only inventory of legacy, malformed and finite overrides."""
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
        OverrideAuthorizationError,
    )

    try:
        actor = _actor_or_fail(actor_user_id)
        result = AdminOnlineOverrideService.inventory_legacy_overrides(actor=actor)
    except (OverrideAuthorizationError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc
    except Exception as exc:
        db.session.rollback()
        raise click.ClickException(
            f"Legacy override inventory failed: {type(exc).__name__}"
        ) from exc

    click.echo(json.dumps(result, indent=2, sort_keys=True, default=str))


@override_group.command("transition")
@click.option(
    "--actor-user-id",
    type=click.IntRange(min=1),
    required=True,
    help="Authenticated global administrator authorizing the transition.",
)
@click.option(
    "--driver-code",
    "driver_codes",
    multiple=True,
    required=True,
    help="Public driver code selected from the reviewed inventory. Repeat per driver.",
)
@click.option(
    "--grace-hours",
    type=click.Choice(["24", "72", "168"]),
    default="168",
    show_default=True,
    help="One-time transition grace period; never more than seven days.",
)
@click.option(
    "--approval-reference",
    default="",
    help="Human approval/decision reference. Required with --apply.",
)
@click.option(
    "--transition-reason",
    default="",
    help="Documented transition reason (10–500 characters). Required with --apply.",
)
@click.option(
    "--apply",
    is_flag=True,
    default=False,
    help="Apply the reviewed transition. Without this flag the command is read-only dry-run.",
)
def transition(
    actor_user_id: int,
    driver_codes: tuple[str, ...],
    grace_hours: str,
    approval_reference: str,
    transition_reason: str,
    apply: bool,
):
    """Plan or apply one audited, bounded legacy transition for selected drivers."""
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
        OverrideAuthorizationError,
    )

    if apply:
        if not approval_reference.strip():
            raise click.ClickException("--approval-reference is required with --apply.")
        if not transition_reason.strip():
            raise click.ClickException("--transition-reason is required with --apply.")
        click.confirm(
            "Apply a one-time legacy transition to only the selected driver codes?",
            abort=True,
        )

    try:
        actor = _actor_or_fail(actor_user_id)
        result = AdminOnlineOverrideService.transition_legacy_overrides(
            driver_codes=list(driver_codes),
            actor=actor,
            approval_reference=approval_reference,
            transition_reason=transition_reason,
            grace_hours=int(grace_hours),
            apply=bool(apply),
        )
    except (OverrideAuthorizationError, ValueError) as exc:
        db.session.rollback()
        raise click.ClickException(str(exc)) from exc
    except Exception as exc:
        db.session.rollback()
        raise click.ClickException(
            f"Legacy override transition failed: {type(exc).__name__}: {exc}"
        ) from exc

    click.echo(json.dumps(result, indent=2, sort_keys=True, default=str))
    if result.get("dry_run"):
        click.echo(
            "DRY RUN ONLY: no driver metadata, online state, audit or notifications were changed."
        )
    else:
        click.echo(
            "TRANSITION APPLIED: selected grants received one bounded grace expiry. "
            "Strict TTL mode remains disabled pending the separate rollout decision."
        )


@override_group.command("seal")
@click.option(
    "--actor-user-id",
    type=click.IntRange(min=1),
    required=True,
    help="Global owner or super_admin authorizing the permanent expiry lock.",
)
@click.option(
    "--approval-reference",
    default="",
    help="Human approval/decision reference. Required with --apply.",
)
@click.option(
    "--lock-reason",
    default="",
    help="Documented reason for permanently sealing strict override expiry. Required with --apply.",
)
@click.option(
    "--apply",
    is_flag=True,
    default=False,
    help="Create the one-way expiry lock. Without this flag the command is read-only dry-run.",
)
def seal(actor_user_id: int, approval_reference: str, lock_reason: str, apply: bool):
    """Permanently lock strict expiry after the reviewed legacy inventory is clean."""
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
        OverrideAuthorizationError,
        OverrideConflictError,
        OverrideFeatureDisabledError,
    )

    if apply:
        if not approval_reference.strip():
            raise click.ClickException("--approval-reference is required with --apply.")
        if not lock_reason.strip():
            raise click.ClickException("--lock-reason is required with --apply.")
        click.confirm(
            "Permanently seal Transport override expiry after confirming the clean inventory?",
            abort=True,
        )

    try:
        actor = _actor_or_fail(actor_user_id)
        result = AdminOnlineOverrideService.seal_ttl_enforcement(
            actor=actor,
            approval_reference=approval_reference,
            lock_reason=lock_reason,
            apply=bool(apply),
        )
    except (
        OverrideAuthorizationError,
        OverrideConflictError,
        OverrideFeatureDisabledError,
        ValueError,
    ) as exc:
        db.session.rollback()
        raise click.ClickException(str(exc)) from exc
    except Exception as exc:
        db.session.rollback()
        raise click.ClickException(
            f"Transport override expiry seal failed: {type(exc).__name__}"
        ) from exc

    click.echo(json.dumps(result, indent=2, sort_keys=True, default=str))
    if result.get("dry_run"):
        click.echo("DRY RUN ONLY: no policy row, driver metadata or audit record was changed.")
    elif result.get("locked"):
        click.echo(
            "STRICT EXPIRY PERMANENTLY SEALED IN THE DATABASE. Use a policy-aware "
            "release based on PR #355 or newer with the same deployment-managed "
            "TRANSPORT_OVERRIDE_POLICY_TOKEN. PostgreSQL verifies the token's SHA-256 "
            "hash before allowing driver_profiles writes. Recycle every DB pool after "
            "token provisioning or rotation. Token rotation requires an approved DBA "
            "procedure; no application unlock exists. Do not downgrade this migration or "
            "restore a pre-seal backup without approved disaster recovery. Database "
            "superusers and table owners remain the trust boundary."
        )
