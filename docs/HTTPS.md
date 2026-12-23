# HTTPS dos agentes

> Referência da etapa anterior. Em 02/12/2026 foi escolhido HTTP assinado,
> sem certificados. Este fluxo HTTPS não está em uso nem bloqueia o projeto.
> A documentação atual está em [HTTP-AGENTES.md](HTTP-AGENTES.md).

## Estado em 02/12/2026

O suporte TLS está implementado e foi validado com uma CA temporária confiada
somente pelo processo de teste. Nenhum certificado foi instalado no Windows.
Foram aprovados 54 testes Python e 18 verificações PowerShell (7 de autenticação
e 11 de transporte). Os testes de TLS incluem handshake real, envio autenticado,
rejeição de cadeia não confiável, nome incorreto, certificado expirado e validação
nativa do Windows PowerShell contra certificado não confiável.

Não foi possível confirmar uma CA corporativa pelas consultas ao diretório e
não havia certificado de servidor adequado no repositório LocalMachine\My.
Isso não confirma a ausência de uma CA na empresa. A emissão ainda precisa ser
definida com quem administra a infraestrutura de certificados.

A solicitação para `ti.lanobrasil.local` já foi gerada:

- `config/tls/server-request.csr`: solicitação pública que pode ser enviada à CA.
- `config/tls/server-key.pem`: chave privada RSA de 3072 bits; fica somente neste
  servidor. A DACL foi verificada e permite apenas usuário executor, SYSTEM e
  administradores locais, sem herança.

O CSR pede SAN `DNS:ti.lanobrasil.local`, EKU de autenticação de servidor e usos
de chave de assinatura digital/encapsulamento. Sua assinatura foi verificada.
O certificado emitido precisa preservar o SAN e o uso de servidor.

O listener HTTPS não está ativado: ainda não existe certificado assinado nem
`config/server-settings.json` habilitando TLS. O agente TI continua com o envio
local já validado. Não houve alteração de DNS, firewall, confiança do Windows ou
instalação em outras estações.

O novo inicializador já foi aplicado à tarefa existente e validado com HTTPS
desabilitado. A API local e a autenticação individual do TI continuam ativas.
Antes do reinício foi criado o backup consistente
`data/backup/inventory-antes-https-20261202-085707-512860.db`. Após o reinício,
as tabelas de computadores, histórico (três coletas) e agentes foram comparadas
com o backup e permaneceram idênticas. O agendamento semanal foi conferido.

Arquivos desta etapa: `server/main.py`, `server/https_app.py`,
`server/executar_servidor.py`, `server/iniciar-servidor.ps1`,
`server/preparar_https.py`, `server/server-settings.example.json`,
`collector/transporte-agente.ps1`, `collector/enviar-inventario.ps1`,
`server/tests/test_comparacao.py`, `server/tests/test_https.py`,
`collector/tests/test-transporte.ps1`, este documento e `README.md`.

## Listeners e autenticação

O inicializador chama `server/executar_servidor.py`, que mantém:

- API/dashboard local: `http://127.0.0.1:8000`, preservando os endpoints atuais.
- Quando habilitado: listener dos agentes com TLS 1.2 ou superior, porta
  configurável (exemplo: 8443), apenas `GET /health` e `POST /api/inventarios`.

O listener dos agentes não disponibiliza consultas de inventário, Active
Directory, documentação OpenAPI, cadastro ou gerenciamento. HTTPS exige sempre
credencial individual vinculada ao nome do computador. A chave compartilhada
continua restrita à transição local por HTTP, conforme as regras de cadastro.
Recebimento remoto por HTTP e cabeçalhos `Forwarded`/`X-Forwarded-*` são rejeitados.
O Uvicorn é configurado com `proxy_headers=False`; TLS termina no próprio processo.

Os dois listeners compartilham o ciclo de vida. Falha de configuração TLS não
gera um fallback para HTTP. Certificado e chave precisam existir e combinar antes
de iniciar os listeners. O encerramento ou a falha de um listener encerra o outro.

## Emissão do certificado

1. Identifique a autoridade certificadora e o modelo autorizado para servidor Web.
2. Envie **somente** `server-request.csr` para emissão. A chave privada fica no TI.
3. Obtenha o certificado assinado e, quando houver, os certificados intermediários
   e a raiz pública. Confirme a origem e as impressões digitais por canal confiável.
4. Salve `config/tls/server-chain.pem` em formato PEM, começando pelo certificado
   do servidor, seguido dos intermediários. O nome usado pelos agentes deve estar
   no SAN. Usar o IP na URL exige um SAN do tipo IP; o CSR atual pede apenas DNS.
5. Confirme que Windows/SYSTEM das estações confiam na CA e nos intermediários.
   Distribuição de confiança por GPO ou alterações de repositórios precisam de
   uma etapa de infraestrutura autorizada; os scripts deste projeto não fazem isso.

Com OpenSSL e os certificados públicos obtidos, valide a cadeia, nome, validade
e finalidade antes da ativação. Exemplo quando há uma CA intermediária:

```powershell
& 'C:\Program Files\Git\usr\bin\openssl.exe' verify `
  -CAfile config/tls/ca-raiz.pem `
  -untrusted config/tls/intermediarios.pem `
  -purpose sslserver -verify_hostname ti.lanobrasil.local `
  config/tls/server-chain.pem
```

Se o servidor for assinado diretamente pela raiz, omita `-untrusted`. Não use
certificados de teste nem desative verificações de cadeia ou de nome.

## Ativação local após a emissão

Copie `server/server-settings.example.json` para `config/server-settings.json`.
Habilite HTTPS mantendo inicialmente o bind em loopback:

```json
{
  "https": {
    "habilitado": true,
    "host": "127.0.0.1",
    "porta": 8443,
    "certificado": "config/tls/server-chain.pem",
    "chavePrivada": "config/tls/server-key.pem"
  }
}
```

Os caminhos relativos são resolvidos a partir da raiz do projeto. Faça backup
consistente do SQLite e reinicie a tarefa `Lanobrasil Inventory Server`.
Confira o log antes de validar a conexão.

O DNS atual de `ti.lanobrasil.local` aponta para o IP LAN do TI. Para consultar por
esse nome, o listener precisa estar vinculado também ao endereço correspondente.
Com bind apenas em `127.0.0.1`, valide inicialmente via um cliente que permita
conectar ao loopback mantendo o nome TLS, por exemplo OpenSSL:

```powershell
& 'C:\Program Files\Git\usr\bin\openssl.exe' s_client `
  -connect 127.0.0.1:8443 -servername ti.lanobrasil.local `
  -verify_hostname ti.lanobrasil.local -verify_return_error `
  -CAfile config/tls/ca-raiz.pem
```

O OpenSSL usa a raiz especificada para esse processo; isso não instala confiança
no Windows. A validação final do agente exige a cadeia confiável no repositório
usado pelo Windows PowerShell e conexão pelo nome configurado no certificado.

## Liberação para a rede e migração do agente

Após validar o certificado e autorizar a etapa de rede, configure o bind no IP
do servidor (`192.168.0.109`) e uma regra de firewall limitada às estações
autorizadas. Não exponha a API de consultas local na LAN. Antes de instalar em
outra máquina, valide o fluxo completo em uma estação de teste autorizada.

Depois que o bind e a confiança da CA estiverem configurados, confirme no
Windows sem desativar verificações:

```powershell
Invoke-RestMethod 'https://ti.lanobrasil.local:8443/health'
```

O endereço do agente poderá então ser atualizado em `config/agent-settings.json`:

```json
{
  "servidor": { "url": "https://ti.lanobrasil.local:8443/api/inventarios" },
  "agente": { "frequenciaDias": 7, "timeoutSegundos": 30 }
}
```

O PowerShell exige credencial individual em HTTPS, usa TLS 1.2 e a validação
nativa de nome, cadeia e validade. Não há callbacks que aceitem certificados
inválidos. Redirecionamentos HTTP não são seguidos no envio, evitando levar a
credencial para outro endereço. O agendamento semanal continua independente do
transporte e permanece às sextas-feiras, às 11h.

## Solicitação nova e testes

Para outra solicitação, use uma pasta nova; os arquivos existentes nunca são
sobrescritos. OpenSSL é necessário para gerar CSR e executar os testes TLS, não
para rodar o servidor ou os agentes. No ambiente atual usa-se o OpenSSL 3.5 do Git.

```powershell
.\.venv\Scripts\python.exe server/preparar_https.py --hostname TI.lanobrasil.local --saida config/tls-novo
.\.venv\Scripts\python.exe -W error::ResourceWarning -m unittest discover -s server/tests -v
powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File collector/tests/test-transporte.ps1
```

Os testes usam bancos e chaves temporários, sem instalar a CA de teste no Windows.
O teste positivo real do PowerShell com o certificado corporativo permanece
pendente da emissão e da confiança da CA.
