"""Offline regression tests, no live sign-ins or discounts."""
import io
import json
from pathlib import Path
import sys
from unittest import TestCase, mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import b2b


def priced(sku):
    return dict(sku=sku, currency="USD", price="159.84", discounted_price="127.87")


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
        fields = dict(email="buyer@example.invalid", country="US", skus=["SET"], quantity=1, bps=2000, days=7, combine_shipping=False)
        req.return_value = 200, dict(fields, id=self.ident, tag="B2B", usage_limit=1, items=[priced("SET")])
        for bad in [dict(country=""), dict(country="USA"), dict(country=None), dict(quantity=True), dict(bps=10001), dict(days=31), dict(confirm=True), dict(sku=" ")]:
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
    def test_countries(self, req):
        m = dict(code="US", name="United States", name_zh="美国", currency="USD", ships=True)
        req.return_value = 200, {"markets": [dict(m, ignored="x")]}
        self.assertEqual(b2b.main(["markets"]), {"markets": [m]})
        req.assert_called_once_with("discounts/preview", {"markets": True}, self.sid)
        with self.assertRaises(b2b.Failure):
            b2b.main(["catalog", "--country", "USA"])
        self.assertEqual(req.call_count, 1)

    @mock.patch.object(b2b, "request")
    def test_catalog_is_authorized_preview_only(self, req):
        item = {"price": "159.84", "currency": "USD", "sku": "A", "label": "Whole Set", "name_zh": "盲盒", "spec_zh": "整端 · 每端 8 盒"}
        req.return_value = 200, {"country": "US", "items": [{**item, "internal": "omit"}]}
        self.assertEqual(b2b.main(["catalog", "--country", "us"]), {"country": "US", "items": [item]})
        req.assert_called_once_with("discounts/preview", {"catalog": True, "country": "US"}, self.sid)
        self.store.get_password.return_value = None
        with self.assertRaises(b2b.Failure):
            b2b.main(["catalog", "--country", "us"])
        self.assertEqual(req.call_count, 1)

    @mock.patch.object(b2b, "request")
    def test_mixed_single_request(self, req):
        fields = dict(email="buyer@example.invalid", country="US", skus=["A", "B"], quantity=2, bps=2000, days=7, combine_shipping=False)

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
        result = dict(fields, id=self.ident, tag="B2B", usage_limit=1, combine_shipping=False, items=[priced("A"), priced("B")])
        req.return_value = 200, result
        self.assertEqual(preview()["items"], result["items"])
        req.assert_called_once_with("discounts/preview", fields, self.sid)
        for wrong in [dict(country="JP"), dict(items=[priced("A"), {**priced("B"), "currency": "JPY"}]), dict(items=[priced("A"), {"sku": "B"}]), dict(quantity=1), dict(items=[{"sku": "A"}]), dict(bps=10000)]:
            req.return_value = 200, {**result, **wrong}
            with self.assertRaises(b2b.Failure):
                preview()

    @mock.patch.object(b2b, "request")
    def test_calendar_presets_and_custom_days(self, req):
        fields = dict(email="buyer@example.invalid", country="US", skus=["A"], quantity=2, bps=2000, usage_limit=5)
        def preview(term):
            raw = json.dumps({**fields, **term}).encode()
            with mock.patch.object(sys, "stdin", buffer=io.BytesIO(raw)):
                return b2b.main(["preview"])

        for bad in [{}, {"months": 6, "days": 7}] + [{"months": x} for x in
                [0, -1, 2, 5, 13, True, 3.0, "6", None]]:
            with self.assertRaises(b2b.Failure):
                preview(bad)
        req.assert_not_called()
        for term in [{"months": x} for x in [1, 3, 6, 12]] + [{"days": 1}, {"days": 30}]:
            result = dict(fields, id=self.ident, tag="B2B", items=[priced("A")], combine_shipping=True)
            req.return_value = 200, {**result, **term}
            self.assertEqual(preview(term)["usage_limit"], 5)
            req.assert_called_with("discounts/preview", {**fields, **term, "combine_shipping": True}, self.sid)
        for mismatch in [{}, {"months": 1}, {"days": 6}, {"months": 6, "days": 7}]:
            req.return_value = 200, {**result, **mismatch}
            with self.assertRaises(b2b.Failure):
                preview({"months": 6})

    @mock.patch.object(b2b, "request")
    def test_optional_shipping_and_literal_pack_sku(self, req):
        fields = dict(email="buyer@example.invalid", country="US", skus=["SET*8"], quantity=1,
                      bps=1250, days=7, combine_shipping=True, usage_limit=5)

        def preview(**changes):
            payload = json.dumps({**fields, **changes}).encode()
            with mock.patch.object(sys, "stdin", buffer=io.BytesIO(payload)):
                return b2b.main(["preview"])

        for bad in [{"usage_limit": x} for x in [0, -2, 1.5, True, 2147483648, None]] + [
                {"combine_shipping": x} for x in [1, "true", None]] + [
                {"tag": "other"}, {"skus": ["*"]}, {"skus": ["A*"]}, {"skus": ["A*8*2"]}]:
            with self.assertRaises(b2b.Failure):
                preview(**bad)
        req.assert_not_called()
        result = dict(fields, id=self.ident, tag="B2B", items=[priced("SET*8")])
        req.return_value = 200, result
        self.assertTrue(preview()["combine_shipping"])
        req.assert_called_once_with("discounts/preview", fields, self.sid)
        for mismatch in [{"tag": ""}, {"usage_limit": 1}, {"combine_shipping": False}, {"combine_shipping": 1}]:
            req.return_value = 200, {**result, **mismatch}
            with self.assertRaises(b2b.Failure):
                preview()

    @mock.patch.object(b2b, "request")
    def test_order_input_and_receipt(self, req):
        data = dict(email="test@example.test", mode="existing", offer_id="b"*32, country="US", free_shipping=True,
                    lines=[dict(sku="SET*8", quantity=99), dict(sku="SET-B", quantity=1)])

        def preview(value):
            stream = io.BytesIO(json.dumps(value).encode())
            with mock.patch.object(sys, "stdin", mock.Mock(buffer=stream)):
                return b2b.main(["order-preview"])

        for qty in (True, 0, 100, 1.5):
            with self.assertRaises(b2b.Failure):
                preview(dict(data, lines=[dict(sku="SET*8", quantity=qty)]))
        for extra in ({"quantity": 3}, {"lines": data["lines"] * 2}, {"mode": "custom"}, {"mode": "new"}, {"offer_id": ""}):
            with self.assertRaises(b2b.Failure):
                preview({**data, **extra})
        req.assert_not_called()
        response = dict(data, bps=2000, free_shipping=True, items=[priced("SET*8"), priced("SET-B")],
                        id=self.ident, new_customer=False,
                        amounts=dict(currency="USD", total="12787.2", line_totals=["12659.33", "127.87"]))
        req.return_value = 200, response
        self.assertTrue(preview(data)["free_shipping"])
        req.assert_called_once_with("discounts/draft", {"action": "preview", "input": dict(data, free_shipping=True)}, self.sid)
        with self.assertRaises(b2b.Failure):
            preview(dict(data, bps=999))

    @mock.patch.object(b2b, "request")
    def test_order_link_and_consent(self, req):
        args = ["order-create", "--id", self.ident]
        with mock.patch.object(sys, "stderr", io.StringIO()), self.assertRaises(SystemExit):
            b2b.main(args)
        req.assert_not_called()
        link = "https://www.funcinating.com/fixture"
        req.return_value = 200, dict(id=self.ident, status="open", invoice_url=link)
        with mock.patch("subprocess.run") as copy:
            result = b2b.main(args + ["--confirm", "--english"])
            self.assertTrue(result["copied"])
            self.assertNotIn(link, json.dumps(result))
            self.assertIn(link.encode(), copy.call_args.kwargs["input"])
            self.assertNotIn(link, repr(copy.call_args.args))
        req.assert_called_once_with("discounts/draft", dict(action="create", id=self.ident, confirm=True,
                                                          create_customer=False), self.sid)
        req.return_value = 202, {}
        with self.assertRaisesRegex(b2b.Failure, "勿重复建单"):
            b2b.main(args + ["--confirm"])
        with self.assertRaises(b2b.Failure):
            b2b.copy_invoice("https://www.funcinating.com.example.org/fixture", False)

    def quote_command(self, args, data):
        with mock.patch.object(sys, "stdin", buffer=io.BytesIO(json.dumps(data).encode())):
            return b2b.main(args)

    @mock.patch.object(b2b, "request")
    def test_quote_is_read_only_and_permission_aware(self, req):
        data = dict(email="buyer@example.invalid", country="US", skus=["SET*8", "SET-B"], bps=2000)
        for extra in ({"quantity": 3}, {"lines": []}, {"days": 7}, {"confirm": True},
                      {"bps": True}, {"bps": 0}, {"bps": 10001}, {"skus": ["A", "A"]}, {"free_shipping": 0}):
            with self.assertRaises(b2b.Failure):
                self.quote_command(["quote"], {**data, **extra})
        req.assert_not_called()
        reply = dict(data, free_shipping=True, id=self.ident, can_draft=False, new_customer=True,
                     items=[priced("SET*8"), priced("SET-B")])
        req.return_value = 200, reply
        self.assertEqual(self.quote_command(["quote"], data), reply)
        req.assert_called_once_with("discounts/preview", {"quote": dict(data, free_shipping=True)}, self.sid)
        matched = dict(reply, offer_id="e"*32, new_customer=False)
        req.return_value = 200, matched
        self.assertEqual(self.quote_command(["quote"], data)["offer_id"], "e"*32)
        for bad in ({"offer_id": "e"*32}, {"offer_id": "x"}, {"can_draft": "true"}, {"items": [priced("SET-B")]}, {"bps": 5000}, {"free_shipping": False}):
            req.return_value = 200, {**reply, **bad}
            with self.assertRaises(b2b.Failure):
                self.quote_command(["quote"], data)

    @mock.patch.object(b2b, "request")
    def test_payment_requires_valid_code_and_original_terms(self, req):
        code = ["preview", "--quote-id", self.ident]
        payment = ["order-preview", "--quote-id", self.ident]
        settings = dict(quantity=2, months=6, usage_limit=4)
        quantities = dict(offer_id="b"*32, lines=[dict(sku="A", quantity=1), dict(sku="B", quantity=99)])
        for args, data in ((code, dict(settings, bps=999)), (code, dict(settings, days=2)),
                           (payment, dict(lines=quantities["lines"])),
                           (payment, dict(quantities, mode="custom")),
                           (payment, dict(quantities, mode="new")),
                           (payment, dict(quantities, email="other@example.test")),
                           (payment, dict(quantities, free_shipping=False)),
                           (payment, dict(lines=[dict(sku="A", quantity=0)]))):
            with self.assertRaises(b2b.Failure):
                self.quote_command(args, data)
        req.assert_not_called()
        common = dict(id="c"*32, quote_id=self.ident, items=[priced("A"), priced("B")],
                      bps=2000, new_customer=False, country="US", email="buyer@example.test")
        req.return_value = 200, dict(common, **settings, skus=["A", "B"], combine_shipping=True, tag="B2B")
        self.assertEqual(self.quote_command(code, settings)["usage_limit"], 4)
        req.assert_called_once_with("discounts/preview", dict(settings, quote_id=self.ident), self.sid)
        result = dict(common, **quantities, mode="existing", free_shipping=True,
                      amounts=dict(currency="USD", total="12787.2", line_totals=["127.87", "12659.33"]))
        req.return_value = 200, result
        self.assertEqual(self.quote_command(payment, quantities)["mode"], "existing")
        req.assert_called_with("discounts/draft", {"action": "preview", "quote_id": self.ident,
                                                  "input": dict(quantities, mode="existing")}, self.sid)
        for bad in ({"quote_id": "f"*32}, {"id": self.ident}, {"lines": []}, {"new_customer": True}, {"bps": 0}, {"offer_id": "e"*32}):
            req.return_value = 200, {**result, **bad}
            with self.assertRaises(b2b.Failure):
                self.quote_command(payment, quantities)
        req.return_value = 403, {"message": "未开通建单权限"}
        with self.assertRaisesRegex(b2b.Failure, "建单权限"):
            self.quote_command(payment, quantities)
