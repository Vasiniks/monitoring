# agentmon installer for Windows (PowerShell 5+)
#
#   irm https://raw.githubusercontent.com/Vasiniks/monitoring/main/install.ps1 | iex
#
# Installs uv (if missing), then agentmon as an isolated tool with its own
# Python, and puts the `agentmon` and `mntr` commands on your PATH: right away
# in this window, and permanently for new ones. Re-run to update.
# Uninstall: uv tool uninstall agentmon
# Env overrides: AGENTMON_REPO, AGENTMON_REF, AGENTMON_SRC.

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$Repo = if ($env:AGENTMON_REPO) { $env:AGENTMON_REPO } else { "https://github.com/Vasiniks/monitoring" }
$Ref  = if ($env:AGENTMON_REF)  { $env:AGENTMON_REF }  else { "main" }
$Src  = if ($env:AGENTMON_SRC)  { $env:AGENTMON_SRC }  else { "$Repo/archive/refs/heads/$Ref.zip" }
# Run from a checkout (.\install.ps1)? Install that instead. Empty under irm | iex.
if (-not $env:AGENTMON_SRC -and $PSScriptRoot -and (Test-Path "$PSScriptRoot\pyproject.toml") -and
    (Select-String -Quiet -Path "$PSScriptRoot\pyproject.toml" -Pattern '^name = "agentmon"')) { $Src = $PSScriptRoot }

function Say($msg) { Write-Host "==> " -ForegroundColor DarkYellow -NoNewline; Write-Host $msg }

function Add-ToPath($dir) {
    # this window (irm | iex runs in the caller's session, so this sticks)
    if (-not (($env:Path -split ';') -contains $dir)) { $env:Path = "$dir;$env:Path" }
    # new windows
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    if (-not $user) { $user = "" }
    if (-not (($user -split ';') -contains $dir)) {
        [Environment]::SetEnvironmentVariable("Path", (@($dir) + ($user -split ';' | Where-Object { $_ })) -join ';', "User")
    }
}

# 1) uv
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    foreach ($d in @("$env:USERPROFILE\.local\bin", "$env:USERPROFILE\.cargo\bin")) {
        if (Test-Path "$d\uv.exe") { $env:Path = "$d;$env:Path"; break }
    }
}
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Say "installing uv (fast Python package manager from astral.sh)..."
    powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex" | Out-Null
    $env:Path = "$env:USERPROFILE\.local\bin;$env:USERPROFILE\.cargo\bin;$env:Path"
}

# 2) agentmon
Say "installing agentmon from $Src"
uv tool install --force --quiet --python 3.12 --from "$Src" agentmon
if ($LASTEXITCODE -ne 0) { throw "uv tool install failed" }

# 3) PATH
$BinDir = (uv tool dir --bin).Trim()
Add-ToPath $BinDir

Write-Host ""
& "$BinDir\agentmon.exe" doctor
Write-Host ""
Say "done. 'agentmon' and 'mntr' are on your PATH ($BinDir):"
Write-Host "  mntr            open the dashboard (same as agentmon)"
Write-Host "  mntr stats      quick summary in the terminal"
Write-Host "  mntr --demo     try it on sample data"
