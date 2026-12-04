# agentmon installer for Windows (PowerShell 5+)
#
#   irm https://raw.githubusercontent.com/Vasiniks/monitoring/main/install.ps1 | iex
#
# Installs uv (if missing) and then agentmon as an isolated tool with its own
# Python. Re-run to update. Env overrides: AGENTMON_REPO, AGENTMON_REF, AGENTMON_SRC.

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$Repo = if ($env:AGENTMON_REPO) { $env:AGENTMON_REPO } else { "https://github.com/Vasiniks/monitoring" }
$Ref  = if ($env:AGENTMON_REF)  { $env:AGENTMON_REF }  else { "main" }
$Src  = if ($env:AGENTMON_SRC)  { $env:AGENTMON_SRC }  else { "$Repo/archive/refs/heads/$Ref.zip" }

function Say($msg) { Write-Host "==> " -ForegroundColor DarkYellow -NoNewline; Write-Host $msg }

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
uv tool update-shell 2>$null | Out-Null

$BinDir = (uv tool dir --bin).Trim()
$env:Path = "$BinDir;$env:Path"
Write-Host ""
& "$BinDir\agentmon.exe" doctor
Write-Host ""
Say "done. Run 'agentmon' (open a new terminal if the command isn't found)."
Write-Host "  agentmon          open the dashboard"
Write-Host "  agentmon stats    quick summary in the terminal"
Write-Host "  agentmon --demo   try it on sample data"
