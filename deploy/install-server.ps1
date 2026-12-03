$ErrorActionPreference = 'Stop' # aborts at any error
Set-StrictMode -Version Latest  # variable name types become errors


$ServiceName  = 'cloud-server'
$Source       = Join-Path $PSScriptRoot '..\backend' #location of files deploying
$Target       = 'C:\app\backend' # location they end up on server
$Python       = (Get-Command python).Source # grabs path to python.exe
$LogFile      = 'C:\app\server.log' # outside backend\ so robocopy /MIR doesn't delete it

if (-not $env:NEON_DB_URL_DEREK) { throw 'NEON_DB_URL_DEREK is not set' } # server exits without its own database
if (-not $env:NEON_DB_URL_LEON) { throw 'NEON_DB_URL_LEON is not set' }   # server exits without House B's database

robocopy $Source $Target /MIR # copies code into the app\backend files, removes stale code (MIR copies source)

if ($LASTEXITCODE -ge 8) {throw "robocopy failed: $LASTEXITCODE"} #0-7 means success, 8 means failure CHECK THE CODE
if (-not (Get-Service $ServiceName -ErrorAction SilentlyContinue)) {
    nssm install $ServiceName $Python # Registers the service if not registered
} 


nssm set $ServiceName AppDirectory $Target          # service runs here
nssm set $ServiceName AppParameters '-u server.py'  # service runs this
nssm set $ServiceName Start SERVICE_AUTO_START      # start at boot
nssm set $ServiceName AppEnvironmentExtra "NEON_DB_URL_DEREK=$env:NEON_DB_URL_DEREK" "NEON_DB_URL_LEON=$env:NEON_DB_URL_LEON" # server.py reads the database urls from here
nssm set $ServiceName AppStdout $LogFile            # the server's prints (cache loads, refreshes, errors) go here
nssm set $ServiceName AppStderr $LogFile

Restart-Service $ServiceName # starts or restarts service to pick up new code

# the server loads the past month from both databases before it listens, so wait for the port, not just the service
$Listening = $false
for ($i = 0; $i -lt 60; $i++) {
    if (Get-NetTCPConnection -LocalPort 6767 -State Listen -ErrorAction SilentlyContinue) { $Listening = $true; break }
    Start-Sleep -Seconds 1
}
if (-not $Listening) { throw "server is not listening on 6767 after 60 s, see $LogFile" } # e.g. a bad database url or a failed cache load

# CI reports the last native exit code; make success explicit
exit 0


