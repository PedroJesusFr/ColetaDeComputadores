param()
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'instalacao-comum.ps1')
Exigir-Administrador
$destino = Obter-DestinoAgente
$marcador = Join-Path $destino 'installation.json'
if (!(Test-Path -LiteralPath $marcador)) { throw 'Instalacao nao reconhecida; nenhuma remocao realizada.' }
$instalado = Get-Content -LiteralPath $marcador -Raw | ConvertFrom-Json
if ($instalado.computador -ine $env:COMPUTERNAME) { throw 'Instalacao pertence a outro computador.' }
$resolvido = (Resolve-Path -LiteralPath $destino).Path.TrimEnd('\')
if ($resolvido -ine [IO.Path]::GetFullPath($destino).TrimEnd('\')) { throw 'Destino invalido para remocao.' }
$itens = @((Get-Item -LiteralPath $destino)) + @(Get-ChildItem -LiteralPath $destino -Recurse -Force)
foreach ($item in $itens) {
    if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
        ($item.FullName -ine $resolvido -and !$item.FullName.StartsWith($resolvido + '\', [StringComparison]::OrdinalIgnoreCase))) { throw 'Link ou caminho fora da instalacao; remocao interrompida.' }
}
foreach ($nome in @('Lanobrasil Inventory - Coleta','Lanobrasil Inventory - Reenvio','Lanobrasil Inventory - Solicitacoes','Lanobrasil Inventory - Atualizacao')) {
    $tarefa = Get-ScheduledTask -TaskName $nome -ErrorAction SilentlyContinue
    if ($tarefa -and $tarefa.Actions.Arguments -notlike ('*' + $destino + '\collector\executar-agente.ps1*') -and !($nome -eq 'Lanobrasil Inventory - Solicitacoes' -and $tarefa.Actions.Arguments -like ('*' + $destino + '\collector\escutar-agente.ps1*')) -and !($nome -eq 'Lanobrasil Inventory - Atualizacao' -and $tarefa.Actions.Arguments -like ('*' + $destino + '\bootstrap\bootstrap-atualizacao.ps1*'))) { throw 'Tarefa nao pertence a esta instalacao.' }
}
foreach ($nome in @('Lanobrasil Inventory - Coleta','Lanobrasil Inventory - Reenvio','Lanobrasil Inventory - Solicitacoes','Lanobrasil Inventory - Atualizacao')) {
    if (Get-ScheduledTask -TaskName $nome -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName $nome -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $nome -Confirm:$false
    }
}
Remove-Item -LiteralPath $resolvido -Recurse -Force
Write-Output 'Agente removido. Revogue a credencial deste computador no servidor; o historico central foi preservado.'
