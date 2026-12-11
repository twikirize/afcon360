"""Retain the vehicle-clarification branch point for media resilience.

Revision ID: 20261208120000
Revises: ad4beae8a459
Create Date: 2026-12-08

The deployed historical revision a1ca589357b8b1e6 is the sole owner of the
vehicle-clarification columns and requester FK. This sibling revision remains
as the parent of 20261208220000, but must not add the same columns a second
time during a clean replay of the complete migration graph.

Both supplied live databases already contain these fields via a1ca... and
their recorded revisions do not include this sibling branch.
"""
revision = "20261208120000"
down_revision = "ad4beae8a459"
branch_labels = None
depends_on = None


def upgrade():
    # Intentionally no-op. Vehicle clarification schema is owned by the
    # deployed a1ca589357b8b1e6 migration; this branch exists for media lineage.
    pass


def downgrade():
    # Intentionally no-op. Do not drop columns owned by a1ca... .
    pass
