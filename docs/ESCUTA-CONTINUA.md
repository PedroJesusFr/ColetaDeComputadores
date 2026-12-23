# Agente iniciado com o Windows

Atualização de 04/12/2026. O agente versão 3 fica em segundo plano aguardando
pedidos do dashboard. Não abre um PowerShell novo a cada minuto e não coleta
hardware enquanto está aguardando.

## PCs e notebooks

Pacote exclusivo do piloto PC, preservando a credencial atual:

`data/pacotes/agentes/v3-inicio-windows/PC/PC-inicio-windows-20261204-110853.zip`

Extraia no PC e execute PowerShell **como administrador** na pasta extraída:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\collector\instalar-agente.ps1
```

A instalação existente é atualizada na mesma pasta. A tarefa
`Lanobrasil Inventory - Solicitacoes` passa a iniciar com o Windows, como SYSTEM,
com atraso de 30 segundos, sem login, sem janela e sem limite de duração. O
instalador também a inicia imediatamente, dispensando reiniciar o computador.
Se o processo encerrar com falha, o Agendador tenta reiniciá-lo.

As tarefas de coleta semanal e reenvio continuam separadas. A escuta ociosa não
segura a trava usada pela coleta. Os gatilhos e condições permitem uso na bateria.
Um notebook suspenso ou desligado não recebe pedidos; ao retornar e reconectar,
retoma a comunicação. Fora da empresa, continua necessária LAN/VPN até o TI.

Não é um serviço registrado no Gerenciador de Serviços: é uma tarefa de
inicialização que mantém um único processo PowerShell em segundo plano. Não
requer programa de terceiros nem abre porta de entrada no computador cliente.

## TI

O script abaixo adapta somente a tarefa adicional de pedidos, preservando a
tarefa semanal legada. Em uma sessão administrativa, registra SYSTEM e início
com o Windows. Sem elevação, registra início ao entrar no Windows com o usuário
atual, sem janela:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Users\Expol\Documents\Dev\PROJETOS-PEDRO\Lanobrasil-Inventory\collector\registrar-solicitacoes-ti.ps1"
```

Nesta sessão, o TI foi configurado **ao entrar no Windows**, pois não havia
elevação administrativa. O início antes do login fica pendente da execução do
mesmo comando como administrador. A escuta já está ativa na sessão atual.

## Como o botão avisa o agente

O agente envia uma requisição assinada para `POST /api/agentes/aguardar`, com
`{"versao":3}`. O servidor deixa a requisição aguardando por até 20 segundos.
Quando um pedido é criado, acorda imediatamente a conexão daquele computador
e devolve somente a ação fixa `coletar_inventario`, com resposta assinada.

Sem pedidos, responde vazio ao término da espera; o mesmo processo renova a
requisição. Essa renovação mantém a conexão utilizável sem abrir processos
periódicos. Após erro, o agente tenta reconectar com intervalos progressivos de
5 até 60 segundos, sem repetir mensagens idênticas no log a cada tentativa.
O endpoint de consulta da versão 2 continua disponível para agentes anteriores.

Não há execução de comandos recebidos, chaves no dashboard, mudança de porta,
certificadora ou alteração de firewall. O transporte permanece HTTP assinado,
sem criptografar o conteúdo. O nonce é reservado antes da espera e a credencial
é conferida novamente antes de entregar o pedido.

## Validação

Um pedido real do TI concluiu em aproximadamente 1,7 segundo, com o processo
residente já em execução. A coleta foi associada ao pedido e o histórico foi
preservado. Backup consistente anterior à ativação:

`data/backup/inventory-antes-agente-continuo-20261204-110816.db`

Foram aprovados 99 testes Python e 46 verificações PowerShell, além da análise
de sintaxe dos scripts. Build do dashboard aprovado; lint somente com o aviso
preexistente de `Date.now()` durante renderização. Os nove registros anteriores
do histórico e os dois cadastros de agentes foram preservados. A coleta real
acrescentou o décimo registro, com SQLite íntegro.

Os testes verificam assinatura, repetição, revogação durante a espera,
isolamento entre computadores, cancelamento da conexão e notificação após o
clique. Uma integração com PowerShell real valida o processo ocioso sem coletar,
coletas sucessivas no mesmo processo, reconexão após erro HTTP e continuidade
após falha de coleta. As configurações de início no boot/SYSTEM são inspecionadas
sem registrar tarefas de teste. O PC ainda precisa receber o pacote atualizado;
não foi reiniciado nenhum equipamento para esta validação.
