import os
os.environ['FLASK_ENV'] = 'development'
from app import create_app
app = create_app()

from app.extensions import db
from app.identity.models import User
from app.notifications.models import Notification, NotificationModule, NotificationType

with app.app_context():
    # Just get first user
    admin = User.query.first()
    
    if admin:
        user_id = admin.id
        print(f'User found: id={admin.id}, email={admin.email}, role_names={admin.role_names}')
        
        test_types = ['driver_approved', 'driver_rejected', 'driver_eligible']
        
        for nt in test_types:
            try:
                n = Notification(
                    user_id=user_id,
                    type=NotificationType(nt),
                    module=NotificationModule.TRANSPORT.value,
                    body=f'Admin test: {nt}'
                )
                db.session.add(n)
                db.session.commit()
                count = db.session.query(Notification).filter(
                    Notification.user_id == user_id,
                    Notification.type == nt,
                    Notification.module == NotificationModule.TRANSPORT.value
                ).count()
                print(f'  OK {nt}: {count} notification(s) in DB')
                db.session.delete(n)
                db.session.commit()
            except Exception as e:
                print(f'  FAIL {nt}: {e}')
        
        total = db.session.query(Notification).filter(
            Notification.user_id == user_id,
            Notification.module == NotificationModule.TRANSPORT.value
        ).count()
        print(f'Total transport notifications for user {user_id}: {total}')
    else:
        print('No user found')