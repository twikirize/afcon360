#!/usr/bin/env python3
"""
MFA Backup Code Recovery Script

This script helps you recover your MFA backup codes by:
1. Querying the mfa_secrets table in your PostgreSQL database
2. Decrypting the encrypted backup_codes using your ENCRYPTION_KEY
3. Outputting the 8-character hex codes you can use to log in

BEFORE RUNNING:
1. Ensure you have PostgreSQL client access to your server's database
2. Have the cryptography library installed: pip install cryptography
3. Your .env.docker must contain ENCRYPTION_KEY (you already have it)

USAGE:
1. Run this script on your server (or a machine with DB access)
2. Provide your user_id when prompted
3. The script will decrypt and display your backup codes
3. Use any of those 8-character hex codes to log into the system
4. Immediately generate new backup codes using the system

SAFETY:
- This script ONLY reads from your database - it does NOT modify anything
- The Fernet key is read from your .env.docker file locally
- No codes are transmitted over the network
"""

import sys
import os
import json
import base64

# Add the app directory to path so we can import the app config
sys.path.insert(0, '/opt/afcon360_app')

# Try to import the encryption key configuration
try:
    from app.utils.security import get_encryption_key, _get_fernet
    print("✓ Successfully imported app security utilities")
except ImportError as e:
    print(f"✗ Could not import app utilities: {e}")
    print("   Make sure you're running this from the afcon360_app directory")
    sys.exit(1)

def get_fernet_key():
    """Get the Fernet encryption key from environment or app config."""
    # Try environment variable first
    env_key = os.environ.get('ENCRYPTION_KEY')
    if env_key and not env_key.startswith('REPLACE_'):
        print("✓ Using ENCRYPTION_KEY from environment")
        return env_key
    
    # Try importing from app utilities
    try:
        key = get_encryption_key()
        print("✓ Using ENCRYPTION_KEY from app config")
        return key
    except Exception as e:
        print(f"✗ Could not get key from app config: {e}")
    
    # Ask user for the key
    print("\n⚠️  ENCRYPTION_KEY not found automatically.")
    print("   You'll need to provide it manually.")
    print("   It should be in your .env.docker file (line 20):")
    print("   ENCRYPTION_KEY=3p9JO47XkNqDxdHWnBA953bMmf4BhxaFAVmSfyLWgs8")
    key = input("\nEnter ENCRYPTION_KEY (or press Enter to use the known value): ").strip()
    if not key:
        key = "3p9JO47XkNqDxdHWnBA953bMmf4BhxaFAVmSfyLWgs8"
    return key


def query_mfa_secrets(user_id):
    """Query the mfa_secrets table from PostgreSQL."""
    import psycopg2
    
    print(f"\n🔍 Querying mfa_secrets for user_id = {user_id}...")
    
    try:
        conn = psycopg2.connect(
            host="localhost",
            dbname="afcon360_prod",
            user="afcon_prod",
        )
        cur = conn.cursor()
        
        # Query all MFA secrets, filter for yours
        cur.execute(
            "SELECT id, user_id, mfa_type, is_active, backup_codes, created_at "
            "FROM mfa_secrets WHERE user_id = %s ORDER BY created_at DESC",
            (user_id,)
        )
        
        rows = cur.fetchall()
        cur.close()
        conn.close()
        
        if not rows:
            print(f"✗ No MFA secrets found for user_id = {user_id}")
            print("   Make sure your user_id is correct")
            return None
        
        print(f"✓ Found {len(rows)} MFA secret(s):")
        for row in rows:
            row_id, uid, mfa_type, is_active, backup_codes, created_at = row
            print(f"  - ID: {row_id}, user_id: {uid}, mfa_type: {mfa_type}, "
                  f"is_active: {is_active}, created_at: {created_at}")
            print(f"     backup_codes (encrypted): {backup_codes[:50] if backup_codes else 'None'}...")
        
        return rows[0]  # Return the first (most recent) record
        
    except Exception as e:
        print(f"✗ Database query failed: {e}")
        print("   Make sure:")
        print("   1. PostgreSQL is running")
        print("   2. You have correct DB credentials")
        print("   3. The database name is afcon360_prod")
        return None


def decrypt_backup_codes(encrypted_codes, fernet_key):
    """Decrypt the backup codes using Fernet."""
    from cryptography.fernet import Fernet
    
    print(f"\n🔐 Decrypting backup codes...")
    print(f"   Using Fernet key (first 20 chars): {fernet_key[:20]}...")
    
    try:
        fernet = Fernet(fernet_key.encode())
        decrypted = fernet.decrypt(encrypted_codes.encode()).decode()
        print(f"✓ Successfully decrypted!")
        print(f"   Decrypted codes: {decrypted}")
        return decrypted
    except Exception as e:
        print(f"✗ Decryption failed: {e}")
        print("   This could mean:")
        print("   1. The Fernet key is incorrect")
        print("   2. The encrypted_codes value is wrong")
        print("   3. The data has been corrupted")
        return None


def main():
    print("=" * 70)
    print("MFA BACKUP CODE RECOVERY SCRIPT")
    print("=" * 70)
    print()
    print("This script will:")
    print("  1. Query your mfa_secrets table from PostgreSQL")
    print("  2. Decrypt the backup_codes using your ENCRYPTION_KEY")
    print("  3. Display the 8-character hex recovery codes")
    print("  4. You can then use any code to log into the system")
    print()
    print("⚠️  IMPORTANT: After recovering, immediately generate new backup codes")
    print("   using the system's generate_backup_codes function.")
    print("=" * 70)
    print()
    
    # Get user_id
    try:
        user_id_input = input("Enter your user_id (numeric): ").strip()
        user_id = int(user_id_input)
    except ValueError:
        print("✗ Invalid user_id. Please enter a numeric value.")
        sys.exit(1)
    
    # Get Fernet key
    fernet_key = get_fernet_key()
    
    # Query database
    mfa_record = query_mfa_secrets(user_id)
    
    if mfa_record is None:
        print("\n❌ Could not retrieve MFA secrets. Aborting.")
        sys.exit(1)
    
    # Extract the encrypted backup_codes
    row_id, uid, mfa_type, is_active, backup_codes, created_at = mfa_record
    
    if not backup_codes:
        print("\n⚠️  No backup_codes found in the database for this MFA secret.")
        print("   This could mean:")
        print("   1. Backup codes were never generated")
        print("   2. Backup codes were already consumed")
        print("   3. The MFA secret was set up without backup codes")
        print("   4. The backup_codes field is NULL")
        
        # Try to check if there's a different MFA secret
        print("\n   Showing all MFA secrets for this user:")
        # We already queried all, so just inform
        
        # Ask if they want to generate new codes
        response = input("\n   Generate new backup codes? (y/n): ").strip().lower()
        if response in ('y', 'yes'):
            # This would require importing the app, which may not work outside the app context
            print("   To generate new codes, you'll need to use the system's generate_backup_codes function")
            print("   This typically requires running within the AFCON360 application context.")
        sys.exit(0)
    
    # Decrypt the codes
    encrypted_codes = backup_codes  # This is the string from the DB
    decrypted = decrypt_backup_codes(encrypted_codes, fernet_key)
    
    if decrypted is None:
        sys.exit(1)
    
    # Parse the decrypted codes
    try:
        codes_list = json.loads(decrypted)
        if not isinstance(codes_list, list):
            print(f"✗ Unexpected format: expected list, got {type(codes_list)}")
            sys.exit(1)
        
        print(f"\n✅ Successfully recovered {len(codes_list)} backup code(s):")
        for i, code in enumerate(codes_list, 1):
            # Validate format: should be 8 uppercase hex characters
            if len(code) == 8 and all(c in '0123456789ABCDEF' for c in code):
                print(f"   {i}. {code} ✓ (valid format)")
            else:
                print(f"   {i}. {code} ⚠ (may not be valid format)")
        
        print(f"\n📋 USAGE INSTRUCTIONS:")
        print(f"   1. Copy any of the codes above")
        print(f"   2. Go to the login page")
        print(f"   2. When prompted for MFA code, enter any of these codes")
        print(f"   3. The system will accept the code and consume it")
        print(f"   4. 🔒 Immediately save the remaining codes in 3 separate locations:")
        print("      - Physical location (safe, e.g., locked drawer)")
        print("      - Encrypted password manager")
        print("      - Secure cloud storage (with strong access controls)")
        print()
        print("   ⚠️  Each code can only be used ONCE. After use, it will be consumed.")
        print(f"   ⚠️  Generate new codes immediately: generate_backup_codes(user_id)")
        
    except json.JSONDecodeError as e:
        print(f"✗ Failed to parse decrypted codes as JSON: {e}")
        print("   The encrypted data may be corrupted or use a different format")
        print("   The ENCRYPTION_KEY may be incorrect")
        print(f"   Raw decrypted output: {decrypted[:200] if decrypted else 'None'}")


if __name__ == "__main__":
    main()