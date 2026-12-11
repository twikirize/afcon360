import os
os.environ['FLASK_ENV'] = 'development'
from app import create_app
app = create_app()

from app.extensions import db
from app.transport.models import DriverProfile
from app.transport.services import driver_notify
from app.notifications.models import Notification, NotificationModule

with app.app_context():
    driver = db.session.get(DriverProfile, 29)
    if driver is None:
        print('No driver with id=29')
    else:
        user_id = driver.user_id
        print(f'Driver: id={driver.id}, user_id={user_id}, driver_code={driver.driver_code}')
        
        actions = [
            ('approve', 'driver_approved', 'Your driver profile has been approved'),
            ('reject', 'driver_rejected', 'The review team could not approve your driver profile'),
            ('set_tier', 'driver_certification_changed', 'Your driver certification tier has been updated'),
        ]
        
        for action, expected_type, body_contains in actions:
            result = driver_notify.notify_review_decision(driver, action, f'probe {action} reason')
            if result.get('success'):
                n = db.session.query(Notification).filter(
                    Notification.user_id == user_id,
                    Notification.type == expected_type,
                    Notification.module == NotificationModule.TRANSPORT.value
                ).order_by(Notification.id.desc()).first()
                if n:
                    print(f'  OK {action}: type={n.type}, user_id={n.user_id}, body contains="{body_contains}", link={n.link}')
                else:
                    print(f'  WARN {action}: send succeeded but no notification found in DB')
            else:
                print(f'  FAIL {action}: {result.get("error")}')