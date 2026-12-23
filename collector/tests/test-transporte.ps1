$ErrorActionPreference = 'Stop'
. (Join-Path (Split-Path $PSScriptRoot -Parent) 'transporte-agente.ps1')
$total = 0
if (!(Validar-EnderecoInventario 'http://127.0.0.1:8000/api/inventarios')) { throw 'HTTP local deveria ser preservado' }
$total++
foreach ($endereco in @('http://TI.lanobrasil.local:8001/api/inventarios', 'http://192.168.0.109:8001/api/inventarios')) {
    if (!(Validar-EnderecoInventario $endereco)) { throw 'HTTP valido deveria ser aceito' }
    $total++
}
foreach ($endereco in @(
    'https://TI.lanobrasil.local:8443/api/inventarios',
    'file:///api/inventarios',
    'https://usuario:senha@TI.lanobrasil.local/api/inventarios',
    'https://TI.lanobrasil.local/api/inventarios?chave=teste',
    'https://TI.lanobrasil.local/api/inventarios#fragmento',
    'https://TI.lanobrasil.local/outra-rota',
    'ftp://TI.lanobrasil.local/api/inventarios',
    'nao-e-uma-url'
)) {
    $rejeitado = $false
    try { Validar-EnderecoInventario $endereco | Out-Null } catch { $rejeitado = $true }
    if (!$rejeitado) { throw 'Endereco invalido nao foi rejeitado' }
    $total++
}
Write-Output "$total verificacoes de transporte aprovadas; nenhuma conexao realizada."
