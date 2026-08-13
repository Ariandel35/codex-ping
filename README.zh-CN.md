# Codex Ping

在 Codex 每次任务完成时，向手机推送通知。

Codex 支持在 `~/.codex/config.toml` 里配置 `notify` 命令。本项目安装一个
跨平台 hook 脚本，可以通过 ntfy、Bark、Telegram、Pushover 或通用 webhook
发送完成提醒。

它覆盖两个场景：

- Codex 跑在 macOS、Linux 或 Windows 上，通知推送到手机。
- 如果 Apple Watch 镜像了手机 app 的通知，同一条消息也会显示在手表上。

## Provider 选择

| Provider | 适合场景 | 成本 | 备注 |
| --- | --- | --- | --- |
| ntfy | Android、iOS、桌面端、自托管 | 免费/开源 | 推荐默认选择，跨平台最好。 |
| Bark | iPhone 和 Apple Watch | 免费/开源 | iOS 生态简单好用。 |
| Telegram | Android、iOS、桌面端 | 免费 | 需要 Telegram bot 和 chat ID。 |
| Pushover | Android、iOS、桌面端 | 付费 app | 保留给已经在用 Pushover 的用户。 |
| Webhook | 自定义系统 | 取决于服务 | 向任意 HTTP endpoint 发送 JSON。 |

Provider 参考：

- ntfy publish API：<https://docs.ntfy.sh/publish/>
- Bark 项目和 API 示例：<https://github.com/Finb/Bark>
- Telegram `sendMessage`：<https://core.telegram.org/bots/api#sendmessage>
- Pushover API：<https://pushover.net/api>

## macOS 或 Linux 安装

```sh
git clone https://github.com/Ariandel35/codex-ping.git
cd codex-ping
./install.sh
```

然后编辑：

```sh
~/.codex/codex-ping.env
```

## Windows 安装

在 PowerShell 里运行：

```powershell
git clone https://github.com/Ariandel35/codex-ping.git
cd codex-ping
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

然后编辑：

```powershell
notepad "$env:USERPROFILE\.codex\codex-ping.env"
```

Windows 需要 Python 3。安装脚本会优先使用 `py -3`，其次是 `python3` 或
`python`。

## 配置 ntfy

如果你想绕过 Pushover，并且同时兼容 Android/iOS，推荐 ntfy。

1. 在手机上安装 ntfy。
2. 订阅一个私有、随机的 topic。
3. 在 `codex-ping.env` 里写入同一个 topic：

```sh
CODEX_NOTIFY_PROVIDER=ntfy
NTFY_SERVER='https://ntfy.sh'
NTFY_TOPIC='your_private_random_topic'
```

测试：

```sh
~/.codex/codex-ping.py --test
```

Windows：

```powershell
py -3 "$env:USERPROFILE\.codex\codex-ping.py" --test
```

把 ntfy topic 当成密码看待。除非你使用带认证的自托管服务，否则知道 topic
的人都可以向它推送消息。

## 配置 Bark

Bark 适合 iPhone 和 Apple Watch 用户，不需要 Pushover。

```sh
CODEX_NOTIFY_PROVIDER=bark
BARK_SERVER='https://api.day.app'
BARK_KEY='your_bark_device_key'
```

## 配置 Telegram

```sh
CODEX_NOTIFY_PROVIDER=telegram
TELEGRAM_BOT_TOKEN='your_telegram_bot_token'
TELEGRAM_CHAT_ID='your_chat_id'
```

## 配置 Pushover

```sh
CODEX_NOTIFY_PROVIDER=pushover
PUSHOVER_TOKEN='your_pushover_application_token'
PUSHOVER_USER='your_pushover_user_key'
```

## 同时推送到多个 provider

```sh
CODEX_NOTIFY_PROVIDERS=ntfy,telegram
```

## 通用配置

```sh
CODEX_NOTIFY_TITLE='Codex'
CODEX_NOTIFY_MESSAGE='Codex task completed'
CODEX_NOTIFY_DESKTOP=1
```

如果不想保留 Codex Desktop 原本的本地完成通知：

```sh
CODEX_NOTIFY_DESKTOP=0
```

## 推送 Codex 回复内容

Codex 会把每轮完成时的最终回复写入本地 session 日志。Codex Ping 可以读取最新的
`task_complete.last_agent_message`，并把它作为通知正文发送：

```sh
CODEX_NOTIFY_INCLUDE_LAST_MESSAGE=1
CODEX_NOTIFY_MESSAGE_MAX_CHARS=900
```

如果想在回复前加机器名或时间，可以用模板：

```sh
CODEX_NOTIFY_MESSAGE_TEMPLATE='Codex on {host} at {time}:\n{last_message}'
```

支持的模板字段：

- `{host}`：机器 hostname
- `{time}` 或 `{timestamp}`：本地发送时间
- `{last_message}`：最近一次 Codex 最终回复
- `{default_message}`：默认完成提醒

如果设置了 `CODEX_NOTIFY_MESSAGE`，它会优先生效，不再读取回复内容。不同 provider
的通知长度限制不同，建议保留 `CODEX_NOTIFY_MESSAGE_MAX_CHARS`，避免正文过长。

默认会忽略子 agent 的完成事件，所以使用子 agent 的流程只会推送主任务的最终回复。
如果你也想收到子 agent 通知，可以设置：

```sh
CODEX_NOTIFY_INCLUDE_SUBAGENTS=1
```

Codex Ping 默认也会等到新的 `task_complete` 事件后才发送通知。这样子 agent 的
hook 调用会因为找不到主任务完成事件而自动跳过。如果你需要旧版“hook 一触发就发送固定文案”
的行为，可以设置：

```sh
CODEX_NOTIFY_REQUIRE_TASK_COMPLETE=0
```

## Dry Run

```sh
~/.codex/codex-ping.py --dry-run
```

Dry run 会打印当前解析到的 provider 配置，并隐藏敏感值。

## 卸载

macOS/Linux：

```sh
./uninstall.sh
```

Windows：

```powershell
powershell -ExecutionPolicy Bypass -File .\uninstall.ps1
```

卸载脚本会移除安装的 hook 和脚本，但会保留 `codex-ping.env`，避免误删你的
凭据。

## 安全

不要提交真实 token、ntfy topic、Telegram bot token、webhook URL 或本地生成的
env 文件。仓库里只保留示例模板。如果启用 `CODEX_NOTIFY_INCLUDE_LAST_MESSAGE`，
Codex 的回复内容会被发送给你配置的通知 provider，所以要把这个 provider 也视为你的
数据边界的一部分。

## License

MIT
