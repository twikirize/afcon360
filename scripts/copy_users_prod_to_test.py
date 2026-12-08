#!/usr/bin/env python
"""Copy selected users from production to test database.

Run with: python scripts/copy_users_prod_to_test.py

This script:
1. Reads users from afcon360_prod (source)
2. Inserts them into afcon360_test (target) with new passwords
3. Preserves public_id, email, profile data
4. Sets known test passwords for login
"""

import os
import sys
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)) + "/..")

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from werkzeug.security import generate_password_hash

# Database URLs
PROD_URL = os.getenv("PROD_DATABASE_URL", "postgresql://postgres@localhost:5432/afcon360_prod")
TEST_URL = os.getenv("TEST_DATABASE_URL", "postgresql://postgres@localhost:5432/afcon360_test")

# Test password for copied users
TEST_PASSWORD = "TestPass123!"

# Emails to copy (add/remove as needed)
TARGET_EMAILS = [
    "twikirizeobed@gmail.com",
    "twikirizeobed@yahoo.com",
    "capital.autotune@gmail.com",
    "bsmgroup22015@gmail.com",
    "attendee@example.com",
    "verifyhube2e@gmail.com",
    "geo14admin@example.com",
]

def copy_users():
    prod_engine = create_engine(PROD_URL)
    test_engine = create_engine(TEST_URL)
    
    ProdSession = sessionmaker(bind=prod_engine)
    TestSession = sessionmaker(bind=test_engine)
    
    prod_session = ProdSession()
    test_session = TestSession()
    
    try:
        # Fetch users from production
        placeholders = ",".join([f":email{i}" for i in range(len(TARGET_EMAILS))])
        query = text(f"""
            SELECT id, email, public_id, password_hash, username, phone,
                   is_verified, is_active, created_at, updated_at
            FROM users
            WHERE email IN ({placeholders})
        """)
        params = {f"email{i}": email for i, email in enumerate(TARGET_EMAILS)}
        
        result = prod_session.execute(query, params)
        users = result.fetchall()
        
        print(f"Found {len(users)} users in production to copy")
        
        copied = 0
        for user in users:
            # Check if already exists in test
            exists = test_session.execute(
                text("SELECT 1 FROM users WHERE public_id = :pid"),
                {"pid": user.public_id}
            ).scalar()
            
            if exists:
                print(f"  SKIP: {user.email} (already exists)")
                continue
            
            # Insert into test with new password hash
            password_hash = generate_password_hash(TEST_PASSWORD)
            
            test_session.execute(text("""
                INSERT INTO users (
                    email, public_id, password_hash, username, phone,
                    is_verified, is_active, created_at, updated_at,
                    is_deleted, email_verified, phone_verified,
                    is_protected, can_be_deleted_by,
                    mfa_enabled, failed_logins, transaction_pin_failed_attempts,
                    kyc_level, is_agent
                ) VALUES (
                    :email, :public_id, :password_hash, :username, :phone,
                    :is_verified, :is_active, :created_at, :updated_at,
                    :is_deleted, :email_verified, :phone_verified,
                    :is_protected, :can_be_deleted_by,
                    :mfa_enabled, :failed_logins, :transaction_pin_failed_attempts,
                    :kyc_level, :is_agent
                )
            """), {
                "email": user.email,
                "public_id": user.public_id,
                "password_hash": password_hash,
                "username": user.username,
                "phone": user.phone,
                "is_verified": user.is_verified,
                "is_active": user.is_active,
                "created_at": user.created_at,
                "updated_at": user.updated_at,
                "is_deleted": False,
                "email_verified": False,
                "phone_verified": False,
                "is_protected": False,
                "can_be_deleted_by": None,
                "mfa_enabled": False,
                "failed_logins": 0,
                "transaction_pin_failed_attempts": 0,
                "kyc_level": 0,
                "is_agent": False,
            })
            copied += 1
            print(f"  COPIED: {user.email} (public_id: {user.public_id})")
        
        test_session.commit()
        print(f"\nDone. Copied {copied} new users to test database.")
        print(f"Test password for all: {TEST_PASSWORD}")
        
    except Exception as e:
        test_session.rollback()
        print(f"ERROR: {e}")
        raise
    finally:
        prod_session.close()
        test_session.close()

if __name__ == "__main__":
    copy_users()