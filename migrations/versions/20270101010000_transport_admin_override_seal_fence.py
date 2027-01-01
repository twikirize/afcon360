"""Create one-way Transport override policy seal and legacy-build write fence.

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
    # Used only to verify the high-entropy connection proof in the DB trigger.
    # The extension is shared infrastructure and is intentionally not dropped
    # by this migration's downgrade.
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA public")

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
        sa.PrimaryKeyConstraint("singleton_id", name="pk_transport_admin_override_policy"),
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
               OR NEW.approval_reference IS NULL OR NEW.lock_reason IS NULL THEN
                RAISE EXCEPTION
                    'A sealed Transport policy requires timestamp, actor, approval reference and reason'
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

    # Every driver_profiles write takes a shared row lock on the policy record.
    # The seal transaction takes FOR UPDATE on the same row before inventory,
    # serializing the inventory and the one-way policy change. Once sealed,
    # older builds without the v2 session marker cannot write driver profiles.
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
                        'This application connection is not authorized by the sealed Transport override policy'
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
                        'This application connection is not authorized by the sealed Transport override policy; driver_profiles truncate is blocked'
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
"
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
               OR NEW.approval_reference IS NULL OR NEW.lock_reason IS NULL THEN
                RAISE EXCEPTION
                    'A sealed Transport policy requires timestamp, actor, approval reference and reason'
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

    # Every driver_profiles write takes a shared row lock on the policy record.
    # The seal transaction takes FOR UPDATE on the same row before inventory,
    # serializing the inventory and the one-way policy change. Once sealed,
    # older builds without the v2 session marker cannot write driver profiles.
    op.execute("""
        CREATE FUNCTION public.transport_driver_profile_policy_fence()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            policy_is_sealed boolean;
            policy_marker text;
        BEGIN
            SELECT policy.sealed
              INTO policy_is_sealed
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
                    'afcon360.transport_override_policy',
                    true
                );
                IF policy_marker IS DISTINCT FROM 'v2' THEN
                    RAISE EXCEPTION
                        'This application build is not compatible with the sealed Transport override policy; use a policy-aware release'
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
            policy_marker text;
        BEGIN
            SELECT policy.sealed
              INTO policy_is_sealed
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
                    'afcon360.transport_override_policy',
                    true
                );
                IF policy_marker IS DISTINCT FROM 'v2' THEN
                    RAISE EXCEPTION
                        'This application build is not compatible with the sealed Transport override policy; driver_profiles truncate is blocked'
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
