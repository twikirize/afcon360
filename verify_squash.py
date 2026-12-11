import psycopg2
conn = psycopg2.connect('dbname=afcon360_test user=israeli host=localhost')
cur = conn.cursor()

# Check if the squash columns exist
cur.execute("""
    SELECT column_name FROM information_schema.columns
    WHERE table_name='transport_vehicles'
    AND column_name IN ('clarification_reason', 'clarification_requested_at', 'clarification_requested_by')
""")
print('clarification columns in transport_vehicles:', cur.fetchall())

cur.execute("""
    SELECT column_name FROM information_schema.columns
    WHERE table_name='user_profiles'
    AND column_name IN ('first_name', 'last_name')
""")
print('first_name/last_name in user_profiles:', cur.fetchall())

cur.execute("""
    SELECT data_type FROM information_schema.columns
    WHERE table_name='notifications' AND column_name='context'
""")
print('notifications.context type:', cur.fetchall())

cur.execute("""
    SELECT constraint_name FROM information_schema.table_constraints
    WHERE table_name='notifications' AND constraint_type='CHECK'
""")
print('notifications constraints:', cur.fetchall())

cur.execute("""
    SELECT constraint_name FROM information_schema.table_constraints
    WHERE table_name='wallet_marketplace_invoices' AND constraint_type='check'
""")
print('wallet_marketplace_invoices constraints:', cur.fetchall())

cur.close()
conn.close()