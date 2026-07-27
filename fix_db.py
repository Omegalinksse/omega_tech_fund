import sqlite3
import os

# Check common database locations in Flask apps
db_paths = ['instance/app.db', 'app.db']

for path in db_paths:
    if os.path.exists(path):
        conn = sqlite3.connect(path)
        cursor = conn.cursor()
        try:
            cursor.execute("ALTER TABLE user ADD COLUMN has_paid_referral_bonus BOOLEAN DEFAULT 0;")
            conn.commit()
            print(f"Successfully added column to {path}!")
        except sqlite3.OperationalError as e:
            print(f"Info for {path}: {e}")
        finally:
            conn.close()
