# Creates the application role and databases on a native local PostgreSQL.
# Reads POSTGRES_USER / POSTGRES_PASSWORD / POSTGRES_DB from the repository .env.
# psql prompts for the *superuser* (postgres) password; it is never stored by this script.
# Idempotent: safe to run again (also resynchronizes the role password with .env).

param(
    [string]$PsqlPath = "C:\Program Files\PostgreSQL\18\bin\psql.exe",
    [string]$SuperUser = "postgres"
)
$ErrorActionPreference = "Stop"

$repoRoot = Resolve-Path "$PSScriptRoot\..\.."
$envFile = Join-Path $repoRoot ".env"
if (-not (Test-Path $envFile)) { throw ".env not found at $envFile (copy .env.example first)." }

$vars = @{}
foreach ($line in Get-Content $envFile) {
    if ($line -match '^\s*([A-Z_]+)=(.*)$') { $vars[$Matches[1]] = $Matches[2].Trim() }
}
$appUser = $vars["POSTGRES_USER"]
$appPassword = $vars["POSTGRES_PASSWORD"]
$appDb = $vars["POSTGRES_DB"]
foreach ($name in @($appUser, $appPassword, $appDb)) {
    # Values are interpolated into SQL below: only allow a safe character set.
    if ($name -notmatch '^[A-Za-z0-9_-]+$') { throw "Unexpected characters in .env database settings." }
}
$testDb = "${appDb}_test"

$sql = @"
SELECT format('CREATE ROLE %I LOGIN', '$appUser')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$appUser')\gexec
ALTER ROLE "$appUser" WITH LOGIN PASSWORD '$appPassword';
SELECT format('CREATE DATABASE %I OWNER %I', '$appDb', '$appUser')
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '$appDb')\gexec
SELECT format('CREATE DATABASE %I OWNER %I', '$testDb', '$appUser')
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '$testDb')\gexec
"@

# SQL goes through stdin so the application password never appears on a command line.
$sql | & $PsqlPath -h 127.0.0.1 -U $SuperUser -d postgres -v ON_ERROR_STOP=1 -q -f -
if ($LASTEXITCODE -ne 0) { throw "psql failed with exit code $LASTEXITCODE" }
Write-Host "Role '$appUser' and databases '$appDb', '$testDb' are ready."
