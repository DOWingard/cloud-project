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

# robocopy leaves a non-zero $LASTEXITCODE on success (1 = files copied); reset it so the CI step reports success
exit 0
