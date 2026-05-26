#!/usr/bin/env python3
"""Codex Ping: Codex completion notifications for phones and watches.

The script intentionally exits with status 0 on notification failures by
default. A broken notification provider should not make Codex think its task
failed.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import platform
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable


SENSITIVE_KEYS = {
    "BARK_KEY",
    "NTFY_TOKEN",
    "NTFY_PASSWORD",
    "PUSHOVER_TOKEN",
    "PUSHOVER_USER",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
    "WEBHOOK_URL",
}

PLACEHOLDER_PREFIXES = ("your_", "YOUR_", "<", "replace_me")


class NotifyError(RuntimeError):
    pass


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Send a Codex completion notification.")
    parser.add_argument("--test", action="store_true", help="send a test notification")
    parser.add_argument("--dry-run", action="store_true", help="print resolved provider config without sending")
    parser.add_argument("--provider", help="override CODEX_NOTIFY_PROVIDER for this run")
    parser.add_argument("--title", help="notification title")
    parser.add_argument("--message", help="notification message body")
    parser.add_argument("--env-file", help="path to a dotenv-style config file")
    parser.add_argument("codex_args", nargs="*", help=argparse.SUPPRESS)
    return parser.parse_args()


def codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser()


def default_env_files(args: argparse.Namespace) -> list[Path]:
    if args.env_file:
        return [Path(args.env_file).expanduser()]
    if os.environ.get("CODEX_NOTIFY_ENV"):
        return [Path(os.environ["CODEX_NOTIFY_ENV"]).expanduser()]

    home = codex_home()
    return [
        home / "codex-ping.env",
        home / "codex-notify.env",  # backward compatibility
        home / "applewatch-notify.env",  # backward compatibility
    ]


def load_dotenv(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}

    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            tokens = shlex.split(line, comments=True, posix=True)
        except ValueError:
            continue
        if tokens and tokens[0] == "export":
            tokens = tokens[1:]
        for token in tokens:
            if "=" not in token:
                continue
            key, value = token.split("=", 1)
            key = key.strip()
            if key:
                values[key] = value
    return values


def load_config(args: argparse.Namespace) -> dict[str, str]:
    config: dict[str, str] = {}
    for env_file in default_env_files(args):
        config.update(load_dotenv(env_file))
    config.update(os.environ)

    if args.provider:
        config["CODEX_NOTIFY_PROVIDER"] = args.provider
    if args.title:
        config["CODEX_NOTIFY_TITLE"] = args.title
    if args.message:
        config["CODEX_NOTIFY_MESSAGE"] = args.message
    return config


def value(config: dict[str, str], key: str, default: str = "") -> str:
    candidate = config.get(key, default)
    if candidate is None:
        return default
    candidate = str(candidate).strip()
    if not candidate:
        return default
    if candidate.startswith(PLACEHOLDER_PREFIXES):
        return default
    return candidate


def first_value(config: dict[str, str], keys: list[str], default: str = "") -> str:
    for key in keys:
        found = value(config, key)
        if found:
            return found
    return default


def title_and_message(config: dict[str, str], args: argparse.Namespace) -> tuple[str, str]:
    title = first_value(config, ["CODEX_NOTIFY_TITLE", "CODEX_PUSHOVER_TITLE"], "Codex")

    timestamp = time.strftime("%Y-%m-%d %H:%M:%S %Z")
    host = platform.node() or "this machine"
    default_message = f"Codex task completed on {host}: {timestamp}"
    if args.test:
        default_message = f"Codex test notification from {host}: {timestamp}"

    message = first_value(config, ["CODEX_NOTIFY_MESSAGE", "CODEX_PUSHOVER_MESSAGE"], default_message)
    return title, message


def provider_list(config: dict[str, str]) -> list[str]:
    configured = first_value(config, ["CODEX_NOTIFY_PROVIDERS", "CODEX_NOTIFY_PROVIDER"])
    if configured:
        providers = [item.strip().lower() for item in configured.split(",") if item.strip()]
        if providers and providers != ["auto"]:
            return providers

    if value(config, "NTFY_TOPIC"):
        return ["ntfy"]
    if value(config, "BARK_KEY"):
        return ["bark"]
    if value(config, "PUSHOVER_TOKEN") and value(config, "PUSHOVER_USER"):
        return ["pushover"]
    if value(config, "TELEGRAM_BOT_TOKEN") and value(config, "TELEGRAM_CHAT_ID"):
        return ["telegram"]
    if value(config, "WEBHOOK_URL"):
        return ["webhook"]
    return []


def request(
    url: str,
    *,
    data: bytes,
    headers: dict[str, str] | None = None,
    method: str = "POST",
    timeout: float = 15.0,
) -> bytes:
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            body = response.read()
            if response.status >= 400:
                raise NotifyError(f"HTTP {response.status}")
            return body
    except urllib.error.HTTPError as exc:
        detail = exc.read(512).decode("utf-8", errors="replace")
        raise NotifyError(f"HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise NotifyError(str(exc.reason)) from exc


def form_request(url: str, payload: dict[str, str]) -> bytes:
    body = urllib.parse.urlencode(payload).encode("utf-8")
    return request(url, data=body, headers={"Content-Type": "application/x-www-form-urlencoded"})


def json_request(url: str, payload: dict[str, object], headers: dict[str, str] | None = None) -> bytes:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    merged_headers = {"Content-Type": "application/json; charset=utf-8"}
    if headers:
        merged_headers.update(headers)
    return request(url, data=body, headers=merged_headers)


def notify_ntfy(config: dict[str, str], title: str, message: str) -> None:
    topic = value(config, "NTFY_TOPIC")
    if not topic:
        raise NotifyError("NTFY_TOPIC is required")

    server = value(config, "NTFY_SERVER", "https://ntfy.sh").rstrip("/")
    topic_path = urllib.parse.quote(topic.strip("/"), safe="")
    headers = {"Title": title}

    optional_headers = {
        "Priority": "NTFY_PRIORITY",
        "Tags": "NTFY_TAGS",
        "Click": "NTFY_CLICK",
        "Actions": "NTFY_ACTIONS",
        "Icon": "NTFY_ICON",
    }
    for header, key in optional_headers.items():
        found = value(config, key)
        if found:
            headers[header] = found

    token = value(config, "NTFY_TOKEN")
    username = value(config, "NTFY_USERNAME")
    password = value(config, "NTFY_PASSWORD")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    elif username and password:
        raw_auth = f"{username}:{password}".encode("utf-8")
        headers["Authorization"] = "Basic " + base64.b64encode(raw_auth).decode("ascii")

    request(f"{server}/{topic_path}", data=message.encode("utf-8"), headers=headers)


def notify_bark(config: dict[str, str], title: str, message: str) -> None:
    key = value(config, "BARK_KEY")
    if not key:
        raise NotifyError("BARK_KEY is required")

    server = value(config, "BARK_SERVER", "https://api.day.app").rstrip("/")
    payload: dict[str, object] = {
        "device_key": key,
        "title": title,
        "body": message,
    }

    optional_fields = {
        "sound": "BARK_SOUND",
        "level": "BARK_LEVEL",
        "group": "BARK_GROUP",
        "url": "BARK_URL",
        "icon": "BARK_ICON",
    }
    for field, key_name in optional_fields.items():
        found = value(config, key_name)
        if found:
            payload[field] = found

    json_request(f"{server}/push", payload)


def notify_pushover(config: dict[str, str], title: str, message: str) -> None:
    token = value(config, "PUSHOVER_TOKEN")
    user = value(config, "PUSHOVER_USER")
    if not token or not user:
        raise NotifyError("PUSHOVER_TOKEN and PUSHOVER_USER are required")

    payload = {
        "token": token,
        "user": user,
        "title": title,
        "message": message,
    }
    for field, key_name in {
        "sound": "PUSHOVER_SOUND",
        "priority": "PUSHOVER_PRIORITY",
        "url": "PUSHOVER_URL",
        "url_title": "PUSHOVER_URL_TITLE",
    }.items():
        found = value(config, key_name)
        if found:
            payload[field] = found

    form_request("https://api.pushover.net/1/messages.json", payload)


def notify_telegram(config: dict[str, str], title: str, message: str) -> None:
    token = value(config, "TELEGRAM_BOT_TOKEN")
    chat_id = value(config, "TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        raise NotifyError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are required")

    api_base = value(config, "TELEGRAM_API_BASE", "https://api.telegram.org").rstrip("/")
    payload = {
        "chat_id": chat_id,
        "text": f"{title}\n{message}",
    }
    parse_mode = value(config, "TELEGRAM_PARSE_MODE")
    if parse_mode:
        payload["parse_mode"] = parse_mode

    form_request(f"{api_base}/bot{token}/sendMessage", payload)


def notify_webhook(config: dict[str, str], title: str, message: str) -> None:
    url = value(config, "WEBHOOK_URL")
    if not url:
        raise NotifyError("WEBHOOK_URL is required")

    payload = {
        "title": title,
        "message": message,
        "source": "codex",
        "hostname": platform.node(),
        "timestamp": int(time.time()),
    }
    json_request(url, payload)


PROVIDERS: dict[str, Callable[[dict[str, str], str, str], None]] = {
    "ntfy": notify_ntfy,
    "bark": notify_bark,
    "pushover": notify_pushover,
    "telegram": notify_telegram,
    "webhook": notify_webhook,
}


def maybe_run_desktop_notifier(config: dict[str, str], args: argparse.Namespace) -> None:
    if value(config, "CODEX_NOTIFY_DESKTOP", "1") == "0":
        return

    default_path = codex_home() / "computer-use" / "Codex Computer Use.app" / "Contents" / "SharedSupport" / "SkyComputerUseClient.app" / "Contents" / "MacOS" / "SkyComputerUseClient"
    desktop_notify = Path(value(config, "CODEX_DESKTOP_NOTIFY", str(default_path))).expanduser()
    if not desktop_notify.is_file():
        return

    try:
        subprocess.run(
            [str(desktop_notify), "turn-ended", *args.codex_args],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=10,
        )
    except Exception:
        return


def redact(config: dict[str, str], key: str) -> str:
    found = value(config, key)
    if not found:
        return ""
    if key in SENSITIVE_KEYS:
        return found[:3] + "..." + found[-3:] if len(found) > 8 else "***"
    return found


def dry_run(config: dict[str, str], providers: list[str], title: str, message: str) -> None:
    print("codex-ping dry run")
    print(f"providers: {', '.join(providers) if providers else '(none configured)'}")
    print(f"title: {title}")
    print(f"message: {message}")
    for key in sorted(SENSITIVE_KEYS | {"CODEX_NOTIFY_PROVIDER", "CODEX_NOTIFY_PROVIDERS", "NTFY_TOPIC", "BARK_SERVER", "NTFY_SERVER"}):
        found = redact(config, key)
        if found:
            print(f"{key}={found}")


def main() -> int:
    args = parse_args()
    config = load_config(args)
    title, message = title_and_message(config, args)
    providers = provider_list(config)

    if args.dry_run:
        dry_run(config, providers, title, message)
        return 0

    maybe_run_desktop_notifier(config, args)

    if not providers:
        print("codex-ping: no provider configured", file=sys.stderr)
        return 0

    strict = value(config, "CODEX_NOTIFY_STRICT", "0") == "1"
    failures = 0
    for provider in providers:
        handler = PROVIDERS.get(provider)
        if not handler:
            print(f"codex-ping: unknown provider: {provider}", file=sys.stderr)
            failures += 1
            continue
        try:
            handler(config, title, message)
        except NotifyError as exc:
            print(f"codex-ping: {provider} failed: {exc}", file=sys.stderr)
            failures += 1

    return 1 if strict and failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
