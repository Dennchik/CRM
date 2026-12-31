#requires -Version 7.4
# Без -Apply выводится только план, без создания секретов и запуска служб.
[CmdletBinding()]
param([switch]$Apply)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$target = Join-Path $PSScriptRoot 'state'
if (-not $Apply) {
    Write-Output 'План: создать только каталог state рядом со скриптом, сертификаты и отдельные реквизиты стенда crystal-p4. Контейнеры и миграции не запускаются.'
    return
}
if (Test-Path -LiteralPath $target) { throw 'Каталог state уже существует. Повторная генерация и замена реквизитов запрещены.' }
$null = New-Item -ItemType Directory -Path $target
$sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
$acl = [System.Security.AccessControl.DirectorySecurity]::new()
$acl.SetAccessRuleProtection($true, $false)
foreach ($principal in @($sid, [System.Security.Principal.SecurityIdentifier]::new('S-1-5-18'), [System.Security.Principal.SecurityIdentifier]::new('S-1-5-32-544'))) {
    $rule = [System.Security.AccessControl.FileSystemAccessRule]::new($principal, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
    $acl.AddAccessRule($rule)
}
Set-Acl -LiteralPath $target -AclObject $acl
function Write-Private([string]$Name, [string]$Value) {
    $file = [System.IO.Path]::GetFullPath((Join-Path $target $Name))
    if (-not $file.StartsWith($target + [System.IO.Path]::DirectorySeparatorChar, [System.StringComparison]::OrdinalIgnoreCase)) { throw 'Выход за каталог стенда.' }
    $null = [System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($file))
    $stream = [System.IO.File]::Open($file, [System.IO.FileMode]::CreateNew)
    try {
        $writer = [System.IO.StreamWriter]::new($stream, [System.Text.UTF8Encoding]::new($false))
        try { $writer.Write($Value) } finally { $writer.Dispose() }
    } finally { $stream.Dispose() }
}
function New-Secret { [System.Convert]::ToHexString([System.Security.Cryptography.RandomNumberGenerator]::GetBytes(32)).ToLowerInvariant() }
$secrets = @{}
foreach ($name in @('core-root','tenant-root','core-api','core-worker','core-migrator','api-signing','operator-1','operator-2','storage-root-secret','storage-worker-secret')) {
    $secrets[$name] = New-Secret
    Write-Private "secrets/$name" $secrets[$name]
}
$rootAccess = 'p4root' + (New-Secret).Substring(0, 14)
$workerAccess = 'p4worker' + (New-Secret).Substring(0, 12)
Write-Private 'secrets/storage-root-access' $rootAccess
Write-Private 'secrets/storage-worker-access' $workerAccess
$now = [System.DateTimeOffset]::UtcNow
$caKey = [System.Security.Cryptography.RSA]::Create(3072)
$caRequest = [System.Security.Cryptography.X509Certificates.CertificateRequest]::new('CN=Crystal P4 Local CA', $caKey, [System.Security.Cryptography.HashAlgorithmName]::SHA256, [System.Security.Cryptography.RSASignaturePadding]::Pkcs1)
$caRequest.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]::new($true, $false, 0, $true))
$caRequest.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509KeyUsageExtension]::new([System.Security.Cryptography.X509Certificates.X509KeyUsageFlags]::KeyCertSign -bor [System.Security.Cryptography.X509Certificates.X509KeyUsageFlags]::CrlSign, $true))
$ca = $caRequest.CreateSelfSigned($now.AddMinutes(-5), $now.AddDays(90))
Write-Private 'ca.crt' $ca.ExportCertificatePem()
Write-Private 'ca.key' $caKey.ExportPkcs8PrivateKeyPem()
foreach ($service in @('core','tenant','vault','storage')) {
    $dns = if ($service -in @('core','tenant')) { "$service-db" } else { $service }
    $key = [System.Security.Cryptography.RSA]::Create(2048)
    try {
        $request = [System.Security.Cryptography.X509Certificates.CertificateRequest]::new("CN=$dns", $key, [System.Security.Cryptography.HashAlgorithmName]::SHA256, [System.Security.Cryptography.RSASignaturePadding]::Pkcs1)
        $san = [System.Security.Cryptography.X509Certificates.SubjectAlternativeNameBuilder]::new()
        $san.AddDnsName($dns); $san.AddDnsName('localhost'); $san.AddIpAddress([System.Net.IPAddress]::Loopback)
        $request.CertificateExtensions.Add($san.Build())
        $request.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]::new($false, $false, 0, $true))
        $usages = [System.Security.Cryptography.OidCollection]::new()
        $null = $usages.Add([System.Security.Cryptography.Oid]::new('1.3.6.1.5.5.7.3.1'))
        $request.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509EnhancedKeyUsageExtension]::new($usages, $true))
        $request.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509KeyUsageExtension]::new([System.Security.Cryptography.X509Certificates.X509KeyUsageFlags]::DigitalSignature -bor [System.Security.Cryptography.X509Certificates.X509KeyUsageFlags]::KeyEncipherment, $true))
        $serial = [System.Security.Cryptography.RandomNumberGenerator]::GetBytes(16)
        $serial[0] = $serial[0] -band 0x7f
        $certificate = $request.Create($ca, $now.AddMinutes(-5), $now.AddDays(89), $serial)
        try { Write-Private "tls/$service/server.crt" $certificate.ExportCertificatePem() } finally { $certificate.Dispose() }
        Write-Private "tls/$service/server.key" $key.ExportPkcs8PrivateKeyPem()
    } finally { $key.Dispose() }
}
$ca.Dispose(); $caKey.Dispose()
$operator1 = [guid]::NewGuid().ToString(); $operator2 = [guid]::NewGuid().ToString()
$configuration = @{
    core_host='core-db'; cluster_id=[guid]::NewGuid().ToString(); tenant_host='tenant-db'; tenant_port=5432; tenant_ssl_mode='verify-full'
    provisioning_secret_ref='crystal/tdm-isolated/clusters/default/provisioning'
    operators=@(@{id=$operator1; email='operator1@tdm-isolated.example.com'; full_name='Первый оператор P4'}, @{id=$operator2; email='operator2@tdm-isolated.example.com'; full_name='Второй оператор P4'})
}
Write-Private 'bootstrap.json' ($configuration | ConvertTo-Json -Depth 4)
Write-Private 'identity.json' (@{project='crystal-p4'; core_database='crystal_core_tdm_isolated'; generated_at=$now.ToString('O')} | ConvertTo-Json)
$common = @"
CRYSTAL_ENVIRONMENT=staging
CRYSTAL_DEBUG=false
CRYSTAL_SECRET_KEY=$($secrets['api-signing'])
CRYSTAL_EVENT_WORKER_ENABLED=false
CRYSTAL_VAULT_ADDRESS=https://vault:8200
CRYSTAL_VAULT_TOKEN_FILE=/run/identity/vault.token
CRYSTAL_VAULT_CA_BUNDLE=/home/crystal/.postgresql/root.crt
CRYSTAL_VAULT_KV_MOUNT=secret
CRYSTAL_TDM_DEFAULT_CLUSTER_CODE=tdm-isolated
CRYSTAL_TDM_TENANT_SECRET_PREFIX=crystal/tdm-isolated/tenants
CRYSTAL_TDM_PLATFORM_ADMIN_USER_IDS=$operator1,$operator2
"@
foreach ($role in @('api','worker','migrator')) {
    $isWorker = if ($role -eq 'worker') { 'true' } else { 'false' }
    $contents = $common + "`nCRYSTAL_CORE_DATABASE_URL=postgresql+asyncpg://crystal_p4_${role}:$($secrets["core-$role"])@core-db:5432/crystal_core_tdm_isolated?ssl=verify-full`nCRYSTAL_TDM_WORKER_ENABLED=$isWorker`n"
    if ($role -eq 'worker') {
        $contents += @"
CRYSTAL_TDM_BACKUP_S3_BUCKET=crystal-tdm-isolated-backups
CRYSTAL_TDM_BACKUP_S3_KMS_KEY_ID=p4-backups
CRYSTAL_TDM_BACKUP_S3_REGION=us-east-1
CRYSTAL_TDM_BACKUP_S3_ENDPOINT_URL=https://storage:9000
CRYSTAL_TDM_BACKUP_S3_PREFIX=acceptance/tenant-database-backups
CRYSTAL_TDM_BACKUP_RETENTION_DAYS=2
AWS_ACCESS_KEY_ID=$workerAccess
AWS_SECRET_ACCESS_KEY=$($secrets['storage-worker-secret'])
AWS_DEFAULT_REGION=us-east-1
AWS_EC2_METADATA_DISABLED=true
AWS_CA_BUNDLE=/home/crystal/.postgresql/root.crt
"@
    }
    if ($role -eq 'migrator') { $contents += "CRYSTAL_TDM_ISOLATED_OPERATOR_1_PASSWORD=$($secrets['operator-1'])`nCRYSTAL_TDM_ISOLATED_OPERATOR_2_PASSWORD=$($secrets['operator-2'])`n" }
    Write-Private "$role.env" ($contents.Replace("`r`n", "`n"))
}
Write-Output 'Подготовлены отдельные материалы crystal-p4. Секреты не выводятся. Контейнеры и миграции не запускались.'
