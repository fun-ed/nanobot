from __future__ import annotations

import importlib.util
import json
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT_PATH = Path(__file__).with_name("nanobot-ops.py")
MODULE_SPEC = importlib.util.spec_from_file_location("nanobot_ops", SCRIPT_PATH)
assert MODULE_SPEC and MODULE_SPEC.loader
nanobot_ops = importlib.util.module_from_spec(MODULE_SPEC)
MODULE_SPEC.loader.exec_module(nanobot_ops)


class NanobotOpsTests(unittest.TestCase):
    def test_password_update_is_atomic_and_owner_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "config.json"
            config_path.write_text(
                json.dumps(
                    {
                        "channels": {
                            "websocket": {
                                "tokenIssueSecret": "old-secret",
                                "enabled": True,
                            }
                        },
                        "other": {"value": 1},
                    }
                ),
                encoding="utf-8",
            )
            config_path.chmod(0o600)

            backup = nanobot_ops.write_new_password(config_path, "new-secret")

            saved = json.loads(config_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["channels"]["websocket"]["tokenIssueSecret"], "new-secret")
            self.assertEqual(saved["other"]["value"], 1)
            self.assertTrue(backup.is_file())
            self.assertEqual(stat.S_IMODE(config_path.stat().st_mode), 0o600)
            self.assertEqual(
                json.loads(backup.read_text(encoding="utf-8"))["channels"]["websocket"]["tokenIssueSecret"],
                "old-secret",
            )

    def test_config_summary_reports_secret_presence_without_values(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state = root / "state"
            state.mkdir()
            config_path = state / "config.json"
            config_path.write_text(
                json.dumps(
                    {
                        "channels": {
                            "websocket": {
                                "enabled": True,
                                "host": "127.0.0.1",
                                "port": 18765,
                                "token": "static-secret",
                                "tokenIssueSecret": "issue-secret",
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            config_path.chmod(0o600)
            paths = {"config": config_path}

            summary, checks = nanobot_ops.config_summary(paths)
            rendered = json.dumps(summary)

            self.assertTrue(all(check.ok for check in checks))
            self.assertTrue(summary["websocket"]["static_token_configured"])
            self.assertTrue(summary["websocket"]["token_issue_secret_configured"])
            self.assertNotIn("static-secret", rendered)
            self.assertNotIn("issue-secret", rendered)

    def test_gateway_process_check_uses_webui_run_state(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config_path = root / "config.json"
            run_state = root / "gateway.json"
            config_path.write_text("{}", encoding="utf-8")
            run_state.write_text(
                json.dumps({"pid": 79132, "config_path": str(config_path)}),
                encoding="utf-8",
            )

            paths = {"config": config_path, "run_state": run_state}
            with mock.patch.object(nanobot_ops.os, "kill") as kill:
                check = nanobot_ops.gateway_process_check(paths)

            self.assertTrue(check.ok)
            self.assertIn("pid 79132", check.detail)
            kill.assert_called_once_with(79132, 0)


if __name__ == "__main__":
    unittest.main()
