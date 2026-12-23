# Lanobrasil Inventory

Inventário interno com FastAPI, SQLite, dashboard React e coletores PowerShell.

## Instalação do zero

O repositório contém código e documentação. Bancos, usuários, senhas, chaves e
instaladores já gerados não são publicados. Para uma instalação nova, use um
servidor Windows com Docker Desktop em modo Linux e PowerShell:

```powershell
git clone https://github.com/PedroJesusFr/ColetaDeComputadores.git
cd ColetaDeComputadores
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\server\preparar-empresa.ps1 -Identificador empresa-exemplo -Empresa "Empresa Exemplo" -IpServidor 192.168.1.10 -Iniciar
```

Substitua o nome e o IP pelo servidor da empresa. A conta `admin` e uma senha
aleatória são criadas no arquivo privado
`instancias/empresa-exemplo/config/primeiro-acesso.json`. Abra o dashboard em
`http://127.0.0.1:5173` e gere os instaladores em **Agentes → Instalador único**.
Os PCs precisam de privilégios administrativos na instalação e acesso ao servidor
pela LAN/VPN. Veja [outras empresas](docs/OUTRAS-EMPRESAS.md) para portas alternativas,
AD opcional e operação do Compose com o arquivo `.env` de cada instância.

O transporte atual é HTTP assinado: os inventários não são cifrados na rede.
O projeto é destinado a rede interna/VPN; não publique suas entradas diretamente
na internet. A primeira configuração deve seguir o preparador acima: o comando
`docker compose up` sem arquivo de empresa usa os padrões da instalação original
documentada a seguir e exige seus arquivos de configuração existentes.

## Outras empresas

O preparador `server/preparar-empresa.ps1` cria instalações independentes, com
dados, usuários e chaves próprios. IP, portas e Active Directory são configuráveis.
Veja [docs/OUTRAS-EMPRESAS.md](docs/OUTRAS-EMPRESAS.md). A distribuição limpa do
código é gerada por `server/empacotar_aplicacao.py`, sem dados da instalação atual.

## Execução atual: Docker

Servidor e dashboard estão no projeto Docker Compose `lanobrasil-inventory`.
Abra **http://127.0.0.1:5173**. O dashboard usa uma compilação de produção;
não precisa manter PowerShell, npm ou Vite abertos.

```powershell
docker compose up -d
docker compose ps
```

O endereço dos agentes continua `http://192.168.0.109:8001`. Banco e pacotes
persistem em `data/`; configurações e chaves são montadas de `config/`, somente
para leitura. O marcador `config/docker-ativo.json` impede o inicializador
Windows antigo de disputar as portas. Veja [docs/DOCKER.md](docs/DOCKER.md)
para atualização, backup, dependência do Docker Desktop e retorno ao Windows.

## Transporte atual dos agentes

O coletor v5 acrescenta IPv4/IPv6 por adaptador em **Ver detalhes → Rede e IPs**.
O envio foi confirmado no TI. A distribuição encontrou um defeito no bootstrap
instalado; o reparo e o estado do rollout estão em
[docs/COLETA-IPS.md](docs/COLETA-IPS.md). Não considere todos os PCs atualizados
até conferir suas versões e a chegada de uma nova coleta.

Para instalar em vários PCs com o **mesmo ZIP**, entre como administrador no
dashboard → **Agentes → Instalador único**. Gere um lote, baixe e extraia o
pacote em cada PC. No PowerShell como administrador, execute
`powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\instalar.ps1`.
O nome e a credencial individual são preparados automaticamente. Veja
[docs/INSTALADOR-UNICO.md](docs/INSTALADOR-UNICO.md).

A coleta pelo botão **Atualizar dispositivo** está implementada. Consulte
[docs/ATUALIZACAO-MANUAL.md](docs/ATUALIZACAO-MANUAL.md) para uso e atualização do agente PC.
O pacote atual inicia junto com o Windows e aguarda pedidos em segundo plano:
[docs/ESCUTA-CONTINUA.md](docs/ESCUTA-CONTINUA.md).
O pacote base **v4** acrescenta atualização do coletor pela rede, pela aba
**Agentes** do dashboard. Instale essa base uma vez; as versões seguintes do
código podem ser publicadas e enviadas pelo TI. Veja
[docs/ATUALIZACAO-REDE.md](docs/ATUALIZACAO-REDE.md).

Os arquivos de distribuição ficam em `data/pacotes/agentes/<versão>/<computador>/`.
O índice `data/pacotes/LEIA-ME.txt` identifica a versão atual e as anteriores;
`data/pacotes/servidor-ti/` reúne as instruções locais do servidor. Novos pacotes
são organizados automaticamente quando `--saida` não é informado ao gerador.

O fluxo escolhido é **HTTP com envios e confirmações assinados**, sem
certificadora ou certificados. A chave individual não é transmitida. Assinaturas
HMAC-SHA256, horário e nonce identificam o agente e impedem alteração e repetição
de envios. **Os dados do inventário não são criptografados no transporte.**

A API do dashboard permanece em `http://127.0.0.1:8000`. A entrada exclusiva dos
agentes usa a porta 8001, habilitada explicitamente por `config/server-settings.json`.
Veja [docs/HTTP-AGENTES.md](docs/HTTP-AGENTES.md) para configuração e limitações.

Instalador, desinstalador e fila para PCs/notebooks estão preparados. O pacote
individual do piloto **PC** e os passos de liberação da LAN/instalação estão em
[docs/INSTALACAO-AGENTES.md](docs/INSTALACAO-AGENTES.md). A conta pode ser local;
somente a instalação exige privilégio administrativo. O recebimento do piloto
já foi confirmado. Para receber pedidos do dashboard, atualize o agente conforme o documento acima.

## Comparação de inventários

`GET /api/computadores/{nome}/comparar` compara as duas últimas coletas
**recebidas**, pela ordem dos IDs do histórico. O nome é normalizado para maiúsculas.

- Computador desconhecido: HTTP 404, `Computador nao encontrado`.
- Uma única coleta: HTTP 200, `comparavel: false`.
- Duas coletas: HTTP 200 com IDs, datas, `houve_alteracoes`, contagem e valores
  `antes`/`depois` de cada componente alterado.
- Datas de coleta, espaço livre e ordem dos componentes não geram alterações.
- Coletas idênticas continuam preservadas no histórico.
- Discos identificados pela interface USB ou pela palavra USB no modelo aparecem
  separadamente em `Discos USB externos`, com `tipo: periferico_usb`. Os demais
  componentes usam `tipo: configuracao`. Uma mudança USB pode ser temporária;
  a comparação não prova uma substituição definitiva. A identificação depende
  das informações fornecidas pelo Windows.

A aba **Alterações entre coletas**, em **Ver detalhes**, consulta a comparação ao abrir e mostra datas,
valores anteriores/atuais, ausência de alterações, histórico insuficiente e erro
com opção de tentar novamente. A consulta não solicita uma nova coleta.

## Organização do dashboard

**Ver detalhes** organiza as especificações em blocos de processador, módulos
de RAM, discos e unidades com barras de ocupação, identificação e BIOS.
Inclui atalhos de navegação e **Copiar resumo**, mantendo o azul escuro.
Veja [docs/DETALHES-ESPECIFICACOES.md](docs/DETALHES-ESPECIFICACOES.md).

Computadores podem receber **apelidos somente no dashboard**, sem mudar o nome
do Windows, da rede ou das credenciais. Use **Apelido** na lista ou **Editar
apelido** nos detalhes. Pesquisa, limpeza e agentes mostram o nome de exibição
junto do identificador original. Consulte [docs/APELIDOS.md](docs/APELIDOS.md).

O dashboard agora exige **login com JWT e perfis de permissão**. Apenas
operadores e administradores podem solicitar novas coletas. O primeiro acesso
está no arquivo privado `config/primeiro-acesso.json`; criação de contas,
bloqueio e troca de perfil são feitos localmente pelo administrador do TI.
Veja [docs/AUTENTICACAO-DASHBOARD.md](docs/AUTENTICACAO-DASHBOARD.md).

O menu **Última limpeza** permite registrar ou corrigir manualmente a data de
limpeza de cada computador, com observação e histórico. Esse registro é
independente das coletas e não exige reinstalar o agente. Veja
[docs/LIMPEZAS.md](docs/LIMPEZAS.md) para uso, validação e limites.

Interface revisada em 09/12/2026, com menu lateral, tema azul escuro e quatro
indicadores que também filtram a lista. Pesquisa, tipo e situação ficam juntos;
a lista mostra 12 dispositivos por página e inclui o filtro **Fora do AD**.
Nos detalhes, as abas separam **Especificações** de **Alterações entre coletas**.
**Atualizar lista** recarrega os dados recebidos; **Atualizar dispositivo** solicita
uma coleta nova e continua exibindo seu andamento. As abas também aceitam as
teclas de seta, Home e End. O layout se adapta a telas menores.

Build e lint aprovados. As consultas de lista, AD, detalhes e comparação foram
conferidas pela API. A inspeção visual no navegador não pôde ser feita nesta
sessão, pois o controle nativo do computador estava indisponível.

## Testes locais

Na raiz do projeto, com o ambiente virtual existente:

```powershell
.\.venv\Scripts\python.exe -W error::ResourceWarning -m unittest discover -s server/tests -v
powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File collector/tests/test-autenticacao.ps1
powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File collector/tests/test-transporte.ps1
powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File collector/tests/test-notebook.ps1
powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File collector/tests/test-solicitacoes.ps1
powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File collector/tests/test-atualizacao.ps1
Push-Location dashboard
npm.cmd run build
npm.cmd run lint
Pop-Location
```

Os testes usam a aplicação ASGI e bancos SQLite temporários. Não gravam no banco
de inventário nem dependem de pytest/httpx. A autenticação dos testes utiliza
chaves fictícias. Os scripts de verificação PowerShell não coletam hardware nem
enviam dados. Os testes de integração podem abrir listeners locais temporários
para validar envios fictícios e confirmações assinadas.

## Credenciais individuais dos agentes

O envio assinado usa `X-Inventory-Agent-Id`, `X-Inventory-Timestamp`,
`X-Inventory-Nonce` e `X-Inventory-Signature`. Cada cadastro pertence a um único
nome de computador. A chave aleatória de 256 bits fica no agente; o hash SHA-256
armazenado no servidor é a chave derivada utilizada pelo HMAC. **Esse hash é um
segredo equivalente para assinar; banco e backups precisam de acesso restrito.**
Uma credencial não pode enviar inventário em
nome de outro computador. A tabela `agentes` é criada na inicialização, sem
substituir as tabelas ou os registros de inventário existentes.

A administração individual continua local, via `server/gerenciar_agentes.py`.
O instalador único permite cadastro na LAN usando uma autorização temporária
de lote gerada por um administrador autenticado no dashboard. Revogar o lote
encerra novos cadastros; revogar um agente continua sendo uma ação distinta.
Restrinja o acesso ao diretório do servidor e ao banco às contas autorizadas
da TI. Os comandos não imprimem chaves nem hashes.

Antes da primeira ativação, faça um backup SQLite consistente e reinicie o
backend para carregar o código novo. Não cadastre o TI enquanto o processo
antigo ainda estiver atendendo à API: ele não reconhece credenciais individuais.

Exemplo de ativação local **após atualizar o servidor**, na raiz do projeto:

```powershell
.\.venv\Scripts\python.exe server/gerenciar_agentes.py criar TI --saida config/agent-credentials.json
.\.venv\Scripts\python.exe server/gerenciar_agentes.py listar
```

O nome deve corresponder ao nome real do computador, não a um apelido. O arquivo
é criado sem sobrescrever um arquivo existente. No Windows, já nasce com DACL
protegida, permitindo acesso somente ao usuário executor, SYSTEM e
administradores locais. Nenhuma credencial é exibida no terminal ou no frontend.
O envio assinado exige `config/agent-credentials.json`. Um arquivo individual
inválido causa falha; o script de envio não usa chave compartilhada como fallback.

Rotação e revogação:

```powershell
.\.venv\Scripts\python.exe server/gerenciar_agentes.py rotacionar TI --saida config/agent-credentials-nova.json
.\.venv\Scripts\python.exe server/gerenciar_agentes.py revogar TI
```

Na rotação, a chave anterior é invalidada imediatamente após a exportação bem
sucedida. Substitua o arquivo ativo pelo novo arquivo protegido antes da próxima
coleta; planeje essa troca em janela de manutenção. A rotação também reativa um
cadastro revogado. Falha de exportação não troca a chave no banco.

Na compatibilidade antiga da API local, `config/agent-key.txt` continua válido somente para o próprio
computador servidor, em conexão direta de loopback, enquanto ele não possuir
cadastro individual. Após cadastrar ou revogar um computador, a chave antiga
não pode contornar esse cadastro. Remover ou esvaziar o arquivo de chave do
servidor e reiniciar o backend desabilita o modo legado; a autenticação individual
continua funcionando.

O recebimento remoto padrão passa pelo listener HTTP dos agentes e exige
assinatura individual. Esse listener rejeita o cabeçalho de chave em texto.
O trabalho anterior de HTTPS permanece desativado e não é requisito para avançar.
Coletas solicitadas pelo dashboard usam sessão local e agentes autenticados.
A distribuição para outras estações continua por pacote individual. O agendamento semanal não foi alterado.

## Diagnóstico de rota e atualização do servidor

O inicializador `server/iniciar-servidor.ps1` executa `server/executar_servidor.py`
no ambiente virtual do projeto, com diretório de trabalho `server`. A API local
continua em `127.0.0.1:8000`; o listener HTTP dos agentes depende da configuração
explícita em `config/server-settings.json`. A tarefa é `Lanobrasil Inventory Server`.
Ele não usa `--reload`: salvar arquivos Python não atualiza um processo já iniciado.

```powershell
(Invoke-RestMethod 'http://127.0.0.1:8000/openapi.json').paths.PSObject.Properties.Name
Invoke-RestMethod 'http://127.0.0.1:8000/api/computadores/TI/comparar' | ConvertTo-Json -Depth 10
Get-NetTCPConnection -LocalPort 8000 -State Listen | Select-Object LocalAddress,OwningProcess
```

Na inspeção de 30/11/2026, a rota já constava no OpenAPI e respondeu HTTP 200,
comparando os IDs 1 e 2 do TI, sem alterações. O erro original `Not Found` não foi
reproduzido; sua causa histórica não pôde ser confirmada. A rota
`/api/computadores/{nome}` corresponde a apenas um segmento e não captura
`/api/computadores/{nome}/comparar`.

Após mudanças no backend, reinicie a tarefa em uma sessão com permissão para
gerenciá-la e confira o OpenAPI e `logs/stderr.log`. Aguarde a tarefa encerrar
antes de iniciá-la novamente; não execute uma segunda instância na porta 8000.
Na etapa de comparação de 30/11/2026, o processo não foi reiniciado. Na etapa
de autenticação de 01/12/2026, a tarefa foi reiniciada e a nova API foi validada.

## Validação da autenticação em 01/12/2026

- 40 testes Python e 7 verificações PowerShell aprovados, incluindo identidade,
  revogação, rotação, ausência de fallback e permissões NTFS do arquivo exportado.
- Backup consistente criado antes da atualização:
  `data/backup/inventory-antes-auth-20261201-140004-289984.db`.
  O backup anterior de 30/11 foi preservado.
- Backend reiniciado pela tarefa existente, que permanece em execução.
- Credencial individual do TI ativada em `config/agent-credentials.json`, com
  DACL restrita verificada. O conteúdo da credencial não foi exibido.
- Coleta e envio reais do TI concluídos com autenticação individual (HTTP 201).
  O histórico passou de duas para três coletas; os dois registros anteriores
  foram comparados com o backup e preservados integralmente. SQLite íntegro.
- Tentativa de enviar como outro computador rejeitada com HTTP 403; chave
  compartilhada para o TI já migrado rejeitada com HTTP 401. Esses testes não
  adicionaram inventários ao histórico.
- Agendamento semanal existente conferido: sexta-feira, 11h, intervalo de uma
  semana. A tarefa do agente não foi alterada.

Arquivos desta etapa: `server/agentes.py`, `server/gerenciar_agentes.py`,
`server/database.py`, `server/main.py`, `collector/autenticacao-agente.ps1`,
`collector/enviar-inventario.ps1`, `server/tests/test_agentes.py`,
`server/tests/test_comparacao.py`, `collector/tests/test-autenticacao.ps1` e este README.

## Próximas etapas do handoff

A autenticação individual já está implementada e ativa no TI. A atualização
manual autenticada está implementada. Instalador/desinstalador e suporte a fila
de notebooks estão preparados; a entrada na LAN foi ativada pelo operador e
verificada. O PC já enviou inventário; falta atualizar seu agente e validar o pedido pelo dashboard. O fluxo
atual dos agentes é HTTP assinado; não depende de emissão de certificados.
Antes de distribuir agentes,
validar a comunicação segura e as permissões de cada dispositivo. O fluxo
semanal existente permanece sob o Task Scheduler.

Rodar o Dashboard:

cd "C:\Users\Expol\Documents\Dev\PROJETOS-PEDRO\Lanobrasil-Inventory\dashboard"
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
