$ErrorActionPreference = "Stop"

$CodexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME ".codex" }
$ConfigFile = if ($env:CODEX_CONFIG) { $env:CODEX_CONFIG } else { Join-Path $CodexHome "config.toml" }
$TargetScript = Join-Path $CodexHome "codex-ping.py"
$EnvFile = Join-Path $CodexHome "codex-ping.env"
$LegacyNotifyEnvFile = Join-Path $CodexHome "codex-notify.env"
$LegacyEnvFile = Join-Path $CodexHome "applewatch-notify.env"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SourceScript = Join-Path $ScriptDir "scripts\codex-ping.py"
$ExampleEnv = Join-Path $ScriptDir "examples\codex-ping.env.example"

function Escape-TomlString([string]$Value) {
    return $Value.Replace("\", "\\").Replace('"', '\"')
}

function Find-PythonCommand {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        return @("py", "-3")
    }
    if (Get-Command python3 -ErrorAction SilentlyContinue) {
        return @("python3")
    }
    if (Get-Command python -ErrorAction SilentlyContinue) {
        return @("python")
    }
    throw "Python 3 was not found. Install Python 3, then rerun install.ps1."
}

if (!(Test-Path $SourceScript)) {
    throw "Missing source script: $SourceScript"
}

New-Item -ItemType Directory -Force -Path $CodexHome | Out-Null
Copy-Item -Force $SourceScript $TargetScript

if (!(Test-Path $EnvFile)) {
    if (Test-Path $LegacyNotifyEnvFile) {
        Copy-Item $LegacyNotifyEnvFile $EnvFile
        Write-Host "Migrated existing provider config to: $EnvFile"
    } elseif (Test-Path $LegacyEnvFile) {
        Copy-Item $LegacyEnvFile $EnvFile
        Write-Host "Migrated existing credential file to: $EnvFile"
    } else {
        Copy-Item $ExampleEnv $EnvFile
        Write-Host "Created provider template: $EnvFile"
        Write-Host "Edit it and configure at least one provider before relying on notifications."
    }
} else {
    Write-Host "Kept existing provider config: $EnvFile"
}

$PythonCommand = @(Find-PythonCommand)
$NotifyItems = @($PythonCommand + @($TargetScript)) | ForEach-Object { '"' + (Escape-TomlString $_) + '"' }
$NotifyLine = "notify = [" + ($NotifyItems -join ", ") + "]"
$Timestamp = Get-Date -Format "yyyyMMddHHmmss"

if (Test-Path $ConfigFile) {
    Copy-Item $ConfigFile "$ConfigFile.bak.$Timestamp"
    $Lines = Get-Content $ConfigFile
    $Output = New-Object System.Collections.Generic.List[string]
    $Replaced = $false
    foreach ($Line in $Lines) {
        if ($Line -match '^\s*notify\s*=') {
            if (!$Replaced) {
                $Output.Add($NotifyLine)
                $Replaced = $true
            }
            continue
        }
        $Output.Add($Line)
    }
    if (!$Replaced) {
        $Output.Add("")
        $Output.Add($NotifyLine)
    }
    Set-Content -Path $ConfigFile -Value $Output -Encoding UTF8
    Write-Host "Updated Codex notify hook in: $ConfigFile"
} else {
    Set-Content -Path $ConfigFile -Value $NotifyLine -Encoding UTF8
    Write-Host "Created Codex config: $ConfigFile"
}

Write-Host ""
Write-Host "Installed Codex Ping."
Write-Host "Test with:"
Write-Host "  $($PythonCommand -join ' ') `"$TargetScript`" --test"
