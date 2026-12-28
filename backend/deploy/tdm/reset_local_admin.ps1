param(
    [Parameter(Mandatory = $true)][string]$PasswordFile,
    [Parameter(Mandatory = $true)][string]$StatusFile
)

$ErrorActionPreference = 'Stop'
$serviceName = 'postgresql-x64-18'
$dataDirectory = 'D:\Program Files\PostgreSQL\18\data'
$psql = 'D:\Program Files\PostgreSQL\18\bin\psql.exe'
$hba = Join-Path $dataDirectory 'pg_hba.conf'
$backup = Join-Path $dataDirectory 'pg_hba.conf.crystal-reset-backup'
$restoreRequired = $false
$passwordChanged = $false
$operationError = $null

function Set-ResetStatus([string]$Stage) {
    [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($StatusFile)) | Out-Null
    [IO.File]::WriteAllText(
        $StatusFile, (@{ stage = $Stage } | ConvertTo-Json -Compress),
        (New-Object Text.UTF8Encoding($false))
    )
}

function Invoke-LocalSql([string]$Sql) {
    $start = New-Object Diagnostics.ProcessStartInfo
    $start.FileName = $psql
    $start.Arguments = '-X -w -q -t -A -v ON_ERROR_STOP=1 -h 127.0.0.1 -p 5434 -U postgres -d postgres'
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardInput = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.EnvironmentVariables['PGPASSFILE'] = $PasswordFile
    $start.EnvironmentVariables['PGCONNECT_TIMEOUT'] = '5'
    $start.EnvironmentVariables.Remove('PGPASSWORD')
    $process = [Diagnostics.Process]::Start($start)
    $process.StandardInput.WriteLine($Sql)
    $process.StandardInput.Close()
    $output = $process.StandardOutput.ReadToEnd()
    $null = $process.StandardError.ReadToEnd()
    if (-not $process.WaitForExit(15000)) {
        $process.Kill()
        throw 'postgres_command_timeout'
    }
    if ($process.ExitCode -ne 0) { throw 'postgres_command_failed' }
    return $output.Trim()
}

function Stop-TargetService {
    $service = Get-Service -Name $serviceName
    if ($service.Status -ne 'Stopped') {
        Stop-Service -Name $serviceName
        $service.WaitForStatus('Stopped', [TimeSpan]::FromSeconds(30))
    }
}

function Start-TargetService {
    Start-Service -Name $serviceName
    (Get-Service -Name $serviceName).WaitForStatus('Running', [TimeSpan]::FromSeconds(30))
}

try {
    $principal = New-Object Security.Principal.WindowsPrincipal(
        [Security.Principal.WindowsIdentity]::GetCurrent()
    )
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'windows_elevation_required'
    }
    $service = Get-CimInstance Win32_Service -Filter "Name='$serviceName'"
    if (-not $service.PathName.Contains($dataDirectory)) { throw 'unexpected_service_target' }
    if ([IO.File]::Exists($backup)) { throw 'existing_recovery_backup' }
    $original = [IO.File]::ReadAllBytes($hba)
    [IO.File]::WriteAllBytes($backup, $original)
    $restoreRequired = $true
    Set-ResetStatus 'stopping_postgresql_18'
    Stop-TargetService
    $prefix = [Text.Encoding]::ASCII.GetBytes(
        "# Crystal temporary local admin recovery`r`nhost postgres postgres 127.0.0.1/32 trust`r`n"
    )
    [IO.File]::WriteAllBytes($hba, [byte[]]($prefix + $original))
    Start-TargetService
    Set-ResetStatus 'resetting_postgres_password'

    $random = New-Object byte[] 36
    $generator = [Security.Cryptography.RandomNumberGenerator]::Create()
    $generator.GetBytes($random)
    $generator.Dispose()
    $password = [Convert]::ToBase64String($random).Replace('+', '-').Replace('/', '_').TrimEnd('=')
    $sql = "SET log_statement='none'; SET log_min_duration_statement=-1; " +
        "SET password_encryption='scram-sha-256'; ALTER ROLE postgres PASSWORD '$password';"
    $null = Invoke-LocalSql $sql
    $passwordChanged = $true

    [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($PasswordFile)) | Out-Null
    $existing = @()
    if ([IO.File]::Exists($PasswordFile)) {
        $existing = @([IO.File]::ReadAllLines($PasswordFile) | Where-Object {
            -not $_.StartsWith('127.0.0.1:5434:postgres:postgres:')
        })
    }
    [IO.File]::WriteAllLines(
        $PasswordFile, [string[]]($existing + "127.0.0.1:5434:postgres:postgres:$password"),
        (New-Object Text.UTF8Encoding($false))
    )
    $password = $null
    $sql = $null
} catch {
    $operationError = 'admin_reset_failed'
} finally {
    if ($restoreRequired) {
        try {
            Set-ResetStatus 'restoring_original_access_rules'
            Stop-TargetService
            [IO.File]::WriteAllBytes($hba, [IO.File]::ReadAllBytes($backup))
            Start-TargetService
            [IO.File]::Delete($backup)
        } catch {
            $operationError = 'access_rules_restore_failed'
        }
    }
}

if ($operationError) {
    Set-ResetStatus $operationError
    exit 1
}
if ($passwordChanged -and (Invoke-LocalSql 'SELECT 1;') -eq '1') {
    Set-ResetStatus 'completed'
} else {
    Set-ResetStatus 'final_connection_check_failed'
    exit 1
}
