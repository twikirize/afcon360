import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from app import create_app
app = create_app()
with app.app_context():
    from app.models.theme import UserThemePreference, GlobalTheme
    from app.identity.models.user import User
    users = User.query.all()
    for u in users:
        pref = UserThemePreference.query.get(u.id)
        print(f'User {u.id}: has_preference={pref is not None}')