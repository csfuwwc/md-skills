#!/usr/bin/env python3
"""Employee-scoped Shopify B2B discounts. No plaintext fallback."""
import argparse
import http.client
import json
from pathlib import Path
import re
import socket
import ssl
import sys
import time
from urllib.parse import urlencode, urlsplit
import webbrowser

HOST = "api-ai.modianinc.com"
PORT = 8081
AUTHORITY = f"{HOST}:{PORT}"
CA = Path(__file__).resolve().parent.parent / "assets" / "gateway.pem"
SERVICE = "shopify-b2b-discount." + AUTHORITY
ACCOUNT = "current-employee"
ALLOWED = {"start", "exchange", "status", "logout", "discounts/preview",
           "discounts/issue", "discounts/history", "discounts/reconcile", "discounts/draft"}


class Failure(Exception):
    pass


class Expired(Failure):
    pass


def connect():
    # Authenticate the installation with the certificate bundled in this Skill.
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    tls.minimum_version = ssl.TLSVersion.TLSv1_3
    tls.load_verify_locations(cafile=str(CA))
    raw = socket.create_connection((HOST, PORT), timeout=10)
    try:
        raw.sendall((f"GET /B2B/skill/connect HTTP/1.1\r\nHost: {AUTHORITY}\r\n"
                     "Connection: Upgrade\r\nUpgrade: TLS/1.3\r\n\r\n").encode("ascii"))
        buf = bytearray()
        deadline = time.monotonic() + 12
        while not buf.endswith(b"\r\n\r\n"):
            c = raw.recv(1)
            if not c or len(buf) >= 1024 or time.monotonic() >= deadline:
                raise Failure("安全连接建立失败，请检查网络或更新 Skill。")
            buf.extend(c)
        lines = bytes(buf).lower().split(b"\r\n")
        if not (lines[0].startswith(b"http/1.1 101 ") and b"upgrade: tls/1.3" in lines
                and b"connection: upgrade" in lines):
            raise Failure("服务器未接受加密连接，已停止。请检查网络或更新 Skill。")
        secure = tls.wrap_socket(raw, server_hostname=HOST)
        secure.settimeout(65)
        return secure
    except BaseException:
        raw.close()
        raise


def encode_payload(body):
    payload = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
    if len(payload) > 2048:
        raise Failure("选择的 SKU 数据过长，请减少所选商品。")
    return payload


def request(action, body=None, session=None):
    if action not in ALLOWED or (action not in {"start", "exchange", "status"} and not session):
        raise Failure("请求未获授权。")
    headers = {"Connection": "close", "Host": AUTHORITY}
    method = "GET" if action in {"status", "discounts/history"} else "POST"
    payload = None
    if session:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{43}", session):
            raise Failure("会话不可用，请重新授权。")
        headers["Authorization"] = "Bearer " + session
    if method == "POST":
        if action.startswith("discounts/"):
            headers["Content-Type"] = "application/json"
            payload = encode_payload(body)
        else:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            payload = urlencode(body or {}).encode()
    conn = http.client.HTTPSConnection(HOST, PORT, timeout=65)
    try:
        conn.sock = connect()
        conn.auto_open = False
        conn.request(method, "/B2B/skill/" + action, payload, headers)
        response = conn.getresponse()
        raw = response.read(131073)
        if len(raw) > 131072:
            raise Failure("响应过大，已停止。")
        status = response.status
        parsed = json.loads(raw) if raw and response.headers.get_content_type() == "application/json" else {}
        if not isinstance(parsed, dict):
            raise Failure("响应格式错误。")
        return status, parsed
    finally:
        conn.close()


def vault():
    # Never fall back to a file-based backend.
    try:
        if sys.platform == "darwin":
            from keyring.backends.macOS import Keyring
        elif sys.platform == "win32":
            from keyring.backends.Windows import WinVaultKeyring as Keyring
        elif sys.platform.startswith("linux"):
            from keyring.backends.SecretService import Keyring
        else:
            raise Failure("当前系统缺少支持的个人凭据库。")
        return Keyring()
    except Exception:
        raise Failure("请安装 Python keyring 并启用本机系统凭据库。") from None


def checked(action, data=None, session=None):
    status, obj = request(action, data, session)
    if status in (200, 204) or status == 202 and action == "exchange":
        return status, obj
    if status == 401:
        raise Expired("会话已过期，请重新 login。")
    messages = {
        400: "请核对邮箱、准确 SKU、数量、优惠和有效期。",
        403: "授权未通过。请核对公司账号、账号状态和 Skill 权限。",
        409: "请检查预览有效期、建档确认及重复发码记录。",
        410: "授权已过期，请重新 login。",
        429: "操作过于频繁，请稍后再试。",
    }
    if action == "discounts/draft" and status not in (400, 403, 409, 429):
        raise Failure("请先查 orders 并刷新原草稿，勿重复建单。")
    if status == 202:
        raise Failure("发码结果待核实，请查 history 并用 reconcile 核对原申请，不要重新发码。")
    if action.startswith("discounts/") and status in (400, 403, 409, 429):
        message = obj.get("message")
        if isinstance(message, str) and message and len(message) < 128:
            raise Failure(message)
    raise Failure(messages.get(status, "服务暂不可用，请先查 history，勿重复发码。"))


def login(store):
    if store.get_password(SERVICE, ACCOUNT):
        raise Failure("本机已有会话，请先 status。切换员工时先 logout。")
    _, p = checked("start")
    url = p["browser"]
    u = urlsplit(url)
    if (any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url
            or u.scheme != "https" or u.netloc != "accounts.feishu.cn" or not u.path.startswith("/oauth/")
            or not re.fullmatch(r"[a-zA-Z0-9_-]{43}", p["handle"])):
        raise Failure("授权地址异常。")
    end = time.monotonic() + min(int(p["expires_in"]), 300)
    if not webbrowser.open(url, new=2):
        raise Failure("无法打开本机浏览器。请在员工本人电脑完成登录。")
    delay = max(int(p["interval"]), 5)
    while time.monotonic() + delay < end:
        time.sleep(delay)
        status, result = checked("exchange", {"handle": p["handle"]})
        if status == 202:
            delay = max(int(result["interval"]), 5)
            continue
        sid = result["session"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]{43}", sid):
            raise Failure("授权异常。")
        try:
            store.set_password(SERVICE, ACCOUNT, sid)
        except Exception:
            checked("logout", session=sid)
            raise Failure("系统凭据库无法保存会话，已注销。") from None
        return {"authorized": True, "name": result["name"]}
    raise Failure("本次飞书授权已超时。")


def check_prices(items, preview=False):
    if not isinstance(items, list) or (preview and not items):
        raise Failure("未获取到该市场的整端商品。")
    currency = None
    for item in items:
        if (not isinstance(item, dict) or not re.fullmatch(r"[A-Z]{3}", str(item.get("currency", "")))
                or currency not in (None, item["currency"])
                or any(not isinstance(item.get(k), str) or not re.fullmatch(r"[0-9]+(?:[.][0-9]+)?", item[k])
                       for k in (("price", "discounted_price") if preview else ("price",)))):
            raise Failure("市场价格或币种不完整，请重新选国家并核对商品。")
        currency = item["currency"]


def read_input():
    raw = sys.stdin.buffer.read(8193)
    if len(raw) > 8192:
        raise Failure("请缩短输入。")
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeError):
        raise Failure("请通过标准输入提供一个 JSON 对象。") from None
    if not isinstance(data, dict):
        raise Failure("预览参数应为 JSON 对象。")
    return data


def check_quote_id(ident):
    if not isinstance(ident, str) or not re.fullmatch("[a-f0-9]{32}", ident):
        raise Failure("请使用本人当前会话返回的报价 ID。")


def check_terms(data):
    term = "months" if "months" in data else "days"
    data.setdefault("usage_limit", 1)
    if (type(data.get(term)) is not int or type(data["usage_limit"]) is not int
            or not 1 <= data["usage_limit"] <= 2147483647
            or (data[term] not in (1, 3, 6, 12) if term == "months" else not 1 <= data[term] <= 30)):
        raise Failure("请核对有效期和使用次数。")
    return term


def quote(sid):
    data = read_input()
    data.setdefault("free_shipping", True)
    skus = data.get("skus")
    if (set(data) != {"email", "country", "skus", "bps", "free_shipping"}
            or not isinstance(data["email"], str) or not data["email"].strip()
            or not isinstance(data["country"], str) or not re.fullmatch("[A-Z]{2}", data["country"])
            or type(data["free_shipping"]) is not bool
            or type(data["bps"]) is not int or not 0 <= data["bps"] <= 10000
            or not isinstance(skus, list) or not 1 <= len(skus) <= 100
            or any(not isinstance(s, str) or len(s) > 100
                   or not re.fullmatch(r"[a-zA-Z0-9_./+-]+(?:\*[1-9][0-9]*)?", s) for s in skus)
            or len(set(skus)) != len(skus)):
        raise Failure("请核对邮箱、市场、整端 SKU、优惠比例和免运费选项。")
    data["email"] = data["email"].strip().lower()
    body = {"quote": data}
    encode_payload(body)
    _, result = checked("discounts/preview", body, sid)
    check_quote_id(result.get("id"))
    check_prices(result.get("items"), bool(data["bps"]))
    if (any(result.get(k) != v for k, v in data.items())
            or type(result.get("bps")) is not int or type(result.get("free_shipping")) is not bool
            or type(result.get("new_customer")) is not bool or type(result.get("can_draft")) is not bool
            or (not data["bps"] and not result["can_draft"])
            or [x.get("sku") for x in result["items"]] != skus):
        raise Failure("客户或市场报价不一致，请重新预览。")
    return {k: result[k] for k in (*data, "id", "items", "new_customer", "can_draft")}


def quoted_offer(sid, ident):
    check_quote_id(ident)
    data = read_input()
    term = check_terms(data)
    if (set(data) != {term, "quantity", "usage_limit"}
            or type(data["quantity"]) is not int or not 1 <= data["quantity"] <= 1000000):
        raise Failure("请选择合计起订端数、有效期和使用次数。")
    body = {"quote_id": ident, **data}
    _, result = checked("discounts/preview", body, sid)
    check_quote_id(result.get("id"))
    check_prices(result.get("items"), True)
    if (result["id"] == ident or any(result.get(k) != v for k, v in body.items())
            or type(result.get("new_customer")) is not bool or type(result.get("combine_shipping")) is not bool
            or result.get("tag") != "B2B" or ("months" in result and "days" in result)
            or [x.get("sku") for x in result["items"]] != result.get("skus")):
        raise Failure("发码条件与报价不符，请重新核对。")
    return result


def order_input(quoted=False):
    data = read_input()
    invalid = Failure("请按报价顺序逐款填写整端 SKU 和数量，每款限 1 至 99 端。")
    allowed = {"lines", "mode"}
    if quoted:
        data.setdefault("mode", "custom")
    else:
        data.setdefault("free_shipping", True)
        allowed.update({"email", "country", "free_shipping"})
        if (not isinstance(data.get("email"), str) or not data["email"].strip()
                or not isinstance(data.get("country"), str) or not re.fullmatch("[A-Z]{2}", data["country"])
                or type(data["free_shipping"]) is not bool):
            raise invalid
        data["email"] = data["email"].strip().lower()
    mode = data.get("mode")
    if mode == "existing":
        allowed.add("offer_id")
        check_quote_id(data.get("offer_id"))
    elif mode in ("custom", "new"):
        if not quoted:
            allowed.add("bps")
            if type(data.get("bps")) is not int or not (0 if mode == "custom" else 1) <= data["bps"] <= 10000:
                raise invalid
        if mode == "new":
            allowed.update({"usage_limit", check_terms(data)})
    else:
        raise invalid
    if set(data) != allowed or not isinstance(data["lines"], list) or not 1 <= len(data["lines"]) <= 100:
        raise invalid
    seen = set()
    for item in data["lines"]:
        if (not isinstance(item, dict) or set(item) != {"sku", "quantity"}
                or not isinstance(item["sku"], str) or len(item["sku"]) > 100
                or not re.fullmatch(r"[a-zA-Z0-9_./+-]+(?:\*[1-9][0-9]*)?", item["sku"])
                or item["sku"] in seen or type(item["quantity"]) is not int or not 1 <= item["quantity"] <= 99):
            raise invalid
        seen.add(item["sku"])
    return data


def copy_invoice(link, english):
    import subprocess
    parsed = urlsplit(link)
    if (parsed.scheme != "https" or not parsed.path.strip("/") or
            parsed.netloc not in {"www.funcinating.com", "funcinating.com", "shopify.com", "checkout.shopify.com",
                                  "shop.app", "qs0nxk-ft.myshopify.com", "funcinating-mystery.myshopify.com"}
            or re.search(r"[\s\\]", link)):
        raise Failure("付款链接未通过验证，请核实原草稿。")
    text = ("Please review your order, enter your shipping address and complete checkout securely with Shopify. "
            "The final amount is shown at checkout.\n" if english else "") + link
    options = ([["/usr/bin/pbcopy"]] if sys.platform == "darwin" else [["clip.exe"]]
               if sys.platform == "win32" else [["wl-copy"], ["xclip", "-selection", "clipboard"]])
    for command in options:
        try:
            subprocess.run(command, input=text.encode(), timeout=4, check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except (OSError, subprocess.SubprocessError):
            continue
    return False


def orders(a, sid):
    action = {"order-preview": "preview", "order-create": "create", "order-refresh": "refresh", "orders": "history"}[a.op]
    body = {"action": action}
    if action == "preview":
        if a.quote_id is not None:
            check_quote_id(a.quote_id)
            body["quote_id"] = a.quote_id
        body["input"] = order_input(a.quote_id is not None)
    elif action in ("create", "refresh"):
        if not re.fullmatch("[a-f0-9]{32}", a.id):
            raise Failure("请使用本人预览或记录中的申请 ID。")
        body["id"] = a.id
        if action == "create":
            body.update(confirm=True, create_customer=a.create_customer)
    encode_payload(body)
    try:
        _, result = checked("discounts/draft", body, sid)
    except Failure:
        raise
    except Exception:
        raise Failure("未核实草稿，请先查 orders 并刷新原记录，勿重复建单。") from None
    link = result.pop("invoice_url", None)
    if action == "preview":
        expected = body["input"]
        items = result.get("items")
        check_prices(items, bool(result.get("bps")))
        amounts = result.get("amounts", {})
        if (not re.fullmatch("[a-f0-9]{32}", str(result.get("id", "")))
                or (a.quote_id is not None and (result.get("quote_id") != a.quote_id or result["id"] == a.quote_id))
                or any(result.get(k) != v for k, v in expected.items())
                or [x["sku"] for x in items] != [x["sku"] for x in expected["lines"]]
                or amounts.get("currency") != items[0]["currency"]
                or len(amounts.get("line_totals", [])) != len(items)
                or not amounts.get("total") or type(result.get("new_customer")) is not bool):
            raise Failure("试算与请求不符，请重新核对，禁止建单。")
    elif action == "history":
        for item in result["items"]:
            item.pop("invoice_url", None)
    else:
        if result.get("id") != a.id:
            raise Failure("申请 ID 不符，请先核实原草稿。")
        if result.get("status") == "open" and link:
            result["copied"] = copy_invoice(link, a.english)
            if not result["copied"]:
                result["message"] = "本机剪贴板不可用，请换有剪贴板的个人设备刷新原记录，勿重建。"
    return result


def main(args):
    parser = argparse.ArgumentParser(allow_abbrev=False)
    sub = parser.add_subparsers(dest="op", required=True)
    for name in ("doctor", "login", "logout", "status", "markets", "quote", "history"):
        sub.add_parser(name)
    sub.add_parser("preview", allow_abbrev=False).add_argument("--quote-id")
    sub.add_parser("catalog", allow_abbrev=False).add_argument("--country", required=True, type=str.upper)
    for name in ("issue", "reconcile"):
        cmd = sub.add_parser(name, allow_abbrev=False)
        cmd.add_argument("--id", required=True)
        if name == "issue":
            cmd.add_argument("--confirm", required=True, action="store_true")
            cmd.add_argument("--create-customer", action="store_true")
    for name in ("order-preview", "orders", "order-create", "order-refresh"):
        cmd = sub.add_parser(name, allow_abbrev=False)
        if name == "order-preview":
            cmd.add_argument("--quote-id")
        if name in ("order-create", "order-refresh"):
            cmd.add_argument("--id", required=True)
            cmd.add_argument("--english", action="store_true")
        if name == "order-create":
            cmd.add_argument("--confirm", required=True, action="store_true")
            cmd.add_argument("--create-customer", action="store_true")
    a = parser.parse_args(args)
    if a.op == "doctor":
        status, _ = request("status")
        if status != 401:
            raise Failure("未通过匿名拒绝检查。")
        return {"tls": True, "anonymous_rejected": True, "vpn_required": False}
    store = vault()
    if a.op == "login":
        return login(store)
    sid = store.get_password(SERVICE, ACCOUNT)
    if not sid:
        if a.op == "logout":
            return {"logged_out": True}
        raise Failure("请先本人执行 login 授权。")
    if a.op == "logout":
        checked("logout", session=sid)
        store.delete_password(SERVICE, ACCOUNT)
        return {"logged_out": True}
    if a.op == "status":
        try:
            _, info = checked("status", session=sid)
        except Expired:
            if store.get_password(SERVICE, ACCOUNT) == sid:
                store.delete_password(SERVICE, ACCOUNT)
            raise
        return {**{k: info[k] for k in ("name", "status", "skill")}, "draft": info.get("draft") is True}
    if a.op == "quote":
        return quote(sid)
    if a.op == "preview" and a.quote_id is not None:
        return quoted_offer(sid, a.quote_id)
    if a.op.startswith("order"):
        return orders(a, sid)
    if a.op == "markets":
        _, result = checked("discounts/preview", {"markets": True}, sid)
        markets = result.get("markets")
        fields = ("code", "name", "name_zh", "currency", "ships")
        if not isinstance(markets, list) or not markets or any(
                not isinstance(m, dict) or not all(m.get(k) for k in fields[:-1])
                or type(m.get("ships")) is not bool for m in markets):
            raise Failure("未获取到可用的国家或地区，请重新查询。")
        return {"markets": [{k: m[k] for k in fields} for m in markets]}
    if a.op == "catalog":
        if not re.fullmatch(r"[A-Z]{2}", a.country):
            raise Failure("请用 markets 查询两位国家或地区代码。")
        _, result = checked("discounts/preview", {"catalog": True, "country": a.country}, sid)
        if result.get("country") != a.country:
            raise Failure("市场与请求不符，请重新选择。")
        check_prices(result.get("items"))
        items = [{"sku": x["sku"], "label": x["label"], "price": x["price"], "currency": x["currency"],
                  **{k: x[k] for k in ("name_zh", "spec_zh") if k in x}}
                 for x in result["items"]]
        return {"country": a.country, "items": items}
    body = None
    if a.op == "preview":
        raw = sys.stdin.buffer.read(8193)
        if len(raw) > 8192:
            raise Failure("请缩短预览输入。")
        body = json.loads(raw)
        term = "months" if isinstance(body, dict) and "months" in body else "days"
        fields = {"email", "quantity", "bps", "country", term}
        if (not isinstance(body, dict) or set(body) - {"combine_shipping", "usage_limit"} not in (fields | {"sku"}, fields | {"skus"})
                or not isinstance(body["country"], str) or not re.fullmatch(r"[A-Z]{2}", body["country"])
                or type(body.get("combine_shipping", True)) is not bool
                or type(body.get("usage_limit", 1)) is not int
                or not 1 <= body.get("usage_limit", 1) <= 2147483647
                or not all(type(body[k]) is int for k in ("quantity", "bps", term))
                or not isinstance(body["email"], str) or not body["email"].strip()
                or not 1 <= body["bps"] <= 10000
                or (term == "days" and not 1 <= body[term] <= 30)
                or (term == "months" and body[term] not in (1, 3, 6, 12))
                or not 1 <= body["quantity"] <= 1000000):
            raise Failure("请核对预览输入字段和范围。")
        skus = body["skus"] if "skus" in body else [body["sku"]]
        pattern = r"[a-zA-Z0-9_./+-]+" + (r"(?:\*[1-9][0-9]*)?" if "skus" in body else "")
        if (not isinstance(skus, list) or not 1 <= len(skus) <= 100
                or any(not isinstance(s, str) or len(s) > 100 or not re.fullmatch(pattern, s)
                       for s in skus) or len(set(skus)) != len(skus)):
            raise Failure("请从 catalog 中选择不重复的整端 SKU。")
        if "sku" in body:
            body["skus"] = [body.pop("sku")]
        body.setdefault("combine_shipping", True)
        encode_payload(body)
    if a.op in ("issue", "reconcile"):
        if not re.fullmatch(r"[0-9a-f]{32}", a.id):
            raise Failure("请使用本人预览或记录中的申请 ID。")
        body = {"id": a.id}
        if a.op == "issue":
            body.update(confirm=True, create_customer=a.create_customer)
    _, result = checked("discounts/" + a.op, body, sid)
    if a.op == "preview" and (type(result.get(term)) is not int or result[term] != body[term]
                              or ("days" in result and "months" in result)):
        raise Failure("预览有效期与请求不一致，禁止发码。请重新预览。")
    if a.op == "preview" and (result.get("tag") != "B2B" or
                              type(result.get("usage_limit")) is not int or
                              result["usage_limit"] != body.get("usage_limit", 1) or
                              result.get("combine_shipping") is not body["combine_shipping"]):
        raise Failure("B2B 标记、使用次数或免邮组合未能核对，禁止发码。请重新预览。")
    if a.op == "preview":
        if result.get("country") != body["country"]:
            raise Failure("预览市场与所选国家不符，禁止发码。")
        items = result.get("items")
        check_prices(items, preview=True)
        if (not isinstance(items, list) or not result.get("id")
                or [item.get("sku") for item in items] != body["skus"]
                or any(result.get(k) != body[k] for k in ("quantity", "bps"))):
            raise Failure("预览与所选商品或条件不一致，请重新核对，禁止发码。")
    if a.op == "history":
        for item in result["items"]:
            item.pop("code", None)
    return result


if __name__ == "__main__":
    try:
        print(json.dumps(main(sys.argv[1:]), ensure_ascii=False))
    except Failure as err:
        print(json.dumps({"error": str(err)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
    except Exception:
        print('{"error":"无法确认结果，请检查安全连接、个人凭据库或输入格式。发码后先查 history，勿重复提交。"}', file=sys.stderr)
        sys.exit(1)
