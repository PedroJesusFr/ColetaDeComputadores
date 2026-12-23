# Coleta solicitada pelo dashboard

**Segurança atualizada em 11/12/2026:** pedidos de coleta agora exigem login
com JWT e perfil operador ou administrador. A sessão automática descrita
como comportamento local inicial foi substituída. Consulte
[AUTENTICACAO-DASHBOARD.md](AUTENTICACAO-DASHBOARD.md).

Implementada em 04/12/2026. No TI, abra `http://127.0.0.1:5173`, entre em **Ver detalhes** de um computador e clique em **Atualizar dispositivo**.

**Evolução para versão 3:** o pacote atual inicia junto do Windows e aguarda
pedidos em segundo plano. Use o pacote e os passos de
[ESCUTA-CONTINUA.md](ESCUTA-CONTINUA.md). As referências a consulta a cada minuto
e ao pacote anterior abaixo registram a implementação inicial da versão 2.

O servidor registra o pedido. O agente consulta pedidos a cada minuto, executa o coletor local existente e envia um inventário novo. O dashboard acompanha os estados **Aguardando o agente**, **Coletando inventário**, **Atualização concluída** ou **Falha na atualização**. Ao concluir, recarrega as especificações e a comparação com a coleta anterior.

## Atualizar o piloto PC

A primeira coleta do PC já foi recebida em 03/12/2026. O agente antigo precisa ser atualizado uma vez para receber pedidos do dashboard.

Pacote preparado, reutilizando exatamente a credencial existente:

`data/pacotes/agentes/v2-coleta-manual/PC/PC-atualizacao-manual-20261204-091333.zip`

Copie o ZIP para o **PC**, extraia e abra PowerShell **como administrador** na pasta extraída:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\collector\instalar-agente.ps1
```

O instalador atualiza a mesma pasta `C:\ProgramData\LanobrasilInventory` e as tarefas existentes, sem cadastrar outro agente nem trocar a credencial. Acrescenta `Lanobrasil Inventory - Solicitacoes`, executada como SYSTEM a cada minuto, inclusive em notebooks na bateria e sem usuário conectado. O ZIP contém uma credencial individual; transfira por meio controlado e não use em outro computador.

Depois da atualização, aguarde o contato do agente aparecer no dashboard e solicite uma coleta. Essa instalação física e a coleta solicitada no PC ainda dependem da execução no próprio equipamento.

## Conexão e falhas

- Computador desligado, suspenso ou fora da LAN/VPN: o pedido aguarda a reconexão. A tarefa não acorda o equipamento.
- Pedido recebido pelo agente: prazo de dez minutos para concluir. Falha ou prazo esgotado aparece no dashboard, permitindo tentar novamente.
- Cliques repetidos reutilizam o pedido ativo. Uma trava local impede coleta semanal, reenvio e coleta manual simultâneos.
- A coleta manual fica na fila antes do envio. O agente só a remove após validar a confirmação assinada.
- Reenvio idêntico da mesma coleta manual não duplica o histórico. Essa deduplicação não abrange coletas semanais antigas sem identificação de pedido.
- A coleta semanal continua independente. Fora da empresa, é necessária uma VPN com rota e permissão de acesso ao servidor.

## Limites de acesso

O gerenciamento do dashboard permanece local ao TI. A sessão automática usa cookie HttpOnly/SameSite Strict e token CSRF, com validação de origem e endereço local. Isso protege a operação no contexto local; não constitui autenticação multiusuário para publicar o dashboard na LAN.

Os agentes continuam por HTTP assinado na porta 8001. Consultas e respostas são autenticadas, vinculadas ao computador e protegidas contra repetição. O transporte não criptografa o inventário. Nenhuma senha ou chave é mostrada pelo dashboard.

O agente aceita somente a ação fixa `coletar_inventario`, executando o coletor instalado. O servidor não envia scripts, comandos de terminal ou URLs para execução. As rotas novas são `POST /api/agentes/consultar` e `POST /api/agentes/resultado`; ambas exigem assinatura individual e têm respostas assinadas.

## TI e validação

O TI usa a tarefa adicional `Lanobrasil Inventory - Solicitacoes TI`, com a conta atual. Ela depende de uma sessão iniciada desse usuário; pode funcionar com a tela bloqueada. Essa adaptação preserva a tarefa semanal legada, seus argumentos, conta e horário. Os agentes instalados pelo pacote usam SYSTEM e não têm essa dependência.

Correção em 04/12: a consulta do TI passou a iniciar por `wscript.exe` e
`collector/consultar-ti-oculto.vbs`, que executa somente o runner local no modo
`Consultar`, sem janela. O inicializador aguarda o PowerShell e devolve seu código
de saída ao Agendador. Isso elimina a janela que aparecia a cada minuto com a
ação anterior. A tarefa semanal legada continua intacta. A execução corrigida
retornou código zero e atualizou o contato do agente no servidor.

Foram concluídas duas solicitações reais no TI, incluindo uma retirada automaticamente pela tarefa de um minuto. O fluxo passou pela API utilizada pelo dashboard e confirmou a associação do inventário ao pedido. A inspeção visual pelo navegador não estava disponível nesta sessão.

O histórico passou de seis para oito coletas. Os seis registros anteriores e os cadastros de agentes foram comparados com o backup e preservados; SQLite íntegro. Backup anterior à alteração:

`data/backup/inventory-antes-atualizacao-manual-20261204-090842-998703.db`

A entrada do servidor, firewall e portas Docker não foram alterados nesta etapa.

Foram aprovados 95 testes Python e 43 verificações PowerShell. Cobrem sessão/CSRF, assinaturas, isolamento entre agentes, concorrência, expiração, falha e rollback, reenvio sem duplicação, preservação de credenciais e execução real do runner PowerShell contra API temporária. O dashboard compilou; o lint apontou somente o aviso preexistente de `Date.now()` durante renderização. Veja os comandos de teste no README.
