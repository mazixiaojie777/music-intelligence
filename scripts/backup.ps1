param([string]$Destination = "backups/music-$([DateTime]::UtcNow.ToString('yyyyMMddTHHmmssZ')).dump")
$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSVersion -lt [version]'7.4') {
  throw 'Run this script in PowerShell 7.4 or newer for binary redirection.'
}
if (Test-Path -LiteralPath $Destination) { throw 'The backup destination already exists.' }
$parent = Split-Path -Parent $Destination
if ($parent) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
$temp = "$Destination.$([Guid]::NewGuid().ToString('N')).partial"
try {
  docker compose exec -T postgres sh -c 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > $temp
  if ($LASTEXITCODE -ne 0) { throw 'pg_dump failed.' }
  Move-Item -LiteralPath $temp -Destination $Destination -ErrorAction Stop
  Write-Output $Destination
} finally {
  if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp }
}
