
param(
    [string]$ServidorAD = '',
    [string]$Dominio = '',
    [string]$ArquivoConfiguracao = (Join-Path (Split-Path $PSScriptRoot -Parent) 'config\server-settings.json'),
    [string]$ArquivoSaida = (Join-Path (Split-Path $PSScriptRoot -Parent) 'data\computadores-ad.json')
)
# Inventario
# Descoberta de computadores via Active Directory
# Versao 0.1

$ErrorActionPreference = "Stop"

if (Test-Path -LiteralPath $ArquivoConfiguracao) {
    $configAD = (Get-Content -LiteralPath $ArquivoConfiguracao -Raw -Encoding UTF8 | ConvertFrom-Json).activeDirectory
    if ($configAD -and !$ServidorAD -and !$configAD.habilitado) { throw 'Descoberta AD desabilitada nesta empresa. Informe -ServidorAD para habilitar uma consulta explicita.' }
    if (!$ServidorAD -and $configAD) { $ServidorAD = $configAD.servidor }
    if (!$Dominio -and $configAD) { $Dominio = $configAD.dominio }
}
# Compatibilidade com a instalacao original, cuja configuracao antecede o campo AD.
if (!$ServidorAD) { $ServidorAD = 'VMDC01.lanobrasil.local' }

try {
    Import-Module ActiveDirectory -ErrorAction Stop

    Write-Host "Inventario - Descoberta AD" -ForegroundColor Cyan

    # Solicitar credenciais autorizadas do dominio
    $cred = Get-Credential -Message "Credenciais de leitura do Active Directory"

    if ($null -eq $cred) {
        throw "Nenhuma credencial informada."
    }
    if (!$Dominio) { $Dominio = (Get-ADDomain -Server $ServidorAD -Credential $cred).DNSRoot }

    # Consultar computadores no dominio
    $computadoresAD = @(
        Get-ADComputer -Filter * `
            -Server $servidorAD `
            -Credential $cred `
            -Properties OperatingSystem, LastLogonDate, Enabled |
        Sort-Object Name
    )

    # Preparar registros
    $computadores = @(
        foreach ($pc in $computadoresAD) {

            $tipo = if ($pc.OperatingSystem -match "Server") {
                "Servidor"
            } else {
                "Estacao"
            }

            [PSCustomObject]@{
                nome = $pc.Name
                sistema = $pc.OperatingSystem
                tipo = $tipo
                habilitadoAD = $pc.Enabled
                ultimoLogon = if ($pc.LastLogonDate) {
                    $pc.LastLogonDate.ToString("o")
                } else {
                    $null
                }
            }
        }
    )

    # Criar pasta de resultados
    $pasta = Split-Path ([IO.Path]::GetFullPath($ArquivoSaida)) -Parent

    if (!(Test-Path $pasta)) {
        New-Item -ItemType Directory -Path $pasta -Force | Out-Null
    }

    $arquivo = [IO.Path]::GetFullPath($ArquivoSaida)

    $resultado = [PSCustomObject]@{
        dominio = $Dominio
        dataConsulta = (Get-Date).ToString("o")
        total = $computadores.Count
        computadores = $computadores
    }

    # Salvar JSON
    $resultado |
        ConvertTo-Json -Depth 6 |
        Set-Content -Path $arquivo -Encoding UTF8

    Write-Host ""
    Write-Host "Descoberta concluida!" -ForegroundColor Green
    Write-Host "Computadores encontrados: $($computadores.Count)"
    Write-Host "Arquivo salvo em: $arquivo"

    $computadores |
        Format-Table nome, tipo, sistema, habilitadoAD -AutoSize
}
catch {
    Write-Host "Erro: $($_.Exception.Message)" -ForegroundColor Red
}
