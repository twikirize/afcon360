"""Create one-way Transport override policy seal and token-authenticated DB fence.

Revision ID: 20270101010000
Revises: 20261231103000
Create Date: 2027-01-01
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "20270101010000"
down_revision = "20261231103000"
branch_labels = None
depends_on = None


def upgrade():
    # Required for SHA-256 verification of the per-deployment policy token.
    # The extension is shared infrastructure and is intentionally not dropped.
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA public")
    # Relocate a pre-existing pgcrypto installation if it lives elsewhere;
    # the trigger functions reference public.digest explicitly.
    op.execute("""
        DO $extension$
        DECLARE
            installed_schema text;
        BEGIN
            SELECT namespace.nspname
              INTO installed_schema
              FROM pg_extension AS extension
              JOIN pg_namespace AS namespace
                ON namespace.oid = extension.extnamespace
             WHERE extension.extname = 'pgcrypto';
            IF installed_schema IS DISTINCT FROM 'public' THEN
                ALTER EXTENSION pgcrypto SET SCHEMA public;
            END IF;
        END;
        $extension$;
    """)

    # Drain in-flight driver writes before backfill and trigger installation.
    # This closes the upgrade window where an older app could write a grant
    # after the backfill but before the event-capture trigger becomes active.
    op.execute("LOCK TABLE public.driver_profiles IN SHARE ROW EXCLUSIVE MODE")

    op.create_table(
        "transport_admin_override_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("event_uuid", sa.String(length=36), nullable=False),
        sa.Column("driver_id", sa.BigInteger(), nullable=False),
        sa.Column("driver_code", sa.String(length=20), nullable=True),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("grant_id", sa.String(length=128), nullable=True),
        sa.Column("actor_user_id", sa.BigInteger(), nullable=True),
        sa.Column("purpose", sa.String(length=64), nullable=True),
        sa.Column("duration_hours", sa.SmallInteger(), nullable=True),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("event_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("source_audit_id", sa.BigInteger(), nullable=True),
        sa.PrimaryKeyConstraint(
            "id",
            name="pk_transport_admin_override_events",
        ),
        sa.UniqueConstraint(
            "event_uuid",
            name="uq_transport_admin_override_event_uuid",
        ),
        sa.UniqueConstraint(
            "source_audit_id",
            name="uq_transport_admin_override_source_audit",
        ),
        sa.CheckConstraint(
            "event_type IN ("
            "'grant', 'renew', 'legacy_transition', 'revoke', "
            "'expire', 'first_online', 'reminder_24h'"
            ")",
            name="ck_transport_admin_override_event_type",
        ),
        sa.CheckConstraint(
            "duration_hours IS NULL OR duration_hours IN (24, 72, 168)",
            name="ck_transport_admin_override_event_duration",
        ),
    )
    op.create_index(
        "ix_transport_admin_override_event_driver_type",
        "transport_admin_override_events",
        ["driver_id", "event_type", "id"],
    )

    # Backfill historic grant evidence before installing immutability guards.
    # DataChangeLog is a mirror; after this migration the new table is the
    # durable source used by runtime policy checks.
    op.execute("""
        INSERT INTO public.transport_admin_override_events (
            event_uuid, driver_id, driver_code, event_type, grant_id,
            actor_user_id, purpose, duration_hours, event_at, reason,
            payload, source_audit_id
        )
        SELECT
            gen_random_uuid()::text,
            audit.entity_id::bigint,
            left(source.new_value ->> 'driver_code', 20),
            right(
                audit.operation,
                length(audit.operation) -
                    length('driver_admin_online_override_')
            ),
            left(source.new_value ->> 'grant_id', 128),
            audit.changed_by,
            left(source.new_value ->> 'purpose', 64),
            CASE
                WHEN COALESCE(source.new_value ->> 'duration_hours', '') IN ('24', '72', '168')
                THEN (source.new_value ->> 'duration_hours')::smallint
                ELSE NULL
            END,
            audit.created_at,
            left(source.new_value ->> 'reason', 500),
            jsonb_build_object(
                'source', 'data_change_logs_migration_backfill',
                'old_value', source.old_value,
                'new_value', source.new_value
            ),
            audit.id
        FROM public.data_change_logs AS audit
        CROSS JOIN LATERAL (
            SELECT
                COALESCE(audit.new_value::jsonb, '{}'::jsonb) AS new_value,
                COALESCE(audit.old_value::jsonb, '{}'::jsonb) AS old_value
        ) AS source
        WHERE audit.entity_type = 'transport_driver'
          AND audit.entity_id ~ '^[0-9]+$'
          AND audit.operation IN (
              'driver_admin_online_override_grant',
              'driver_admin_online_override_renew',
              'driver_admin_online_override_legacy_transition'
          )
    """)

    op.execute("""
        CREATE FUNCTION public.transport_admin_override_event_immutable_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            RAISE EXCEPTION
                'Transport admin override event ledger is append-only'
                USING ERRCODE = '55000';
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_admin_override_event_immutable
        BEFORE UPDATE OR DELETE ON public.transport_admin_override_events
        FOR EACH ROW
        EXECUTE FUNCTION public.transport_admin_override_event_immutable_guard();
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_admin_override_event_no_truncate
        BEFORE TRUNCATE ON public.transport_admin_override_events
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.transport_admin_override_event_immutable_guard();
    """)

    op.execute("""
        CREATE FUNCTION public.transport_driver_override_event_capture()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            old_override jsonb := '{}'::jsonb;
            new_override jsonb := '{}'::jsonb;
            old_enabled text;
            new_enabled text;
            old_grant_id text;
            new_grant_id text;
            old_expires_at text;
            new_expires_at text;
            event_kind text;
            actor_text text;
            actor_id bigint;
            duration_text text;
            duration_value smallint;
            grant_id_value text;
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                old_override := COALESCE(
                    OLD.driver_metadata -> 'admin_online_override',
                    '{}'::jsonb
                );
            END IF;
            new_override := COALESCE(
                NEW.driver_metadata -> 'admin_online_override',
                '{}'::jsonb
            );

            IF old_override IS NOT DISTINCT FROM new_override THEN
                RETURN NEW;
            END IF;

            old_enabled := old_override ->> 'enabled';
            new_enabled := new_override ->> 'enabled';
            old_grant_id := old_override ->> 'grant_id';
            new_grant_id := new_override ->> 'grant_id';
            old_expires_at := old_override ->> 'expires_at';
            new_expires_at := new_override ->> 'expires_at';

            -- Record normal first-use separately from a grant/renewal change.
            IF NULLIF(old_override ->> 'first_used_at', '') IS NULL
               AND NULLIF(new_override ->> 'first_used_at', '') IS NOT NULL THEN
                event_kind := 'first_online';
            ELSIF new_enabled = 'true'
               AND new_override ->> 'legacy_transition' = 'true'
               AND (
                   old_enabled IS DISTINCT FROM 'true'
                   OR old_grant_id IS DISTINCT FROM new_grant_id
               ) THEN
                event_kind := 'legacy_transition';
            ELSIF new_enabled = 'true'
               AND (
                   new_override ? 'grant_id'
                   OR new_override ? 'expires_at'
                   OR new_override ? 'duration_hours'
               ) THEN
                IF old_enabled = 'true'
                   AND (
                       old_grant_id IS DISTINCT FROM new_grant_id
                       OR old_expires_at IS DISTINCT FROM new_expires_at
                   ) THEN
                    event_kind := 'renew';
                ELSIF old_enabled IS DISTINCT FROM 'true' THEN
                    event_kind := 'grant';
                END IF;
            ELSIF NULLIF(new_override ->> 'expired_at', '') IS NOT NULL
               OR NULLIF(new_override ->> 'expiry_failure_reason', '') IS NOT NULL THEN
                event_kind := 'expire';
            ELSIF NULLIF(new_override ->> 'revoked_at', '') IS NOT NULL
               OR (
                   old_enabled = 'true'
                   AND new_enabled IS DISTINCT FROM 'true'
               )
               OR (
                   old_enabled = 'true'
                   AND (
                       (old_override ? 'grant_id' OR old_override ? 'expires_at'
                        OR old_override ? 'duration_hours')
                       AND NOT (
                           new_override ? 'grant_id' OR new_override ? 'expires_at'
                           OR new_override ? 'duration_hours'
                       )
                   )
               ) THEN
                event_kind := 'revoke';
                -- Projection removal/corruption must never leave an override
                -- driver in the dispatch pool.
                NEW.is_online := false;
                NEW.is_available := false;
            END IF;

            IF event_kind IS NULL THEN
                RETURN NEW;
            END IF;

            actor_text := COALESCE(
                new_override ->> 'by',
                old_override ->> 'by',
                ''
            );
            IF actor_text ~ '^[0-9]{1,18}    op.create_table(
        "transport_admin_override_policy",
        sa.Column("singleton_id", sa.SmallInteger(), nullable=False),
        sa.Column("sealed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sealed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sealed_by", sa.BigInteger(), nullable=True),
        sa.Column("approval_reference", sa.String(length=200), nullable=True),
        sa.Column("lock_reason", sa.String(length=500), nullable=True),
        sa.Column("app_token_hash", sa.String(length=64), nullable=True),
        sa.Column(
            "inventory_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.PrimaryKeyConstraint(
            "singleton_id",
            name="pk_transport_admin_override_policy",
        ),
        sa.ForeignKeyConstraint(
            ["sealed_by"],
            ["users.id"],
            name="fk_transport_admin_override_policy_sealed_by_users",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "singleton_id = 1",
            name="ck_transport_admin_override_policy_singleton",
        ),
        sa.CheckConstraint(
            "("
            "sealed = false AND sealed_at IS NULL AND sealed_by IS NULL "
            "AND approval_reference IS NULL AND lock_reason IS NULL "
            "AND app_token_hash IS NULL"
            ") OR ("
            "sealed = true AND sealed_at IS NOT NULL AND sealed_by IS NOT NULL "
            "AND approval_reference IS NOT NULL "
            "AND length(trim(approval_reference)) BETWEEN 1 AND 200 "
            "AND lock_reason IS NOT NULL "
            "AND length(trim(lock_reason)) BETWEEN 10 AND 500 "
            "AND length(app_token_hash) = 64"
            ")",
            name="ck_transport_admin_override_policy_seal_fields",
        ),
    )
    op.execute(
        "INSERT INTO public.transport_admin_override_policy "
        "(singleton_id, sealed, inventory_snapshot) VALUES (1, false, '{}'::jsonb)"
    )

    op.execute("""
        CREATE FUNCTION public.transport_admin_override_policy_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION
                    'Transport admin override policy is a permanent singleton and cannot be deleted'
                    USING ERRCODE = '55000';
            END IF;

            IF OLD.sealed IS TRUE THEN
                RAISE EXCEPTION
                    'Transport admin override policy is permanently sealed and immutable'
                    USING ERRCODE = '55000';
            END IF;

            IF NEW.singleton_id IS DISTINCT FROM OLD.singleton_id THEN
                RAISE EXCEPTION
                    'Transport admin override policy singleton identity is immutable'
                    USING ERRCODE = '55000';
            END IF;

            IF NEW.sealed IS DISTINCT FROM TRUE THEN
                RAISE EXCEPTION
                    'The only permitted policy update is the one-way false-to-true seal'
                    USING ERRCODE = '55000';
            END IF;

            IF NEW.sealed_at IS NULL OR NEW.sealed_by IS NULL
               OR NEW.approval_reference IS NULL OR NEW.lock_reason IS NULL
               OR NEW.app_token_hash IS NULL
               OR length(NEW.app_token_hash) <> 64 THEN
                RAISE EXCEPTION
                    'A sealed Transport policy requires timestamp, actor, approval reference, reason and token hash'
                    USING ERRCODE = '23514';
            END IF;

            RETURN NEW;
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_admin_override_policy_guard
        BEFORE UPDATE OR DELETE ON public.transport_admin_override_policy
        FOR EACH ROW
        EXECUTE FUNCTION public.transport_admin_override_policy_guard();
    """)
    op.execute("""
        CREATE FUNCTION public.transport_admin_override_policy_truncate_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            RAISE EXCEPTION
                'Transport admin override policy cannot be truncated'
                USING ERRCODE = '55000';
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_admin_override_policy_no_truncate
        BEFORE TRUNCATE ON public.transport_admin_override_policy
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.transport_admin_override_policy_truncate_guard();
    """)

    # All driver-profile INSERT/UPDATE/DELETE takes FOR SHARE on the policy
    # singleton. The one-time seal transaction takes FOR UPDATE on that same
    # row before scanning metadata, so no write can cross the inventory/seal
    # boundary. A sealed policy accepts only DB connections proving possession
    # of the separate high-entropy token; a plain custom GUC/version label is
    # not sufficient because it would be forgeable by any SQL caller.
    op.execute("""
        CREATE FUNCTION public.transport_driver_profile_policy_fence()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            policy_is_sealed boolean;
            policy_token_hash text;
            policy_marker text;
        BEGIN
            SELECT policy.sealed, policy.app_token_hash
              INTO policy_is_sealed, policy_token_hash
              FROM public.transport_admin_override_policy AS policy
             WHERE policy.singleton_id = 1
             FOR SHARE;

            IF NOT FOUND THEN
                RAISE EXCEPTION
                    'Transport admin override policy singleton is missing; refusing driver profile write'
                    USING ERRCODE = '55000';
            END IF;

            IF policy_is_sealed IS TRUE THEN
                policy_marker := current_setting(
                    'afcon360.transport_override_policy_token',
                    true
                );
                IF policy_marker IS NULL OR policy_token_hash IS NULL
                   OR encode(
                       public.digest(convert_to(policy_marker, 'UTF8'), 'sha256'),
                       'hex'
                   ) IS DISTINCT FROM policy_token_hash THEN
                    RAISE EXCEPTION
                        'This database connection cannot prove compatibility with the sealed Transport override policy'
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_driver_profile_policy_fence
        BEFORE INSERT OR UPDATE OR DELETE ON public.driver_profiles
        FOR EACH ROW
        EXECUTE FUNCTION public.transport_driver_profile_policy_fence();
    """)
    op.execute("""
        CREATE FUNCTION public.transport_driver_profile_truncate_fence()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            policy_is_sealed boolean;
            policy_token_hash text;
            policy_marker text;
        BEGIN
            SELECT policy.sealed, policy.app_token_hash
              INTO policy_is_sealed, policy_token_hash
              FROM public.transport_admin_override_policy AS policy
             WHERE policy.singleton_id = 1
             FOR SHARE;

            IF NOT FOUND THEN
                RAISE EXCEPTION
                    'Transport admin override policy singleton is missing; refusing driver profile truncate'
                    USING ERRCODE = '55000';
            END IF;

            IF policy_is_sealed IS TRUE THEN
                policy_marker := current_setting(
                    'afcon360.transport_override_policy_token',
                    true
                );
                IF policy_marker IS NULL OR policy_token_hash IS NULL
                   OR encode(
                       public.digest(convert_to(policy_marker, 'UTF8'), 'sha256'),
                       'hex'
                   ) IS DISTINCT FROM policy_token_hash THEN
                    RAISE EXCEPTION
                        'This database connection cannot prove compatibility with the sealed Transport override policy; driver_profiles truncate is blocked'
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            RETURN NULL;
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_driver_profile_truncate_fence
        BEFORE TRUNCATE ON public.driver_profiles
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.transport_driver_profile_truncate_fence();
    """)


def downgrade():
    bind = op.get_bind()
    sealed = bind.execute(
        sa.text(
            "SELECT sealed FROM public.transport_admin_override_policy "
            "WHERE singleton_id = 1"
        )
    ).scalar()
    if sealed:
        raise RuntimeError(
            "Refusing to downgrade the sealed Transport override policy. "
            "The driver_profiles compatibility fence is permanent; use a "
            "separately approved database recovery procedure."
        )

    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_admin_override_event_no_truncate "
        "ON public.transport_admin_override_events"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_admin_override_event_immutable "
        "ON public.transport_admin_override_events"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_admin_override_event_immutable_guard()"
    )
    op.drop_index(
        "ix_transport_admin_override_event_driver_type",
        table_name="transport_admin_override_events",
    )
    op.drop_table("transport_admin_override_events")

    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_driver_profile_truncate_fence "
        "ON public.driver_profiles"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_driver_profile_policy_fence "
        "ON public.driver_profiles"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_driver_profile_truncate_fence()"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_driver_profile_policy_fence()"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_admin_override_policy_no_truncate "
        "ON public.transport_admin_override_policy"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_admin_override_policy_guard "
        "ON public.transport_admin_override_policy"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_admin_override_policy_truncate_guard()"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_admin_override_policy_guard()"
    )
    op.drop_table("transport_admin_override_policy")

    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_admin_override_event_no_truncate "
        "ON public.transport_admin_override_events"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_admin_override_event_immutable "
        "ON public.transport_admin_override_events"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_admin_override_event_immutable_guard()"
    )
    op.drop_index(
        "ix_transport_admin_override_event_driver_type",
        table_name="transport_admin_override_events",
    )
    op.drop_table("transport_admin_override_events")

          AND audit.operation IN (
              'driver_admin_online_override_grant',
              'driver_admin_online_override_renew',
              'driver_admin_online_override_legacy_transition'
          )
    """)

    op.execute("""
        CREATE FUNCTION public.transport_admin_override_event_immutable_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            RAISE EXCEPTION
                'Transport admin override event ledger is append-only'
                USING ERRCODE = '55000';
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_admin_override_event_immutable
        BEFORE UPDATE OR DELETE ON public.transport_admin_override_events
        FOR EACH ROW
        EXECUTE FUNCTION public.transport_admin_override_event_immutable_guard();
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_admin_override_event_no_truncate
        BEFORE TRUNCATE ON public.transport_admin_override_events
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.transport_admin_override_event_immutable_guard();
    """)

    op.create_table(
        "transport_admin_override_policy",
        sa.Column("singleton_id", sa.SmallInteger(), nullable=False),
        sa.Column("sealed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sealed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sealed_by", sa.BigInteger(), nullable=True),
        sa.Column("approval_reference", sa.String(length=200), nullable=True),
        sa.Column("lock_reason", sa.String(length=500), nullable=True),
        sa.Column("app_token_hash", sa.String(length=64), nullable=True),
        sa.Column(
            "inventory_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.PrimaryKeyConstraint(
            "singleton_id",
            name="pk_transport_admin_override_policy",
        ),
        sa.ForeignKeyConstraint(
            ["sealed_by"],
            ["users.id"],
            name="fk_transport_admin_override_policy_sealed_by_users",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "singleton_id = 1",
            name="ck_transport_admin_override_policy_singleton",
        ),
        sa.CheckConstraint(
            "("
            "sealed = false AND sealed_at IS NULL AND sealed_by IS NULL "
            "AND approval_reference IS NULL AND lock_reason IS NULL "
            "AND app_token_hash IS NULL"
            ") OR ("
            "sealed = true AND sealed_at IS NOT NULL AND sealed_by IS NOT NULL "
            "AND approval_reference IS NOT NULL "
            "AND length(trim(approval_reference)) BETWEEN 1 AND 200 "
            "AND lock_reason IS NOT NULL "
            "AND length(trim(lock_reason)) BETWEEN 10 AND 500 "
            "AND length(app_token_hash) = 64"
            ")",
            name="ck_transport_admin_override_policy_seal_fields",
        ),
    )
    op.execute(
        "INSERT INTO public.transport_admin_override_policy "
        "(singleton_id, sealed, inventory_snapshot) VALUES (1, false, '{}'::jsonb)"
    )

    op.execute("""
        CREATE FUNCTION public.transport_admin_override_policy_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION
                    'Transport admin override policy is a permanent singleton and cannot be deleted'
                    USING ERRCODE = '55000';
            END IF;

            IF OLD.sealed IS TRUE THEN
                RAISE EXCEPTION
                    'Transport admin override policy is permanently sealed and immutable'
                    USING ERRCODE = '55000';
            END IF;

            IF NEW.singleton_id IS DISTINCT FROM OLD.singleton_id THEN
                RAISE EXCEPTION
                    'Transport admin override policy singleton identity is immutable'
                    USING ERRCODE = '55000';
            END IF;

            IF NEW.sealed IS DISTINCT FROM TRUE THEN
                RAISE EXCEPTION
                    'The only permitted policy update is the one-way false-to-true seal'
                    USING ERRCODE = '55000';
            END IF;

            IF NEW.sealed_at IS NULL OR NEW.sealed_by IS NULL
               OR NEW.approval_reference IS NULL OR NEW.lock_reason IS NULL
               OR NEW.app_token_hash IS NULL
               OR length(NEW.app_token_hash) <> 64 THEN
                RAISE EXCEPTION
                    'A sealed Transport policy requires timestamp, actor, approval reference, reason and token hash'
                    USING ERRCODE = '23514';
            END IF;

            RETURN NEW;
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_admin_override_policy_guard
        BEFORE UPDATE OR DELETE ON public.transport_admin_override_policy
        FOR EACH ROW
        EXECUTE FUNCTION public.transport_admin_override_policy_guard();
    """)
    op.execute("""
        CREATE FUNCTION public.transport_admin_override_policy_truncate_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            RAISE EXCEPTION
                'Transport admin override policy cannot be truncated'
                USING ERRCODE = '55000';
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_admin_override_policy_no_truncate
        BEFORE TRUNCATE ON public.transport_admin_override_policy
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.transport_admin_override_policy_truncate_guard();
    """)

    # All driver-profile INSERT/UPDATE/DELETE takes FOR SHARE on the policy
    # singleton. The one-time seal transaction takes FOR UPDATE on that same
    # row before scanning metadata, so no write can cross the inventory/seal
    # boundary. A sealed policy accepts only DB connections proving possession
    # of the separate high-entropy token; a plain custom GUC/version label is
    # not sufficient because it would be forgeable by any SQL caller.
    op.execute("""
        CREATE FUNCTION public.transport_driver_profile_policy_fence()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            policy_is_sealed boolean;
            policy_token_hash text;
            policy_marker text;
        BEGIN
            SELECT policy.sealed, policy.app_token_hash
              INTO policy_is_sealed, policy_token_hash
              FROM public.transport_admin_override_policy AS policy
             WHERE policy.singleton_id = 1
             FOR SHARE;

            IF NOT FOUND THEN
                RAISE EXCEPTION
                    'Transport admin override policy singleton is missing; refusing driver profile write'
                    USING ERRCODE = '55000';
            END IF;

            IF policy_is_sealed IS TRUE THEN
                policy_marker := current_setting(
                    'afcon360.transport_override_policy_token',
                    true
                );
                IF policy_marker IS NULL OR policy_token_hash IS NULL
                   OR encode(
                       public.digest(convert_to(policy_marker, 'UTF8'), 'sha256'),
                       'hex'
                   ) IS DISTINCT FROM policy_token_hash THEN
                    RAISE EXCEPTION
                        'This database connection cannot prove compatibility with the sealed Transport override policy'
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_driver_profile_policy_fence
        BEFORE INSERT OR UPDATE OR DELETE ON public.driver_profiles
        FOR EACH ROW
        EXECUTE FUNCTION public.transport_driver_profile_policy_fence();
    """)
    op.execute("""
        CREATE FUNCTION public.transport_driver_profile_truncate_fence()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            policy_is_sealed boolean;
            policy_token_hash text;
            policy_marker text;
        BEGIN
            SELECT policy.sealed, policy.app_token_hash
              INTO policy_is_sealed, policy_token_hash
              FROM public.transport_admin_override_policy AS policy
             WHERE policy.singleton_id = 1
             FOR SHARE;

            IF NOT FOUND THEN
                RAISE EXCEPTION
                    'Transport admin override policy singleton is missing; refusing driver profile truncate'
                    USING ERRCODE = '55000';
            END IF;

            IF policy_is_sealed IS TRUE THEN
                policy_marker := current_setting(
                    'afcon360.transport_override_policy_token',
                    true
                );
                IF policy_marker IS NULL OR policy_token_hash IS NULL
                   OR encode(
                       public.digest(convert_to(policy_marker, 'UTF8'), 'sha256'),
                       'hex'
                   ) IS DISTINCT FROM policy_token_hash THEN
                    RAISE EXCEPTION
                        'This database connection cannot prove compatibility with the sealed Transport override policy; driver_profiles truncate is blocked'
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            RETURN NULL;
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_driver_profile_truncate_fence
        BEFORE TRUNCATE ON public.driver_profiles
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.transport_driver_profile_truncate_fence();
    """)


def downgrade():
    bind = op.get_bind()
    sealed = bind.execute(
        sa.text(
            "SELECT sealed FROM public.transport_admin_override_policy "
            "WHERE singleton_id = 1"
        )
    ).scalar()
    if sealed:
        raise RuntimeError(
            "Refusing to downgrade the sealed Transport override policy. "
            "The driver_profiles compatibility fence is permanent; use a "
            "separately approved database recovery procedure."
        )

    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_driver_profile_truncate_fence "
        "ON public.driver_profiles"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_driver_profile_policy_fence "
        "ON public.driver_profiles"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_driver_profile_truncate_fence()"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_driver_profile_policy_fence()"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_admin_override_policy_no_truncate "
        "ON public.transport_admin_override_policy"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_admin_override_policy_guard "
        "ON public.transport_admin_override_policy"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_admin_override_policy_truncate_guard()"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_admin_override_policy_guard()"
    )
    op.drop_table("transport_admin_override_policy")
 THEN
                actor_id := actor_text::bigint;
            ELSE
                actor_id := NULL;
            END IF;

            duration_text := COALESCE(
                new_override ->> 'duration_hours',
                old_override ->> 'duration_hours',
                ''
            );
            IF duration_text IN ('24', '72', '168') THEN
                duration_value := duration_text::smallint;
            ELSE
                duration_value := NULL;
            END IF;

            grant_id_value := COALESCE(new_grant_id, old_grant_id);

            INSERT INTO public.transport_admin_override_events (
                event_uuid, driver_id, driver_code, event_type, grant_id,
                actor_user_id, purpose, duration_hours, event_at, reason, payload
            )
            VALUES (
                gen_random_uuid()::text,
                NEW.id,
                left(NEW.driver_code, 20),
                event_kind,
                left(grant_id_value, 128),
                actor_id,
                left(COALESCE(new_override ->> 'purpose', old_override ->> 'purpose'), 64),
                duration_value,
                clock_timestamp(),
                left(COALESCE(new_override ->> 'reason', old_override ->> 'reason'), 500),
                jsonb_build_object(
                    'source', 'driver_profiles_override_event_trigger',
                    'old_override', old_override,
                    'new_override', new_override
                )
            );

            RETURN NEW;
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_driver_override_event_capture
        BEFORE INSERT OR UPDATE OF driver_metadata ON public.driver_profiles
        FOR EACH ROW
        EXECUTE FUNCTION public.transport_driver_override_event_capture();
    """)

    op.create_table(
        "transport_admin_override_policy",
        sa.Column("singleton_id", sa.SmallInteger(), nullable=False),
        sa.Column("sealed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sealed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sealed_by", sa.BigInteger(), nullable=True),
        sa.Column("approval_reference", sa.String(length=200), nullable=True),
        sa.Column("lock_reason", sa.String(length=500), nullable=True),
        sa.Column("app_token_hash", sa.String(length=64), nullable=True),
        sa.Column(
            "inventory_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.PrimaryKeyConstraint(
            "singleton_id",
            name="pk_transport_admin_override_policy",
        ),
        sa.ForeignKeyConstraint(
            ["sealed_by"],
            ["users.id"],
            name="fk_transport_admin_override_policy_sealed_by_users",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "singleton_id = 1",
            name="ck_transport_admin_override_policy_singleton",
        ),
        sa.CheckConstraint(
            "("
            "sealed = false AND sealed_at IS NULL AND sealed_by IS NULL "
            "AND approval_reference IS NULL AND lock_reason IS NULL "
            "AND app_token_hash IS NULL"
            ") OR ("
            "sealed = true AND sealed_at IS NOT NULL AND sealed_by IS NOT NULL "
            "AND approval_reference IS NOT NULL "
            "AND length(trim(approval_reference)) BETWEEN 1 AND 200 "
            "AND lock_reason IS NOT NULL "
            "AND length(trim(lock_reason)) BETWEEN 10 AND 500 "
            "AND length(app_token_hash) = 64"
            ")",
            name="ck_transport_admin_override_policy_seal_fields",
        ),
    )
    op.execute(
        "INSERT INTO public.transport_admin_override_policy "
        "(singleton_id, sealed, inventory_snapshot) VALUES (1, false, '{}'::jsonb)"
    )

    op.execute("""
        CREATE FUNCTION public.transport_admin_override_policy_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION
                    'Transport admin override policy is a permanent singleton and cannot be deleted'
                    USING ERRCODE = '55000';
            END IF;

            IF OLD.sealed IS TRUE THEN
                RAISE EXCEPTION
                    'Transport admin override policy is permanently sealed and immutable'
                    USING ERRCODE = '55000';
            END IF;

            IF NEW.singleton_id IS DISTINCT FROM OLD.singleton_id THEN
                RAISE EXCEPTION
                    'Transport admin override policy singleton identity is immutable'
                    USING ERRCODE = '55000';
            END IF;

            IF NEW.sealed IS DISTINCT FROM TRUE THEN
                RAISE EXCEPTION
                    'The only permitted policy update is the one-way false-to-true seal'
                    USING ERRCODE = '55000';
            END IF;

            IF NEW.sealed_at IS NULL OR NEW.sealed_by IS NULL
               OR NEW.approval_reference IS NULL OR NEW.lock_reason IS NULL
               OR NEW.app_token_hash IS NULL
               OR length(NEW.app_token_hash) <> 64 THEN
                RAISE EXCEPTION
                    'A sealed Transport policy requires timestamp, actor, approval reference, reason and token hash'
                    USING ERRCODE = '23514';
            END IF;

            RETURN NEW;
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_admin_override_policy_guard
        BEFORE UPDATE OR DELETE ON public.transport_admin_override_policy
        FOR EACH ROW
        EXECUTE FUNCTION public.transport_admin_override_policy_guard();
    """)
    op.execute("""
        CREATE FUNCTION public.transport_admin_override_policy_truncate_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            RAISE EXCEPTION
                'Transport admin override policy cannot be truncated'
                USING ERRCODE = '55000';
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_admin_override_policy_no_truncate
        BEFORE TRUNCATE ON public.transport_admin_override_policy
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.transport_admin_override_policy_truncate_guard();
    """)

    # All driver-profile INSERT/UPDATE/DELETE takes FOR SHARE on the policy
    # singleton. The one-time seal transaction takes FOR UPDATE on that same
    # row before scanning metadata, so no write can cross the inventory/seal
    # boundary. A sealed policy accepts only DB connections proving possession
    # of the separate high-entropy token; a plain custom GUC/version label is
    # not sufficient because it would be forgeable by any SQL caller.
    op.execute("""
        CREATE FUNCTION public.transport_driver_profile_policy_fence()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            policy_is_sealed boolean;
            policy_token_hash text;
            policy_marker text;
        BEGIN
            SELECT policy.sealed, policy.app_token_hash
              INTO policy_is_sealed, policy_token_hash
              FROM public.transport_admin_override_policy AS policy
             WHERE policy.singleton_id = 1
             FOR SHARE;

            IF NOT FOUND THEN
                RAISE EXCEPTION
                    'Transport admin override policy singleton is missing; refusing driver profile write'
                    USING ERRCODE = '55000';
            END IF;

            IF policy_is_sealed IS TRUE THEN
                policy_marker := current_setting(
                    'afcon360.transport_override_policy_token',
                    true
                );
                IF policy_marker IS NULL OR policy_token_hash IS NULL
                   OR encode(
                       public.digest(convert_to(policy_marker, 'UTF8'), 'sha256'),
                       'hex'
                   ) IS DISTINCT FROM policy_token_hash THEN
                    RAISE EXCEPTION
                        'This database connection cannot prove compatibility with the sealed Transport override policy'
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_driver_profile_policy_fence
        BEFORE INSERT OR UPDATE OR DELETE ON public.driver_profiles
        FOR EACH ROW
        EXECUTE FUNCTION public.transport_driver_profile_policy_fence();
    """)
    op.execute("""
        CREATE FUNCTION public.transport_driver_profile_truncate_fence()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            policy_is_sealed boolean;
            policy_token_hash text;
            policy_marker text;
        BEGIN
            SELECT policy.sealed, policy.app_token_hash
              INTO policy_is_sealed, policy_token_hash
              FROM public.transport_admin_override_policy AS policy
             WHERE policy.singleton_id = 1
             FOR SHARE;

            IF NOT FOUND THEN
                RAISE EXCEPTION
                    'Transport admin override policy singleton is missing; refusing driver profile truncate'
                    USING ERRCODE = '55000';
            END IF;

            IF policy_is_sealed IS TRUE THEN
                policy_marker := current_setting(
                    'afcon360.transport_override_policy_token',
                    true
                );
                IF policy_marker IS NULL OR policy_token_hash IS NULL
                   OR encode(
                       public.digest(convert_to(policy_marker, 'UTF8'), 'sha256'),
                       'hex'
                   ) IS DISTINCT FROM policy_token_hash THEN
                    RAISE EXCEPTION
                        'This database connection cannot prove compatibility with the sealed Transport override policy; driver_profiles truncate is blocked'
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            RETURN NULL;
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_driver_profile_truncate_fence
        BEFORE TRUNCATE ON public.driver_profiles
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.transport_driver_profile_truncate_fence();
    """)


def downgrade():
    bind = op.get_bind()
    sealed = bind.execute(
        sa.text(
            "SELECT sealed FROM public.transport_admin_override_policy "
            "WHERE singleton_id = 1"
        )
    ).scalar()
    if sealed:
        raise RuntimeError(
            "Refusing to downgrade the sealed Transport override policy. "
            "The driver_profiles compatibility fence is permanent; use a "
            "separately approved database recovery procedure."
        )

    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_admin_override_event_no_truncate "
        "ON public.transport_admin_override_events"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_admin_override_event_immutable "
        "ON public.transport_admin_override_events"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_admin_override_event_immutable_guard()"
    )
    op.drop_index(
        "ix_transport_admin_override_event_driver_type",
        table_name="transport_admin_override_events",
    )
    op.drop_table("transport_admin_override_events")

    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_driver_profile_truncate_fence "
        "ON public.driver_profiles"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_driver_profile_policy_fence "
        "ON public.driver_profiles"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_driver_profile_truncate_fence()"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_driver_profile_policy_fence()"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_admin_override_policy_no_truncate "
        "ON public.transport_admin_override_policy"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_admin_override_policy_guard "
        "ON public.transport_admin_override_policy"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_admin_override_policy_truncate_guard()"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_admin_override_policy_guard()"
    )
    op.drop_table("transport_admin_override_policy")

    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_admin_override_event_no_truncate "
        "ON public.transport_admin_override_events"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_admin_override_event_immutable "
        "ON public.transport_admin_override_events"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_admin_override_event_immutable_guard()"
    )
    op.drop_index(
        "ix_transport_admin_override_event_driver_type",
        table_name="transport_admin_override_events",
    )
    op.drop_table("transport_admin_override_events")

          AND audit.operation IN (
              'driver_admin_online_override_grant',
              'driver_admin_online_override_renew',
              'driver_admin_online_override_legacy_transition'
          )
    """)

    op.execute("""
        CREATE FUNCTION public.transport_admin_override_event_immutable_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            RAISE EXCEPTION
                'Transport admin override event ledger is append-only'
                USING ERRCODE = '55000';
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_admin_override_event_immutable
        BEFORE UPDATE OR DELETE ON public.transport_admin_override_events
        FOR EACH ROW
        EXECUTE FUNCTION public.transport_admin_override_event_immutable_guard();
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_admin_override_event_no_truncate
        BEFORE TRUNCATE ON public.transport_admin_override_events
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.transport_admin_override_event_immutable_guard();
    """)

    op.create_table(
        "transport_admin_override_policy",
        sa.Column("singleton_id", sa.SmallInteger(), nullable=False),
        sa.Column("sealed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sealed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sealed_by", sa.BigInteger(), nullable=True),
        sa.Column("approval_reference", sa.String(length=200), nullable=True),
        sa.Column("lock_reason", sa.String(length=500), nullable=True),
        sa.Column("app_token_hash", sa.String(length=64), nullable=True),
        sa.Column(
            "inventory_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.PrimaryKeyConstraint(
            "singleton_id",
            name="pk_transport_admin_override_policy",
        ),
        sa.ForeignKeyConstraint(
            ["sealed_by"],
            ["users.id"],
            name="fk_transport_admin_override_policy_sealed_by_users",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "singleton_id = 1",
            name="ck_transport_admin_override_policy_singleton",
        ),
        sa.CheckConstraint(
            "("
            "sealed = false AND sealed_at IS NULL AND sealed_by IS NULL "
            "AND approval_reference IS NULL AND lock_reason IS NULL "
            "AND app_token_hash IS NULL"
            ") OR ("
            "sealed = true AND sealed_at IS NOT NULL AND sealed_by IS NOT NULL "
            "AND approval_reference IS NOT NULL "
            "AND length(trim(approval_reference)) BETWEEN 1 AND 200 "
            "AND lock_reason IS NOT NULL "
            "AND length(trim(lock_reason)) BETWEEN 10 AND 500 "
            "AND length(app_token_hash) = 64"
            ")",
            name="ck_transport_admin_override_policy_seal_fields",
        ),
    )
    op.execute(
        "INSERT INTO public.transport_admin_override_policy "
        "(singleton_id, sealed, inventory_snapshot) VALUES (1, false, '{}'::jsonb)"
    )

    op.execute("""
        CREATE FUNCTION public.transport_admin_override_policy_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION
                    'Transport admin override policy is a permanent singleton and cannot be deleted'
                    USING ERRCODE = '55000';
            END IF;

            IF OLD.sealed IS TRUE THEN
                RAISE EXCEPTION
                    'Transport admin override policy is permanently sealed and immutable'
                    USING ERRCODE = '55000';
            END IF;

            IF NEW.singleton_id IS DISTINCT FROM OLD.singleton_id THEN
                RAISE EXCEPTION
                    'Transport admin override policy singleton identity is immutable'
                    USING ERRCODE = '55000';
            END IF;

            IF NEW.sealed IS DISTINCT FROM TRUE THEN
                RAISE EXCEPTION
                    'The only permitted policy update is the one-way false-to-true seal'
                    USING ERRCODE = '55000';
            END IF;

            IF NEW.sealed_at IS NULL OR NEW.sealed_by IS NULL
               OR NEW.approval_reference IS NULL OR NEW.lock_reason IS NULL
               OR NEW.app_token_hash IS NULL
               OR length(NEW.app_token_hash) <> 64 THEN
                RAISE EXCEPTION
                    'A sealed Transport policy requires timestamp, actor, approval reference, reason and token hash'
                    USING ERRCODE = '23514';
            END IF;

            RETURN NEW;
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_admin_override_policy_guard
        BEFORE UPDATE OR DELETE ON public.transport_admin_override_policy
        FOR EACH ROW
        EXECUTE FUNCTION public.transport_admin_override_policy_guard();
    """)
    op.execute("""
        CREATE FUNCTION public.transport_admin_override_policy_truncate_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            RAISE EXCEPTION
                'Transport admin override policy cannot be truncated'
                USING ERRCODE = '55000';
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_admin_override_policy_no_truncate
        BEFORE TRUNCATE ON public.transport_admin_override_policy
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.transport_admin_override_policy_truncate_guard();
    """)

    # All driver-profile INSERT/UPDATE/DELETE takes FOR SHARE on the policy
    # singleton. The one-time seal transaction takes FOR UPDATE on that same
    # row before scanning metadata, so no write can cross the inventory/seal
    # boundary. A sealed policy accepts only DB connections proving possession
    # of the separate high-entropy token; a plain custom GUC/version label is
    # not sufficient because it would be forgeable by any SQL caller.
    op.execute("""
        CREATE FUNCTION public.transport_driver_profile_policy_fence()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            policy_is_sealed boolean;
            policy_token_hash text;
            policy_marker text;
        BEGIN
            SELECT policy.sealed, policy.app_token_hash
              INTO policy_is_sealed, policy_token_hash
              FROM public.transport_admin_override_policy AS policy
             WHERE policy.singleton_id = 1
             FOR SHARE;

            IF NOT FOUND THEN
                RAISE EXCEPTION
                    'Transport admin override policy singleton is missing; refusing driver profile write'
                    USING ERRCODE = '55000';
            END IF;

            IF policy_is_sealed IS TRUE THEN
                policy_marker := current_setting(
                    'afcon360.transport_override_policy_token',
                    true
                );
                IF policy_marker IS NULL OR policy_token_hash IS NULL
                   OR encode(
                       public.digest(convert_to(policy_marker, 'UTF8'), 'sha256'),
                       'hex'
                   ) IS DISTINCT FROM policy_token_hash THEN
                    RAISE EXCEPTION
                        'This database connection cannot prove compatibility with the sealed Transport override policy'
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_driver_profile_policy_fence
        BEFORE INSERT OR UPDATE OR DELETE ON public.driver_profiles
        FOR EACH ROW
        EXECUTE FUNCTION public.transport_driver_profile_policy_fence();
    """)
    op.execute("""
        CREATE FUNCTION public.transport_driver_profile_truncate_fence()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            policy_is_sealed boolean;
            policy_token_hash text;
            policy_marker text;
        BEGIN
            SELECT policy.sealed, policy.app_token_hash
              INTO policy_is_sealed, policy_token_hash
              FROM public.transport_admin_override_policy AS policy
             WHERE policy.singleton_id = 1
             FOR SHARE;

            IF NOT FOUND THEN
                RAISE EXCEPTION
                    'Transport admin override policy singleton is missing; refusing driver profile truncate'
                    USING ERRCODE = '55000';
            END IF;

            IF policy_is_sealed IS TRUE THEN
                policy_marker := current_setting(
                    'afcon360.transport_override_policy_token',
                    true
                );
                IF policy_marker IS NULL OR policy_token_hash IS NULL
                   OR encode(
                       public.digest(convert_to(policy_marker, 'UTF8'), 'sha256'),
                       'hex'
                   ) IS DISTINCT FROM policy_token_hash THEN
                    RAISE EXCEPTION
                        'This database connection cannot prove compatibility with the sealed Transport override policy; driver_profiles truncate is blocked'
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            RETURN NULL;
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_transport_driver_profile_truncate_fence
        BEFORE TRUNCATE ON public.driver_profiles
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.transport_driver_profile_truncate_fence();
    """)


def downgrade():
    bind = op.get_bind()
    sealed = bind.execute(
        sa.text(
            "SELECT sealed FROM public.transport_admin_override_policy "
            "WHERE singleton_id = 1"
        )
    ).scalar()
    if sealed:
        raise RuntimeError(
            "Refusing to downgrade the sealed Transport override policy. "
            "The driver_profiles compatibility fence is permanent; use a "
            "separately approved database recovery procedure."
        )

    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_driver_profile_truncate_fence "
        "ON public.driver_profiles"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_driver_profile_policy_fence "
        "ON public.driver_profiles"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_driver_profile_truncate_fence()"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_driver_profile_policy_fence()"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_admin_override_policy_no_truncate "
        "ON public.transport_admin_override_policy"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_transport_admin_override_policy_guard "
        "ON public.transport_admin_override_policy"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_admin_override_policy_truncate_guard()"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.transport_admin_override_policy_guard()"
    )
    op.drop_table("transport_admin_override_policy")
