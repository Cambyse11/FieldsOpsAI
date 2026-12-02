# Resets the local PostgreSQL superuser password, then creates the FieldOps role/databases.
# Run in an *Administrator* PowerShell. For a native dev install whose `postgres` password
# is unknown (e.g. installed unattended via winget).
#
# How: temporarily switch localhost authentication to `trust` in pg_hba.conf, set a new
# password interactively, create the app role/databases, then ALWAYS restore the original
# pg_hba.conf and restart the service (even if a step fails).

param(
    [string]$PgHome = "C:\Program Files\PostgreSQL\18",
    [string]$ServiceName = "postgresql-x64-18"
)
$ErrorActionPreference = "Stop"

$principal = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Run this script from an Administrator PowerShell."
}

$hba = Join-Path $PgHome "data\pg_hba.conf"
$backup = "$hba.fieldops-backup"
$psql = Join-Path $PgHome "bin\psql.exe"

Copy-Item $hba $backup -Force
try {
    # Only the localhost TCP lines are relaxed, and only for the duration of this script.
    (Get-Content $hba) -replace '^(host\s+all\s+all\s+(127\.0\.0\.1/32|::1/128)\s+)scram-sha-256', '$1trust' |
        Set-Content $hba -Encoding ascii
    Restart-Service $ServiceName
    Start-Sleep -Seconds 3

    Write-Host "Choose a NEW password for the 'postgres' superuser (keep it in your password manager):"
    & $psql -h 127.0.0.1 -U postgres -d postgres -c "\password postgres"
    if ($LASTEXITCODE -ne 0) { throw "Setting the postgres password failed." }

    & "$PSScriptRoot\create-local-db.ps1" -PsqlPath $psql
}
finally {
    Copy-Item $backup $hba -Force
    Remove-Item $backup
    Restart-Service $ServiceName
    Write-Host "pg_hba.conf restored (scram-sha-256) and service restarted."
}
