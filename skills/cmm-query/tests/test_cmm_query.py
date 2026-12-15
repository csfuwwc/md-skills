import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import cmm_query as cli


class QueryTests(unittest.TestCase):
    def test_identity(self):
        with patch.object(cli.subprocess, "run") as run:
            profile = {"open_id": "ou_test", "union_id": "synthetic", "tenant_key": "example"}
            data = {"ok": True, "identity": "user", "data": {"user": profile}}
            run.return_value.stdout = json.dumps(data)
            identity = cli.current_user()
            self.assertEqual(set(identity), {"open_id", "union_hash"})
            self.assertNotIn("synthetic", identity.values())
            self.assertIn("user", run.call_args.args[0])
            data["identity"] = "bot"
            run.return_value.stdout = json.dumps(data)
            with self.assertRaises(cli.ClientError):
                cli.current_user()

    @patch.object(cli, "post")
    @patch.object(cli, "current_user", return_value={})
    def test_commands(self, current, post):
        cli.run(["doctor"])
        post.assert_not_called()
        for action, result in [("status", {"authorized": True}), ("shops", {"shops": []})]:
            post.return_value = result
            self.assertEqual(cli.run([action]), (result, 0))
            post.assert_called_with(action, {})
        period = ["--start", "2025-01-01", "--end", "2025-01-13"]
        for action, args, field, expected in [
            ("sales", period + ["--details"], "details", True),
            ("new", ["--month", "2025-01", "--through", "2025-01-12"], "monthThrough", "2025-01-12"),
            ("product", period + ["--id", "00012345678901234567890"], "productId", "00012345678901234567890")
        ]:
            post.return_value = {"source": "live", "rows": [], "completed": 1, "requested": 1}
            result, code = cli.run([action, "--shop", "A", "--shop", "B"] + args)
            self.assertEqual(code, 0)
            self.assertEqual(post.call_args.args[0], "query")
            self.assertEqual(result["filters"][field], expected)
            self.assertEqual(result["filters"]["shops"], ["A", "B"])

    @patch.object(cli, "post")
    @patch.object(cli, "current_user", return_value={})
    def test_incomplete(self, current, post):
        args = ["new", "--shop", "A", "--month", "2025-01"]
        for patch_data in [{"completed": 0}, {"undated": 2}, {"rows": [{"partial": True}]}]:
            post.return_value = {"source": "live", "rows": [], "completed": 1, "requested": 1, **patch_data}
            output, code = cli.run(args)
            self.assertTrue(output["incomplete"])
            self.assertEqual(code, 2)
        post.return_value = {"source": "demo"}
        with self.assertRaises(cli.ClientError):
            cli.run(args)

    @patch.object(cli, "post")
    def test_no_invalid_request(self, post):
        for args in [
            ["new", "--month", "2025-01", "--through", "2025-02-01"],
            ["sales", "--start", "2025-01-01", "--end", "2025-02-01"],
            ["product", "--id", " ", "--start", "2025-01-01", "--end", "2025-01-02"]
        ]:
            with self.assertRaises(cli.ClientError):
                cli.run(args + ["--shop", "A"])
        post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
