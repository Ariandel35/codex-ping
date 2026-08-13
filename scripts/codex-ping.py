#!/usr/bin/env python3
"""Codex Ping: Codex completion notifications for phones and watches.

The script intentionally exits with status 0 on notification failures by
default. A broken notification provider should not make Codex think its task
failed.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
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
from string import Formatter
from typing import Callable

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None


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
SUBAGENT_THREAD_SOURCE = "subagent"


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


def flag_enabled(config: dict[str, str], key: str, default: bool = False) -> bool:
    raw = value(config, key)
    if not raw:
        return default
    return raw.lower() in {"1", "true", "yes", "on"}


def int_value(config: dict[str, str], key: str, default: int) -> int:
    raw = value(config, key)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def truncate_text(text: str, max_chars: int) -> str:
    if max_chars <= 0 or len(text) <= max_chars:
        return text
    if max_chars == 1:
        return "…"
    return text[: max_chars - 1].rstrip() + "…"


def newest_session_files(home: Path, limit: int = 25) -> list[Path]:
    roots = [home / "sessions", home / "archived_sessions"]
    files: list[tuple[float, Path]] = []
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.rglob("*.jsonl"):
            try:
                files.append((path.stat().st_mtime, path))
            except OSError:
                continue
    files.sort(reverse=True, key=lambda item: item[0])
    return [path for _, path in files[:limit]]


def tail_lines(path: Path, max_bytes: int) -> list[str]:
    try:
        with path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - max_bytes))
            data = handle.read()
    except OSError:
        return []

    return data.decode("utf-8", errors="replace").splitlines()


def session_meta_payloads(path: Path, max_lines: int = 32) -> list[dict[str, object]]:
    payloads: list[dict[str, object]] = []
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for index, line in enumerate(handle):
                if index >= max_lines:
                    break
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if entry.get("type") != "session_meta":
                    continue
                payload = entry.get("payload")
                if isinstance(payload, dict):
                    payloads.append(payload)
    except OSError:
        return []
    return payloads


def is_subagent_session(path: Path) -> bool:
    for payload in session_meta_payloads(path):
        thread_source = payload.get("thread_source")
        if isinstance(thread_source, str) and thread_source.lower() == SUBAGENT_THREAD_SOURCE:
            return True

        agent_path = payload.get("agent_path")
        if isinstance(agent_path, str) and agent_path.strip():
            return True
    return False


def is_subagent_task_payload(payload: dict[str, object]) -> bool:
    thread_source = payload.get("thread_source")
    if isinstance(thread_source, str) and thread_source.lower() == SUBAGENT_THREAD_SOURCE:
        return True

    parent_thread_id = payload.get("sub_agent_parent_thread_id")
    if isinstance(parent_thread_id, str) and parent_thread_id.strip():
        return True

    depth = payload.get("sub_agent_depth")
    return isinstance(depth, int) and depth > 0


def latest_task_complete(
    config: dict[str, str],
    min_completed_at: int = 0,
) -> dict[str, str | int] | None:
    max_age = int_value(config, "CODEX_NOTIFY_LAST_MESSAGE_MAX_AGE_SECONDS", 900)
    scan_limit = int_value(config, "CODEX_NOTIFY_SESSION_SCAN_LIMIT", 50)
    tail_bytes = int_value(config, "CODEX_NOTIFY_SESSION_TAIL_BYTES", 1_048_576)
    now = int(time.time())
    best: dict[str, str | int] | None = None
    include_subagents = flag_enabled(config, "CODEX_NOTIFY_INCLUDE_SUBAGENTS")

    for path in newest_session_files(codex_home(), limit=scan_limit):
        if not include_subagents and is_subagent_session(path):
            continue

        for line in reversed(tail_lines(path, tail_bytes)):
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue

            payload = entry.get("payload")
            if not isinstance(payload, dict) or payload.get("type") != "task_complete":
                continue
            if not include_subagents and is_subagent_task_payload(payload):
                continue

            message = payload.get("last_agent_message")
            if not isinstance(message, str) or not message.strip():
                continue

            completed_at = payload.get("completed_at")
            if not isinstance(completed_at, int):
                continue
            if completed_at < min_completed_at:
                continue
            if max_age > 0 and isinstance(completed_at, int) and abs(now - completed_at) > max_age:
                continue

            digest = hashlib.sha256(message.strip().encode("utf-8")).hexdigest()[:16]
            candidate: dict[str, str | int] = {
                "completed_at": completed_at,
                "fingerprint": f"{path}:{completed_at}:{digest}",
                "message": message.strip(),
                "path": str(path),
            }
            if best is None or completed_at > int(best["completed_at"]):
                best = candidate
            break
    return best


def wait_for_task_complete(config: dict[str, str], started_at: int) -> dict[str, str | int] | None:
    wait_seconds = max(0, int_value(config, "CODEX_NOTIFY_WAIT_SECONDS", 8))
    grace_seconds = max(0, int_value(config, "CODEX_NOTIFY_COMPLETION_GRACE_SECONDS", 10))
    min_completed_at = max(0, started_at - grace_seconds)
    deadline = time.monotonic() + wait_seconds

    while True:
        found = latest_task_complete(config, min_completed_at=min_completed_at)
        if found:
            return found
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.25)


def latest_agent_message(config: dict[str, str]) -> str:
    found = latest_task_complete(config)
    return str(found["message"]) if found else ""


def claim_notification(config: dict[str, str], fingerprint: str) -> bool:
    if not fingerprint:
        return True

    state_path = Path(value(config, "CODEX_NOTIFY_STATE_FILE", str(codex_home() / "codex-ping-state.json"))).expanduser()
    ttl_seconds = max(60, int_value(config, "CODEX_NOTIFY_DEDUPE_TTL_SECONDS", 604800))
    now = int(time.time())
    cutoff = now - ttl_seconds
    state_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = state_path.with_name(state_path.name + ".lock")

    with lock_path.open("w", encoding="utf-8") as lock_handle:
        if fcntl is not None:
            fcntl.flock(lock_handle, fcntl.LOCK_EX)
        try:
            raw_state = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw_state = {}

        raw_sent = raw_state.get("sent") if isinstance(raw_state, dict) else {}
        sent: dict[str, int] = {}
        if isinstance(raw_sent, dict):
            for key, value_ in raw_sent.items():
                if isinstance(key, str) and isinstance(value_, int) and value_ >= cutoff:
                    sent[key] = value_

        if fingerprint in sent:
            return False

        sent[fingerprint] = now
        tmp_path = state_path.with_name(state_path.name + ".tmp")
        tmp_path.write_text(json.dumps({"sent": sent}, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp_path.replace(state_path)
        return True


class SafeFormatDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def render_template(template: str, values: dict[str, str]) -> str:
    field_names = [item[1] for item in Formatter().parse(template) if item[1]]
    available = SafeFormatDict(values)
    for field_name in field_names:
        root_name = field_name.split(".", 1)[0].split("[", 1)[0]
        available.setdefault(root_name, "{" + field_name + "}")
    try:
        return template.format_map(available).replace("\\n", "\n")
    except (KeyError, ValueError):
        return template.replace("\\n", "\n")


def title_and_message(
    config: dict[str, str],
    args: argparse.Namespace,
    completion_message: str = "",
) -> tuple[str, str]:
    title = first_value(config, ["CODEX_NOTIFY_TITLE", "CODEX_PUSHOVER_TITLE"], "Codex")

    timestamp = time.strftime("%Y-%m-%d %H:%M:%S %Z")
    host = platform.node() or "this machine"
    default_message = f"Codex task completed on {host}: {timestamp}"
    if args.test:
        default_message = f"Codex test notification from {host}: {timestamp}"

    last_message = completion_message
    if not args.test and flag_enabled(config, "CODEX_NOTIFY_INCLUDE_LAST_MESSAGE"):
        if not last_message:
            last_message = latest_agent_message(config)
        if last_message:
            default_message = last_message

    explicit_message = first_value(config, ["CODEX_NOTIFY_MESSAGE", "CODEX_PUSHOVER_MESSAGE"])
    template = value(config, "CODEX_NOTIFY_MESSAGE_TEMPLATE")
    if explicit_message:
        message = explicit_message
    elif template:
        message = render_template(
            template,
            {
                "host": host,
                "time": timestamp,
                "timestamp": timestamp,
                "last_message": last_message,
                "default_message": default_message,
            },
        )
    else:
        message = default_message

    max_chars = int_value(
        config,
        "CODEX_NOTIFY_MESSAGE_MAX_CHARS",
        int_value(config, "CODEX_NOTIFY_LAST_MESSAGE_MAX_CHARS", 900),
    )
    return title, truncate_text(message, max_chars)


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
    for key in sorted(
        SENSITIVE_KEYS
        | {
            "BARK_SERVER",
            "CODEX_NOTIFY_INCLUDE_SUBAGENTS",
            "CODEX_NOTIFY_INCLUDE_LAST_MESSAGE",
            "CODEX_NOTIFY_MESSAGE_MAX_CHARS",
            "CODEX_NOTIFY_PROVIDER",
            "CODEX_NOTIFY_PROVIDERS",
            "CODEX_NOTIFY_REQUIRE_TASK_COMPLETE",
            "NTFY_SERVER",
            "NTFY_TOPIC",
        }
    ):
        found = redact(config, key)
        if found:
            print(f"{key}={found}")


def main() -> int:
    started_at = int(time.time())
    args = parse_args()
    config = load_config(args)

    if args.dry_run:
        title, message = title_and_message(config, args)
        providers = provider_list(config)
        dry_run(config, providers, title, message)
        return 0

    completion: dict[str, str | int] | None = None
    require_completion = flag_enabled(
        config,
        "CODEX_NOTIFY_REQUIRE_TASK_COMPLETE",
        True,
    )
    if not args.test and not args.message and require_completion:
        completion = wait_for_task_complete(config, started_at)
        if completion is None:
            print("codex-ping: no fresh task_complete found; skipping notification", file=sys.stderr)
            return 0
        if not claim_notification(config, str(completion["fingerprint"])):
            print("codex-ping: duplicate task_complete; skipping notification", file=sys.stderr)
            return 0

    title, message = title_and_message(
        config,
        args,
        str(completion["message"]) if completion else "",
    )
    providers = provider_list(config)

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
