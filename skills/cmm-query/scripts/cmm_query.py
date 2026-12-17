#!/usr/bin/env python3
"""Read-only CMM client. Python 3.9+, standard library only."""
import argparse
import datetime as dt
import hashlib
import http.client
import json
import subprocess
import sys
import urllib.error
import urllib.request

GATEWAY = "http://api-ai.modianinc.com:8080/CMM/agent/"
MAX_BYTES = 32 * 1024 * 1024


class ClientError(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def current_user():
    try:
        result = subprocess.run(
            ["lark-cli", "contact", "+get-user", "--as", "user", "--format", "json"],
            capture_output=True, check=True, timeout=25,
        )
        data = json.loads(result.stdout)
        if data.get("ok", data.get("code") == 0) is not True or data.get("identity", "user") != "user":
            raise ValueError
        user = data["data"]["user"]
        uid = user["open_id"].strip()
        union = user["union_id"].strip()
        if not uid.startswith("ou_") or not union or not user["tenant_key"].strip():
            raise ValueError
    except FileNotFoundError:
        raise ClientError("未找到 lark-cli，请先安装公司使用的飞书 CLI。") from None
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError, KeyError):
        raise ClientError("无法读取当前用户，请检查公司飞书登录和个人资料读取权限。") from None
    return {"open_id": uid, "union_hash": hashlib.sha256(union.encode()).hexdigest()}


def post(action, body):
    if action not in {"query", "shops", "status", "authors", "author"}:
        raise ClientError("不支持该操作")
    request = urllib.request.Request(
        GATEWAY + action, json.dumps(body).encode(),
        {"Content-Type": "application/json", "Accept": "application/json"},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(request, timeout=110) as response:
            raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise ClientError("结果过大，请缩小查询范围。")
            data = json.loads(raw)
            if not isinstance(data, dict) or "error" in data:
                raise ClientError("网关响应异常")
            return data
    except urllib.error.HTTPError as exc:
        hints = {400: "请核对查询参数、日期和商品 ID", 401: "请先登录公司飞书",
                 403: "请确认公司飞书身份，先登录 CMM 网页登记，再联系管理员单独启用 CLI", 404: "请检查公司 VPN 和服务是否上线",
                 422: "请用 authors 核对已激活达人" if action=="author" else "请用 shops 核对已配置的店铺", 429: "有其他查询正在执行，请稍后再试",
                 503: "飞书权限校验或数据服务不可用，请联系管理员"}
        raise ClientError(f"HTTP {exc.code} {hints.get(exc.code, '网关请求失败')}") from None
    except (OSError, ValueError, http.client.HTTPException):
        raise ClientError("网关连接或响应异常，请核对公司 VPN。未自动重试。") from None


def parse_args(argv):
    root = argparse.ArgumentParser(description="蝉妈妈店铺销售、商品与达人带货查询")
    commands = root.add_subparsers(dest="action", required=True)
    commands.add_parser("doctor", help="仅检查本机飞书用户身份")
    commands.add_parser("status", help="只读检查 CLI 权限，需管理员单独启用")
    commands.add_parser("shops", help="列出已配置的店铺")
    commands.add_parser("authors", help="仅列出网页已激活的达人")
    author = commands.add_parser("author", help="查询一位已激活达人的直播及短视频带货明细")
    author.add_argument("--author", required=True, help="仅接受 authors 返回的完整名称或 key")
    author.add_argument("--start", required=True)
    author.add_argument("--end", required=True)
    for mode in ("sales", "new", "product"):
        parser = commands.add_parser(mode)
        parser.add_argument("--shop", action="append", required=True, help="仅限 shops 返回的完整店名或 key，可重复指定，不能新增")
        if mode == "new":
            parser.add_argument("--month", required=True, help="YYYY-MM")
            parser.add_argument("--through", help="月内截止日期 YYYY-MM-DD")
        else:
            parser.add_argument("--start", required=True)
            parser.add_argument("--end", required=True)
            if mode == "product":
                parser.add_argument("--id", required=True, help="抖音或蝉妈妈商品 ID")
            else:
                parser.add_argument("--details", action="store_true")
    return root.parse_args(argv)


def build_query(args):
    if args.action == "author":
        if not args.author.strip():
            raise ClientError("请指定已激活的达人")
        query = {}
    else:
        shops = list(dict.fromkeys(s.strip() for s in args.shop))
        if not all(shops):
            raise ClientError("请指定店铺")
        query = {"mode": args.action, "shops": shops}
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
    try:
        if args.action == "new":
            start = dt.date.fromisoformat(args.month + "-01")
            end = dt.date.fromisoformat(args.through) if args.through else start
            if start.day != 1 or start.isoformat()[:7] != args.month or end.replace(day=1) != start:
                raise ValueError
            query["month"] = args.month
            if args.through:
                query["monthThrough"] = end.isoformat()
        else:
            start = dt.date.fromisoformat(args.start)
            end = dt.date.fromisoformat(args.end)
            query.update(start=start.isoformat(), end=end.isoformat())
        if not 0 <= (end - start).days <= 30 or end > today:
            raise ValueError
    except ValueError:
        raise ClientError("请用北京时间指定有效日期，最多 31 天，截止日不可晚于今天，上新截止日须在当月。") from None
    if args.action == "product":
        value = args.id.strip()
        if not value or len(value) > 150 or "/" in value or any(c.isspace() for c in value):
            raise ClientError("请提供准确的商品 ID")
        query["productId"] = value
    elif args.action == "sales":
        query["details"] = args.details
    return query


def existing_shops(identity):
    directory = post("shops", identity)
    if directory.get("scope") != "existing_seats" or not isinstance(directory.get("shops"), list):
        raise ClientError("网关未确认已有店铺范围，为避免占用新名额，已停止查询。")
    return directory


def configured_keys(requested, directory):
    """Resolve every shop from the current directory before sending any query."""
    shops = directory.get("shops")
    if not isinstance(shops, list) or not shops:
        raise ClientError("没有可用的店铺名单，已停止查询。")
    for shop in shops:
        if not isinstance(shop, dict) or any(
                not isinstance(shop.get(k), str) or not shop[k].strip() for k in ("name", "key")):
            raise ClientError("店铺名单格式异常，已停止查询。")
    keys = []
    for value in requested:
        matches = [s["key"] for s in shops if s["key"] == value or s["name"].lower() == value.lower()]
        if len(matches) != 1:
            raise ClientError("仅支持已配置且网页已查到有效商品的店铺。新增店铺及首次查询请在网页完成。请用 shops 核对完整店名或 key，整批未查询。")
        if matches[0] not in keys:
            keys.append(matches[0])
    return keys


def existing_authors(identity):
    directory = post("authors", identity)
    authors = directory.get("authors")
    if (directory.get("scope") != "existing_author_seats" or not isinstance(authors, list)
            or any(not isinstance(a, dict) or any(not isinstance(a.get(k), str) or not a[k].strip()
                                                 for k in ("key", "name")) for a in authors)):
        raise ClientError("网关未确认已激活达人名单，已停止查询。")
    return directory


def run(argv):
    args = parse_args(argv)
    query = build_query(args) if args.action in ("author", "sales", "new", "product") else None
    identity = current_user()
    if args.action == "doctor":
        return {"feishuUserReady": True}, 0
    if args.action == "authors":
        return existing_authors(identity), 0
    if args.action == "shops":
        return existing_shops(identity), 0
    if args.action == "status":
        result = post("status", identity)
        if result.get("authorized") is not True:
            raise ClientError("无法确认权限或店铺列表")
        return result, 0
    if args.action == "author":
        authors = existing_authors(identity)["authors"]
        name = args.author.strip()
        matches = [a for a in authors if name == a["key"] or name.lower() == a["name"].lower()]
        if len(matches) != 1:
            raise ClientError("仅可查询网页已激活的达人，请用 authors 核对名称或 key。")
        query["key"] = matches[0]["key"]
        result = post("author", dict(identity, author=query))
        if result.get("active") is not True or result.get("name") != matches[0]["name"]:
            raise ClientError("无法核对达人身份，已停止查询。")
    else:
        query["shops"] = configured_keys(query["shops"], existing_shops(identity))
        result = post("query", dict(identity, query=query))
    if (result.get("source") != "live" or not isinstance(result.get("rows"), list)
            or not isinstance(result.get("requested"), int) or result["requested"] < 1
            or not isinstance(result.get("completed"), int)):
        raise ClientError("未收到有效的蝉妈妈查询结果")
    partial = (bool(result.get("warning")) or bool(result.get("failures")) or result["completed"] != result["requested"]
               or bool(result.get("undated")) or any(row.get("partial") for row in result["rows"]))
    result.update(incomplete=partial, filters=query)
    return result, 2 if partial else 0


if __name__ == "__main__":
    try:
        output, code = run(sys.argv[1:])
        print(json.dumps(output, ensure_ascii=False))
        sys.exit(code)
    except ClientError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
