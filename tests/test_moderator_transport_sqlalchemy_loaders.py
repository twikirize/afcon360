"""SQLAlchemy 2.x contract for moderator transport relationship loaders."""
from pathlib import Path

from sqlalchemy.orm import joinedload

from app.extensions import db


def test_moderator_transport_loaders_use_mapped_relationship_attributes(app):
    from app.identity.models.user import User
    from app.transport.models import DriverProfile, Vehicle

    with app.app_context():
        driver_options = (
            joinedload(DriverProfile.user).joinedload(User.profile),
            joinedload(DriverProfile.user).joinedload(User.verifications),
            joinedload(DriverProfile.user).joinedload(User.kyc_records),
            joinedload(DriverProfile.user).joinedload(User.documents),
        )
        vehicle_options = (
            joinedload(Vehicle.owner_driver)
            .joinedload(DriverProfile.user)
            .joinedload(User.profile),
            joinedload(Vehicle.owner_driver)
            .joinedload(DriverProfile.user)
            .joinedload(User.verifications),
            joinedload(Vehicle.owner_driver)
            .joinedload(DriverProfile.user)
            .joinedload(User.kyc_records),
        )

        # Build and execute both query shapes, exercising SQLAlchemy's mapper
        # validation and SQL compilation without requiring seeded driver rows.
        db.session.query(DriverProfile).options(*driver_options).limit(1).all()
        db.session.query(Vehicle).options(*vehicle_options).limit(1).all()

    source_path = (
        Path(__file__).resolve().parents[1]
        / "app"
        / "admin"
        / "moderator"
        / "routes.py"
    )
    source = source_path.read_text(encoding="utf-8")

    assert "joinedload(DriverProfile.user).joinedload(User.profile)" in source
    assert "joinedload(DriverProfile.user).joinedload(User.verifications)" in source
    assert "joinedload(DriverProfile.user).joinedload(User.kyc_records)" in source
    assert "joinedload(DriverProfile.user).joinedload(User.documents)" in source
    assert ".joinedload('profile')" not in source
    assert ".joinedload('verifications')" not in source
    assert ".joinedload('kyc_records')" not in source
    assert ".joinedload('documents')" not in source
