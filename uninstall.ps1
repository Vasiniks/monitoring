# agentmon uninstaller for Windows (PowerShell 5+)
#
#   irm https://raw.githubusercontent.com/Vasiniks/monitoring/main/uninstall.ps1 | iex
#
# Removes the `agentmon` and `mntr` commands, agentmon's index cache and its
# config (settings, account names). It never touches the Claude Code, OpenCode,
# Codex, ... data it reads, and leaves uv installed.

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

function Say($msg) { Write-Host "==> " -ForegroundColor DarkYellow -NoNewline; Write-Host $msg }

# 1) commands
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    foreach ($d in @("$env:USERPROFILE\.local\bin", "$env:USERPROFILE\.cargo\bin")) {
        if (Test-Path "$d\uv.exe") { $env:Path = "$d;$env:Path"; break }
    }
}
$installed = $false
if (Get-Command uv -ErrorAction SilentlyContinue) {
    $installed = [bool]((uv tool list 2>$null) -match '^agentmon ')
}
if ($installed) {
    # stop the start-at-login task first, while the command still exists
    try { & mntr serve --uninstall *> $null } catch {}
    $global:LASTEXITCODE = 0
    uv tool uninstall agentmon 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "could not remove agentmon: close any window running agentmon or mntr and try again" }
    Say "removed the agentmon and mntr commands"
} else {
    Say "agentmon commands were not installed"
}

# 2) data agentmon created
function Wipe($dir, [switch]$Owned) {
    if (-not $dir -or -not (Test-Path $dir)) { return }
    if ($Owned) {
        Remove-Item -Recurse -Force $dir
    } else {
        # a custom AGENTMON_*_DIR: only remove our own files
        foreach ($f in @("index.sqlite", "index.sqlite-wal", "index.sqlite-shm", "config.toml", "labels.json")) {
            Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $dir $f)
        }
        if (-not (Get-ChildItem -Force $dir)) { Remove-Item -Force $dir }
    }
    Say "removed $dir"
}
if ($env:AGENTMON_CACHE_DIR)  { Wipe $env:AGENTMON_CACHE_DIR }
if ($env:AGENTMON_CONFIG_DIR) { Wipe $env:AGENTMON_CONFIG_DIR }
if ($env:LOCALAPPDATA) { Wipe "$env:LOCALAPPDATA\agentmon" -Owned }
if ($env:APPDATA)      { Wipe "$env:APPDATA\agentmon" -Owned }

Say "agentmon is uninstalled. Your agents' own logs were not touched."
