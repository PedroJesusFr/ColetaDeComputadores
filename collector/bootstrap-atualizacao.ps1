# Instalado em bootstrap/. Nao e substituido pelos pacotes de codigo remotos.
function Confirmar-CaminhoAtualizacao {
    param([string]$Raiz, [string]$Caminho)
    $base = [IO.Path]::GetFullPath($Raiz).TrimEnd('\')
    $alvo = [IO.Path]::GetFullPath($Caminho).TrimEnd('\')
    if ($alvo -ine $base -and !$alvo.StartsWith($base + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Caminho fora da instalacao.' }
    $atual = $alvo
    while ($atual.Length -ge $base.Length) {
        if ((Test-Path -LiteralPath $atual) -and ((Get-Item -LiteralPath $atual -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Links nao sao permitidos na atualizacao.' }
        if ($atual -ieq $base) { break }
        $atual = [IO.Path]::GetDirectoryName($atual)
    }
    return $alvo
}

function Gravar-EstadoAtualizacao {
    param([string]$Caminho, $Dados)
    $temporario = $Caminho + '.novo-' + [Guid]::NewGuid().ToString('N')
    [IO.File]::WriteAllText($temporario, ($Dados | ConvertTo-Json -Depth 12), (New-Object Text.UTF8Encoding($false)))
    if (Test-Path -LiteralPath $Caminho) { [IO.File]::Replace($temporario, $Caminho, [NullString]::Value) }
    else { [IO.File]::Move($temporario, $Caminho) }
}

function Expandir-PacoteAtualizacao {
    param([string]$Raiz, [string]$Pacote, [string]$Destino, [int]$Versao, [string]$Sha256)
    $Pacote = Confirmar-CaminhoAtualizacao $Raiz $Pacote
    $Destino = Confirmar-CaminhoAtualizacao $Raiz $Destino
    if ((Get-Item -LiteralPath $Pacote).Length -gt 2097152 -or (Get-FileHash -LiteralPath $Pacote -Algorithm SHA256).Hash.ToLowerInvariant() -cne $Sha256) { throw 'Pacote alterado ou grande demais.' }
    $obrigatorios = @('coletar-inventario.ps1','enviar-inventario.ps1','autenticacao-agente.ps1','assinatura-agente.ps1',
        'transporte-agente.ps1','fila-agente.ps1','executar-agente.ps1','instalacao-comum.ps1','desinstalar-agente.ps1',
        'solicitacoes-agente.ps1','escutar-agente.ps1','atualizacao-agente.ps1')
    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [IO.Compression.ZipFile]::OpenRead($Pacote)
    $arquivos = @{}
    $total = 0
    try {
        if ($zip.Entries.Count -lt ($obrigatorios.Count + 1) -or $zip.Entries.Count -gt 65) { throw 'Conteudo do pacote invalido.' }
        foreach ($entrada in $zip.Entries) {
            $nome = $entrada.FullName
            if (($nome -cne 'manifesto.json' -and ($nome -cnotmatch '\A[a-z0-9][a-z0-9-]{0,63}\.ps1\z' -or $nome -ceq 'bootstrap-atualizacao.ps1')) -or $arquivos.ContainsKey($nome) -or $entrada.Length -gt 524288) { throw 'Arquivo nao permitido ou repetido.' }
            $stream = $entrada.Open()
            $memoria = New-Object IO.MemoryStream
            try {
                $buffer = New-Object byte[] 8192
                while (($n = $stream.Read($buffer, 0, $buffer.Length)) -gt 0) {
                    $total += $n
                    if ($total -gt 2097152 -or $memoria.Length + $n -gt 524288) { throw 'Conteudo descompactado excede limite.' }
                    $memoria.Write($buffer, 0, $n)
                }
                $arquivos[$nome] = $memoria.ToArray()
            } finally { $stream.Dispose(); $memoria.Dispose() }
        }
    } finally { $zip.Dispose() }
    $permitidos = @($arquivos.Keys | Where-Object { $_ -cne 'manifesto.json' })
    foreach ($nome in $obrigatorios) { if ($permitidos -cnotcontains $nome) { throw 'Arquivo obrigatorio ausente.' } }
    $manifesto = [Text.Encoding]::UTF8.GetString($arquivos['manifesto.json']) | ConvertFrom-Json
    if ($manifesto.protocolo -ne 4 -or $manifesto.versao -ne $Versao -or @($manifesto.arquivos.PSObject.Properties).Count -ne $permitidos.Count) { throw 'Manifesto incompativel.' }
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        foreach ($nome in $permitidos) {
            $esperado = [string]$manifesto.arquivos.$nome
            $calculado = [BitConverter]::ToString($sha.ComputeHash($arquivos[$nome])).Replace('-','').ToLowerInvariant()
            if ($esperado -cnotmatch '\A[0-9a-f]{64}\z' -or $calculado -cne $esperado) { throw 'Hash de arquivo invalido.' }
            $tokens = $null; $erros = $null
            [Management.Automation.Language.Parser]::ParseInput([Text.Encoding]::UTF8.GetString($arquivos[$nome]), [ref]$tokens, [ref]$erros) | Out-Null
            if ($erros.Count) { throw 'Script com erro de sintaxe.' }
        }
    } finally { $sha.Dispose() }
    if (Test-Path -LiteralPath $Destino) { throw 'Pasta de preparacao ja existe.' }
    New-Item -ItemType Directory -Path $Destino | Out-Null
    foreach ($nome in $permitidos) { [IO.File]::WriteAllBytes((Join-Path $Destino $nome), $arquivos[$nome]) }
}

function Testar-PrincipalSistema {
    param([string]$Usuario)
    if ($Usuario -in @('SYSTEM','S-1-5-18')) { return $true }
    try {
        $sid = (New-Object Security.Principal.NTAccount($Usuario)).Translate([Security.Principal.SecurityIdentifier])
        return $sid.Value -ceq 'S-1-5-18'
    } catch { return $false }
}

function Reiniciar-EscutaReconhecida {
    param([string]$Raiz)
    $t = Get-ScheduledTask -TaskName 'Lanobrasil Inventory - Solicitacoes' -ErrorAction Stop
    $script = Join-Path $Raiz 'collector\escutar-agente.ps1'
    if ($t.Settings.Enabled -and @($t.Actions).Count -eq 1 -and
        $t.Actions.Arguments -like ('*"' + $script + '"*') -and (Testar-PrincipalSistema $t.Principal.UserId)) {
        Start-ScheduledTask -TaskName 'Lanobrasil Inventory - Solicitacoes'
    }
}

function Obter-TarefasAtualizacao {
    param([string]$Raiz)
    foreach ($nome in @('Lanobrasil Inventory - Coleta','Lanobrasil Inventory - Reenvio','Lanobrasil Inventory - Solicitacoes')) {
        $t = Get-ScheduledTask -TaskName $nome -ErrorAction Stop
        $script = if ($nome -eq 'Lanobrasil Inventory - Solicitacoes') { 'escutar-agente.ps1' } else { 'executar-agente.ps1' }
        if (@($t.Actions).Count -ne 1 -or $t.Actions.Arguments -notlike ('*"' + (Join-Path $Raiz ('collector\' + $script)) + '"*') -or
            !(Testar-PrincipalSistema $t.Principal.UserId)) { throw 'Tarefa nao pertence ao agente instalado.' }
        [PSCustomObject]@{ nome = $nome; habilitada = [bool]$t.Settings.Enabled }
    }
}

function Parar-TarefasAtualizacao {
    param($Tarefas)
    foreach ($t in $Tarefas) { Disable-ScheduledTask -TaskName $t.nome | Out-Null; Stop-ScheduledTask -TaskName $t.nome -ErrorAction SilentlyContinue }
}

function Aguardar-TarefasAntesAtualizacao {
    param($Tarefas)
    foreach ($t in $Tarefas) { Disable-ScheduledTask -TaskName $t.nome | Out-Null }
    Stop-ScheduledTask -TaskName 'Lanobrasil Inventory - Solicitacoes' -ErrorAction SilentlyContinue
    # Uma coleta/reenvio ja iniciada termina antes da troca, para nao cortar a fila.
    $limite = [DateTime]::UtcNow.AddMinutes(10)
    while (@($Tarefas | Where-Object { $_.nome -ne 'Lanobrasil Inventory - Solicitacoes' -and (Get-ScheduledTask -TaskName $_.nome).State -eq 'Running' }).Count) {
        if ([DateTime]::UtcNow -ge $limite) { throw 'Coleta ou reenvio ainda em andamento.' }
        Start-Sleep -Seconds 1
    }
}

function Restaurar-TarefasAtualizacao {
    param($Tarefas)
    foreach ($t in $Tarefas) {
        if ($t.habilitada) { Enable-ScheduledTask -TaskName $t.nome | Out-Null }
        else { Disable-ScheduledTask -TaskName $t.nome | Out-Null }
    }
    if (@($Tarefas | Where-Object { $_.nome -eq 'Lanobrasil Inventory - Solicitacoes' -and $_.habilitada }).Count) {
        Start-ScheduledTask -TaskName 'Lanobrasil Inventory - Solicitacoes'
    }
}

function Esperar-SaudeAtualizacao {
    param([string]$Raiz, $Pedido)
    $saude = Join-Path $Raiz ('data\atualizacoes\' + $Pedido.id + '\saude.json')
    $limite = [DateTime]::UtcNow.AddSeconds(70)
    while ([DateTime]::UtcNow -lt $limite) {
        if (Test-Path -LiteralPath $saude) {
            try {
                $s = Get-Content -LiteralPath $saude -Raw -Encoding UTF8 | ConvertFrom-Json
                if ($s.id -ceq $Pedido.id -and $s.versao -eq $Pedido.versao -and (Get-ScheduledTask -TaskName 'Lanobrasil Inventory - Solicitacoes').State -eq 'Running') { return }
            } catch { }
        }
        Start-Sleep -Milliseconds 500
    }
    throw 'Nova versao nao confirmou funcionamento.'
}

function Enviar-ResultadoAtualizacao {
    param([string]$Raiz, $Pedido)
    foreach ($nome in @('autenticacao-agente.ps1','transporte-agente.ps1','assinatura-agente.ps1','solicitacoes-agente.ps1')) { . (Join-Path $Raiz ('bootstrap\' + $nome)) }
    $marca = Get-Content -LiteralPath (Join-Path $Raiz 'installation.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    Enviar-ControleAgente -PastaProjeto $Raiz -Caminho '/api/agentes/atualizacao/resultado' -Dados @{
        id = $Pedido.id; estado = $Pedido.estado; versaoCodigo = [int]$marca.versaoCodigo
    } | Out-Null
}

function Invoke-AtualizacaoAgente {
    param([string]$Raiz)
    $Raiz = Confirmar-CaminhoAtualizacao $Raiz $Raiz
    $pasta = Confirmar-CaminhoAtualizacao $Raiz (Join-Path $Raiz 'data\atualizacoes')
    if (!(Test-Path -LiteralPath $pasta)) { return }
    $trava = $null
    try {
        try { $trava = [IO.File]::Open((Join-Path $pasta 'atualizador.lock'), 'OpenOrCreate', 'ReadWrite', 'None') }
        catch [IO.IOException] { if (($_.Exception.HResult -band 65535) -in @(32,33)) { return }; throw }
        $arquivoPedido = Confirmar-CaminhoAtualizacao $Raiz (Join-Path $pasta 'pendente.json')
        if (!(Test-Path -LiteralPath $arquivoPedido)) { return }
        $pedido = Get-Content -LiteralPath $arquivoPedido -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($pedido.id -cnotmatch '\A[0-9a-f]{32}\z' -or $pedido.sha256 -cnotmatch '\A[0-9a-f]{64}\z' -or
            $pedido.versao -isnot [int] -or $pedido.versao -lt 4 -or $pedido.estado -notin @('preparado','aplicando','testando','concluido','falhou')) { throw 'Pedido local invalido.' }
        if ($pedido.confirmado) { return }
        $job = Confirmar-CaminhoAtualizacao $Raiz (Join-Path $pasta $pedido.id)
        $collector = Confirmar-CaminhoAtualizacao $Raiz (Join-Path $Raiz 'collector')
        $anterior = Confirmar-CaminhoAtualizacao $Raiz (Join-Path $job 'collector-anterior')
        $novo = Confirmar-CaminhoAtualizacao $Raiz (Join-Path $job 'collector-novo')
        $arquivoMarca = Confirmar-CaminhoAtualizacao $Raiz (Join-Path $Raiz 'installation.json')
        $marca = Get-Content -LiteralPath $arquivoMarca -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($marca.versao -ne 4 -or $marca.computador -ine $env:COMPUTERNAME) { throw 'Instalacao sem suporte ao atualizador.' }
        if ($pedido.estado -notin @('concluido','falhou')) {
            $tarefas = $null
            try {
                $tarefas = @(Obter-TarefasAtualizacao $Raiz)
                if ($pedido.estado -ne 'preparado') { throw 'Atualizacao interrompida: recuperando versao anterior.' }
                if ($pedido.versao -le $marca.versaoCodigo -or [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - $pedido.criadoEm -gt 1800) { throw 'Versao antiga ou pedido expirado.' }
                $pacote = Confirmar-CaminhoAtualizacao $Raiz (Join-Path $job 'pacote.zip')
                Expandir-PacoteAtualizacao $Raiz $pacote $novo $pedido.versao $pedido.sha256
                if (!($tarefas | Where-Object { $_.nome -eq 'Lanobrasil Inventory - Solicitacoes' }).habilitada) { throw 'Escuta esta desabilitada.' }
                $pedido | Add-Member -NotePropertyName tarefas -NotePropertyValue $tarefas -Force
                $pedido | Add-Member -NotePropertyName anterior -NotePropertyValue ($marca | ConvertTo-Json -Depth 8 | ConvertFrom-Json) -Force
                $pedido.estado = 'aplicando'
                Gravar-EstadoAtualizacao $arquivoPedido $pedido
                Aguardar-TarefasAntesAtualizacao $tarefas
                # Nao move codigo com outra coleta ou consulta usando a instalacao.
                $locks = @()
                try {
                    foreach ($nome in @('agente.lock','escuta.lock')) { $locks += [IO.File]::Open((Join-Path $Raiz ('data\' + $nome)), 'OpenOrCreate', 'ReadWrite', 'None') }
                    foreach ($item in Get-ChildItem -LiteralPath $collector -Force) {
                        if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Pasta de codigo nao reconhecida.' }
                    }
                    [IO.Directory]::Move($collector, $anterior)
                    [IO.Directory]::Move($novo, $collector)
                    $marca.versaoCodigo = $pedido.versao
                    Gravar-EstadoAtualizacao $arquivoMarca $marca
                    $pedido.estado = 'testando'
                    Gravar-EstadoAtualizacao $arquivoPedido $pedido
                } finally { foreach ($lock in $locks) { $lock.Dispose() } }
                Enable-ScheduledTask -TaskName 'Lanobrasil Inventory - Solicitacoes' | Out-Null
                Start-ScheduledTask -TaskName 'Lanobrasil Inventory - Solicitacoes'
                Esperar-SaudeAtualizacao $Raiz $pedido
                $pedido.estado = 'concluido'
                Gravar-EstadoAtualizacao $arquivoPedido $pedido
            } catch {
                Write-Verbose ('Atualizador: ' + $_.Exception.Message)
                if (Test-Path -LiteralPath $anterior) {
                    Parar-TarefasAtualizacao $pedido.tarefas
                    if (Test-Path -LiteralPath $collector) {
                        $falhou = Confirmar-CaminhoAtualizacao $Raiz (Join-Path $job ('collector-rejeitado-' + [Guid]::NewGuid().ToString('N')))
                        [IO.Directory]::Move($collector, $falhou)
                    }
                    [IO.Directory]::Move($anterior, $collector)
                }
                if ($pedido.anterior) { Gravar-EstadoAtualizacao $arquivoMarca $pedido.anterior }
                $pedido.estado = 'falhou'
                Gravar-EstadoAtualizacao $arquivoPedido $pedido
                if (!$pedido.tarefas -and $tarefas) {
                    Stop-ScheduledTask -TaskName 'Lanobrasil Inventory - Solicitacoes' -ErrorAction SilentlyContinue
                    Start-ScheduledTask -TaskName 'Lanobrasil Inventory - Solicitacoes'
                }
                if (!$pedido.tarefas -and !$tarefas) { Reiniciar-EscutaReconhecida $Raiz }
            }
        }
        if ($pedido.tarefas) { Restaurar-TarefasAtualizacao $pedido.tarefas }
        # Falha apenas na confirmacao nao desfaz uma versao que ja passou no teste.
        Enviar-ResultadoAtualizacao $Raiz $pedido
        $pedido.confirmado = $true
        Gravar-EstadoAtualizacao $arquivoPedido $pedido
    } finally { if ($null -ne $trava) { $trava.Dispose() } }
}

if ($MyInvocation.InvocationName -ne '.') {
    $ErrorActionPreference = 'Stop'
    try { Invoke-AtualizacaoAgente -Raiz (Split-Path $PSScriptRoot -Parent) }
    catch { Write-Error 'Atualizador nao concluiu. Sera tentado novamente pelo Agendador.'; exit 1 }
}
