"""Offline regression tests, no live sign-ins or discounts."""
import io
import json
from pathlib import Path
import sys
from unittest import TestCase, mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import b2b


class ClientTests(TestCase):
    def setUp(self):
        self.sid = "S" * 43
        self.ident = "d" * 32
        self.store = mock.Mock()
        self.store.get_password.return_value = self.sid
        self.v = mock.patch.object(b2b, "vault", return_value=self.store)
        self.v.start()
        self.addCleanup(self.v.stop)

    def test_whitelist_and_session(self):
        with mock.patch.object(b2b, "connect") as connect:
            for op, sid in [("discounts/issue", None), ("shops", self.sid),
                            ("status", self.sid + "\r\n")]:
                with self.assertRaises(b2b.Failure):
                    b2b.request(op, session=sid)
            connect.assert_not_called()

    def test_downgrade_refused_before_authorization(self):
        sock = mock.Mock()
        sock.recv.side_effect = [bytes([v]) for v in b"HTTP/1.1 200 OK\r\n\r\n"]
        with mock.patch.object(b2b.socket, "create_connection", return_value=sock):
            with self.assertRaises(b2b.Failure):
                b2b.request("status", session=self.sid)
        sock.close.assert_called_once()
        sock.sendall.assert_called_once()
        self.assertNotIn(b"Authorization", sock.sendall.call_args.args[0])

    @mock.patch.object(b2b, "request")
    def test_doctor(self, req):
        req.return_value = 401, {}
        self.assertTrue(b2b.main(["doctor"])["anonymous_rejected"])
        req.return_value = 200, {}
        with self.assertRaises(b2b.Failure):
            b2b.main(["doctor"])
        b2b.vault.assert_not_called()

    @mock.patch.object(b2b, "request")
    def test_confirmation(self, req):
        with mock.patch.object(sys, "stderr", io.StringIO()), self.assertRaises(SystemExit):
            b2b.main(["issue", "--id", self.ident])
        req.assert_not_called()
        req.return_value = 200, {"status": "issued"}
        b2b.main(["issue", "--id", self.ident, "--confirm"])
        req.assert_called_once_with("discounts/issue", {"id": self.ident, "confirm": True,
                                                        "create_customer": False}, self.sid)

    @mock.patch.object(b2b, "request")
    def test_no_retry(self, req):
        req.return_value = 202, {}
        with self.assertRaisesRegex(b2b.Failure, "reconcile"):
            b2b.main(["issue", "--id", self.ident, "--confirm", "--create-customer"])
        req.assert_called_once()
        self.assertTrue(req.call_args.args[1]["create_customer"])

    @mock.patch.object(b2b, "request")
    def test_status_expiry_and_logout(self, req):
        req.return_value = 401, {}
        with self.assertRaises(b2b.Expired):
            b2b.main(["status"])
        self.store.delete_password.assert_called_once()
        req.return_value = 204, {}
        self.assertTrue(b2b.main(["logout"])["logged_out"])
        req.assert_called_with("logout", None, self.sid)

    @mock.patch.object(b2b, "request")
    def test_preview(self, req):
        req.return_value = 200, {"id": self.ident}
        fields = dict(email="buyer@example.invalid", sku="SET", quantity=1, bps=2000, days=7)
        for bad in [dict(quantity=True), dict(bps=10001), dict(days=31), dict(confirm=True), dict(sku=" ")]:
            with mock.patch.object(sys, "stdin", buffer=io.BytesIO(json.dumps({**fields, **bad}).encode())):
                with self.assertRaises(b2b.Failure):
                    b2b.main(["preview"])
        req.assert_not_called()
        with mock.patch.object(sys, "stdin", buffer=io.BytesIO(json.dumps(fields).encode())):
            self.assertEqual(b2b.main(["preview"])["id"], self.ident)
        req.assert_called_once_with("discounts/preview", fields, self.sid)

    @mock.patch.object(b2b, "request")
    def test_history_redacted(self, req):
        req.return_value = 200, {"items": [{"code": "example", "id": self.ident}]}
        self.assertEqual(b2b.main(["history"]), {"items": [{"id": self.ident}]})

    @mock.patch.object(b2b.webbrowser, "open", return_value=True)
    @mock.patch.object(b2b.time, "sleep")
    @mock.patch.object(b2b, "request")
    def test_employee_login(self, req, sleep, launch):
        self.store.get_password.return_value = None
        first = dict(browser="https://accounts.feishu.cn.invalid/oauth/fake",
                     handle="H" * 43, interval=1, expires_in=60)
        req.return_value = 200, first
        with self.assertRaises(b2b.Failure):
            b2b.main(["login"])
        launch.assert_not_called()
        first["browser"] = "https://accounts.feishu.cn/oauth/example"
        req.side_effect = [(200, first), (202, {"interval": 8}),
                           (200, {"session": self.sid, "name": "employee"})]
        self.assertEqual(b2b.main(["login"]), {"name": "employee", "authorized": True})
        self.assertEqual(sleep.call_args_list, [mock.call(5), mock.call(8)])
        self.store.set_password.assert_called_once_with(b2b.SERVICE, b2b.ACCOUNT, self.sid)

    @mock.patch.object(b2b, "request")
    def test_catalog_is_authorized_preview_only(self, req):
        item = {"sku": "A", "label": "Whole Set"}
        req.return_value = 200, {"items": [{**item, "internal": "omit"}]}
        self.assertEqual(b2b.main(["catalog"]), {"items": [item]})
        req.assert_called_once_with("discounts/preview", {"catalog": True}, self.sid)
        self.store.get_password.return_value = None
        with self.assertRaises(b2b.Failure):
            b2b.main(["catalog"])
        self.assertEqual(req.call_count, 1)

    @mock.patch.object(b2b, "request")
    def test_mixed_single_request(self, req):
        fields = dict(email="buyer@example.invalid", skus=["A", "B"], quantity=2, bps=2000, days=7)

        def preview(**overrides):
            data = json.dumps({**fields, **overrides}).encode()
            with mock.patch.object(sys, "stdin", buffer=io.BytesIO(data)):
                return b2b.main(["preview"])

        for skus in [[], ["A", "A"], ["A", " "], "A", ["A", 2], None,
                     ["SKU"+str(i) for i in range(101)], ["A"*95+str(i) for i in range(25)]]:
            with self.assertRaises(b2b.Failure):
                preview(skus=skus)
        with self.assertRaises(b2b.Failure):
            preview(sku="A")
        req.assert_not_called()
        result = dict(fields, id=self.ident, items=[{"sku": "A"}, {"sku": "B"}])
        req.return_value = 200, result
        self.assertEqual(preview()["items"], result["items"])
        req.assert_called_once_with("discounts/preview", fields, self.sid)
        for wrong in [dict(quantity=1), dict(items=[{"sku": "A"}]), dict(bps=10000)]:
            req.return_value = 200, {**result, **wrong}
            with self.assertRaises(b2b.Failure):
                preview()
