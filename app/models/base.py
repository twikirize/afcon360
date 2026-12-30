# app/models/base.py
"""
DEVELOPER SAFETY GUARD - SQLAlchemy Model Conventions

RULES FOR THIS PROJECT:
1. NEVER name @property the same as a Column field
2. All computed fields must use suffix:
   - _flag
   - _status
   - _computed
3. SQLAlchemy Column names are DB source of truth
4. Properties are derived only

Violations can cause:
- ORM mapping conflicts
- Runtime attribute errors
- Data integrity issues
- Debugging nightmares
"""

from datetime import datetime, timezone
from sqlalchemy import Column, BigInteger, DateTime, Boolean, event, select
from sqlalchemy.sql import func
from app.extensions import db
from app.utils.id_guard import IDGuard


class TimestampMixin:
    """Mixin for models that require created_at and updated_at timestamps"""
    created_at = Column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),  # ← Python-side: populates before INSERT
        server_default=func.now(),  # ← DB-side: fallback for raw SQL inserts
        index=True
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),  # ← Python-side: populates before INSERT
        server_default=func.now(),
        onupdate=lambda: datetime.now(timezone.utc),  # ← Python-side onupdate too, for consistency
        index=True
    )

class BaseModel(TimestampMixin, db.Model):
    """
    Enterprise Base Model for AFCON 360
    - BIGINT Primary Keys
    - Automatic Timestamps
    - Soft Delete Support
    - Runtime ID Protection
    """
    __abstract__ = True

    id = Column(BigInteger, primary_key=True, autoincrement=True)

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)

    # Soft Delete Fields
    is_deleted = Column(Boolean, default=False, nullable=False, index=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    # Automatic Timestamps
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), index=True)

    def soft_delete(self):
        """Mark record as deleted without removing from DB"""
        self.is_deleted = True
        self.deleted_at = datetime.now(timezone.utc)
        db.session.add(self)
        db.session.commit()

    def restore(self):
        """Restore a soft-deleted record"""
        self.is_deleted = False
        self.deleted_at = None
        db.session.add(self)
        db.session.commit()

    def __setattr__(self, name, value):
        """Validate mapped identifier assignments using their declared IDKind."""
        if value is not None and (
            name.endswith("_id") or name == "public_id" or name.endswith("_by")
        ):
            table = getattr(self.__class__, "__table__", None)
            column = table.columns.get(name) if table is not None else None
            # Only mapped columns are guarded. Relationship attributes and
            # arbitrary Python attributes are outside the identifier contract.
            if column is not None:
                from app.utils.id_kinds import IDKind, id_kind_of

                IDGuard.enable()
                kind = id_kind_of(column)
                source = f"Assignment in {self.__class__.__name__}.__setattr__"
                if kind == IDKind.INTERNAL_FK:
                    IDGuard.check_fk_assignment(
                        self.__class__.__name__, name, value, source
                    )
                elif kind == IDKind.CROSS_MODULE_REF:
                    IDGuard.check_soft_reference(value, source)
                elif kind == IDKind.EXTERNAL_STRING_ID:
                    IDGuard.check_external_ref(value, source)
                elif kind == IDKind.PUBLIC_ID:
                    IDGuard.check_public_id(value, source)

        super().__setattr__(name, value)

    def save(self):
        """Save with automatic type validation"""
        db.session.add(self)
        db.session.commit()
        return self

class ProtectedModel(BaseModel):
    """Alias for legacy compatibility"""
    __abstract__ = True

# SQLite BIGINT auto-increment fix
@event.listens_for(BaseModel, 'before_insert', propagate=True)
def fix_sqlite_autoincrement(mapper, connection, target):
    """Manually set ID for SQLite since it doesn't support BIGINT auto-increment"""
    if connection.engine.name != 'sqlite':
        return

    # Get primary key column
    pk_col = mapper.primary_key[0]
    pk_name = pk_col.name

    # Check if ID is None (needs generation)
    if getattr(target, pk_name) is None:
        table_name = mapper.local_table.name
        # Get current max ID
        result = connection.execute(
            select(func.coalesce(func.max(pk_col), 0)).select_from(mapper.local_table)
        ).scalar()
        # Set new ID
        setattr(target, pk_name, result + 1)

# Global Event Listener to force updated_at update
@event.listens_for(BaseModel, 'before_update', propagate=True)
def _set_updated_at(mapper, connection, target):
    if hasattr(target, 'updated_at'):
        target.updated_at = datetime.now(timezone.utc)

