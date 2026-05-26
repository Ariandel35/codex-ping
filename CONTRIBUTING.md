# Contributing

Thanks for improving Codex Ping.

## Development

Run syntax checks before opening a pull request:

```sh
bash -n install.sh uninstall.sh
zsh -n scripts/notify-applewatch.sh
python3 -m py_compile scripts/codex-ping.py
```

Use a temporary Codex home to test the installer without touching your real
configuration:

```sh
tmp_home="$(mktemp -d)"
CODEX_HOME="$tmp_home" ./install.sh
```

## Security

Never include real provider tokens, ntfy topics, webhook URLs, or generated
local env files in a pull request.
