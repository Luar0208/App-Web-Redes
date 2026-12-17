import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from db import get_db, init_db


class SQLiteDatabaseTests(unittest.TestCase):
    def test_init_is_idempotent_and_creates_database_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "nested" / "app.sqlite3"
            with patch.dict(
                os.environ,
                {
                    "DB_ENGINE": "sqlite",
                    "SQLITE_PATH": str(database_path),
                },
            ):
                self.assertTrue(init_db())
                self.assertTrue(database_path.is_file())
                self.assertTrue(init_db())

                conn = get_db()
                try:
                    with conn.cursor() as cur:
                        cur.execute(
                            "INSERT INTO users (username, password_hash) VALUES (%s, %s)",
                            ("sqlite_test", "test-hash"),
                        )
                        cur.execute(
                            "UPDATE users SET created_at = NOW() WHERE username = %s",
                            ("sqlite_test",),
                        )
                        cur.execute(
                            "SELECT username, role, created_at FROM users WHERE username = %s",
                            ("sqlite_test",),
                        )
                        user = cur.fetchone()
                    conn.commit()
                finally:
                    conn.close()

                self.assertEqual(user["username"], "sqlite_test")
                self.assertTrue(user["created_at"])
                self.assertIsInstance(user, dict)
                self.assertEqual(user.get("role"), "user")


if __name__ == "__main__":
    unittest.main()
