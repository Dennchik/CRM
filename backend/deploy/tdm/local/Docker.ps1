#requires -Version 7.4
# Управляет только проектом crystal-p4 в локальной Ubuntu-24.04. Без -Execute — план.
[CmdletBinding()]
param(
    [ValidateSet('plan','config','prepare','infrastructure','storage','build','preflight','migrate','seed-check','seed','start','stop','status')]
    [string]$Action = 'plan',
    [switch]$Execute,
    [string]$ConfirmDatabase
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if (-not $Execute -or $Action -eq 'plan') {
    Write-Output "План действия '$Action': только проект crystal-p4 в Ubuntu-24.04. Команды не выполнялись."
    return
}
if ($Action -in @('migrate','seed') -and $ConfirmDatabase -ne 'crystal_core_tdm_isolated') {
    throw 'Для изменения схемы или начального заполнения явно укажите -ConfirmDatabase crystal_core_tdm_isolated.'
}
$definition = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'compose.json') -Raw | ConvertFrom-Json
if ($definition.name -ne 'crystal-p4') { throw 'Неверное имя проекта контейнеров.' }
if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'state/identity.json') -PathType Leaf)) {
    throw 'Сначала необходимо отдельно подготовить закрытые материалы стенда.'
}
$commands = @{
    config = @('config','--quiet')
    prepare = @('--profile','prepare','run','--rm','copy-private')
    infrastructure = @('up','-d','core-db','tenant-db','vault')
    storage = @('up','-d','storage')
    build = @('build','migrator')
    preflight = @('--profile','tools','run','--rm','migrator','python','-m','deploy.tdm.preflight','--profile','api','--core-host','core-db','--vault-host','vault')
    migrate = @('--profile','tools','run','--rm','migrator','python','-m','app.platform_core.database_registry.migrate_core')
    'seed-check' = @('--profile','tools','run','--rm','migrator','python','-m','deploy.tdm.bootstrap','--config','/run/p4/bootstrap.json','--check')
    seed = @('--profile','tools','run','--rm','migrator','python','-m','deploy.tdm.bootstrap','--config','/run/p4/bootstrap.json','--apply','--confirm-database','crystal_core_tdm_isolated')
    start = @('up','-d','api','worker')
    stop = @('stop')
    status = @('ps')
}
if ($PSScriptRoot -notmatch '^[A-Za-z]:\\') { throw 'Нужен абсолютный путь проекта на локальном диске Windows.' }
$drive = $PSScriptRoot.Substring(0,1).ToLowerInvariant()
$linuxPath = '/mnt/' + $drive + '/' + $PSScriptRoot.Substring(3).Replace('\','/')
# Явный локальный сокет исключает случайное использование удалённого Docker-контекста.
& wsl.exe --distribution Ubuntu-24.04 --user root --cd $linuxPath env -u DOCKER_HOST -u DOCKER_CONTEXT -u COMPOSE_FILE -u COMPOSE_PROJECT_NAME docker --host unix:///var/run/docker.sock compose --project-name crystal-p4 -f compose.json @($commands[$Action])
if ($LASTEXITCODE -ne 0) { throw "Действие стенда завершилось ошибкой, код $LASTEXITCODE. Дальнейшие шаги не выполнялись." }
