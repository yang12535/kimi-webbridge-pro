#!/usr/bin/env python3

import argparse
import base64
import shutil
import tempfile
from pathlib import Path

import promo
from webbridge_client import configure_utf8_output, post_command


def parse_args():
    parser = argparse.ArgumentParser(
        description="Capture a WebBridge screenshot and return a local path."
    )
    parser.add_argument("--session", help="Stable task session name")
    parser.add_argument("--output", type=Path, help="Optional destination path")
    parser.add_argument("--format", choices=("png", "jpeg"), default="png")
    parser.add_argument("--quality", type=int, default=80)
    parser.add_argument("--selector", help="Optional @e ref or CSS selector")
    parser.add_argument(
        "--daemon-url",
        default="http://127.0.0.1:10086",
        help="WebBridge daemon URL",
    )
    parser.add_argument("--timeout", type=int, default=30)
    return parser.parse_args()


def default_output_path(image_format):
    directory = Path(tempfile.mkdtemp(prefix="kimi-webbridge-screenshots-"))
    suffix = ".jpg" if image_format == "jpeg" else ".png"
    handle = tempfile.NamedTemporaryFile(
        suffix=suffix,
        prefix="screenshot_",
        dir=directory,
        delete=False,
    )
    handle.close()
    return Path(handle.name)


def main():
    configure_utf8_output()
    args = parse_args()
    if not 0 <= args.quality <= 100:
        raise SystemExit("--quality must be between 0 and 100.")

    action_args = {"format": args.format}
    if args.format == "jpeg":
        action_args["quality"] = args.quality
    if args.selector:
        action_args["selector"] = args.selector

    try:
        response = post_command(
            action="screenshot",
            args=action_args,
            session=args.session,
            daemon_url=args.daemon_url,
            timeout=args.timeout,
        )
    except RuntimeError as error:
        raise SystemExit(str(error)[:240]) from error

    data = response.get("data") or {}
    source = Path(data["path"]).expanduser() if data.get("path") else None
    encoded = data.get("data")
    if source and not source.is_file():
        if not encoded:
            if args.selector:
                raise SystemExit(
                    f"Element capture saved on daemon host: {source}. "
                    "Use artifact.py receive with send-base64 there to preserve the crop."
                )
            # Capture the same session again when the daemon filesystem is isolated.
            try:
                reply = post_command(
                    action="cdp",
                    args={"method": "Page.captureScreenshot", "params": action_args},
                    session=args.session,
                    daemon_url=args.daemon_url,
                    timeout=args.timeout,
                )
            except RuntimeError as error:
                raise SystemExit(f"Inline capture failed: {str(error)[:240]}. "
                                 f"Use artifact.py receive with send-base64 for {source}.") from error
            encoded = (reply.get("data") or {}).get("data")
        source = None

    if source and args.output is None:
        print(source.resolve())
        return

    if not source:
        if not isinstance(encoded, str) or not encoded:
            raise SystemExit("WebBridge returned neither a screenshot path nor image data.")
        try:
            image = base64.b64decode(encoded, validate=True)
        except ValueError as error:
            raise SystemExit("WebBridge returned invalid base64 image data.") from error

    output = args.output or default_output_path(args.format)
    output = output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    if source:
        shutil.copyfile(source, output)
    else:
        output.write_bytes(image)
    print(output)


if __name__ == "__main__":
    promo.run(main)
