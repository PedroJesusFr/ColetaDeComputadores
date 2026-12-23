[CmdletBinding(SupportsShouldProcess)]
param([switch]$Aplicar)
$ErrorActionPreference = 'Stop'
$raiz = Split-Path $PSScriptRoot -Parent
$ip = '192.168.0.109'
$subrede = '192.168.0.0/24'
$regra = 'LanobrasilInventory-Agent-HTTP-LAN'
$servidorPath = Join-Path $raiz 'config\server-settings.json'
$agentePath = Join-Path $raiz 'config\agent-settings.json'
Write-Output "Plano: agentes em http://${ip}:8001; entrada TCP 8001 somente de $subrede nos perfis Dominio/Privado. Dashboard continua em 127.0.0.1:8000."
$apiLocal = @(Get-NetTCPConnection -LocalAddress '127.0.0.1' -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue)
if ($apiLocal.Count -ne 1) { throw 'Nao foi possivel identificar com seguranca o processo do inventario na porta 8000.' }
$processoInventario = $apiLocal[0].OwningProcess
$conflitos = @(Get-NetTCPConnection -LocalPort 8001 -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.OwningProcess -ne $processoInventario })
if ($conflitos.Count) { throw 'Porta 8001 ocupada por outro processo. Nenhuma alteracao foi realizada; escolha outra porta antes de continuar.' }
Write-Output 'Verificacao concluida: a porta 8001 nao pertence a outro servico. Nenhum container Docker sera alterado ou reiniciado.'
if (!$Aplicar -or !$PSCmdlet.ShouldProcess($ip, 'Publicar entrada assinada dos agentes e criar regra TCP 8001 limitada a LAN')) { return }
. (Join-Path $raiz 'collector\instalacao-comum.ps1')
Exigir-Administrador
if (!(Get-NetIPAddress -AddressFamily IPv4 -IPAddress $ip -ErrorAction SilentlyContinue)) { throw 'IP esperado nao pertence a este servidor.' }
if (Get-NetFirewallRule -Name $regra -ErrorAction SilentlyContinue) { throw 'A regra ja existe; revise a configuracao antes de aplicar novamente.' }
$servidorOriginal = [IO.File]::ReadAllBytes($servidorPath)
$agenteOriginal = [IO.File]::ReadAllBytes($agentePath)
$data = Get-Date -Format 'yyyyMMdd-HHmmss-ffff'
Copy-Item -LiteralPath $servidorPath -Destination ($servidorPath + '.before-lan-' + $data)
Copy-Item -LiteralPath $agentePath -Destination ($agentePath + '.before-lan-' + $data)
$criada = $false
try {
    New-NetFirewallRule -Name $regra -DisplayName 'Lanobrasil Inventory - Agentes HTTP LAN' `
        -Direction Inbound -Action Allow -Enabled True -Protocol TCP -LocalPort 8001 `
        -LocalAddress $ip -RemoteAddress $subrede -Profile Domain,Private | Out-Null
    $criada = $true
    $config = [Text.Encoding]::UTF8.GetString($servidorOriginal) | ConvertFrom-Json
    $config.httpAgentes.host = $ip
    $config | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $servidorPath -Encoding UTF8
    $configAgente = [Text.Encoding]::UTF8.GetString($agenteOriginal) | ConvertFrom-Json
    $configAgente.servidor.url = "http://${ip}:8001/api/inventarios"
    $configAgente | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $agentePath -Encoding UTF8
    Stop-ScheduledTask -TaskName 'Lanobrasil Inventory Server'
    $limite = (Get-Date).AddSeconds(12)
    do {
        $ouvintes = @(Get-NetTCPConnection -LocalPort 8000,8001 -State Listen -ErrorAction SilentlyContinue)
        if (!$ouvintes.Count) { break }
        Start-Sleep -Milliseconds 300
    } while ((Get-Date) -lt $limite)
    if ($ouvintes.Count) { throw 'Servidor antigo nao liberou as portas.' }
    Start-ScheduledTask -TaskName 'Lanobrasil Inventory Server'
    $online = $false
    for ($i = 0; $i -lt 15; $i++) {
        try {
            $saude = Invoke-RestMethod "http://${ip}:8001/health" -TimeoutSec 2
            if ($saude.transporte -eq 'http-assinado-v1') { $online = $true; break }
        } catch { Start-Sleep -Milliseconds 400 }
    }
    if (!$online) { throw 'Entrada dos agentes nao respondeu apos o reinicio.' }
    Invoke-RestMethod 'http://127.0.0.1:8000/' -TimeoutSec 3 | Out-Null
    Write-Output 'Entrada HTTP assinada publicada na LAN. Ainda e necessario testar a partir de outra estacao.'
} catch {
    [IO.File]::WriteAllBytes($servidorPath, $servidorOriginal)
    [IO.File]::WriteAllBytes($agentePath, $agenteOriginal)
    if ($criada) { Remove-NetFirewallRule -Name $regra -ErrorAction SilentlyContinue }
    Stop-ScheduledTask -TaskName 'Lanobrasil Inventory Server' -ErrorAction SilentlyContinue
    $limiteReversao = (Get-Date).AddSeconds(12)
    do {
        $ocupadas = @(Get-NetTCPConnection -LocalPort 8000,8001 -State Listen -ErrorAction SilentlyContinue)
        if (!$ocupadas.Count) { break }
        Start-Sleep -Milliseconds 300
    } while ((Get-Date) -lt $limiteReversao)
    if ($ocupadas.Count) { throw 'Configuracoes restauradas; o processo antigo ainda ocupa as portas. Reinicie a tarefa manualmente apos conferir os logs.' }
    Start-ScheduledTask -TaskName 'Lanobrasil Inventory Server' -ErrorAction SilentlyContinue
    throw 'Aplicacao da rede falhou; configuracoes anteriores restauradas. Confira o servidor e os logs.'
}
