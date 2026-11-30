$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $project

$python = Join-Path $project '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    throw 'Python virtual environment not found. Run: python -m venv .venv; .venv\Scripts\Activate.ps1; python -m pip install -r backend\requirements.txt'
}
if (-not (Test-Path (Join-Path $project 'node_modules\vite\bin\vite.js'))) {
    throw 'Frontend dependencies not found. Run npm install from the project folder first.'
}

$env:FLASK_APP = 'backend:create_app'
$env:DATABASE_URL = 'sqlite:///aagman.db'
$lanAddress = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } | Select-Object -First 1 -ExpandProperty IPAddress
function Test-PortAvailable([int]$Port) {
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Any, $Port)
    try { $listener.Start(); return $true } catch { return $false } finally { $listener.Stop() }
}
$apiPort = 5000
while (-not (Test-PortAvailable $apiPort)) { $apiPort++ }
$vitePort = 5173
while (-not (Test-PortAvailable $vitePort)) { $vitePort++ }
if ($lanAddress) { $env:VITE_PUBLIC_TRACKING_URL = "http://${lanAddress}:${vitePort}" } else { $env:VITE_PUBLIC_TRACKING_URL = "http://127.0.0.1:${vitePort}" }
& $python -m flask seed
if ($LASTEXITCODE -ne 0) { throw 'Could not seed the SQLite database.' }

$hostExe = (Get-Process -Id $PID).Path
$apiCommand = "Set-Location -LiteralPath '$project'; `$env:FLASK_APP='backend:create_app'; `$env:DATABASE_URL='sqlite:///aagman.db'; `$env:API_PORT='$apiPort'; & '$python' -m flask run --host 127.0.0.1 --port $apiPort"
$viteCommand = "Set-Location -LiteralPath '$project'; `$env:API_PORT='$apiPort'; `$env:VITE_PUBLIC_TRACKING_URL='$($env:VITE_PUBLIC_TRACKING_URL)'; npm.cmd run dev -- --host 0.0.0.0 --port $vitePort --strictPort"
Start-Process -FilePath $hostExe -ArgumentList '-NoExit', '-Command', $apiCommand -WorkingDirectory $project
Start-Process -FilePath $hostExe -ArgumentList '-NoExit', '-Command', $viteCommand -WorkingDirectory $project

Start-Sleep -Seconds 2
Write-Output "Servers started. Open http://127.0.0.1:$vitePort. API port: $apiPort. QR tracking address: $($env:VITE_PUBLIC_TRACKING_URL)"
