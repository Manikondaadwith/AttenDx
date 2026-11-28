from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fastapi import BackgroundTasks, HTTPException

import auth
import onboarding
import participants


class AuthenticationTests(unittest.TestCase):
    email = "fixture@example.invalid"
    password = "ResearchPass8"

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.start_patch(patch.object(auth, "DB_PATH", Path(temporary.name) / "fixture.sqlite3"))
        self.start_patch(patch.dict("os.environ", {"AUTH_TOKEN_SECRET": "test-fixture-only"}))
        self.mail = self.start_patch(patch.object(auth, "_send_auth_code"))

    def start_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def request(self, purpose="signup", email=None):
        return auth._issue_code(email or self.email, purpose, "fixture-ip")

    def verify(self, issued, purpose="signup", code=None, email=None):
        body = auth.EmailCodeRequest(email=email or self.email, challenge=issued["challenge"],
                                     code=code if code is not None else self.mail.call_args.args[1])
        return auth._verify_code(body, purpose, "fixture-ip")["verificationToken"]

    def credentials(self, password=None, token=""):
        return auth.Credentials(email=self.email, password=password or self.password,
                                verification_token=token, terms_accepted=True)

    def assert_status(self, status, fn, *args, **kwargs):
        with self.assertRaises(HTTPException) as error:
            fn(*args, **kwargs)
        self.assertEqual(error.exception.status_code, status)
        return error.exception

    def move_code_state(self, **changes):
        with closing(auth.db()) as conn, conn:
            for column, value in changes.items():
                conn.execute(f"UPDATE auth_email_challenges SET {column}=?", (value,))

    def test_cooldown_failure_recovery_expiration_and_resend(self):
        self.mail.side_effect = HTTPException(503, "Fixture mail failed")
        self.assert_status(503, self.request)
        self.mail.side_effect = None
        issued = self.request()
        self.assertTrue(0 < issued["resendAvailableIn"] <= auth.RESEND_DELAY)
        code = self.mail.call_args.args[1]
        throttle = self.assert_status(429, self.request)
        self.assertTrue(0 < int(throttle.headers["Retry-After"]) <= auth.RESEND_DELAY)
        self.move_code_state(code_expires_at=0, sent_at=0)
        self.assertIn("expired", self.assert_status(400, self.verify, issued, code=code).detail)
        resent = self.request()
        self.assertNotEqual(resent["challenge"], issued["challenge"])
        self.assert_status(400, self.verify, issued, code=code)
        self.assert_status(400, self.verify, resent, email="other@example.invalid")
        with patch.object(auth.secrets, "randbelow", return_value=123456):
            self.move_code_state(sent_at=0)
            resent = self.request()
        for _ in range(auth.CODE_ATTEMPTS):
            self.assert_status(400, self.verify, resent, code="000000")
        self.assert_status(429, self.verify, resent)
        self.move_code_state(sent_at=0)
        self.assertTrue(self.verify(self.request()))

    def test_registration_is_single_use_and_signin_keeps_legacy_passwords(self):
        self.assert_status(403, auth.signup, self.credentials())
        issued = self.request()
        token = self.verify(issued)
        self.assert_status(400, self.verify, issued)
        for invalid in ["lowercase9", "UppercaseOnly", "A2short", "A1" + "x" * 127]:
            self.assert_status(400, auth.signup, self.credentials(invalid, token))
        with patch.object(auth, "token_for", side_effect=HTTPException(503, "Fixture failure")):
            self.assert_status(503, auth.signup, self.credentials(token=token))
        with closing(auth.db()) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM users").fetchone()[0], 0)

        def register():
            try:
                return auth.signup(self.credentials(token=token))
            except HTTPException as error:
                return error.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: register(), range(2)))
        self.assertIn(403, results)
        account = next(result for result in results if isinstance(result, dict))
        self.assertEqual(auth.restore_session("Bearer " + account["token"])["token"], account["token"])
        self.assert_status(401, auth.signin, self.credentials("wrong-password"))
        self.assert_status(401, auth.signin, auth.Credentials(email="unknown@example.invalid", password=self.password))
        with closing(auth.db()) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM users WHERE email_verified=1").fetchone()[0], 1)
        self.move_code_state(sent_at=0)
        self.mail.reset_mock()
        self.assert_status(409, self.request)
        self.mail.assert_not_called()
        self.assertEqual(auth.signin(self.credentials())["userId"], account["userId"])

        with closing(auth.db()) as conn, conn:
            conn.execute("UPDATE users SET password_hash=?", (auth.password_hash("oldlowercase"),))
        self.assertEqual(auth.signin(self.credentials("oldlowercase"))["userId"], account["userId"])

    def test_reset_revokes_all_sessions_and_signout_revokes_only_one(self):
        original = auth.signup(self.credentials(token=self.verify(self.request())))["token"]
        other = auth.signin(self.credentials())["token"]
        self.assertEqual(auth.signout("Bearer " + original).status_code, 204)
        self.assertIsNone(auth.user_from_token(original))
        self.assertIsNotNone(auth.user_from_token(other))
        issued = self.request("reset")
        self.assert_status(400, self.verify, issued, "signup")
        verified = self.verify(issued, "reset")
        reset = auth.PasswordReset(email=self.email, password="NewResearch9", verification_token=verified)
        auth.reset_password(reset)
        self.assertIsNone(auth.user_from_token(other))
        self.assert_status(403, auth.reset_password, reset)
        self.assert_status(401, auth.signin, self.credentials())
        new_session = auth.signin(self.credentials("NewResearch9"))["token"]
        self.assertIsNotNone(auth.user_from_token(new_session))
        with patch.object(auth.time, "time", return_value=auth.time.time() + auth.SESSION_TTL + 1):
            self.assertIsNone(auth.user_from_token(new_session))

    def test_signin_rate_limit_is_generic_for_unknown_accounts(self):
        for _ in range(12):
            self.assert_status(401, auth.signin, self.credentials("wrong-password"))
        self.assertIn("Retry-After", self.assert_status(429, auth.signin, self.credentials()).headers)

    def test_resend_always_replaces_the_previous_code_even_on_rng_collision(self):
        with patch.object(auth.secrets, "randbelow", return_value=123456):
            first = self.request()
            first_code = self.mail.call_args.args[1]
            self.move_code_state(sent_at=0)
            second = self.request()
        second_code = self.mail.call_args.args[1]
        self.assertNotEqual(first_code, second_code)
        self.assertEqual(second["codeExpiresIn"], auth.CODE_TTL)
        self.assert_status(400, self.verify, second, code=first_code)
        self.assert_status(400, self.verify, first, code=second_code)
        verified = self.verify(second, code=second_code)
        self.assert_status(400, self.verify, second, code=second_code)
        self.assertTrue(auth.signup(self.credentials(token=verified))["isNewUser"])

    def test_duplicate_signup_resends_do_not_change_existing_account_or_onboarding(self):
        first = self.request()
        code = self.mail.call_args.args[1]
        token = self.verify(first)
        account = auth.signup(self.credentials(token=token))
        auth_header = "Bearer " + account["token"]
        setup = onboarding.finish_setup(onboarding.Setup(name="Existing fixture", tour_requested=False), auth_header)
        auth.signout(auth_header)
        with closing(auth.db()) as conn:
            existing = dict(conn.execute("SELECT * FROM users WHERE email=?", (self.email,)).fetchone())
        self.mail.reset_mock()
        for _ in range(30):
            background = BackgroundTasks()
            failure = self.assert_status(409, auth.request_signup_code,
                auth.EmailOnlyRequest(email=f"  {self.email.upper()}  "), None, background)
            self.assertEqual(failure.detail, "An account with this email already exists. Please sign in.")
            self.assertEqual(background.tasks, [])
        limited = self.assert_status(429, auth.request_signup_code,
            auth.EmailOnlyRequest(email=self.email), None, BackgroundTasks())
        self.assertIn("Retry-After", limited.headers)
        self.assert_status(400, self.verify, first, code=code)
        self.assert_status(403, auth.signup, self.credentials("DifferentPass9", token))
        with closing(auth.db()) as conn:
            self.assertIsNone(conn.execute("SELECT 1 FROM auth_email_challenges WHERE email=?", (self.email,)).fetchone())
        self.mail.assert_not_called()
        restored = auth.signin(self.credentials())
        self.assertEqual(restored["userId"], account["userId"])
        self.assertEqual(onboarding.get_setup("Bearer " + restored["token"]), setup)
        with closing(auth.db()) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0], 1)
            self.assertEqual(dict(conn.execute("SELECT * FROM users WHERE email=?", (self.email,)).fetchone()), existing)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("""INSERT INTO users(email,name,participant_id,password_hash,created_at,user_id)
                    VALUES (?, 'Fixture', 'FIXTURE', '', 1, 'case-duplicate')""", (self.email.upper(),))
        other = self.request(email="other-fixture@example.invalid")
        self.assertTrue(self.verify(other, email="other-fixture@example.invalid"))

    def test_signup_acknowledges_before_delivery_and_failed_mail_can_retry(self):
        background = BackgroundTasks()
        issued = auth.request_signup_code(auth.EmailOnlyRequest(email=self.email), None, background)
        self.assertEqual(issued["resendAvailableIn"], auth.RESEND_DELAY)
        self.mail.assert_not_called()
        self.assertEqual(len(background.tasks), 1)
        self.mail.side_effect = HTTPException(503, "Mock transport failure")
        task = background.tasks[0]
        with self.assertLogs("attendx.auth", level="WARNING") as logs:
            task.func(*task.args, **task.kwargs)
        self.assertNotIn(self.email, " ".join(logs.output))
        self.assert_status(400, self.verify, issued)
        self.mail.side_effect = None
        retry = auth.request_signup_code(auth.EmailOnlyRequest(email=self.email), None, BackgroundTasks())
        self.assertNotEqual(retry["challenge"], issued["challenge"])

    def test_workspace_setup_saves_only_profile_and_tour_preference(self):
        account = auth.signup(self.credentials(token=self.verify(self.request())))
        header = "Bearer " + account["token"]
        self.assertEqual(onboarding.get_setup(header), {"complete": False})
        self.assert_status(401, onboarding.get_setup, None)
        self.assert_status(422, onboarding.finish_setup, onboarding.Setup(name="　 "), header)
        setup = onboarding.finish_setup(onboarding.Setup(name="  Zoë 李  ", tour_requested=False), header)
        self.assertEqual(setup, {"complete": True, "profile": {"name": "Zoë 李"}, "tour_requested": False})
        self.assertEqual(onboarding.finish_setup(onboarding.Setup(name="Retry"), header), setup)
        self.assertEqual(participants.list_participants(header), [])
        self.assertEqual(participants.list_assessment_sessions(header), [])
        auth.signout(header)
        new_header = "Bearer " + auth.signin(self.credentials())["token"]
        self.assertEqual(onboarding.get_setup(new_header), setup)
        self.assertTrue(onboarding.update_profile(onboarding.NameInput(name="　李 Zoë　"), new_header)["complete"])
        self.assertEqual(onboarding.get_setup(new_header)["profile"]["name"], "李 Zoë")

    def test_legacy_profile_keeps_completion_and_session_links(self):
        account = auth.signup(self.credentials(token=self.verify(self.request())))
        header = "Bearer " + account["token"]
        participant = participants.create_participant(header)
        session = participants.create_assessment_session(participants.SessionCreate(participant_id=participant["participant_id"]), header)
        with closing(auth.db()) as conn, conn:
            conn.execute("""INSERT INTO guided_profiles (owner_user_id,name,age_group,participant_id,session_id,workspace_role)
                VALUES (?, 'Legacy name', 'adult', ?, ?, 'professional')""",
                (account["userId"], participant["participant_id"], session["session_id"]))
        state = onboarding.get_setup(header)
        self.assertTrue(state["complete"])
        self.assertEqual(state["profile"]["name"], "Legacy name")
        self.assertEqual(state["session_id"], session["session_id"])
        self.assertEqual(onboarding.finish_setup(onboarding.Setup(name="Ignored"), header), state)
