# IPs por adaptador

## Complemento: MAC no coletor v6

A versão 6 acrescenta `mac` em cada adaptador ativo com endereço IP. O valor
vem de `NetworkInterface.GetPhysicalAddress()` e é formatado em hexadecimal
com dois pontos. Endereço ausente ou todo zerado fica como não informado.
Uma falha ao consultar o MAC preserva os IPs e sinaliza resultado parcial.
O painel **Rede e IPs** e o resumo copiado incluem o campo.

O MAC é o endereço informado pelo sistema, não uma garantia de identificação
permanente: Wi-Fi pode usar endereços aleatórios. Referências:
[API do .NET](https://learn.microsoft.com/en-us/dotnet/api/system.net.networkinformation.networkinterface.getphysicaladdress)
e [endereços aleatórios no Windows](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/connect-to-a-wi-fi-network-in-windows).

Os 14 testes de rede passaram, incluindo MAC válido, vazio, zerado e falha de
consulta sem perda de IPs. Teste do backend, build e lint passaram. O TI enviou
uma coleta real com dois adaptadores e MACs formatados corretamente.

O instalador em `\\vmdc01\FileServer\Arquivos TI\ColetaPC\Lanobrasil-Instalador`
foi atualizado para v6 com cópia anterior preservada e escrita atômica por
arquivo; passou em `-ValidarSomente` pelo caminho UNC. O ZIP de origem está em
`data/pacotes/instaladores-unicos/9263d4ea6d8849e8b926071059f74ba9/Lanobrasil-Instalador.zip`.
Nenhum novo envio em massa foi disparado: a recuperação dos atualizadores
antigos ainda depende da validação de um PC com o pacote corrigido.

Backup: `data/backup/inventory-antes-mac-20261221-154401.db`.

## Histórico da primeira versão com IPs

Implementado em 21/12/2026. O coletor v5 inclui `rede` no JSON, com estado da
consulta e adaptadores ativos: nome, descrição, tipo informado pelo Windows,
endereços IPv4 e IPv6. Loopback e endereços não especificados são descartados;
adaptadores virtuais e endereços link-local podem aparecer. Não há consulta a
serviço externo de IP público nem tentativa de escolher um único IP como principal.

A coleta usa a API local
[NetworkInterface do .NET](https://learn.microsoft.com/en-us/dotnet/api/system.net.networkinformation.networkinterface?view=netframework-4.8.1),
sem depender de novas classes WMI para consultar rede. Isso não repara uma
instalação WMI já quebrada: o restante da coleta de hardware ainda usa CIM.
Falha em um adaptador produz resultado parcial; falha geral produz estado
indisponível, sem abortar a coleta de hardware apenas por falta dos IPs.

Em **Ver detalhes → Especificações → Rede e IPs**, a tela mostra os adaptadores
e IPv4, com IPv6 expansível. O resumo copiado também inclui os IPs. Eles
correspondem à última coleta e podem mudar com DHCP, Wi-Fi ou VPN.
Coletas anteriores mostram que ainda não contêm esse campo. Nenhuma migração
de esquema foi necessária: o SQLite preserva o JSON completo. Mudança de IP não
é tratada como troca de hardware na comparação de coletas.

Após confirmar uma atualização de código, o servidor agenda uma coleta na mesma
transação da confirmação. Uma confirmação repetida não cria outra coleta depois
que a primeira já terminou; falha de atualização não dispara coleta. Uma coleta
já pendente é reutilizada, sem duplicação.

## Validação e distribuição real

Dez verificações de rede em Windows PowerShell passaram: múltiplos adaptadores,
IPv4/IPv6, filtros, duplicatas, arrays JSON, falha parcial e consulta local.
O teste de persistência/compatibilidade do backend passou. As 33 verificações
do bootstrap e os 12 testes do protocolo de atualização passaram; incluem
principal SYSTEM localizado e idempotência da coleta após atualização.
Build, lint e renderização do painel com os dados reais do TI passaram.

O TI executou coleta real pelo botão do dashboard e enviou `rede.estado=coletado`
com dois adaptadores. O servidor/frontend foram atualizados no Docker e a versão
de código 5 foi publicada como artefato imutável `data/versoes-agente/v5.zip`.

O usuário autorizou atualizar todos os agentes compatíveis. Foram enviados
11 pedidos; a distribuição encontrou falhas no atualizador já instalado nos PCs.
Os pedidos ainda não iniciados foram pausados para diagnóstico, sem reenvio
automático em loop. O plano inicial está em `data/rollouts/rede-v5.json` e os
estados efetivos permanecem nas tabelas de atualizações do servidor.

Foi identificado um defeito concreto no bootstrap anterior: a checagem da
conta das tarefas aceitava `SYSTEM`/SID literal, mas não o nome localizado
`SISTEMA`. O Windows deste servidor demonstra o nome localizado em tarefas
do sistema. O novo bootstrap resolve o nome para o SID `S-1-5-18`, mantendo a
exigência de SYSTEM. Também tenta reiniciar a escuta reconhecida e habilitada
se uma falha ocorre antes de salvar o estado das tarefas. A causa em cada PC
remoto ainda depende da consulta do seu estado local; o protocolo antigo envia
apenas erro genérico e não houve acesso ao compartilhamento administrativo.

O bootstrap fica fora dos arquivos substituídos remotamente. Portanto, a correção
desse componente precisa ser aplicada uma vez pelo instalador local em um PC
piloto antes de retomar a distribuição geral. O novo pacote usa a credencial
existente em uma instalação reconhecida e preserva a fila, sem desinstalação
ou mudança do nome do computador:

`data/pacotes/instaladores-unicos/9d832488349b4e848646ba2465f4315f/Lanobrasil-Instalador.zip`

Extraia inteiro e rode como administrador na pasta extraída:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\instalar.ps1
```

O ZIP contém coletor v5 e bootstrap corrigido e passou em `-ValidarSomente`.
O lote vale até **21/12/2026 às 18:14, Brasília**; depois gere outro no dashboard.
Não use esse instalador para substituir o agente legado do TI: ele já usa o
coletor do repositório e o novo envio foi confirmado. CTB02 e PC também ainda
não reportam suporte ao atualizador remoto e precisam da base v4 para esse recurso.

Backup antes da alteração: `data/backup/inventory-antes-ips-20261221-130445.db`.
Imagem anterior: `inventory-antes-ips:20261221`. Não houve troca de chaves ou
remoção de histórico. A distribuição remota **não foi considerada concluída**.
