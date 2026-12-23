# Instalações independentes por empresa

Implementado em 18/12/2026. Cada empresa tem seu próprio dashboard, projeto
Docker Compose, rede, banco SQLite, usuários, chaves JWT, credenciais dos agentes
e pacotes. Empresas podem ter computadores com o mesmo nome sem conflito.
O administrador do host Docker continua sendo uma pessoa de confiança para
todas as instalações daquele host. Para empresas com administradores distintos,
use servidores próprios. Esta organização não fornece um portal público central.

## Preparar no servidor da empresa

Use o pacote limpo `Inventario-Outras-Empresas-*.zip`, extraia inteiro
e abra PowerShell na pasta extraída. Requisito: Docker Desktop em modo Linux,
em execução, com acesso à internet para a primeira construção da imagem.
Não é necessário instalar Python ou Node no servidor Windows.

Substitua o nome, identificador e IPv4 LAN pelo servidor da nova empresa:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\server\preparar-empresa.ps1 -Identificador empresa-exemplo -Empresa "Empresa Exemplo" -IpServidor 192.168.1.10 -Iniciar
```

Isso cria `instancias/empresa-exemplo/config` e `instancias/empresa-exemplo/data`,
protege a pasta no NTFS para o usuário executor, SYSTEM e administradores,
constrói a imagem `inventory-app:local`, inicializa uma conta `admin` com senha
aleatória e inicia somente o projeto `inventory-empresa-exemplo`.

O primeiro acesso fica no arquivo privado
`instancias/empresa-exemplo/config/primeiro-acesso.json`. Abra-o localmente;
nenhuma senha é mostrada pelo comando. O dashboard fica em
`http://127.0.0.1:5173`. Use Agentes → Instalador único para preparar o ZIP
destinado aos PCs dessa empresa. Cada agente recebe uma credencial individual.

Sem `-Iniciar`, o comando prepara os arquivos e a conta, deixando a entrada
de rede desligada. Um identificador existente nunca é sobrescrito. Se uma
primeira inicialização for interrompida, os arquivos são preservados para
diagnóstico; não copie dados de outra empresa para tentar completá-la.

## Várias instalações no mesmo host

Escolha portas livres e diferentes das já usadas. Por exemplo:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\server\preparar-empresa.ps1 -Identificador segunda-empresa -Empresa "Segunda Empresa" -IpServidor 192.168.1.10 -PortaDashboard 5174 -PortaApi 8002 -PortaAgentes 8003 -Iniciar
```

O dashboard dessa instalação fica em `http://127.0.0.1:5174`. Os ZIPs anunciam
`http://192.168.1.10:8003/api/inventarios`, sem exigir edição manual de scripts.
As portas internas do container são fixas, mas as portas externas são configuráveis.
Apenas a entrada dos agentes é publicada no IPv4 LAN escolhido. O dashboard e
a API humana continuam locais. O preparador não modifica firewall, DNS, WinRM
nem aplicações Docker existentes; a rede deve permitir o TCP escolhido para
os agentes. Uma porta em conflito causa erro na criação do container, preservando
os dados preparados e o serviço que já ocupava a porta.

O arquivo `.env` de cada instalação registra os parâmetros do Compose e os
caminhos absolutos das pastas exclusivas. Para iniciar ou atualizar novamente,
na raiz do pacote use **sempre** o arquivo dessa empresa:

```powershell
docker compose --env-file .\instancias\empresa-exemplo\.env -f .\compose.yaml up -d --build --wait inventory
docker compose --env-file .\instancias\empresa-exemplo\.env -f .\compose.yaml ps
docker compose --env-file .\instancias\empresa-exemplo\.env -f .\compose.yaml logs --tail 100 inventory
```

Para parar somente aquela empresa:

```powershell
docker compose --env-file .\instancias\empresa-exemplo\.env -f .\compose.yaml stop inventory
```

Não execute `docker compose up` sem selecionar a empresa: sem `.env`, o Compose
mantém os padrões da instalação original da Lanobrasil. Não copie o `.env`
gerado para outro servidor sem ajustar seus caminhos absolutos e o endereço LAN.

## Active Directory opcional

Sem AD, os computadores aparecem conforme os agentes enviam suas coletas.
A lista inicial do AD fica vazia, sem dados ou nomes de outra empresa.

Para preparar uma instalação com AD, acrescente ao comando:
`-ServidorAD dc01.empresa.local -DominioAD empresa.local`.
A consulta continua sendo feita no Windows com o módulo ActiveDirectory e
credenciais autorizadas, não no container Linux:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\collector\descobrir-computadores.ps1 -ArquivoConfiguracao .\instancias\empresa-exemplo\config\server-settings.json -ArquivoSaida .\instancias\empresa-exemplo\data\computadores-ad.json
```

As credenciais de domínio são solicitadas interativamente e não ficam no pacote.
A instalação original mantém sua compatibilidade quando os novos campos de AD
não estão configurados. Não foi realizada consulta a um AD de outra empresa
durante os testes desta funcionalidade.

## Isolamento e limites

- Novas instâncias exigem JWT e CSRF também para consultas de inventário,
  detalhes, AD e histórico. O frontend usa a sessão autenticada nessas leituras.
- Cada instância tem um nome de cookie próprio, permitindo dois dashboards
  no mesmo navegador sem sobrescrever a sessão um do outro. As origens permitidas
  correspondem às portas locais da própria empresa.
- JWTs, chaves de agentes e segredos de lotes são criados independentemente.
  Uma credencial de uma empresa não vale para a outra.
- O banco e a configuração recebem uma identificação de instalação em comum.
  O runtime recusa iniciar com uma combinação de pastas de empresas diferentes.
- A empresa original da Lanobrasil continua com seu banco, chaves, senha e
  container anteriores. A política legada de consulta pública em loopback
  não foi migrada automaticamente. O suporte novo é usado nas novas instalações.
- A distribuição usa somente código e exemplos; banco, backups, `.env`, contas,
  chaves e pacotes de agentes já cadastrados não vão no ZIP.

O transporte continua **HTTP assinado**, para LAN/VPN. Inventários não são
cifrados durante o transporte. A atualização do coletor continua executando
como SYSTEM no Windows. Esta entrega não resolve todos os pontos de segurança
da revisão anterior nem habilita publicação direta na internet. Novas empresas
ainda precisam validar um PC piloto, política de acesso, rede e backup.
O Docker Desktop precisa estar em execução para atender os agentes.

## Verificação

Oito testes novos passaram para inicialização vazia, validações, senha/chave,
recusa de sobrescrita, URL pública, origens, pareamento banco/configuração e
login obrigatório nas consultas. Regressões de autenticação e instaladores
também passaram: 30 testes nesses três grupos, além de build e lint do frontend.

A integração Docker executou duas instalações fictícias em paralelo, nas portas
55173/58000/58001 e 55174/58002/58003. Confirmou nomes de computador iguais,
inventários separados, cookies distintos no mesmo navegador, recusa de JWT,
origem e credencial de agente da outra empresa e geração de ZIP com sua própria
porta pública. Os containers de teste foram encerrados ao final. As pastas
fictícias permanecem em `instancias/teste-empresa-*`, fora do controle de versão
e da imagem. Não são empresas reais nem fazem parte do ZIP de distribuição.
