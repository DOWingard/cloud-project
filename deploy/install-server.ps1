$ErrorActionPreference = 'Stop' # aborts at any error
Set-StrictMode -Version Latest  # variable name types become errors


$ServiceName  = 'cloud-server'
$Source       = Join-Path $PSScriptRoot '..\backend' #location of files deploying
$Target       = 'C:\app\backend' # location they end up on server
$Python       = (Get-Command python).Source # grabs path to python.exe

if (-not $env:NEON_DB_URL_DEREK) { throw 'NEON_DB_URL_DEREK is not set' } # server exits without its own database

robocopy $Source $Target /MIR # copies code into the app\backend files, removes stale code (MIR copies source)

if ($LASTEXITCODE -ge 8) {throw "robocopy failed: $LASTEXITCODE"} #0-7 means success, 8 means failure CHECK THE CODE
if (-not (Get-Service $ServiceName -ErrorAction SilentlyContinue)) {
    nssm install $ServiceName $Python # Registers the service if not registered
} 


nssm set $ServiceName AppDirectory $Target          # service runs here
nssm set $ServiceName AppParameters '-u server.py'  # service runs this
nssm set $ServiceName Start SERVICE_AUTO_START      # start at boot
nssm set $ServiceName AppEnvironmentExtra "NEON_DB_URL_DEREK=$env:NEON_DB_URL_DEREK" # server.py reads the database url from here

Restart-Service $ServiceName # starts or restarts service to pick up new code
Start-Sleep -Seconds 3 # wait(3)
if ((Get-Service $ServiceName).Status -ne 'Running') {throw 'server did not start'} # fail pipeline if server crashes at startup

# CI reports the last native exit code; make success explicit
exit 0


