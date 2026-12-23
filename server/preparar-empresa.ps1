param(
    [Parameter(Mandatory = $true)][ValidatePattern('^[a-z0-9][a-z0-9-]{1,47}$')][string]$Identificador,
    [Parameter(Mandatory = $true)][ValidateLength(1,80)][string]$Empresa,
    [Parameter(Mandatory = $true)][string]$IpServidor,
    [ValidateRange(1,65535)][int]$PortaDashboard = 5173,
    [ValidateRange(1,65535)][int]$PortaApi = 8000,
    [ValidateRange(1,65535)][int]$PortaAgentes = 8001,
    [string]$ServidorAD = '',
    [string]$DominioAD = '',
    [switch]$Iniciar
)
$ErrorActionPreference = 'Stop'
$projetoEmpresa = [IO.Path]::GetFullPath((Split-Path $PSScriptRoot -Parent))
$raizInstancias = Join-Path $projetoEmpresa 'instancias'
$pastaEmpresa = [IO.Path]::GetFullPath((Join-Path $raizInstancias $Identificador))
if (!$pastaEmpresa.StartsWith($raizInstancias + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Destino fora de instancias.' }
$ipEmpresa = $null
if (![Net.IPAddress]::TryParse($IpServidor, [ref]$ipEmpresa) -or $ipEmpresa.AddressFamily -ne [Net.Sockets.AddressFamily]::InterNetwork -or [Net.IPAddress]::IsLoopback($ipEmpresa) -or $IpServidor -in @('0.0.0.0','255.255.255.255') -or $ipEmpresa.GetAddressBytes()[0] -ge 224) { throw 'Informe o IPv4 LAN do servidor.' }
if (@($PortaDashboard,$PortaApi,$PortaAgentes | Select-Object -Unique).Count -ne 3) { throw 'As tres portas precisam ser diferentes.' }
foreach ($valorEmpresa in @($Empresa,$ServidorAD,$DominioAD)) {
    if ($valorEmpresa -match '[\x00-\x1f]') { throw 'Campos nao podem conter quebras de linha ou caracteres de controle.' }
}
foreach ($valorEmpresa in @($ServidorAD,$DominioAD)) {
    if ($valorEmpresa -and ($valorEmpresa.Length -gt 253 -or $valorEmpresa -notmatch '^[A-Za-z0-9][A-Za-z0-9.-]*$')) { throw 'Servidor ou dominio AD invalido.' }
}
if (Test-Path -LiteralPath $pastaEmpresa) { throw 'Identificador ja existe; dados preservados. Use o arquivo .env dessa instancia para inicia-la ou escolha outro identificador.' }
if ((Test-Path -LiteralPath $raizInstancias) -and ((Get-Item -LiteralPath $raizInstancias -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'A pasta instancias nao pode ser um link.' }
& docker info --format '{{.OSType}}' | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Inicie o Docker Desktop no modo Linux.' }
New-Item -ItemType Directory -Path $pastaEmpresa -Force | Out-Null
$diretorioEmpresa = Get-Item -LiteralPath $pastaEmpresa
$aclEmpresa = $diretorioEmpresa.GetAccessControl([Security.AccessControl.AccessControlSections]::Access)
$aclEmpresa.SetAccessRuleProtection($true, $false)
foreach ($regraEmpresa in @($aclEmpresa.Access)) { $aclEmpresa.RemoveAccessRuleSpecific($regraEmpresa) }
foreach ($sidEmpresa in @([Security.Principal.WindowsIdentity]::GetCurrent().User.Value,'S-1-5-18','S-1-5-32-544')) {
    $regraEmpresa = New-Object Security.AccessControl.FileSystemAccessRule((New-Object Security.Principal.SecurityIdentifier($sidEmpresa)), 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
    $aclEmpresa.AddAccessRule($regraEmpresa)
}
$diretorioEmpresa.SetAccessControl($aclEmpresa)
foreach ($subpastaEmpresa in @('config','data')) { New-Item -ItemType Directory -Path (Join-Path $pastaEmpresa $subpastaEmpresa) | Out-Null }
function Valor-EnvEmpresa([string]$Valor) { return "'" + $Valor.Replace("'", "\'") + "'" }
$valoresEmpresa = [ordered]@{
    INVENTORY_PROJECT = 'inventory-' + $Identificador
    INVENTORY_IMAGE = 'inventory-app:local'
    INVENTORY_INSTANCE_ID = $Identificador
    INVENTORY_COMPANY_NAME = $Empresa
    INVENTORY_SERVER_IP = $IpServidor
    INVENTORY_DASHBOARD_PORT = [string]$PortaDashboard
    INVENTORY_API_PORT = [string]$PortaApi
    INVENTORY_AGENT_PORT = [string]$PortaAgentes
    INVENTORY_DATA_DIR = (Join-Path $pastaEmpresa 'data').Replace('\','/')
    INVENTORY_CONFIG_DIR = (Join-Path $pastaEmpresa 'config').Replace('\','/')
    INVENTORY_AD_SERVER = $ServidorAD
    INVENTORY_AD_DOMAIN = $DominioAD
}
$linhasEmpresa = foreach ($itemEmpresa in $valoresEmpresa.GetEnumerator()) { $itemEmpresa.Key + '=' + (Valor-EnvEmpresa $itemEmpresa.Value) }
$arquivoEnvEmpresa = Join-Path $pastaEmpresa '.env'
[IO.File]::WriteAllLines($arquivoEnvEmpresa, $linhasEmpresa, (New-Object Text.UTF8Encoding($false)))
$argsEmpresa = @('compose','--env-file',$arquivoEnvEmpresa,'-f',(Join-Path $projetoEmpresa 'compose.yaml'))
& docker @argsEmpresa config --quiet
if ($LASTEXITCODE -ne 0) { throw 'Configuracao Compose invalida.' }
& docker @argsEmpresa build inventory
if ($LASTEXITCODE -ne 0) { throw 'Build falhou. Pastas preservadas para diagnostico.' }
& docker @argsEmpresa --profile setup run --rm --no-deps preparar
if ($LASTEXITCODE -ne 0) { throw 'Inicializacao falhou. Confira as pastas desta instancia; nenhuma instalacao anterior foi alterada.' }
if ($Iniciar) {
    & docker @argsEmpresa up -d --no-build --wait --wait-timeout 90 inventory
    if ($LASTEXITCODE -ne 0) { throw 'Empresa preparada, mas o container nao iniciou. Confira IP e portas ocupadas.' }
}
Write-Output ('Instancia preparada: ' + $pastaEmpresa)
Write-Output ('Primeiro acesso (arquivo privado): ' + (Join-Path $pastaEmpresa 'config\primeiro-acesso.json'))
Write-Output ('Dashboard: http://127.0.0.1:' + $PortaDashboard)
Write-Output ('Agentes: http://' + $IpServidor + ':' + $PortaAgentes + '/api/inventarios')
