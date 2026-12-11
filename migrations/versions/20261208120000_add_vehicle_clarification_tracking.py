"""Ensure vehicle clarification tracking fields exist.

Revision ID: 20261208120000
Revises: ad4beae8a459
Create Date: 2026-12-08

This revision shares vehicle columns with the deployed a1ca589357b8b1e6 path.
Both paths must be safe to apply in either order.
"""
from alembic import op
import sqlalchemy as sa


revision = "20261208120000"
down_revision = "ad4beae8a459"
branch_labels = None
depends_on = None


def _ensure_column(name, column_type):
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("transport_vehicles"):
        raise RuntimeError("Required table transport_vehicles is missing.")
    columns = {column["name"]: column for column in inspector.get_columns("transport_vehicles")}
    if name not in columns:
        op.add_column(
            "transport_vehicles",
            sa.Column(name, column_type, nullable=True),
        )
        return
    actual = columns[name]["type"].compile(dialect=bind.dialect).upper()
    expected = column_type.compile(dialect=bind.dialect).upper()
    if actual != expected or not columns[name]["nullable"]:
        raise RuntimeError(
            f"transport_vehicles.{name} is {actual}, nullable={columns[name]['nullable']}; "
            f"expected {expected}, nullable=True."
        )


def _ensure_fk():
    bind = op.get_bind()
    matches = []
    conflicts = []
    for fk in sa.inspect(bind).get_foreign_keys("transport_vehicles"):
        if fk.get("constrained_columns") == ["clarification_requested_by"]:
            if fk.get("referred_table") == "users" and fk.get("referred_columns") == ["id"]:
                matches.append(fk)
            else:
                conflicts.append(fk)
    if conflicts:
        raise RuntimeError(
            "clarification_requested_by already has a foreign key to an unexpected target."
        )
    if len(matches) > 1:
        raise RuntimeError(
            "Multiple clarification_requested_by foreign keys exist; manual review required."
        )
    canonical = "fk_transport_vehicles_clarification_requested_by_users"
    if not matches:
        op.create_foreign_key(
            canonical, "transport_vehicles", "users",
            ["clarification_requested_by"], ["id"]
        )
        return
    old_name = matches[0].get("name")
    if not old_name:
        raise RuntimeError("Could not determine the existing clarification FK name.")
    if old_name != canonical:
        quote = bind.dialect.identifier_preparer.quote
        op.execute(
            sa.text(
                "ALTER TABLE transport_vehicles RENAME CONSTRAINT "
                f"{quote(old_name)} TO {quote(canonical)}"
            )
        )


def upgrade():
    # The recovery lineage may already have created these columns and FK.
    _ensure_column("clarification_reason", sa.Text())
    _ensure_column("clarification_requested_at", sa.DateTime(timezone=True))
    _ensure_column("clarification_requested_by", sa.BigInteger())
    _ensure_fk()


def downgrade():
    raise RuntimeError(
        "Revision 20261208120000 shares vehicle clarification columns with the "
        "deployed a1ca589357b8b1e6 lineage. Automatic downgrade could remove "
        "columns still owned by the other lineage. Use a reviewed forward migration."
    )
