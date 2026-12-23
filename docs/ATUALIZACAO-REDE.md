# Atualização dos agentes pela rede

Implementada em 10/12/2026, usando HTTP assinado e a conexão de saída já existente
dos agentes. Não habilita WinRM, não altera firewall e não exige certificados.

## Ativação inicial no PC

As versões 1, 2 e 3 não possuem um atualizador. Precisam receber uma vez o
pacote base v4, por instalação local ou por uma ferramenta de distribuição
administrativa que a empresa já utilize. Não existe atualização automática
partindo de um agente que ainda não sabe baixar e aplicar código.

Pacote individual do piloto PC, com a mesma credencial ativa:

`data/pacotes/agentes/v4-atualizacao-rede/PC/PC-20261210-153206.zip`

Extraia no PC e execute PowerShell **como administrador** na pasta extraída:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\collector\instalar-agente.ps1
```

O instalador atualiza a mesma pasta `C:\ProgramData\LanobrasilInventory`.
Acrescenta a tarefa SYSTEM `Lanobrasil Inventory - Atualizacao`, com recuperação
após iniciar o Windows. A tarefa de escuta, a coleta semanal e o reenvio são
preservados. A pasta `bootstrap` contém o núcleo independente do atualizador.
Não há cadastro duplicado nem rotação de credencial nessa instalação.

O PC ainda precisa receber esse pacote. O TI continua com a instalação legada
no repositório de desenvolvimento; ela não é alterada remotamente. Migrar esse
caso para ProgramData exige planejar a substituição da tarefa legada, que não
foi feita nesta etapa. Não use o pacote exclusivo do PC no TI.

## Publicar e enviar novas versões

1. Altere o código do coletor no projeto do TI e valide as alterações.
2. No dashboard, abra **Agentes → Publicar versão atual**.
3. Confira a versão publicada e clique em **Enviar vN** no computador escolhido.
4. Acompanhe **Aguardando conexão**, **Instalando e verificando**, **Atualização
   confirmada** ou **Falha na atualização**.

Publicar não envia a versão automaticamente. Código idêntico reutiliza a versão
existente; código diferente recebe um número novo. Artefatos anteriores não são
sobrescritos. A versão de código começa em 4 e passa a 5, 6 etc.; o protocolo
do atualizador continua sendo 4.

O botão fica indisponível para agentes sem a base v4, credenciais revogadas,
versões iguais/anteriores ao código informado e pedidos já ativos. Computadores
sem contato recente podem receber pedidos, mas só os executam quando voltarem
à LAN ou VPN. Nenhuma porta de entrada é aberta nos clientes.

Mudanças no front e no backend continuam sendo implantadas apenas no TI;
não precisam de atualização dos agentes.

## Aplicação e recuperação

- O pedido e o download são assinados individualmente com HMAC e nonce. Um agente
  não pode baixar nem confirmar o pedido de outro computador.
- O pacote inclui somente código, sem credencial, configurações, banco ou dados
  dos computadores. SHA-256 confere o ZIP e cada script do manifesto.
- O núcleo aceita somente scripts `.ps1` com nomes simples, sem diretórios,
  nomes repetidos, links ou caminhos externos. Os arquivos essenciais precisam
  estar presentes. A sintaxe PowerShell é conferida antes da troca.
- Limites: ZIP de até 2 MB, conteúdo extraído de até 2 MB, cada arquivo com até
  512 KB e até 64 scripts. Arquivos novos precisam ser incluídos explicitamente
  na lista de publicação do servidor.
- A tarefa de atualização aguarda até dez minutos por coleta/reenvio já iniciado
  antes de trocar o código. Não apaga a fila nem altera credenciais ou conexão.
- O código anterior fica em `data\atualizacoes\<pedido>\collector-anterior`.
  A troca das pastas tem um diário persistente para recuperação após interrupção.
- A nova escuta precisa comunicar-se com o servidor e confirmar funcionamento
  em até 70 segundos. Se isso não ocorrer, o código e a versão anteriores são
  restaurados, junto com as condições habilitada/desabilitada das tarefas.
- Se faltar rede apenas na confirmação final, o código que já passou na
  verificação permanece instalado. O atualizador tenta confirmar novamente,
  sem desfazer uma instalação saudável.
- O núcleo em `bootstrap` não é atualizado por esse mecanismo. Mudanças nele
  exigem um pacote base revisado. As atualizações usuais do coletor ficam em
  `collector` e usam a distribuição pela rede.

HTTP assinado preserva autenticidade e integridade, mas não cifra o tráfego.
Publicar código é uma operação administrativa no dashboard local existente;
não há autenticação multiusuário nem publicação do gerenciamento na LAN.

## Validação e estado da implantação

- Dez testes Python novos aprovados: publicação imutável, sessão/CSRF,
  compatibilidade v3/v4, isolamento, replay, versão incorreta, artefato alterado,
  concorrência, prioridade da coleta e confirmação tardia.
- Integração Windows real em pasta temporária: worker recebe o pedido por HTTP
  assinado, baixa o ZIP, aplica o código, inicia um novo processo e confirma v5.
  Somente o Agendador é simulado; credencial e fila são comparadas byte a byte.
- Trinta verificações PowerShell do atualizador aprovadas, incluindo rejeição
  de ZIP com caminho externo, hash ou sintaxe inválida, rollback, interrupção
  entre renomeações, confirmação sem rede e recuperação das tarefas.
- Total de 81 verificações PowerShell aprovadas. Build e lint do dashboard
  aprovados. A validação do instalador usa `-ValidarSomente` em pacote temporário.
- Suíte Python completa: 118 executados, 115 aprovados e as mesmas três falhas
  preexistentes de certificados fictícios nos testes legados de HTTPS.
- Não houve instalação física no PC nem alteração de tarefas dos PCs reais.
  O teste de atualização em uma estação com tarefas SYSTEM reais depende da
  instalação inicial do pacote v4. Inspeção visual no navegador não executada.

Servidor reiniciado, versão de código v4 publicada e tela consultada pela API
do frontend. Nenhum pedido de atualização fictício foi criado no ambiente real.
Os dois inventários, as dezesseis coletas, os dois cadastros de agentes e os
registros de limpeza foram preservados integralmente; SQLite íntegro.

Backup protegido antes da implantação:
`data/backup/inventory-antes-atualizacao-rede-20261210-153206.db`.

## Arquivos principais

Servidor: `server/software_agentes.py`, `server/gerenciamento_software.py`,
`server/controle_agentes.py`, migrações em `server/database.py` e geração dos
pacotes em `server/preparar_pacote_agente.py`.

Agente: `collector/atualizacao-agente.ps1`, `collector/bootstrap-atualizacao.ps1`,
`collector/escutar-agente.ps1` e instalação/desinstalação/tarefas existentes.

Dashboard: `dashboard/src/Agentes.tsx`, navegação e estilos existentes.
