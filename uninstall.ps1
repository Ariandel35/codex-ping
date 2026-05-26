$ErrorActionPreference = "Stop"

$CodexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME ".codex" }
$ConfigFile = if ($env:CODEX_CONFIG) { $env:CODEX_CONFIG } else { Join-Path $CodexHome "config.toml" }
$TargetScript = Join-Path $CodexHome "codex-ping.py"
$LegacyTargetScript = Join-Path $CodexHome "codex-notify.py"
$LegacyScript = Join-Path $CodexHome "notify-applewatch.sh"

function Escape-TomlString([string]$Value) {
    return $Value.Replace("\", "\\").Replace('"', '\"')
}

$DirectNotifyLine = 'notify = ["' + (Escape-TomlString $TargetScript) + '"]'
$LegacyTargetNotifyLine = 'notify = ["' + (Escape-TomlString $LegacyTargetScript) + '"]'
$LegacyNotifyLine = 'notify = ["' + (Escape-TomlString $LegacyScript) + '"]'

if (Test-Path $ConfigFile) {
    $Timestamp = Get-Date -Format "yyyyMMddHHmmss"
    Copy-Item $ConfigFile "$ConfigFile.bak.$Timestamp"
    $Output = Get-Content $ConfigFile | Where-Object {
        $_ -ne $DirectNotifyLine -and $_ -ne $LegacyTargetNotifyLine -and $_ -ne $LegacyNotifyLine -and $_ -notmatch [regex]::Escape($TargetScript) -and $_ -notmatch [regex]::Escape($LegacyTargetScript)
    }
    Set-Content -Path $ConfigFile -Value $Output -Encoding UTF8
    Write-Host "Removed installed notify hook from: $ConfigFile"
}

if (Test-Path $TargetScript) {
    Remove-Item $TargetScript
    Write-Host "Removed: $TargetScript"
}

if (Test-Path $LegacyTargetScript) {
    Remove-Item $LegacyTargetScript
    Write-Host "Removed: $LegacyTargetScript"
}

if (Test-Path $LegacyScript) {
    Remove-Item $LegacyScript
    Write-Host "Removed: $LegacyScript"
}

Write-Host "Provider config left in place: $(Join-Path $CodexHome 'codex-ping.env')"
