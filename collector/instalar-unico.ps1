param([switch]$ValidarSomente)

function Confirmar-CaminhoInstalacao {
    param([string]$Raiz, [string]$Caminho)
    $base = [IO.Path]::GetFullPath($Raiz).TrimEnd('\')
    $alvo = [IO.Path]::GetFullPath($Caminho).TrimEnd('\')
    if ($alvo -ine $base -and !$alvo.StartsWith($base + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Caminho fora do pacote.' }
    $atual = $alvo
    while ($atual.Length -ge $base.Length) {
        if ((Test-Path -LiteralPath $atual) -and ((Get-Item -LiteralPath $atual -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Links nao sao permitidos.' }
        if ($atual -ieq $base) { break }
        $atual = [IO.Path]::GetDirectoryName($atual)
    }
    return $alvo
}

function Salvar-JsonInstalacao {
    param([string]$Arquivo, $Dados)
    $temporario = $Arquivo + '.novo-' + [Guid]::NewGuid().ToString('N')
    [IO.File]::WriteAllText($temporario, ($Dados | ConvertTo-Json -Depth 8), (New-Object Text.UTF8Encoding($false)))
    if (Test-Path -LiteralPath $Arquivo) { [IO.File]::Replace($temporario, $Arquivo, [NullString]::Value) }
    else { [IO.File]::Move($temporario, $Arquivo) }
}

function Hash-Instalacao {
    param([byte[]]$Bytes)
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($sha.ComputeHash($Bytes)).Replace('-','').ToLowerInvariant() }
    finally { $sha.Dispose() }
}

function Hmac-Instalacao {
    param([byte[]]$Chave, [string]$Mensagem)
    $mac = New-Object Security.Cryptography.HMACSHA256
    try { $mac.Key = $Chave; return [BitConverter]::ToString($mac.ComputeHash([Text.Encoding]::ASCII.GetBytes($Mensagem))).Replace('-','').ToLowerInvariant() }
    finally { $mac.Dispose() }
}

function Confirmar-RespostaInstalacao {
    param([byte[]]$Chave, [string]$Assinatura, [string]$Nonce, [int]$Status, [byte[]]$Corpo, [string]$Recebida)
    if ($Status -ne 201 -or $Recebida -cnotmatch '\A[0-9a-f]{64}\z') { throw 'Resposta de cadastro nao autenticada.' }
    $mensagem = @('LANO-INSTALL-RESPONSE-V1',$Assinatura,$Nonce,'201',(Hash-Instalacao $Corpo)) -join "`n"
    $esperada = Hmac-Instalacao $Chave $mensagem
    $diferenca = 0
    for ($i = 0; $i -lt 64; $i++) { $diferenca = $diferenca -bor ([int][char]$esperada[$i] -bxor [int][char]$Recebida[$i]) }
    if ($diferenca -ne 0) { throw 'Resposta de cadastro alterada.' }
}

function Validar-CredencialInstalacao {
    param($Dados)
    if ($Dados.computador -cne $env:COMPUTERNAME.ToUpperInvariant() -or $Dados.agenteId -cnotmatch '\A[0-9a-f]{32}\z' -or $Dados.chave -cnotmatch '\A[A-Za-z0-9_-]{43}\z') {
        throw 'Credencial nao corresponde a este computador.'
    }
}

function Obter-CadastroInstalacao {
    param($Lote, [string]$Trabalho)
    $cache = Confirmar-CaminhoInstalacao $Trabalho (Join-Path $Trabalho 'credencial.json')
    if (Test-Path -LiteralPath $cache) {
        $credencial = Get-Content -LiteralPath $cache -Raw -Encoding UTF8 | ConvertFrom-Json
        Validar-CredencialInstalacao $credencial
        return $credencial
    }
    $arquivoEstado = Confirmar-CaminhoInstalacao $Trabalho (Join-Path $Trabalho 'cadastro.json')
    $rsa = [Security.Cryptography.RSACng]::new(3072)
    try {
        if (Test-Path -LiteralPath $arquivoEstado) {
            $estado = Get-Content -LiteralPath $arquivoEstado -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($estado.computador -cne $env:COMPUTERNAME.ToUpperInvariant() -or $estado.id -cnotmatch '\A[0-9a-f]{32}\z') { throw 'Cadastro local nao reconhecido.' }
            $p = New-Object Security.Cryptography.RSAParameters
            foreach ($campo in @('D','DP','DQ','Exponent','InverseQ','Modulus','P','Q')) { $p.$campo = [Convert]::FromBase64String($estado.privada.$campo) }
            $rsa.ImportParameters($p)
        } else {
            $p = $rsa.ExportParameters($true)
            $privada = @{}
            foreach ($campo in @('D','DP','DQ','Exponent','InverseQ','Modulus','P','Q')) { $privada[$campo] = [Convert]::ToBase64String($p.$campo) }
            $estado = @{ id = [Guid]::NewGuid().ToString('N'); computador = $env:COMPUTERNAME.ToUpperInvariant(); privada = $privada }
            Salvar-JsonInstalacao $arquivoEstado $estado
        }
        $publica = $rsa.ExportParameters($false)
        $dados = @{ id = $estado.id; computador = $env:COMPUTERNAME.ToUpperInvariant();
            modulo = [Convert]::ToBase64String($publica.Modulus); expoente = [Convert]::ToBase64String($publica.Exponent) }
        $corpo = [Text.Encoding]::UTF8.GetBytes(($dados | ConvertTo-Json -Compress))
        $sha = [Security.Cryptography.SHA256]::Create()
        try { $chave = $sha.ComputeHash([Text.Encoding]::ASCII.GetBytes($Lote.segredo)) } finally { $sha.Dispose() }
        $timestamp = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds().ToString([Globalization.CultureInfo]::InvariantCulture)
        $nonce = [Guid]::NewGuid().ToString('N')
        $mensagem = @('LANO-INSTALL-REQUEST-V1','POST','/api/instalacao/registrar',$Lote.loteId,$timestamp,$nonce,(Hash-Instalacao $corpo)) -join "`n"
        $assinatura = Hmac-Instalacao $chave $mensagem
        $url = ([Uri]$Lote.servidor).GetLeftPart([UriPartial]::Authority) + '/api/instalacao/registrar'
        try {
            $resposta = Invoke-WebRequest -UseBasicParsing -Uri $url -Method Post -Body $corpo -ContentType 'application/json; charset=utf-8' -MaximumRedirection 0 -TimeoutSec 30 -Headers @{
                'X-Install-Id' = $Lote.loteId; 'X-Install-Time' = $timestamp; 'X-Install-Nonce' = $nonce; 'X-Install-Signature' = $assinatura
            }
        } catch {
            $detalhe = $null
            try { $detalhe = ($_.ErrorDetails.Message | ConvertFrom-Json).detail } catch { }
            if ($detalhe -is [string]) { throw $detalhe }
            throw 'Nao foi possivel cadastrar. Confira LAN/VPN, servidor e validade do lote; execute novamente para retomar.'
        }
        $bytes = $resposta.RawContentStream.ToArray()
        if ($bytes.Length -gt 4096) { throw 'Resposta de cadastro grande demais.' }
        Confirmar-RespostaInstalacao $chave $assinatura $nonce $resposta.StatusCode $bytes $resposta.Headers['X-Install-Response-Signature']
        $recebido = [Text.Encoding]::UTF8.GetString($bytes) | ConvertFrom-Json
        if ($recebido.computador -cne $env:COMPUTERNAME.ToUpperInvariant()) { throw 'Resposta pertence a outro computador.' }
        $cifrado = [Convert]::FromBase64String($recebido.credencialCifrada)
        if ($cifrado.Length -ne 384) { throw 'Credencial cifrada invalida.' }
        $claro = $rsa.Decrypt($cifrado, [Security.Cryptography.RSAEncryptionPadding]::OaepSHA256)
        $credencial = [Text.Encoding]::UTF8.GetString($claro) | ConvertFrom-Json
        Validar-CredencialInstalacao $credencial
        Salvar-JsonInstalacao $cache $credencial
        return $credencial
    } finally { $rsa.Dispose() }
}

function Validar-TrabalhoInstalacao {
    param([string]$Pasta)
    $Pasta = Confirmar-CaminhoInstalacao $Pasta $Pasta
    $acl = Get-Acl -LiteralPath $Pasta
    $owner = $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value
    if (!$acl.AreAccessRulesProtected -or $owner -notin @('S-1-5-18','S-1-5-32-544')) { throw 'Pasta temporaria sem protecao administrativa.' }
    foreach ($regra in $acl.Access) {
        if ($regra.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value -notin @('S-1-5-18','S-1-5-32-544')) { throw 'Permissao inesperada na pasta temporaria.' }
    }
    $fila = New-Object 'Collections.Generic.Queue[string]'
    $fila.Enqueue($Pasta)
    while ($fila.Count) {
        foreach ($item in Get-ChildItem -LiteralPath ($fila.Dequeue()) -Force) {
            Confirmar-CaminhoInstalacao $Pasta $item.FullName | Out-Null
            if ($item.PSIsContainer) { $fila.Enqueue($item.FullName) }
        }
    }
}

function Invoke-InstaladorUnico {
    param([string]$Pacote, [switch]$ValidarSomente)
    $Pacote = Confirmar-CaminhoInstalacao $Pacote $Pacote
    $arquivos = @('coletar-inventario.ps1','enviar-inventario.ps1','autenticacao-agente.ps1','assinatura-agente.ps1',
        'transporte-agente.ps1','fila-agente.ps1','executar-agente.ps1','instalacao-comum.ps1','instalar-agente.ps1',
        'desinstalar-agente.ps1','solicitacoes-agente.ps1','escutar-agente.ps1','atualizacao-agente.ps1','bootstrap-atualizacao.ps1')
    foreach ($nome in $arquivos) {
        $arquivo = Confirmar-CaminhoInstalacao $Pacote (Join-Path $Pacote ('collector\' + $nome))
        if (!(Test-Path -LiteralPath $arquivo -PathType Leaf)) { throw 'Pacote incompleto; extraia o ZIP inteiro.' }
    }
    $lotePath = Confirmar-CaminhoInstalacao $Pacote (Join-Path $Pacote 'config\instalacao-lote.json')
    $metaPath = Confirmar-CaminhoInstalacao $Pacote (Join-Path $Pacote 'PACOTE.json')
    $lote = Get-Content -LiteralPath $lotePath -Raw -Encoding UTF8 | ConvertFrom-Json
    $meta = Get-Content -LiteralPath $metaPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($lote.loteId -cnotmatch '\A[0-9a-f]{32}\z' -or $lote.segredo -cnotmatch '\A[A-Za-z0-9_-]{43}\z' -or $meta.versao -ne 4 -or $meta.versaoCodigo -lt 4) { throw 'Configuracao do instalador invalida.' }
    . (Join-Path $Pacote 'collector\instalacao-comum.ps1')
    . (Join-Path $Pacote 'collector\transporte-agente.ps1')
    Validar-EnderecoInventario $lote.servidor | Out-Null
    if ($ValidarSomente) { Write-Output 'Instalador unico valido. Nenhum cadastro ou instalacao executado.'; return }
    Exigir-Administrador
    if (Get-ScheduledTask -TaskName 'Lanobrasil Inventory Agent.' -ErrorAction SilentlyContinue) { throw 'Existe agente legado. Solicite a migracao ao TI; nada foi substituido.' }
    $destino = Obter-DestinoAgente
    Confirmar-CaminhoInstalacao $destino $destino | Out-Null
    $instalado = $null
    if (Test-Path -LiteralPath $destino) {
        $marcaPath = Confirmar-CaminhoInstalacao $destino (Join-Path $destino 'installation.json')
        if (!(Test-Path -LiteralPath $marcaPath)) { throw 'Instalacao de destino nao reconhecida; arquivos preservados.' }
        $marca = Get-Content -LiteralPath $marcaPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($marca.computador -ine $env:COMPUTERNAME) { throw 'Instalacao pertence a outro computador.' }
        if ($marca.versaoCodigo -gt $meta.versaoCodigo) { throw 'Este computador possui codigo mais recente; use a atualizacao pelo dashboard.' }
        $credPath = Confirmar-CaminhoInstalacao $destino (Join-Path $destino 'config\agent-credentials.json')
        $instalado = Get-Content -LiteralPath $credPath -Raw -Encoding UTF8 | ConvertFrom-Json
        Validar-CredencialInstalacao $instalado
        if ($instalado.agenteId -cne $marca.agenteId) { throw 'Identidade da instalacao local divergente.' }
    }
    $trabalho = Join-Path ([Environment]::GetFolderPath('CommonApplicationData')) 'LanobrasilInventory-Instalacao'
    Confirmar-CaminhoInstalacao $trabalho $trabalho | Out-Null
    if (!(Test-Path -LiteralPath $trabalho)) {
        New-Item -ItemType Directory -Path $trabalho -ErrorAction Stop | Out-Null
        $acl = Novo-AclAgente
        $acl.SetOwner((New-Object Security.Principal.SecurityIdentifier('S-1-5-32-544')))
        Set-Acl -LiteralPath $trabalho -AclObject $acl
    }
    Validar-TrabalhoInstalacao $trabalho
    $trava = [IO.File]::Open((Join-Path $trabalho 'instalacao.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    try {
        Write-Output "Preparando agente para $env:COMPUTERNAME..."
        $credencial = if ($instalado) { $instalado } else { Obter-CadastroInstalacao $lote $trabalho }
        $preparado = Join-Path $trabalho 'pacote'
        foreach ($pasta in @('collector','config')) { New-Item -ItemType Directory -Path (Join-Path $preparado $pasta) -Force | Out-Null }
        foreach ($nome in $arquivos) { Copy-Item -LiteralPath (Join-Path $Pacote ('collector\' + $nome)) -Destination (Join-Path $preparado ('collector\' + $nome)) -Force }
        Copy-Item -LiteralPath $metaPath -Destination (Join-Path $preparado 'PACOTE.json') -Force
        Salvar-JsonInstalacao (Join-Path $preparado 'config\agent-credentials.json') $credencial
        if ($instalado) {
            $settings = Confirmar-CaminhoInstalacao $destino (Join-Path $destino 'config\agent-settings.json')
            Copy-Item -LiteralPath $settings -Destination (Join-Path $preparado 'config\agent-settings.json') -Force
        } else {
            Salvar-JsonInstalacao (Join-Path $preparado 'config\agent-settings.json') @{ servidor = @{ url = $lote.servidor }; agente = @{ frequenciaDias = 7; timeoutSegundos = 30 } }
        }
        & (Join-Path $preparado 'collector\instalar-agente.ps1')
        if (!$?) { throw 'O instalador retornou falha; execute novamente para retomar.' }
        # Mantem a trava durante a limpeza. A pasta protegida fica sem credenciais.
        Validar-TrabalhoInstalacao $trabalho
        $limpar = Confirmar-CaminhoInstalacao $trabalho (Join-Path $trabalho 'pacote')
        Remove-Item -LiteralPath $limpar -Recurse -Force
        foreach ($nome in @('cadastro.json','credencial.json')) {
            $limpar = Confirmar-CaminhoInstalacao $trabalho (Join-Path $trabalho $nome)
            if (Test-Path -LiteralPath $limpar) { Remove-Item -LiteralPath $limpar -Force }
        }
        Write-Output 'Instalacao concluida. Confira a coleta inicial no dashboard do TI.'
    } finally { $trava.Dispose() }
}

if ($MyInvocation.InvocationName -ne '.') {
    $ErrorActionPreference = 'Stop'
    try { Invoke-InstaladorUnico -Pacote $PSScriptRoot -ValidarSomente:$ValidarSomente }
    catch { Write-Error $_.Exception.Message; exit 1 }
}
