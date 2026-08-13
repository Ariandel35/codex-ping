# Codex Ping

Send a phone notification when a Codex task finishes.

[简体中文说明](README.zh-CN.md)

Codex supports a `notify` command in `~/.codex/config.toml`. This project
installs a small cross-platform hook script that can send completion
notifications through open or widely available providers such as ntfy, Bark,
Telegram, Pushover, or a generic webhook.

It works for two common cases:

- Codex runs on macOS, Linux, or Windows, and your phone receives the
  notification.
- If your Apple Watch mirrors the phone app's notifications, the same message
  also appears on your watch.

## Providers

| Provider | Best for | Cost | Notes |
| --- | --- | --- | --- |
| ntfy | Android, iOS, desktop, self-hosting | Free/open source | Recommended default for cross-platform use. |
| Bark | iPhone and Apple Watch | Free/open source | iOS-focused and simple. |
| Telegram | Android, iOS, desktop | Free | Requires a Telegram bot and chat ID. |
| Pushover | Android, iOS, desktop | Paid app | Supported for users who already use it. |
| Webhook | Custom systems | Depends | Sends a JSON payload to any HTTP endpoint. |

Provider references:

- ntfy publish API: <https://docs.ntfy.sh/publish/>
- Bark project and API examples: <https://github.com/Finb/Bark>
- Telegram `sendMessage`: <https://core.telegram.org/bots/api#sendmessage>
- Pushover API: <https://pushover.net/api>

## Install On macOS Or Linux

```sh
git clone https://github.com/Ariandel35/codex-ping.git
cd codex-ping
./install.sh
```

Then edit:

```sh
~/.codex/codex-ping.env
```

## Install On Windows

Run in PowerShell:

```powershell
git clone https://github.com/Ariandel35/codex-ping.git
cd codex-ping
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

Then edit:

```powershell
notepad "$env:USERPROFILE\.codex\codex-ping.env"
```

Windows requires Python 3. The installer uses `py -3`, `python3`, or `python`,
whichever is available first.

## Configure ntfy

ntfy is the recommended provider if you want Android/iOS support without a paid
app.

1. Install ntfy on your phone.
2. Subscribe to a private, random topic.
3. Put the same topic in `codex-ping.env`:

```sh
CODEX_NOTIFY_PROVIDER=ntfy
NTFY_SERVER='https://ntfy.sh'
NTFY_TOPIC='your_private_random_topic'
```

Test:

```sh
~/.codex/codex-ping.py --test
```

On Windows:

```powershell
py -3 "$env:USERPROFILE\.codex\codex-ping.py" --test
```

Treat the ntfy topic like a password. Anyone who knows the topic can publish to
it unless you use a protected self-hosted server.

## Configure Bark

Bark is a good no-Pushover option for iPhone and Apple Watch users.

```sh
CODEX_NOTIFY_PROVIDER=bark
BARK_SERVER='https://api.day.app'
BARK_KEY='your_bark_device_key'
```

## Configure Telegram

```sh
CODEX_NOTIFY_PROVIDER=telegram
TELEGRAM_BOT_TOKEN='your_telegram_bot_token'
TELEGRAM_CHAT_ID='your_chat_id'
```

## Configure Pushover

```sh
CODEX_NOTIFY_PROVIDER=pushover
PUSHOVER_TOKEN='your_pushover_application_token'
PUSHOVER_USER='your_pushover_user_key'
```

## Configure Multiple Providers

Send the same completion event through more than one provider:

```sh
CODEX_NOTIFY_PROVIDERS=ntfy,telegram
```

## Common Options

```sh
CODEX_NOTIFY_TITLE='Codex'
CODEX_NOTIFY_MESSAGE='Codex task completed'
CODEX_NOTIFY_DESKTOP=1
```

Set `CODEX_NOTIFY_DESKTOP=0` if you do not want the hook to also call Codex
Desktop's local completion notifier when it is available.

## Include The Codex Reply

Codex writes the final assistant message for each completed turn to its local
session log. Codex Ping can read the latest `task_complete.last_agent_message`
and send it as the notification body:

```sh
CODEX_NOTIFY_INCLUDE_LAST_MESSAGE=1
CODEX_NOTIFY_MESSAGE_MAX_CHARS=900
```

Use a template if you want context around the reply:

```sh
CODEX_NOTIFY_MESSAGE_TEMPLATE='Codex on {host} at {time}:\n{last_message}'
```

Supported template fields:

- `{host}`: machine hostname
- `{time}` or `{timestamp}`: local send time
- `{last_message}`: latest Codex final reply
- `{default_message}`: fallback completion message

If `CODEX_NOTIFY_MESSAGE` is set, it takes precedence over the log-derived
reply. Keep `CODEX_NOTIFY_MESSAGE_MAX_CHARS` conservative for providers with
short notification limits.

Subagent completions are ignored by default, so a workflow that uses helper
agents only sends the main task's final reply. To also notify for subagents:

```sh
CODEX_NOTIFY_INCLUDE_SUBAGENTS=1
```

Codex Ping also waits for a fresh `task_complete` event before sending by
default. This is what lets subagent hook calls skip themselves cleanly. If you
need the older "always send a fixed message whenever the hook runs" behavior:

```sh
CODEX_NOTIFY_REQUIRE_TASK_COMPLETE=0
```

## Dry Run

```sh
~/.codex/codex-ping.py --dry-run
```

The dry run prints the resolved provider setup and redacts sensitive values.

## Uninstall

macOS/Linux:

```sh
./uninstall.sh
```

Windows:

```powershell
powershell -ExecutionPolicy Bypass -File .\uninstall.ps1
```

The uninstallers remove the installed hook and script. They leave
`codex-ping.env` in place so credentials are not deleted unexpectedly.

## Security

Do not commit real provider tokens, ntfy topics, Telegram bot tokens, webhook
URLs, or generated local env files. This repository only includes example env
files. If you enable `CODEX_NOTIFY_INCLUDE_LAST_MESSAGE`, Codex replies may be
sent to the configured notification provider, so treat that provider as part of
your data boundary.

## License

MIT
