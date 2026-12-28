import unittest
from unittest.mock import patch
from datetime import datetime, timezone, timedelta
from scripts import instagram_publish as app


class Safety(unittest.TestCase):
    def setUp(self):
        self.rows = []
        for target, kwargs in [
            ("load", {"return_value": self.rows}), ("save", {}),
            ("publish", {"return_value": "media"}), ("subprocess.run", {})]:
            mock = patch("scripts.instagram_publish." + target, **kwargs)
            setattr(self, target.split(".")[-1], mock.start())
            self.addCleanup(mock.stop)
        env = patch.dict("os.environ", IG_TOKEN="fake", IG_USER_ID="fake", GITHUB_ACTIONS="true")
        env.start()
        self.addCleanup(env.stop)

    def invoke(self, op="processar", pid=""):
        with patch("sys.argv", ["test", "--operation", op, "--post-id", pid]):
            app.main()

    def due(self, minutes):
        date = datetime.now(timezone.utc) - timedelta(minutes=minutes)
        self.rows.append(dict(post_id=len(self.rows)+1, status="agendado", scheduled_at=date.isoformat()))

    def test_blocked(self):
        for status in ("publicado", "cancelado", "publicando", "revisar"):
            self.rows[:] = [dict(post_id=1, status=status)]
            for op in ("agendar", "publicar"):
                with self.assertRaisesRegex(RuntimeError, "bloqueado"):
                    self.invoke(op, "1")
        self.publish.assert_not_called()

    def test_one(self):
        self.due(2)
        self.due(3)
        self.invoke()
        self.publish.assert_called_once_with(2)
        self.assertEqual(self.rows[1]["media_id"], "media")

    def test_late(self):
        self.due(65)
        self.invoke_with_error()
        self.publish.assert_not_called()
        self.assertEqual(self.rows[0]["status"], "revisar_atraso")

    def invoke_with_error(self):
        with self.assertRaises(RuntimeError):
            self.invoke()

    def test_future(self):
        self.due(-5)
        self.invoke()
        self.publish.assert_not_called()

    def test_reservation_failure(self):
        self.due(2)
        self.run.side_effect = RuntimeError()
        self.invoke_with_error()
        self.publish.assert_not_called()

    def test_timeout(self):
        self.due(2)
        self.publish.side_effect = RuntimeError()
        self.invoke_with_error()
        self.invoke()
        self.publish.assert_called_once()
        self.assertEqual(self.rows[0]["status"], "revisar")
