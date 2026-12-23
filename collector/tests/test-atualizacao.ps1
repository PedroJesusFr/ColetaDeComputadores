$ErrorActionPreference = 'Stop'
$fonte = Split-Path $PSScriptRoot -Parent
. (Join-Path $fonte 'bootstrap-atualizacao.ps1')
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$temp = Join-Path ([IO.Path]::GetTempPath()) ('lano-upgrade-' + [Guid]::NewGuid().ToString('N'))
$script:total = 0
function Verificar($Valor) { if (!$Valor) { throw ('Teste de atualizacao falhou, verificacao ' + ($script:total + 1) + ', linha ' + (Get-PSCallStack)[1].ScriptLineNumber) }; $script:total++ }
$nomes = @('coletar-inventario.ps1','enviar-inventario.ps1','autenticacao-agente.ps1','assinatura-agente.ps1',
    'transporte-agente.ps1','fila-agente.ps1','executar-agente.ps1','instalacao-comum.ps1','desinstalar-agente.ps1',
    'solicitacoes-agente.ps1','escutar-agente.ps1','atualizacao-agente.ps1')

function Criar-ZipTeste {
    param([string]$Caminho, [string]$Modo = 'valido')
    $sha = [Security.Cryptography.SHA256]::Create()
    $hashes = @{}; $conteudos = @{}
    try {
        foreach ($nome in $nomes) {
            $bytes = [Text.Encoding]::UTF8.GetBytes('# Nova versao de ' + $nome)
            if ($Modo -eq 'sintaxe' -and $nome -eq $nomes[0]) { $bytes = [Text.Encoding]::UTF8.GetBytes('function Incompleta {') }
            $conteudos[$nome] = $bytes
            $hashes[$nome] = [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-','').ToLowerInvariant()
        }
    } finally { $sha.Dispose() }
    if ($Modo -eq 'hash') { $hashes[$nomes[0]] = '0' * 64 }
    $zip = [IO.Compression.ZipFile]::Open($Caminho, [IO.Compression.ZipArchiveMode]::Create)
    try {
        $manifesto = [Text.Encoding]::UTF8.GetBytes((@{ protocolo = 4; versao = 5; arquivos = $hashes } | ConvertTo-Json -Depth 5 -Compress))
        $conteudos['manifesto.json'] = $manifesto
        foreach ($nome in @($conteudos.Keys)) {
            $saida = if ($Modo -eq 'traversal' -and $nome -eq $nomes[0]) { '../config/agent-credentials.json' } else { $nome }
            $entrada = $zip.CreateEntry($saida)
            $stream = $entrada.Open()
            try { $stream.Write($conteudos[$nome],0,$conteudos[$nome].Length) } finally { $stream.Dispose() }
        }
    } finally { $zip.Dispose() }
    return (Get-FileHash -LiteralPath $Caminho -Algorithm SHA256).Hash.ToLowerInvariant()
}

# Simula apenas o Agendador. Nenhuma tarefa do Windows e registrada ou alterada.
function Get-ScheduledTask {
    param($TaskName)
    $script = if ($TaskName -eq 'Lanobrasil Inventory - Solicitacoes') { 'escutar-agente.ps1' } else { 'executar-agente.ps1' }
    return [PSCustomObject]@{ Actions = @([PSCustomObject]@{ Arguments = '-File "' + (Join-Path $script:raiz ('collector\' + $script)) + '"' });
        Principal = [PSCustomObject]@{ UserId = $script:usuarioSistemaTeste }; State = $(if ($TaskName -eq 'Lanobrasil Inventory - Solicitacoes') { 'Running' } else { 'Ready' }); Settings = [PSCustomObject]@{ Enabled = $script:habilitadas[$TaskName] } }
}
function Disable-ScheduledTask { param($TaskName); $script:habilitadas[$TaskName] = $false }
function Enable-ScheduledTask { param($TaskName); $script:habilitadas[$TaskName] = $true }
function Stop-ScheduledTask { param($TaskName) }
function Start-ScheduledTask { param($TaskName) }
function Esperar-SaudeAtualizacao { param($Raiz,$Pedido); if (!$script:saudavel) { throw 'Saude simulada falhou' } }
function Enviar-ResultadoAtualizacao {
    param($Raiz,$Pedido)
    if ($script:semRede) { throw 'Confirmacao simulada indisponivel' }
    $script:resultado = $Pedido.estado
}

function Preparar-InstalacaoTeste {
    param([string]$Nome)
    $script:raiz = Join-Path $temp $Nome
    foreach ($pasta in @('collector','config','data\pendentes','data\atualizacoes')) { New-Item -ItemType Directory -Path (Join-Path $script:raiz $pasta) -Force | Out-Null }
    [IO.File]::WriteAllText((Join-Path $script:raiz 'collector\original.txt'), 'codigo anterior')
    [IO.File]::WriteAllText((Join-Path $script:raiz 'config\agent-credentials.json'), 'credencial preservada')
    [IO.File]::WriteAllText((Join-Path $script:raiz 'data\pendentes\inventario.json'), 'inventario preservado')
    Gravar-EstadoAtualizacao (Join-Path $script:raiz 'installation.json') @{ versao = 4; versaoCodigo = 4; computador = $env:COMPUTERNAME; agenteId = ('a' * 32) }
    $script:id = [Guid]::NewGuid().ToString('N')
    $job = Join-Path $script:raiz ('data\atualizacoes\' + $script:id)
    New-Item -ItemType Directory -Path $job | Out-Null
    $hash = Criar-ZipTeste (Join-Path $job 'pacote.zip')
    Gravar-EstadoAtualizacao (Join-Path $script:raiz 'data\atualizacoes\pendente.json') @{
        id = $script:id; versao = 5; sha256 = $hash; estado = 'preparado'; confirmado = $false;
        criadoEm = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    }
    $script:habilitadas = @{ 'Lanobrasil Inventory - Coleta' = $true; 'Lanobrasil Inventory - Reenvio' = $false; 'Lanobrasil Inventory - Solicitacoes' = $true }
    $script:semRede = $false; $script:saudavel = $true; $script:resultado = ''; $script:usuarioSistemaTeste = 'SYSTEM'
    return $job
}

try {
    New-Item -ItemType Directory -Path $temp | Out-Null
    $sistemaLocalizado = (New-Object Security.Principal.SecurityIdentifier('S-1-5-18')).Translate([Security.Principal.NTAccount]).Value
    Verificar (Testar-PrincipalSistema $sistemaLocalizado)
    Verificar (!(Testar-PrincipalSistema ([Security.Principal.WindowsIdentity]::GetCurrent().Name)))
    $job = Preparar-InstalacaoTeste 'sistema-localizado'
    $script:usuarioSistemaTeste = $sistemaLocalizado
    Invoke-AtualizacaoAgente $script:raiz
    Verificar ($script:resultado -eq 'concluido')
    $hash = Criar-ZipTeste (Join-Path $temp 'valido.zip')
    Expandir-PacoteAtualizacao $temp (Join-Path $temp 'valido.zip') (Join-Path $temp 'expandido') 5 $hash
    Verificar (@(Get-ChildItem -LiteralPath (Join-Path $temp 'expandido')).Count -eq 12)
    foreach ($modo in @('traversal','hash','sintaxe')) {
        $arquivo = Join-Path $temp ($modo + '.zip')
        $hashRuim = Criar-ZipTeste $arquivo $modo
        $falhou = $false
        try { Expandir-PacoteAtualizacao $temp $arquivo (Join-Path $temp ('invalido-' + $modo)) 5 $hashRuim } catch { $falhou = $true }
        Verificar $falhou
        Verificar (!(Test-Path -LiteralPath (Join-Path $temp ('invalido-' + $modo))))
    }
    $falhou = $false
    try { Expandir-PacoteAtualizacao $temp (Join-Path $temp 'valido.zip') (Join-Path $temp 'hash-externo') 5 ('0' * 64) } catch { $falhou = $true }
    Verificar $falhou
    $falhou = $false
    try { Confirmar-CaminhoAtualizacao $temp (Join-Path $temp '..\fora') | Out-Null } catch { $falhou = $true }
    Verificar $falhou

    $job = Preparar-InstalacaoTeste 'sucesso'
    Invoke-AtualizacaoAgente $script:raiz
    Verificar ($script:resultado -eq 'concluido')
    Verificar ((Get-Content -LiteralPath (Join-Path $script:raiz 'installation.json') -Raw | ConvertFrom-Json).versaoCodigo -eq 5)
    Verificar (Test-Path -LiteralPath (Join-Path $job 'collector-anterior\original.txt'))
    Verificar (!(Test-Path -LiteralPath (Join-Path $script:raiz 'collector\original.txt')))
    Verificar ((Get-Content -LiteralPath (Join-Path $script:raiz 'config\agent-credentials.json') -Raw) -ceq 'credencial preservada')
    Verificar ((Get-Content -LiteralPath (Join-Path $script:raiz 'data\pendentes\inventario.json') -Raw) -ceq 'inventario preservado')
    Verificar (!$script:habilitadas['Lanobrasil Inventory - Reenvio'])

    $job = Preparar-InstalacaoTeste 'rollback'
    $script:saudavel = $false
    Invoke-AtualizacaoAgente $script:raiz
    Verificar ($script:resultado -eq 'falhou')
    Verificar ((Get-Content -LiteralPath (Join-Path $script:raiz 'installation.json') -Raw | ConvertFrom-Json).versaoCodigo -eq 4)
    Verificar (Test-Path -LiteralPath (Join-Path $script:raiz 'collector\original.txt'))
    Verificar (!$script:habilitadas['Lanobrasil Inventory - Reenvio'])

    $job = Preparar-InstalacaoTeste 'confirmacao'
    $script:semRede = $true
    $falhou = $false
    try { Invoke-AtualizacaoAgente $script:raiz } catch { $falhou = $true }
    Verificar $falhou
    Verificar ((Get-Content -LiteralPath (Join-Path $script:raiz 'installation.json') -Raw | ConvertFrom-Json).versaoCodigo -eq 5)
    Verificar (!(Get-Content -LiteralPath (Join-Path $script:raiz 'data\atualizacoes\pendente.json') -Raw | ConvertFrom-Json).confirmado)
    # Recupera tarefas desabilitadas mesmo se a queda ocorreu apos o commit local.
    $script:habilitadas['Lanobrasil Inventory - Coleta'] = $false
    $script:habilitadas['Lanobrasil Inventory - Solicitacoes'] = $false
    $script:semRede = $false
    Invoke-AtualizacaoAgente $script:raiz
    Verificar ((Get-Content -LiteralPath (Join-Path $script:raiz 'data\atualizacoes\pendente.json') -Raw | ConvertFrom-Json).confirmado)
    Verificar ($script:resultado -eq 'concluido')
    Verificar $script:habilitadas['Lanobrasil Inventory - Coleta']
    Verificar $script:habilitadas['Lanobrasil Inventory - Solicitacoes']
    Verificar (!$script:habilitadas['Lanobrasil Inventory - Reenvio'])

    $job = Preparar-InstalacaoTeste 'interrompido'
    $arquivo = Join-Path $script:raiz 'data\atualizacoes\pendente.json'
    $pedido = Get-Content -LiteralPath $arquivo -Raw | ConvertFrom-Json
    $pedido | Add-Member -NotePropertyName anterior -NotePropertyValue (Get-Content -LiteralPath (Join-Path $script:raiz 'installation.json') -Raw | ConvertFrom-Json)
    $pedido | Add-Member -NotePropertyName tarefas -NotePropertyValue @(Obter-TarefasAtualizacao $script:raiz)
    $pedido.estado = 'aplicando'
    Gravar-EstadoAtualizacao $arquivo $pedido
    [IO.Directory]::Move((Join-Path $script:raiz 'collector'), (Join-Path $job 'collector-anterior'))
    Invoke-AtualizacaoAgente $script:raiz
    Verificar (Test-Path -LiteralPath (Join-Path $script:raiz 'collector\original.txt'))
    Verificar ($script:resultado -eq 'falhou')
    Write-Output "$script:total verificacoes do atualizador aprovadas; somente pastas temporarias e Agendador simulado."
} finally {
    # O caminho e criado exclusivamente por este teste e validado antes da remocao.
    $esperado = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\') + '\lano-upgrade-'
    $absoluto = [IO.Path]::GetFullPath($temp)
    if ($absoluto.StartsWith($esperado, [StringComparison]::OrdinalIgnoreCase) -and (Test-Path -LiteralPath $absoluto)) { Remove-Item -LiteralPath $absoluto -Recurse -Force }
}
