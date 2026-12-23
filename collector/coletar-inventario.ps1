
# Lanobrasil Inventory
# Coletor local com enderecos dos adaptadores ativos

function Obter-RedeInventario {
    param([object[]]$Interfaces)
    $adaptadores = @()
    $estado = 'coletado'
    try {
        if (!$PSBoundParameters.ContainsKey('Interfaces')) { $Interfaces = [Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() }
        foreach ($interface in $Interfaces) {
            try {
                if ($interface.OperationalStatus -ne [Net.NetworkInformation.OperationalStatus]::Up -or
                    $interface.NetworkInterfaceType -eq [Net.NetworkInformation.NetworkInterfaceType]::Loopback) { continue }
                $ipv4 = @(); $ipv6 = @()
                foreach ($unicast in $interface.GetIPProperties().UnicastAddresses) {
                    $ip = $unicast.Address
                    if ([Net.IPAddress]::IsLoopback($ip) -or $ip.Equals([Net.IPAddress]::Any) -or $ip.Equals([Net.IPAddress]::IPv6Any)) { continue }
                    if ($ip.AddressFamily -eq [Net.Sockets.AddressFamily]::InterNetwork) { $ipv4 += $ip.ToString() }
                    elseif ($ip.AddressFamily -eq [Net.Sockets.AddressFamily]::InterNetworkV6 -and !$ip.IsIPv6Multicast) { $ipv6 += $ip.ToString() }
                }
                if ($ipv4.Count -or $ipv6.Count) {
                    $mac = $null
                    try {
                        $bytesMac = $interface.GetPhysicalAddress().GetAddressBytes()
                        if ($bytesMac.Length -in @(6,8) -and @($bytesMac | Where-Object { $_ -ne 0 }).Count) {
                            $mac = ($bytesMac | ForEach-Object { $_.ToString('X2') }) -join ':'
                        }
                    } catch { $estado = 'parcial' }
                    $adaptadores += [PSCustomObject]@{ nome = $interface.Name; descricao = $interface.Description;
                        tipo = $interface.NetworkInterfaceType.ToString(); mac = $mac; ipv4 = @($ipv4 | Sort-Object -Unique); ipv6 = @($ipv6 | Sort-Object -Unique) }
                }
            } catch { $estado = 'parcial' }
        }
    } catch { $estado = 'indisponivel' }
    return [PSCustomObject]@{ estado = $estado; adaptadores = @($adaptadores | Sort-Object nome,descricao) }
}

# Permite testar somente a funcao de rede sem coletar hardware ou gravar arquivos.
if ($MyInvocation.InvocationName -eq '.') { return }

$ErrorActionPreference = "Stop"

try {
    Write-Host "Iniciando coleta de hardware..." -ForegroundColor Cyan

    # Informacoes do computador
    $computador = Get-CimInstance Win32_ComputerSystem
    $sistema = Get-CimInstance Win32_OperatingSystem
    $processador = @(Get-CimInstance Win32_Processor)
    $memorias = @(Get-CimInstance Win32_PhysicalMemory)
    $placaMae = Get-CimInstance Win32_BaseBoard
    $bios = Get-CimInstance Win32_BIOS
    $discos = @(Get-CimInstance Win32_DiskDrive)
    $unidades = @(Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3")

    # Calcular memoria RAM
    $totalRAM = ($memorias |
        Measure-Object -Property Capacity -Sum).Sum

    # Montar inventario
    $inventario = [PSCustomObject]@{
        computador = [PSCustomObject]@{
            nome = $env:COMPUTERNAME
            dominio = $computador.Domain
            fabricante = $computador.Manufacturer
            modelo = $computador.Model
        }

        sistema = [PSCustomObject]@{
            nome = $sistema.Caption
            versao = $sistema.Version
            arquitetura = $sistema.OSArchitecture
        }

        processadores = @(
            $processador | ForEach-Object {
                [PSCustomObject]@{
                    modelo = $_.Name.Trim()
                    nucleos = $_.NumberOfCores
                    threads = $_.NumberOfLogicalProcessors
                }
            }
        )

        memoria = [PSCustomObject]@{
            totalGB = [math]::Round($totalRAM / 1GB, 2)
            modulos = @(
                $memorias | ForEach-Object {
                    [PSCustomObject]@{
                        capacidadeGB = [math]::Round($_.Capacity / 1GB, 2)
                        fabricante = $_.Manufacturer
                        velocidadeMHz = $_.Speed
                        tipoSMBIOS = $_.SMBIOSMemoryType
                    }
                }
            )
        }

        discos = @(
            $discos | ForEach-Object {
                [PSCustomObject]@{
                    modelo = $_.Model
                    tamanhoGB = [math]::Round($_.Size / 1GB, 2)
                    interface = $_.InterfaceType
                    serial = $_.SerialNumber
                }
            }
        )

        unidades = @(
            $unidades | ForEach-Object {
                [PSCustomObject]@{
                    letra = $_.DeviceID
                    totalGB = [math]::Round($_.Size / 1GB, 2)
                    livreGB = [math]::Round($_.FreeSpace / 1GB, 2)
                }
            }
        )

        placaMae = [PSCustomObject]@{
            fabricante = $placaMae.Manufacturer
            modelo = $placaMae.Product
        }

        bios = [PSCustomObject]@{
            versao = $bios.SMBIOSBIOSVersion
            serial = $bios.SerialNumber
        }

        rede = Obter-RedeInventario

        coletadoEm = (Get-Date).ToString("o")
    }

    # Pasta de destino
    $pasta = Join-Path (Split-Path $PSScriptRoot -Parent) "data"

    if (!(Test-Path $pasta)) {
        New-Item -ItemType Directory -Path $pasta -Force | Out-Null
    }

    # Exportar JSON
    $arquivo = Join-Path $pasta "$($env:COMPUTERNAME).json"

    $inventario |
        ConvertTo-Json -Depth 8 |
        Set-Content -Path $arquivo -Encoding UTF8

    Write-Host "Coleta concluida!" -ForegroundColor Green
    Write-Host "Arquivo: $arquivo"

}
catch {
    throw 'Falha na coleta de hardware; nenhum inventario novo foi gerado.'
}
