"""Account notification preference stays owner-scoped and separate from OTP."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
import auth


PATH = "/api/auth/assessment-email-preference"


class AccountEmailPreferenceTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(auth, "DB_PATH", Path(directory) / "db.sqlite"))
        self.enterContext(patch.dict("os.environ", {"AUTH_TOKEN_SECRET": "isolated-test-secret"}))
        app = FastAPI()
        app.include_router(auth.router)
        self.client = self.enterContext(TestClient(app))
        self.headers = {}
        with closing(auth.db()) as conn, conn:
            for owner in ("alpha", "beta"):
                email = f"{owner}@example.invalid"
                conn.execute("""INSERT INTO users (email, name, participant_id, user_id,
                    password_hash, created_at, email_verified) VALUES (?, ?, ?, ?, ?, ?, 1)
                    """, (email, owner, f"fixture-{owner}", owner, "fixture-only", 0))
                self.headers[owner] = {"Authorization": "Bearer " + auth.token_for(email, owner, f"fixture-{owner}", 0)}

    def get(self, owner):
        res = self.client.get(PATH, headers=self.headers[owner])
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers["Cache-Control"], "no-store")
        return res.json()["enabled"]

    def put(self, owner, payload, expected=200):
        res = self.client.put(PATH, json=payload, headers=self.headers[owner])
        self.assertEqual(res.status_code, expected, res.text)
        return res.json()

    def test_default_enabled_and_preference_persists_only_for_owner(self):
        self.assertTrue(self.get("alpha"))
        self.assertTrue(self.get("beta"))
        self.assertEqual(self.put("alpha", {"enabled": False}), {"enabled": False})
        self.assertFalse(self.get("alpha"))
        self.assertTrue(self.get("beta"))
        with closing(auth.db()) as conn:
            self.assertFalse(auth.account_email_enabled(conn, "alpha"))
            self.assertTrue(auth.account_email_enabled(conn, "beta"))
            self.assertFalse(auth.account_email_enabled(conn, "removed"))

    def test_migrates_disabled_only_if_no_explicit_account_choice(self):
        migration = {"enabled": False, "migrate_legacy": True}
        self.assertEqual(self.put("alpha", migration), {"enabled": False})
        self.assertEqual(self.put("alpha", migration), {"enabled": False})
        self.put("alpha", {"enabled": True})
        self.assertEqual(self.put("alpha", migration), {"enabled": True})
        self.put("beta", {"enabled": False})
        self.assertEqual(self.put("beta", migration), {"enabled": False})
        self.put("beta", {"enabled": True, "migrate_legacy": True}, expected=422)

    def test_requires_valid_session_and_rejects_unexpected_owner(self):
        self.assertEqual(self.client.get(PATH).status_code, 401)
        self.assertEqual(self.client.put(PATH, json={"enabled": False},
                                         headers={"Authorization": "Bearer malformed"}).status_code, 401)
        self.put("alpha", {"enabled": False, "owner_user_id": "beta"}, expected=422)
        self.put("alpha", {"enabled": "false"}, expected=422)
        self.assertTrue(self.get("alpha"))
        self.assertTrue(self.get("beta"))

    def test_account_deletion_cascades_preference(self):
        self.put("alpha", {"enabled": False})
        with closing(auth.db()) as conn, conn:
            conn.execute("DELETE FROM users WHERE user_id=?", ("alpha",))
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM account_email_preferences").fetchone()[0], 0)
        self.assertEqual(self.client.get(PATH, headers=self.headers["alpha"]).status_code, 401)
