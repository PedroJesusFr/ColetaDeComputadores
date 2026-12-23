# Instalação em PCs e notebooks

**Base atual: v4 com atualizador pela rede.** Pacote do PC:
`data/pacotes/agentes/v4-atualizacao-rede/PC/PC-20261210-153206.zip`.
Consulte [ATUALIZACAO-REDE.md](ATUALIZACAO-REDE.md). As versões abaixo ficam
preservadas como histórico.

**Pacote atual:** `data/pacotes/agentes/v3-inicio-windows/PC/PC-inicio-windows-20261204-110853.zip`.
Inclui a escuta iniciada com o Windows, sem login e sem janelas. Consulte
[ESCUTA-CONTINUA.md](ESCUTA-CONTINUA.md). Substitui os pacotes anteriores abaixo.

Atualização de 02/12/2026: o operador executou a liberação administrativa da LAN.
Foi confirmado o listener em `192.168.0.109:8001`, saúde HTTP 200, regra TCP 8001
limitada a `192.168.0.0/24` nos perfis Domínio/Privado e API do dashboard ativa
somente em `127.0.0.1:8000`. Os contêineres Docker permaneceram ativos com as
mesmas portas. A primeira coleta do PC foi recebida em 03/12/2026.

Atualização de 04/12/2026: para receber pedidos pelo dashboard, utilize
`data/pacotes/agentes/v2-coleta-manual/PC/PC-atualizacao-manual-20261204-091333.zip` e reexecute o instalador
no PC. A credencial existente foi preservada. Veja [ATUALIZACAO-MANUAL.md](ATUALIZACAO-MANUAL.md).

O agente funciona com conta local e não exige ingresso no Active Directory.
É necessário Windows PowerShell 5.1 e uma conta com permissão de administrador
para instalar. Depois da instalação, as tarefas executam como SYSTEM, sem senha
armazenada e sem depender de usuário conectado.

## Estado do piloto PC

Pacote inicial criado em 02/12/2026 (substituído pelo pacote de atualização acima):

`data/pacotes/agentes/v1-coleta-programada/PC/PC-20261202-141042-929338.zip`

Esse ZIP contém a credencial do computador **PC**. Transfira por meio controlado
e não o publique em compartilhamento aberto. Não reutilize em outros nomes de
computador. O pacote não contém Python, Node.js, SQLite, banco central, chave
compartilhada ou arquivos de outros projetos.

Na etapa de 02/12, 75 testes Python e 33 verificações PowerShell foram aprovados. Foram verificados os
gatilhos e condições das tarefas, permissões previstas, fila durante indisponibilidade
da rede, preservação diante de confirmação inválida e envio real PowerShell/API.
As verificações não registraram tarefas de instalação no TI. Uma coleta real
do TI validou o novo fluxo com fila, que foi esvaziada somente após confirmação.
O histórico passou de quatro para cinco coletas, preservando as quatro anteriores.

Backup anterior ao cadastro do piloto:
`data/backup/inventory-antes-piloto-PC-20261202-141042-929338.db`.
A credencial do PC está cadastrada e sua primeira coleta foi confirmada.
A atualização para receber pedidos manuais ainda precisa ser instalada no PC. O agente e a tarefa semanal
legados do TI foram preservados.

## 1. Publicar a entrada do servidor na LAN

No TI, em PowerShell **como administrador**:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Users\Expol\Documents\Dev\PROJETOS-PEDRO\Lanobrasil-Inventory\server\habilitar-rede-agentes.ps1" -Aplicar
```

Sem `-Aplicar`, o script apenas mostra e verifica o plano. As alterações são:

- Entrada dos agentes em `192.168.0.109:8001`, mantendo a API do dashboard em
  `127.0.0.1:8000`.
- Regra nova e identificada de entrada TCP 8001, endereço local `192.168.0.109`,
  origem `192.168.0.0/24`, apenas perfis Domínio e Privado.
- Atualização da URL do agente TI para esse endereço e reinício somente da tarefa
  `Lanobrasil Inventory Server`.

O script verifica se a porta 8001 pertence ao mesmo processo da API local. Se
outro serviço usar a porta, aborta antes de qualquer alteração. Na verificação
deste ambiente, 8000 e 8001 já pertenciam ao Inventory; não havia contêiner Docker
publicado em 8001. Não altera Docker, DNS, DHCP nem regras de outros serviços.
Preserva as configurações anteriores e tenta revertê-las se a ativação falhar.

A sessão de execução do agente de desenvolvimento não está elevada. A regra foi
aplicada pelo operador em sessão administrativa e conferida após sua execução.
O handoff do projeto exige autorização explícita para alterações de firewall.

Depois da aplicação, abra no computador PC:

`http://192.168.0.109:8001/health`

O resultado esperado contém `"transporte":"http-assinado-v1"`. Isso verifica a
conectividade; o teste completo é a coleta assinada após instalar o agente.

## 2. Instalar no computador PC

1. Copie o ZIP exclusivo para o PC e extraia seu conteúdo.
2. Abra PowerShell **como administrador**, entre na pasta extraída e execute:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\collector\instalar-agente.ps1
```

O instalador confere se o nome real do dispositivo é PC antes de alterar o
destino. A instalação fica em `C:\ProgramData\LanobrasilInventory`, com acesso
restrito a SYSTEM e administradores. Pastas de destino não reconhecidas e tarefas
de outros aplicativos não são sobrescritas. Instalações antigas do TI são
detectadas e preservadas.

São criadas três tarefas:

| Tarefa | Execução |
| --- | --- |
| Lanobrasil Inventory - Coleta | Sexta-feira, às 11h, com recuperação de execução perdida |
| Lanobrasil Inventory - Reenvio | A cada 30 minutos e após iniciar o Windows, somente para arquivos pendentes |
| Lanobrasil Inventory - Solicitacoes | Inicia com o Windows e permanece aguardando pedidos, sem login |

As tarefas permitem execução na bateria, não são interrompidas ao retirar da
tomada e não exigem usuário conectado. Não acordam um notebook desligado. Quando
uma coleta semanal é recuperada, a data é a da coleta real, sem inventar um
inventário retroativo da sexta-feira.

A instalação solicita uma coleta inicial. Aguarde o resultado no dashboard,
pesquisando **PC**. Se o computador não estiver na lista do AD, o inventário
recebido aparecerá como fora do AD. Com o agente atualizado, o botão **Atualizar dispositivo**
solicita uma coleta nova e acompanha sua conclusão.

Para conferir o pacote sem instalar:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\collector\instalar-agente.ps1 -ValidarSomente
```

Reexecutar o instalador atualiza a mesma instalação e substitui as tarefas com
os mesmos nomes, sem criar duplicatas. Uma credencial diferente só é aceita com
`-AtualizarCredencial`, após planejar sua rotação no servidor.

## Notebooks fora da empresa e falhas de rede

As coletas são salvas em `data\pendentes` antes de tentar enviar. Sem acesso ao
TI, permanecem no disco; o reenvio não faz nova coleta e só apaga cada arquivo
depois de conferir a resposta assinada. O lote é limitado a dez arquivos por
execução. Uma trava de arquivo impede coleta e reenvio simultâneos.

Fora da rede da empresa, o notebook precisa de VPN com rota até o TI. A regra
preparada permite apenas `192.168.0.0/24`; uma VPN com outra faixa exige uma regra
adicional autorizada. Este projeto não instala VPN nem publica o serviço na
internet. Sem LAN/VPN, a fila fica aguardando o próximo acesso.

O transporte continua HTTP assinado, sem criptografar os inventários. O relógio
do PC precisa estar sincronizado, pois a assinatura tem tolerância de cinco minutos.
O endereço do TI precisa permanecer estável; nenhuma reserva DHCP foi alterada.

Se o servidor gravar uma coleta e a conexão cair antes de o agente receber a
confirmação, o reenvio pode produzir um registro duplicado. A fila evita descartar
coletas sem confirmação. Coletas manuais identificadas pelo pedido são deduplicadas;
coletas semanais sem esse identificador ainda podem gerar duplicatas nessa situação.

## Verificação e desinstalação

Logs: `C:\ProgramData\LanobrasilInventory\logs\agentes\PC.log`.
Se o pacote recusar o nome, confira **Configurações → Sistema → Sobre → Nome do
dispositivo**. Conta local, usuário conectado e nome do computador são coisas distintas.

Para remover, execute como administrador no PC:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\ProgramData\LanobrasilInventory\collector\desinstalar-agente.ps1
```

São removidas apenas as tarefas reconhecidas e a pasta validada da instalação,
incluindo pendências locais. Confirme os recebimentos antes de desinstalar.
O histórico central não é apagado. Revogue a credencial no TI separadamente:

```powershell
.\.venv\Scripts\python.exe server/gerenciar_agentes.py revogar PC
```

## Preparar outros computadores

Na raiz do projeto no TI, use um nome de dispositivo e uma pasta nova para cada
pacote. Não distribua a credencial do PC para outras máquinas:

```powershell
.\.venv\Scripts\python.exe server/preparar_pacote_agente.py NOME-DO-NOTEBOOK
```

O comando cadastra a credencial, cria a pasta e um ZIP protegido com os scripts
necessários. Não instala nada remotamente. Cadastro duplicado ou pasta existente
causam falha sem substituir os dados anteriores. A distribuição por GPO continua
como etapa futura, após validar este piloto.
