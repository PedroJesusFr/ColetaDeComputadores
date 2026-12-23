# Agentes por HTTP assinado

Decisão de 02/12/2026: usar HTTP, sem certificadora e sem certificados.

Atualização de 04/12/2026: entrada LAN ativa em `192.168.0.109:8001`, com
recebimento do piloto PC confirmado. Coleta solicitada pelo dashboard implementada;
veja [ATUALIZACAO-MANUAL.md](ATUALIZACAO-MANUAL.md). A validação abaixo registra a etapa inicial de 02/12.

## Validação no TI

- 72 testes Python e 18 verificações PowerShell aprovados, além da análise de
  sintaxe dos scripts. Inclui envio real entre PowerShell e API com chaves fictícias.
- Entrada assinada ativa em `http://127.0.0.1:8001`; API do dashboard preservada
  em `http://127.0.0.1:8000`. A tarefa do servidor foi reiniciada e está executando.
- Credencial individual existente do TI reutilizada, sem rotação nem exposição.
- Coleta real do TI enviada com confirmação assinada validada pelo agente.
  Histórico passou de três para quatro registros; os três anteriores foram
  comparados integralmente com o backup e preservados. Cadastros intactos e
  SQLite íntegro.
- Repetição da coleta real bloqueada com 409, alteração do corpo com 401 e
  tentativa de usar cabeçalho de chave com 401; nenhuma dessas tentativas gerou
  registro adicional.
- Backup consistente e protegido anterior à ativação:
  `data/backup/inventory-antes-http-assinado-20261202-094857-008247.db`.
- Configuração anterior do agente preservada em
  `config/agent-settings-before-http-20261202-094958-779687.json`.
- Diretório de dados e backups com permissões restritas, preservando as contas
  que já tinham controle total: usuário do serviço, SYSTEM, administradores e
  conta de TI existente. Isso protege a chave derivada usada nas assinaturas.
- Agendamento semanal conferido e preservado: sexta-feira às 11h.

Naquela etapa, o teste em outra estação e a liberação da porta na LAN estavam pendentes.
Nenhum agente foi instalado em outra máquina e não houve alteração de DNS,
DHCP ou firewall nesta etapa. Os backups antigos não foram sobrescritos.

## Comportamento

Cada agente utiliza sua credencial individual já cadastrada. A chave não é
transmitida: o agente assina os bytes exatos do inventário com HMAC-SHA256.
O servidor verifica conteúdo, identidade, horário e nonce. Uma credencial
continua limitada ao próprio computador. Revogação e rotação continuam locais,
pelos comandos de `server/gerenciar_agentes.py`.

O horário tem tolerância de 300 segundos. Mantenha os relógios sincronizados.
Cada envio possui um nonce aleatório de 128 bits (GUID); os nonces recebidos
ficam no SQLite. A reserva do nonce e a gravação do histórico acontecem na mesma
transação. Envios simultâneos com o mesmo nonce geram uma única coleta; as demais
tentativas retornam 409. Falha na gravação não consome o nonce. O bloqueio persiste
após reiniciar o serviço. Nonces fora da janela são limpos ao receber novos envios.

A confirmação 201 também é assinada e vinculada à assinatura e ao nonce do
pedido. O agente só registra sucesso depois de validá-la. Confirmações falsas,
alteradas ou de outro pedido são rejeitadas. Não são seguidos redirecionamentos.

**HTTP não cifra os dados:** pessoas com acesso ao tráfego podem ler o inventário.
As assinaturas protegem autenticidade e integridade, não disponibilidade: ainda é
possível bloquear tráfego, interromper conexões ou forjar respostas de erro.

## Segredos e compatibilidade

A chave do HMAC é `SHA256(chave_individual_ASCII)`, em bytes. O campo `chave_hash`
existente já contém essa derivação em hexadecimal; assim, os cadastros e os
arquivos de credencial existentes não precisam ser trocados durante a migração.
**Esse valor passa a ser um segredo capaz de produzir assinaturas.** Não publique
hashes, banco SQLite ou backups. Mantenha seu acesso restrito às contas autorizadas.

O novo sender não transmite `X-Inventory-Key`, nem utiliza chave compartilhada.
A entrada exclusiva dos agentes rejeita esse cabeçalho mesmo quando a assinatura
também está presente. A compatibilidade antiga de chave em texto fica limitada
ao endpoint local antigo; não deve ser publicada na rede.

O serviço não oferece cadastro remoto ou execução arbitrária de comandos.
O polling autenticado permite somente solicitar o coletor local instalado,
com respostas assinadas e isolamento por computador.

## Endereços

- Dashboard/API local: `http://127.0.0.1:8000`, preservando consultas existentes.
- Agentes: porta 8001, `GET /health`, `POST /api/inventarios`,
  `POST /api/agentes/consultar`, `POST /api/agentes/resultado` e
  `POST /api/agentes/aguardar` (espera assinada para agentes versão 3).

Configuração inicial em `config/server-settings.json`:

```json
{
  "httpAgentes": {
    "habilitado": true,
    "host": "127.0.0.1",
    "porta": 8001
  }
}
```

Configuração do agente local, preservando o restante de `agent-settings.json`:

```json
{
  "servidor": { "url": "http://127.0.0.1:8001/api/inventarios" },
  "agente": { "frequenciaDias": 7, "timeoutSegundos": 30 }
}
```

Para estações remotas, o bind e a URL devem utilizar o endereço LAN do servidor,
por exemplo `http://192.168.0.109:8001/api/inventarios`. Isso exige uma etapa de
liberação de rede autorizada e teste em uma estação antes da distribuição.
O projeto não altera firewall, DNS ou DHCP automaticamente. A API de consultas
permanece vinculada ao loopback, independentemente do endereço dos agentes.

## Protocolo v1

Cabeçalhos: `X-Inventory-Agent-Id`, `X-Inventory-Timestamp` (Unix em segundos),
`X-Inventory-Nonce` (32 caracteres hexadecimais minúsculos) e
`X-Inventory-Signature` (HMAC em 64 caracteres hexadecimais minúsculos).

Mensagem da requisição, campos separados por LF, sem LF final:

```text
LANO-REQUEST-V1
POST
/api/inventarios
<agenteId>
<timestamp>
<nonce>
<SHA256 dos bytes do corpo, hexadecimal>
```

O corpo é assinado e enviado como o mesmo array de bytes, incluindo eventual BOM
UTF-8 produzido pelo Windows PowerShell. Não se ordena nem serializa novamente o
JSON para conferir a assinatura. Query strings, cabeçalhos de autenticação
duplicados e `Forwarded`/`X-Forwarded-*` não são aceitos.

A resposta 201 traz `X-Inventory-Response-Signature` com HMAC da mensagem:

```text
LANO-RESPONSE-V1
<assinatura da requisicao>
<nonce>
201
<SHA256 dos bytes do corpo da resposta, hexadecimal>
```

## Verificação

Foram adicionados testes de alteração de corpo, repetição concorrente,
persistência, horário, revogação, rotação, rollback e interoperabilidade real
PowerShell/API com conferência da confirmação assinada. Os testes usam chaves
fictícias e SQLite temporário. Execute na raiz:

```powershell
.\.venv\Scripts\python.exe -W error::ResourceWarning -m unittest discover -s server/tests -v
powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File collector/tests/test-autenticacao.ps1
powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File collector/tests/test-transporte.ps1
```

Arquivos desta etapa: `server/assinaturas.py`, `server/http_agentes.py`,
`server/main.py`, `server/database.py`, `server/executar_servidor.py`,
`server/server-settings.example.json`, `collector/assinatura-agente.ps1`,
`collector/enviar-inventario.ps1`, `collector/transporte-agente.ps1`,
`collector/tests/test-transporte.ps1`, `server/tests/test_comparacao.py`,
`server/tests/test_http_assinado.py`, este documento, `README.md` e a nota em
`docs/HTTPS.md`. Configurações locais ficam em `config/`, fora do versionamento.
