param([switch]$ValidarSomente, [switch]$AtualizarCredencial)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'instalacao-comum.ps1')
$origem = Split-Path $PSScriptRoot -Parent
$id = Validar-PacoteAgente -Raiz $origem
$destino = Obter-DestinoAgente
$arquivos = @('coletar-inventario.ps1', 'enviar-inventario.ps1', 'autenticacao-agente.ps1',
    'assinatura-agente.ps1', 'transporte-agente.ps1', 'fila-agente.ps1', 'executar-agente.ps1',
    'instalacao-comum.ps1', 'desinstalar-agente.ps1', 'solicitacoes-agente.ps1', 'escutar-agente.ps1', 'atualizacao-agente.ps1')
foreach ($nome in $arquivos) {
    if (!(Test-Path -LiteralPath (Join-Path $PSScriptRoot $nome) -PathType Leaf)) { throw 'Pacote incompleto.' }
}
$arquivoBootstrap = Join-Path $PSScriptRoot 'bootstrap-atualizacao.ps1'
if (!(Test-Path -LiteralPath $arquivoBootstrap -PathType Leaf)) { throw 'Pacote sem bootstrap.' }
$meta = Get-Content -LiteralPath (Join-Path $origem 'PACOTE.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ($meta.versao -ne 4 -or $meta.versaoCodigo -lt 4) { throw 'Metadados do pacote invalidos.' }
if ($ValidarSomente) {
    Write-Output "Pacote valido para $env:COMPUTERNAME. Destino: $destino. Nenhuma alteracao realizada."
    exit 0
}
Exigir-Administrador
if (Get-ScheduledTask -TaskName 'Lanobrasil Inventory Agent.' -ErrorAction SilentlyContinue) { throw 'Existe um agente legado neste computador. A instalacao atual foi preservada.' }
$marcador = Join-Path $destino 'installation.json'
if ((Test-Path -LiteralPath $destino) -and !(Test-Path -LiteralPath $marcador)) { throw 'Pasta de destino nao reconhecida; arquivos preservados.' }
if (Test-Path -LiteralPath $marcador) {
    $instalado = Get-Content -LiteralPath $marcador -Raw | ConvertFrom-Json
    if ($instalado.computador -ine $env:COMPUTERNAME -or ($instalado.agenteId -cne $id -and !$AtualizarCredencial)) { throw 'Credencial diferente; confirme a rotacao com -AtualizarCredencial.' }
    if ($instalado.versaoCodigo -gt $meta.versaoCodigo) { throw 'O pacote e anterior ao codigo ja instalado.' }
}
foreach ($nome in @('Lanobrasil Inventory - Coleta', 'Lanobrasil Inventory - Reenvio', 'Lanobrasil Inventory - Solicitacoes')) {
    $existente = Get-ScheduledTask -TaskName $nome -ErrorAction SilentlyContinue
    $runnerReconhecido = $existente -and ($existente.Actions.Arguments -like ('*' + $destino + '\collector\executar-agente.ps1*') -or ($nome -eq 'Lanobrasil Inventory - Solicitacoes' -and $existente.Actions.Arguments -like ('*' + $destino + '\collector\escutar-agente.ps1*')))
    if ($existente -and (!(Test-Path -LiteralPath $marcador) -or !$runnerReconhecido)) { throw 'Tarefa existente nao pertence a esta instalacao.' }
    if ($existente -and $existente.State -eq 'Running' -and $nome -ne 'Lanobrasil Inventory - Solicitacoes') { throw 'Aguarde o agente terminar antes de atualizar.' }
}
$tarefaAtualizador = Get-ScheduledTask -TaskName 'Lanobrasil Inventory - Atualizacao' -ErrorAction SilentlyContinue
if ($tarefaAtualizador) {
    if (!(Test-Path -LiteralPath $marcador) -or $tarefaAtualizador.Actions.Arguments -notlike ('*"' + $destino + '\bootstrap\bootstrap-atualizacao.ps1"*')) { throw 'Tarefa de atualizacao nao pertence ao agente.' }
    if ($tarefaAtualizador.State -eq 'Running') { throw 'Aguarde a atualizacao em andamento terminar.' }
}
$pedidoPendente = Join-Path $destino 'data\atualizacoes\pendente.json'
if (Test-Path -LiteralPath $pedidoPendente) {
    if (!(Get-Content -LiteralPath $pedidoPendente -Raw -Encoding UTF8 | ConvertFrom-Json).confirmado) { throw 'Aguarde a recuperacao ou confirmacao da atualizacao anterior.' }
}
# A escuta e continua; interrompe apenas ela antes de substituir seus arquivos.
if (Get-ScheduledTask -TaskName 'Lanobrasil Inventory - Solicitacoes' -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName 'Lanobrasil Inventory - Solicitacoes'
}
New-Item -ItemType Directory -Path $destino -Force | Out-Null
if ((Get-Item -LiteralPath $destino).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Destino nao pode ser um link.' }
Set-Acl -LiteralPath $destino -AclObject (Novo-AclAgente)
foreach ($pasta in @('collector','config','data','logs','bootstrap')) { New-Item -ItemType Directory -Path (Join-Path $destino $pasta) -Force | Out-Null }
foreach ($nome in $arquivos) { Copy-Item -LiteralPath (Join-Path $PSScriptRoot $nome) -Destination (Join-Path $destino ('collector\' + $nome)) -Force }
foreach ($nome in @('agent-credentials.json','agent-settings.json')) { Copy-Item -LiteralPath (Join-Path $origem ('config\' + $nome)) -Destination (Join-Path $destino ('config\' + $nome)) -Force }
Copy-Item -LiteralPath $arquivoBootstrap -Destination (Join-Path $destino 'bootstrap\bootstrap-atualizacao.ps1') -Force
foreach ($nome in @('autenticacao-agente.ps1','transporte-agente.ps1','assinatura-agente.ps1','solicitacoes-agente.ps1')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $nome) -Destination (Join-Path $destino ('bootstrap\' + $nome)) -Force
}
@{ versao = 4; versaoCodigo = [int]$meta.versaoCodigo; computador = $env:COMPUTERNAME; agenteId = $id } | ConvertTo-Json | Set-Content -LiteralPath $marcador -Encoding UTF8
foreach ($plano in @(Novas-TarefasAgente -Destino $destino)) {
    Register-ScheduledTask -TaskName $plano.Nome -InputObject $plano.Tarefa -Force | Out-Null
}
Start-ScheduledTask -TaskName 'Lanobrasil Inventory - Coleta'
Start-ScheduledTask -TaskName 'Lanobrasil Inventory - Solicitacoes'
Write-Output 'Agente instalado. Escuta em segundo plano iniciada e configurada junto do Windows, sem login. Coleta inicial solicitada; confirme no dashboard.'
