$ErrorActionPreference = 'Stop'

if (-not $env:SERVER_HOST) { throw 'SERVER_HOST is not set' } #Fails if no server address
[Environment]::SetEnvironmentVariable('SERVER_HOST', $env:SERVER_HOST, 'Machine') #Grab the deploy variable


$Source = Join-Path $PSScriptRoot '..\backend' #location of files
$Target = 'C:\app\backend' #location to copy files to

robocopy $Source $Target /MIR # copies code into the app\backend files, removes stale code (MIR copies source)
if ($LASTEXITCODE -ge 8) { throw "robocopy failed: $LASTEXITCODE" } #0-7 means success, 8 means failure CHECK THE CODE

if (-not (Test-NetConnection $env:SERVER_HOST -Port 6767).TcpTestSucceeded) {
    throw "cannot reach server at ${env:SERVER_HOST}:6767" # Tries to open a TCP connection to the server. True means the network, firewalls and server are all working.
}

$FrontendSource = Join-Path $PSScriptRoot '..\frontend' # webpage served by web.py
$FrontendTarget = 'C:\app\frontend' # web.py looks for ..\frontend relative to backend\
$WebService     = 'cloud-web'
$WebPort        = 8080
$Python         = (Get-Command python).Source # grabs path to python.exe
$null           = Get-Command nssm # fails here with a clear error if nssm is not installed

robocopy $FrontendSource $FrontendTarget /MIR
if ($LASTEXITCODE -ge 8) { throw "robocopy frontend failed: $LASTEXITCODE" }

if (-not (Get-Service $WebService -ErrorAction SilentlyContinue)) {
    nssm install $WebService $Python # Registers the service if not registered
}
nssm set $WebService AppDirectory $Target                          # service runs here
nssm set $WebService AppParameters '-u web.py'                     # service runs this
nssm set $WebService AppEnvironmentExtra "SERVER_HOST=$env:SERVER_HOST" # web.py reads the server address from here
nssm set $WebService Start SERVICE_AUTO_START                      # start at boot

Restart-Service $WebService # starts or restarts service to pick up new code
Start-Sleep -Seconds 3 # wait(3)
if ((Get-Service $WebService).Status -ne 'Running') { throw 'web app did not start' }

# the page must actually be served, not just the process running
$page = Invoke-WebRequest -Uri "http://127.0.0.1:$WebPort/" -UseBasicParsing
if ($page.StatusCode -ne 200) { throw "web app returned $($page.StatusCode) for /" }

# robocopy leaves a non-zero $LASTEXITCODE on success (1 = files copied); reset it so the CI step reports success
exit 0
