#!/usr/bin/env python3
"""Discover and borrow existing tabs without opening, focusing, or closing pages."""

import argparse
import json
from urllib.parse import urlsplit

from webbridge_client import (
    SessionRequired,
    UnsupportedAction,
    configure_utf8_output,
    post_command,
)


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("list", "attach"))
    parser.add_argument("--session", required=True)
    parser.add_argument("--daemon-url", default="http://127.0.0.1:10086")
    parser.add_argument("--timeout", type=positive, default=15)
    parser.add_argument("--tab-id", type=positive)
    parser.add_argument("--url", help="Exact HTTP(S) URL including path, query and fragment")
    parser.add_argument("--host", help="Filter by exact hostname (list only)")
    parser.add_argument("--active", action="store_true", help="Active tabs per window (list only)")
    parser.add_argument("--limit", type=positive, default=20)
    parser.add_argument("--offset", type=int, default=0)
    args = parser.parse_args()
    if not args.session.strip() or args.offset < 0:
        parser.error("provide a nonempty session and nonnegative offset")
    if args.host is not None and not args.host.strip():
        parser.error("--host must not be blank")
    if args.url is not None:
        try:
            url = urlsplit(args.url)
            if (
                url.scheme not in ("http", "https")
                or not url.hostname
                or url.username is not None
                or "*" in url.netloc
            ):
                raise ValueError
        except ValueError:
            parser.error("provide an exact HTTP(S) URL without credentials or host wildcards")
    if args.command == "attach":
        if not (args.tab_id or args.url):
            parser.error("attach requires --tab-id or --url")
        if args.host or args.active or args.offset or args.limit != 20:
            parser.error("--host, --active, --offset and --limit are list filters only")
    return args


def call(args, action, payload):
    reply = post_command(action, payload, args.session, args.daemon_url, args.timeout)
    data = reply.get("data")
    if reply.get("ok") is not True or not isinstance(data, dict) or data.get("success") is not True:
        raise RuntimeError(f"{action} failed or returned an invalid reply")
    return data


def inventory(args):
    try:
        data = call(args, "list_browser_tabs", {})
        scope = "browser"
    except (UnsupportedAction, SessionRequired):
        data = call(args, "list_tabs", {})
        scope = "session"
    tabs = data.get("tabs")
    if not isinstance(tabs, list) or any(
        not isinstance(tab, dict) or type(tab.get("tabId")) is not int or not isinstance(tab.get("url"), str)
        for tab in tabs
    ):
        raise RuntimeError("Invalid tab inventory")
    return scope, data


def preview(tab):
    # Avoid printing query strings, fragments, credentials or inline data URLs.
    url = urlsplit(tab["url"])
    display = url.scheme + ":"
    if url.scheme in ("http", "https"):
        display = f"{url.scheme}://{url.netloc.rsplit('@', 1)[-1]}{url.path}"
    fields = {k: tab[k] for k in ("tabId", "windowId", "active", "borrowed", "workId") if k in tab}
    return {**fields, "urlPreview": display[:300], "title": str(tab.get("title", ""))[:120]}


def select(args):
    scope, data = inventory(args)
    matches = [
        t
        for t in data["tabs"]
        if (not args.tab_id or t["tabId"] == args.tab_id)
        and (not args.url or t["url"] == args.url)
        and (not args.host or urlsplit(t["url"]).hostname == args.host.lower())
        and (not args.active or t.get("active") is True)
    ]
    if args.command == "list":
        page = matches[args.offset : args.offset + args.limit]
        result = {"scope": scope, "total": len(matches), "tabs": [preview(t) for t in page]}
        if "workId" in data:
            result["workId"] = data["workId"]
        return result

    if len(matches) > 1:
        raise RuntimeError("Multiple matches. Inspect the candidates and supply --tab-id.")
    if not matches and (scope == "browser" or args.tab_id):
        raise RuntimeError(f"No matching tab in {scope} scope. Refresh the list before retrying.")
    target = matches[0] if matches else None
    via = "attach_tab" if scope == "browser" else "find_tab"
    if via == "attach_tab":
        try:
            tab = call(args, "attach_tab", {"tabId": target["tabId"]})
        except UnsupportedAction:
            via = "find_tab"
    if via == "find_tab":
        # A legacy host match cannot identify a specific ID. Never weaken an ID request.
        if args.tab_id or not args.url:
            raise RuntimeError(
                "Exact tab ID selection unavailable. Use a verified --url for legacy find_tab."
            )
        payload = {"url": args.url}
        if not target or (scope == "browser" and target.get("active") is True):
            payload["active"] = True
        tab = call(args, "find_tab", payload)

    expected = args.url or target["url"]
    if (
        type(tab.get("tabId")) is not int
        or tab.get("url") != expected
        or (target and tab["tabId"] != target["tabId"])
    ):
        raise RuntimeError("Tab ID or URL changed or mismatched. Stop and reselect before acting.")
    return {"via": via, **preview(tab)}


def main():
    configure_utf8_output()
    args = parse_args()
    try:
        print(json.dumps(select(args), ensure_ascii=False))
    except (ValueError, RuntimeError) as error:
        message = str(error)
        if args.url:
            message = message.replace(args.url, "<requested URL>")
        raise SystemExit(message[:500]) from error


if __name__ == "__main__":
    main()
