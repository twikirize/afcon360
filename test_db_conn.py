import psycopg2
import os

os.environ['PGPASSFILE'] = '/run/secrets/pgpass'

try:
    c = psycopg2.connect(
        host="db",
        dbname="afcon360_prod",
        user="afcon_prod"
    )
    print("SUCCESS")
    c.close()
except Exception as e:
    print(f"FAILED: {e}")