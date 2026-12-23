$ErrorActionPreference = 'Stop'
. (Join-Path (Split-Path $PSScriptRoot -Parent) 'coletar-inventario.ps1')
$totalRede = 0
function Verificar-Rede($Condicao) { if (!$Condicao) { throw 'Verificacao de coleta de rede falhou.' }; $script:totalRede++ }
function Novo-AdaptadorTeste([string]$Nome, [string]$Tipo, [string]$Estado, [string[]]$IPs, [bool]$Falhar = $false) {
    $a = [PSCustomObject]@{ Name=$Nome; Description='Adaptador ficticio';
        NetworkInterfaceType=[Net.NetworkInformation.NetworkInterfaceType]$Tipo;
        OperationalStatus=[Net.NetworkInformation.OperationalStatus]$Estado; TestIPs=$IPs; Falhar=$Falhar; TestMac='020000000001'; FalharMac=$false }
    $a | Add-Member -MemberType ScriptMethod -Name GetIPProperties -Value {
        if ($this.Falhar) { throw 'Falha simulada' }
        [PSCustomObject]@{ UnicastAddresses=@($this.TestIPs | ForEach-Object { [PSCustomObject]@{ Address=[Net.IPAddress]::Parse($_) } }) }
    }
    $a | Add-Member -MemberType ScriptMethod -Name GetPhysicalAddress -Value {
        if ($this.FalharMac) { throw 'MAC indisponivel simulado' }
        return [Net.NetworkInformation.PhysicalAddress]::Parse($this.TestMac)
    }
    return $a
}
$ethernet = Novo-AdaptadorTeste 'Ethernet' 'Ethernet' 'Up' @('192.0.2.15','192.0.2.15','2001:db8::1','127.0.0.1','0.0.0.0','::','::1')
$wifi = Novo-AdaptadorTeste 'Wi-Fi' 'Wireless80211' 'Up' @('192.0.2.16')
$inativo = Novo-AdaptadorTeste 'Sem cabo' 'Ethernet' 'Down' @('192.0.2.17')
$loop = Novo-AdaptadorTeste 'Loopback' 'Loopback' 'Up' @('127.0.0.1')
$rede = Obter-RedeInventario -Interfaces @($ethernet,$wifi,$inativo,$loop)
Verificar-Rede ($rede.estado -eq 'coletado')
Verificar-Rede ($rede.adaptadores.Count -eq 2)
Verificar-Rede ($rede.adaptadores[0].ipv4.Count -eq 1 -and $rede.adaptadores[0].ipv4[0] -eq '192.0.2.15')
Verificar-Rede ($rede.adaptadores[0].ipv6.Count -eq 1 -and $rede.adaptadores[0].ipv6[0] -eq '2001:db8::1')
Verificar-Rede ($rede.adaptadores[1].tipo -eq 'Wireless80211')
Verificar-Rede ($rede.adaptadores[0].mac -ceq '02:00:00:00:00:01')
$json = $rede | ConvertTo-Json -Depth 8 | ConvertFrom-Json
Verificar-Rede ($json.adaptadores -is [array] -and $json.adaptadores[0].ipv4 -is [array])
$vazio = Obter-RedeInventario -Interfaces @()
Verificar-Rede ($vazio.estado -eq 'coletado' -and $vazio.adaptadores.Count -eq 0)
$falha = Novo-AdaptadorTeste 'Falha' 'Ethernet' 'Up' @() $true
$parcial = Obter-RedeInventario -Interfaces @($falha,$ethernet)
Verificar-Rede ($parcial.estado -eq 'parcial' -and $parcial.adaptadores.Count -eq 1)
$ipv6 = Novo-AdaptadorTeste 'Tunel' 'Tunnel' 'Up' @('fe80::1%7')
$somente6 = Obter-RedeInventario -Interfaces @($ipv6)
Verificar-Rede ($somente6.adaptadores[0].ipv4.Count -eq 0 -and $somente6.adaptadores[0].ipv6[0] -eq 'fe80::1%7')
$wifi.TestMac = ''
Verificar-Rede ($null -eq (Obter-RedeInventario -Interfaces @($wifi)).adaptadores[0].mac)
$wifi.TestMac = '000000000000'
Verificar-Rede ($null -eq (Obter-RedeInventario -Interfaces @($wifi)).adaptadores[0].mac)
$ethernet.FalharMac = $true
$semMac = Obter-RedeInventario -Interfaces @($ethernet)
Verificar-Rede ($semMac.estado -eq 'parcial' -and $semMac.adaptadores.Count -eq 1 -and $semMac.adaptadores[0].ipv4.Count -eq 1 -and $null -eq $semMac.adaptadores[0].mac)
$local = Obter-RedeInventario
Verificar-Rede ($local.estado -in @('coletado','parcial','indisponivel'))
Write-Output ("Rede: $totalRede verificacoes aprovadas. Nenhuma coleta de hardware, gravacao de inventario ou envio executado.")
