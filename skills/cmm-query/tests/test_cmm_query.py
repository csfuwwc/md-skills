import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import cmm_query as cli


DIRECTORY = {"scope": "existing_seats", "shops": [{"key": "a", "name": "Alpha"}, {"key": "b", "name": "Beta"}]}


class QueryTests(unittest.TestCase):
    @patch.object(cli, "current_user", return_value={})
    @patch.object(cli, "post")
    def test_author_scope_and_lookup(self, post, current):
        row = {"key": "author_1", "name": "样例"}
        directory = {"scope": "existing_author_seats", "authors": [row]}
        post.return_value = directory
        self.assertEqual(cli.run(["authors"]), (directory, 0))
        args = ["author", "--author", "样例", "--start", "2025-01-01", "--end", "2025-01-01"]
        for bad in [DIRECTORY, {"authors": [row]}, dict(directory, authors=[]),
                    dict(directory, authors=[row, row]), dict(directory, authors=[None])]:
            post.reset_mock()
            post.return_value = bad
            with self.assertRaises(cli.ClientError):
                cli.run(args)
            post.assert_called_once_with("authors", {})
        post.reset_mock()
        post.return_value = directory
        with self.assertRaises(cli.ClientError):
            cli.run(args[:2]+["https://www.douyin.com/user/123"]+args[3:])
        post.assert_called_once_with("authors", {})
        post.side_effect = [directory, {"name": "样例", "active": True, "source": "live", "rows": [],
                                        "requested": 1, "completed": 1}]
        result, code = cli.run(args)
        self.assertEqual(code, 0)
        self.assertEqual(result["filters"]["key"], "author_1")
        post.assert_called_with("author", {"author": {"key": "author_1", "start": "2025-01-01", "end": "2025-01-01"}})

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
        for action, result in [("status", {"authorized": True}), ("shops", DIRECTORY)]:
            post.return_value = result
            self.assertEqual(cli.run([action]), (result, 0))
            post.assert_called_with(action, {})
        period = ["--start", "2025-01-01", "--end", "2025-01-13"]
        for action, args, field, expected in [
            ("sales", period + ["--details"], "details", True),
            ("new", ["--month", "2025-01", "--through", "2025-01-12"], "monthThrough", "2025-01-12"),
            ("product", period + ["--id", "00012345678901234567890"], "productId", "00012345678901234567890")
        ]:
            post.side_effect = [DIRECTORY, {"source": "live", "rows": [], "completed": 1, "requested": 1}]
            post.reset_mock()
            result, code = cli.run([action, "--shop", "alpha", "--shop", "b", "--shop", "a"] + args)
            self.assertEqual([call.args[0] for call in post.call_args_list], ["shops", "query"])
            self.assertEqual(post.call_args.args[1]["query"]["shops"], ["a", "b"])
            self.assertEqual(code, 0)
            self.assertEqual(post.call_args.args[0], "query")
            self.assertEqual(result["filters"][field], expected)
            self.assertEqual(result["filters"]["shops"], ["a", "b"])

    @patch.object(cli, "post")
    @patch.object(cli, "current_user", return_value={})
    def test_incomplete(self, current, post):
        args = ["new", "--shop", "Alpha", "--month", "2025-01"]
        for patch_data in [{"completed": 0}, {"undated": 2}, {"rows": [{"partial": True}]}]:
            post.side_effect = [DIRECTORY, {"source": "live", "rows": [], "completed": 1, "requested": 1, **patch_data}]
            output, code = cli.run(args)
            self.assertTrue(output["incomplete"])
            self.assertEqual(code, 2)
        post.side_effect = [DIRECTORY, {"source": "demo"}]
        with self.assertRaises(cli.ClientError):
            cli.run(args)

    @patch.object(cli, "post", return_value=DIRECTORY)
    @patch.object(cli, "current_user", return_value={})
    def test_unknown_shop_blocks_whole_batch(self, current, post):
        period = ["--start", "2025-01-01", "--end", "2025-01-02"]
        for mode, args in [("sales", period + ["--details"]), ("new", ["--month", "2025-01"]),
                           ("product", period + ["--id", "0123"])]:
            for unknown in ("other", "123456", "Alph", "*"):
                with self.subTest(mode=mode, shop=unknown):
                    post.reset_mock()
                    with self.assertRaisesRegex(cli.ClientError, "仅支持已配置"):
                        cli.run([mode, "--shop", "Alpha", "--shop", unknown] + args)
                    post.assert_called_once_with("shops", {})

    @patch.object(cli, "post")
    @patch.object(cli, "current_user", return_value={})
    def test_no_fallback_on_bad_or_changed_directory(self, current, post):
        for directory in [{}, {"shops": []}, {"shops": None}, {"shops": [None]},
                          {"shops": [{"key": "a"}]}, {"shops": [{"name": "Alpha", "key": "a"},
                                                                 {"name": "Alpha", "key": "b"}]},
                          {"shops": [{"key": "b", "name": "Beta"}]}]:
            post.reset_mock()
            post.return_value = {"scope": "existing_seats", **directory}
            with self.assertRaises(cli.ClientError):
                cli.run(["new", "--shop", "Alpha", "--month", "2025-01"])
            post.assert_called_once_with("shops", {})

    @patch.object(cli, "post", return_value={"shops": DIRECTORY["shops"]})
    @patch.object(cli, "current_user", return_value={})
    def test_old_gateway_cannot_authorize_first_use(self, current, post):
        for args in [["shops"], ["new", "--shop", "Alpha", "--month", "2025-01"]]:
            post.reset_mock()
            with self.assertRaisesRegex(cli.ClientError, "避免占用新名额"):
                cli.run(args)
            post.assert_called_once_with("shops", {})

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
