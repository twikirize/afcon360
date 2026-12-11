"""Normalize notifications.context from JSONB to JSON.

Revision ID: 8e362148b8495339
Revises: a1ca589357b8b1e6
Create Date: 2026-12-09 18:00:00.000000

This revision is retained because production has recorded this revision.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "8e362148b8495339"
down_revision = "a1ca589357b8b1e6"
branch_labels = None
depends_on = None


def _context_udt(bind):
    return bind.execute(
        sa.text(
            "SELECT udt_name FROM information_schema.columns "
            "WHERE table_schema = 'public' "
            "AND table_name = 'notifications' AND column_name = 'context'"
        )
    ).scalar_one_or_none()


def upgrade():
    bind = op.get_bind()
    udt = _context_udt(bind)
    if udt == "jsonb":
        op.alter_column(
            "notifications",
            "context",
            existing_type=postgresql.JSONB(astext_type=sa.Text()),
            type_=sa.JSON(),
            existing_nullable=True,
            postgresql_using="context::json",
        )
    elif udt == "json":
        # Already at the required representation.
        return
    else:
        raise RuntimeError(
            "notifications.context must be JSONB or JSON before revision "
            f"8e362148b8495339; found {udt!r}. Refusing an implicit conversion."
        )


def downgrade():
    bind = op.get_bind()
    udt = _context_udt(bind)
    if udt == "json":
        op.alter_column(
            "notifications",
            "context",
            existing_type=sa.JSON(),
            type_=postgresql.JSONB(astext_type=sa.Text()),
            existing_nullable=True,
            postgresql_using="context::jsonb",
        )
    elif udt == "jsonb":
        return
    else:
        raise RuntimeError(
            "Cannot downgrade notifications.context from unexpected type "
            f"{udt!r}."
        )
