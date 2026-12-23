function Validar-EnderecoInventario {
    param([Parameter(Mandatory = $true)][string]$Endereco)
    $uriApi = $null
    if (![Uri]::TryCreate($Endereco, [UriKind]::Absolute, [ref]$uriApi) -or
        $uriApi.UserInfo -or $uriApi.Query -or $uriApi.Fragment -or
        $uriApi.AbsolutePath -cne '/api/inventarios') {
        throw 'Endereco de inventario invalido.'
    }
    if ($uriApi.Scheme -cne 'http') { throw 'O transporte configurado para os agentes e HTTP assinado.' }
    return $true
}
