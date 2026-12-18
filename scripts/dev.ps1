<#
.SYNOPSIS
  Start or stop the whole dev stack: the API (8000), the job worker and the frontend (5173).

.DESCRIPTION
  Default: warns and exits if the ports are busy, runs `uv run gtm db upgrade` once that command exists
  (S05) and `gtm seed dev-users` so the login page has users, opens one window each for gtm-api, gtm-worker and gtm-web, waits until they answer, and prints
  the URLs.
  -Stop: stops the windows this script opened, plus whatever still listens on 8000 or 5173 (with its
  child processes).
  -Catalog <path>: the catalog folder the API and worker load (GTM_CATALOG_DIR), relative to the current
  directory or absolute. Default: gtm_catalog/ once it has a lifecycle.yaml, otherwise the synthetic demo
  catalog in fixtures/demo/catalog. The script prints which one it chose.
  -Llm mock|bedrock: which model writes drafts (S46e). Default `mock`: placeholder text, free, and it sets
  GTM_LLM_PROVIDER=mock itself, so a variable left in your shell can't start a real run by accident.
  `bedrock` is REAL MODE: drafting calls Claude on Amazon Bedrock and COSTS MONEY. Sign in first
  (`aws sso login`). The script sets GTM_LLM_PROVIDER=bedrock and GTM_ALLOW_BEDROCK=1 for the API and worker
  windows, runs `gtm bedrock check` (free: no model call) and stops if it fails, prints a banner, and titles the
  worker window `gtm-worker (REAL)`. The app's status line shows the same thing.
  -Models <path>: the model routes file for `-Llm bedrock` (GTM_MODELS_PATH), for example a git-ignored file that
  holds an application inference profile ARN. Default: storage/models.local.yaml when it exists, otherwise
  config/models.yaml.

  Keep the ports in step with frontend/vite.config.ts and frontend/playwright.config.ts.

.EXAMPLE
  powershell -File scripts/dev.ps1
  powershell -File scripts/dev.ps1 -Catalog fixtures/demo/catalog
  aws sso login; powershell -File scripts/dev.ps1 -Llm bedrock
  powershell -File scripts/dev.ps1 -Llm bedrock -Models storage/models.local.yaml
  powershell -File scripts/dev.ps1 -Stop
#>
[CmdletBinding()]
param(
    [switch]$Stop,
    [string]$Catalog,
    [ValidateSet('mock', 'bedrock')]
    [string]$Llm = 'mock',
    [string]$Models
)

$Root = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $Root 'backend'
$FrontendDir = Join-Path $Root 'frontend'
$PidFile = Join-Path $Root 'storage\dev-pids.json'   # storage/ is git-ignored runtime data
$ApiPort = 8000
$WebPort = 5173

function Get-ListenerPids([int]$Port) {
    $connections = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue
    if (-not $connections) { return @() }
    return @($connections | Select-Object -ExpandProperty OwningProcess -Unique | Where-Object { $_ -gt 4 })
}

# Children first, so a parent that respawns its children (a reloader) can't outlive them.
function Stop-ProcessTree([int]$ProcessId) {
    $children = Get-CimInstance Win32_Process -Filter "ParentProcessId = $ProcessId" -ErrorAction SilentlyContinue
    foreach ($child in $children) { Stop-ProcessTree $child.ProcessId }
    Stop-Process -Id $ProcessId -Force -ErrorAction SilentlyContinue
}

function Stop-DevStack {
    $stopped = 0

    # 1. The windows this script opened. The recorded start time guards against a reused PID.
    if (Test-Path $PidFile) {
        # Windows PowerShell 5.1 returns a JSON array as ONE object. Piping it unrolls it (PowerShell 7 too).
        $recorded = Get-Content $PidFile -Raw | ConvertFrom-Json
        foreach ($entry in @($recorded | ForEach-Object { $_ })) {
            $process = Get-Process -Id $entry.pid -ErrorAction SilentlyContinue
            if ($process -and $process.StartTime.ToString('o') -eq $entry.started) {
                Write-Host "Stopping $($entry.name) (pid $($entry.pid))"
                Stop-ProcessTree $entry.pid
                $stopped++
            }
        }
        Remove-Item $PidFile -Force
    }

    # 2. Anything still listening on the dev ports (started by hand, or orphaned).
    foreach ($port in @($ApiPort, $WebPort)) {
        foreach ($listenerPid in (Get-ListenerPids $port)) {
            $name = (Get-Process -Id $listenerPid -ErrorAction SilentlyContinue).ProcessName
            Write-Host "Stopping $name (pid $listenerPid), which listens on port $port"
            Stop-ProcessTree $listenerPid
            $stopped++
        }
    }

    if ($stopped -eq 0) { Write-Host 'Nothing was running.' } else { Write-Host 'Stopped.' }
}

# `uv` is installed with `py -m pip install --user uv`, and its Scripts folder may not be on PATH.
function Add-UvToPath {
    if (Get-Command uv -ErrorAction SilentlyContinue) { return $true }
    $scripts = Get-ChildItem (Join-Path $env:APPDATA 'Python\Python3*\Scripts\uv.exe') -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1
    if (-not $scripts) { return $false }
    $env:Path = "$($scripts.DirectoryName);$env:Path"   # child windows inherit it
    return $true
}

function Start-DevWindow([string]$Name, [string]$WorkDir, [string]$Command) {
    # -EncodedCommand sidesteps quoting: Start-Process does not quote array arguments on Windows PowerShell.
    $script = "`$Host.UI.RawUI.WindowTitle = '$Name'; $Command"
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($script))
    $process = Start-Process -FilePath 'powershell.exe' -WorkingDirectory $WorkDir -PassThru `
        -ArgumentList @('-NoExit', '-NoProfile', '-EncodedCommand', $encoded)
    Write-Host "Started $Name (pid $($process.Id))"
    return [pscustomobject]@{ name = $Name; pid = $process.Id; started = $process.StartTime.ToString('o') }
}

function Wait-ForUrl([string]$Url, [int]$TimeoutSeconds) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
            if ($response.StatusCode -eq 200) { return $true }
        } catch { }
        Start-Sleep -Milliseconds 500
    }
    return $false
}

if ($Stop) {
    Stop-DevStack
    exit 0
}

# --- start -----------------------------------------------------------------------------------------
$busy = @()
foreach ($port in @($ApiPort, $WebPort)) {
    foreach ($listenerPid in (Get-ListenerPids $port)) {
        $name = (Get-Process -Id $listenerPid -ErrorAction SilentlyContinue).ProcessName
        $busy += "port $port is in use by $name (pid $listenerPid)"
    }
}
if ($busy.Count -gt 0) {
    $busy | ForEach-Object { Write-Warning $_ }
    Write-Warning 'Not starting. Run `powershell -File scripts/dev.ps1 -Stop` first.'
    exit 1
}

# Which catalog the API and worker load. An explicit -Catalog must exist; the default is the real catalog
# once someone has started it (a lifecycle.yaml), otherwise the synthetic demo one. The windows inherit the
# variable, and so does `gtm seed dev-users` below (it warns about seeded roles the catalog doesn't declare).
if ($Catalog) {
    if (-not (Test-Path -LiteralPath $Catalog -PathType Container)) {
        Write-Error "-Catalog '$Catalog' is not a folder."
        exit 1
    }
    $CatalogDir = (Resolve-Path -LiteralPath $Catalog).Path
} elseif (Test-Path (Join-Path $Root 'gtm_catalog\lifecycle.yaml')) {
    $CatalogDir = Join-Path $Root 'gtm_catalog'
} else {
    $CatalogDir = Join-Path $Root 'fixtures\demo\catalog'
}
$env:GTM_CATALOG_DIR = $CatalogDir
Write-Host "Catalog: $CatalogDir"

if (-not (Add-UvToPath)) {
    Write-Error 'uv was not found. Install it with `py -m pip install --user uv` (see README.md).'
    exit 1
}

# Which model writes drafts (S46e). The mode is always set here, so a GTM_LLM_PROVIDER left in your shell can't
# start a real run without the banner below. The windows inherit these variables.
$RealMode = $Llm -eq 'bedrock'
if ($RealMode) {
    if ($Models) {
        if (-not (Test-Path -LiteralPath $Models -PathType Leaf)) {
            Write-Error "-Models '$Models' is not a file."
            exit 1
        }
        $env:GTM_MODELS_PATH = (Resolve-Path -LiteralPath $Models).Path
    } elseif (Test-Path (Join-Path $Root 'storage\models.local.yaml')) {
        $env:GTM_MODELS_PATH = Join-Path $Root 'storage\models.local.yaml'
    }
    if ($env:GTM_MODELS_PATH) { Write-Host "Model routes: $env:GTM_MODELS_PATH" }
    $env:GTM_LLM_PROVIDER = 'bedrock'
    $env:GTM_ALLOW_BEDROCK = '1'

    # Free: it reads the settings and asks AWS who you are. It makes no model call and prints no account ID.
    Write-Host 'Checking the Bedrock set-up (free: no model call)...'
    Push-Location $BackendDir
    try {
        & uv run gtm bedrock check
        $checkExit = $LASTEXITCODE
    } finally {
        Pop-Location
    }
    if ($checkExit -ne 0) {
        Write-Error 'The Bedrock check failed, so nothing was started. Fix what it names (run `aws sso login` if your sign-in expired) and start again.'
        exit 1
    }
    Write-Host ''
    Write-Host 'REAL MODE: drafting calls Claude on Amazon Bedrock and costs money' -ForegroundColor Yellow
    Write-Host ''
} else {
    if ($Models) { Write-Warning '-Models only applies with -Llm bedrock, so it is ignored.' }
    $env:GTM_LLM_PROVIDER = 'mock'
    Remove-Item Env:GTM_ALLOW_BEDROCK -ErrorAction SilentlyContinue
}

# `gtm db upgrade` arrives in S05. Until the command exists there is nothing to migrate.
Push-Location $BackendDir
try {
    & uv run gtm db upgrade --help *> $null
    if ($LASTEXITCODE -eq 0) {
        Write-Host 'Upgrading the database...'
        & uv run gtm db upgrade
        if ($LASTEXITCODE -ne 0) {
            Write-Error 'gtm db upgrade failed. Nothing was started.'
            exit 1
        }
        # The login page lists these demo users (config/dev_users.yaml). Idempotent; it refuses GTM_ENV=production.
        Write-Host 'Seeding the dev users...'
        & uv run gtm seed dev-users
        if ($LASTEXITCODE -ne 0) {
            Write-Error 'gtm seed dev-users failed. Nothing was started.'
            exit 1
        }
    }
} finally {
    Pop-Location
}

$WorkerName = if ($RealMode) { 'gtm-worker (REAL)' } else { 'gtm-worker' }
$windows = @(
    Start-DevWindow 'gtm-api' $BackendDir "uv run uvicorn gtm_studio.api.app:create_app --factory --reload --port $ApiPort"
    Start-DevWindow $WorkerName $BackendDir 'uv run gtm worker'
    Start-DevWindow 'gtm-web' $FrontendDir 'npm run dev'
)
New-Item -ItemType Directory -Force -Path (Split-Path $PidFile) | Out-Null
ConvertTo-Json -InputObject $windows | Set-Content -Path $PidFile -Encoding ASCII

Write-Host 'Waiting for the API and the frontend (the first start can take a while)...'
$apiUp = Wait-ForUrl "http://127.0.0.1:$ApiPort/api/health" 90
# Through the Vite proxy, so this also proves the frontend can reach the API.
$webUp = Wait-ForUrl "http://localhost:$WebPort/api/health" 30

Write-Host ''
if ($RealMode) {
    Write-Host '  Drafting  REAL MODE: Claude on Amazon Bedrock, costs money (the app shows it under the menu)' -ForegroundColor Yellow
} else {
    Write-Host '  Drafting  mock model: placeholder text, free'
}
Write-Host "  Web       http://localhost:$WebPort"
Write-Host "  API       http://127.0.0.1:$ApiPort/api/health"
Write-Host "  API docs  http://localhost:$WebPort/api/docs"
Write-Host '  Stop      powershell -File scripts/dev.ps1 -Stop'
if (-not ($apiUp -and $webUp)) {
    Write-Warning 'Not everything answered in time. Check the gtm-api and gtm-web windows.'
    exit 1
}
