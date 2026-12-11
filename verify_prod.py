import psycopg2
conn = psycopg2.connect('dbname=afcon360_prod user=israeli host=localhost')
cur = conn.cursor()

# Check clarification columns
cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name='transport_vehicles' AND column_name IN ('clarification_reason', 'clarification_requested_at', 'clarification_requested_by')")
print('clarification columns:', cur.fetchall())

# Check ck_notifications_type
cur.execute("SELECT constraint_name FROM information_schema.table_constraints WHERE table_name='notifications' AND constraint_type='CHECK' AND constraint_name='ck_notifications_type'")
print('ck_notifications_type:', cur.fetchall())

# Check notifications.context type
cur.execute("SELECT data_type FROM information_schema.columns WHERE table_name='notifications' AND column_name='context'")
print('notifications.context type:', cur.fetchall())

# Check wallet constraints - use proper info_schema column names
cur.execute("SELECT constraint_name, check_clause FROM information_schema.check_constraints WHERE constraint_name LIKE '%marketplace%'")
print('wallet constraints:', cur.fetchall())

cur.close()
conn.close()
print('Done.')