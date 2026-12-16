import sys
sys.path.insert(0, "/app")

from app.profile.models import UserProfile, IMMUTABLE_AFTER_VERIFICATION
from app.extensions import db
from app import create_app

app = create_app()

with app.app_context():
    from app.profile.models import UserProfile
    from app.identity.models.user import User
    from app.extensions import db
    
    # Find a user with a verified profile
    user = User.query.first()
    if user:
        profile = user.profile
        if profile:
            print(f"User: {user.username}")
            print(f"Profile verification_status: {profile.verification_status}")
            print(f"Profile completed: {profile.profile_completed}")
            print(f"Full name: {profile.full_name}")
            
            # Test if we can update full_name
            try:
                profile.full_name = "Test Name"
                db.session.commit()
                print("SUCCESS: full_name updated successfully")
            except Exception as e:
                print(f"ERROR: {e}")
                db.session.rollback()
        else:
            print("No users found")