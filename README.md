# Coleta de Computadores

Inventário de computadores Windows para equipes de TI. Reúne especificações de hardware, informações de rede e histórico de coletas em um dashboard web, com agentes em PowerShell e servidor executado no Docker.

O projeto está em desenvolvimento e pode ser instalado em diferentes empresas. Cada instalação mantém seu próprio banco, usuários e credenciais.

## Funcionalidades

- **Especificações detalhadas:** processador, módulos de RAM, discos, espaço livre, placa-mãe, BIOS e sistema operacional.
- **Informações de rede:** IPv4, IPv6 e MAC dos adaptadores ativos, conforme a última coleta enviada.
- **Coleta pelo dashboard:** solicite uma nova coleta e acompanhe o pedido.
- **Histórico e comparação:** consulte diferenças entre as duas últimas coletas recebidas.
- **Organização dos dispositivos:** pesquise, filtre e atribua apelidos sem alterar o nome do computador no Windows ou na rede.
- **Registro de manutenção:** informe a data da última limpeza, com observações e histórico.
- **Instalador para vários PCs:** gere um ZIP com validade e limite de cadastros, mantendo uma credencial individual por computador.
- **Controle de acesso:** contas com perfis de consulta, operação e administração.

Os agentes também oferecem coleta semanal, fila de reenvio e atualização de código pela rede nas instalações compatíveis. Valide o processo em um PC piloto antes de distribuir uma atualização para vários dispositivos.

## Como funciona

1. O agente coleta as informações no próprio computador Windows.
2. Envia o inventário ao servidor pela rede interna ou VPN.
3. O servidor armazena os dados e preserva o histórico no SQLite.
4. A equipe de TI consulta os dispositivos e solicita novas coletas pelo dashboard.

O dashboard é acessado localmente no servidor. Os computadores da rede se comunicam com uma entrada separada, destinada aos agentes.

| Componente | Tecnologia | Execução |
| --- | --- | --- |
| Dashboard | React e TypeScript | Compilado com Vite e servido no Docker |
| API | Python e FastAPI | Docker |
| Banco de dados | SQLite | Pasta persistente da instalação |
| Agente | PowerShell e Agendador de Tarefas | Cada computador Windows |
| Descoberta de dispositivos | Active Directory, opcional | Windows com o módulo ActiveDirectory |

As estações não precisam de Python, Node.js ou Docker. A instalação do agente exige privilégios administrativos; suas tarefas executam em segundo plano com o Windows.

## Requisitos

**Servidor:** Windows com PowerShell, Git e Docker Desktop em modo de containers Linux. É necessário acesso à internet na primeira construção das imagens, um IPv4 LAN acessível pelas estações e portas disponíveis para a aplicação.

**Computadores inventariados:** Windows com PowerShell, privilégios de administrador para instalar ou reparar o agente e comunicação com o servidor pela rede interna ou VPN.

O domínio não é obrigatório. É possível usar computadores com conta local e notebooks. A integração com Active Directory é opcional.

## Instalação rápida

### 1. Obter o projeto

No servidor que receberá a aplicação:

```powershell
git clone https://github.com/PedroJesusFr/ColetaDeComputadores.git
cd ColetaDeComputadores
```

### 2. Preparar a instalação da empresa

Com o Docker Desktop em execução, rode:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\server\preparar-empresa.ps1 `
  -Identificador empresa-exemplo `
  -Empresa "Empresa Exemplo" `
  -IpServidor 192.168.1.10 `
  -Iniciar
```

Substitua o identificador, o nome da empresa e o IP pelos dados do seu ambiente. O IP deve ser o do **servidor**, não o de uma estação.

O preparador cria uma instalação independente em `instancias/empresa-exemplo/`, com banco vazio, chaves próprias e uma conta administrativa. Ele não sobrescreve uma instalação existente nem modifica as regras de firewall.

### 3. Acessar o dashboard

Abra **http://127.0.0.1:5173** no servidor.

O usuário inicial é `admin`. A senha é gerada aleatoriamente e fica no arquivo privado:

```text
instancias/empresa-exemplo/config/primeiro-acesso.json
```

Não existe senha padrão compartilhada entre instalações. Guarde esse arquivo em local restrito e não o envie ao repositório.

### 4. Instalar os agentes

No dashboard, entre como administrador e abra **Agentes → Instalador único**. Gere um lote, escolha sua validade e limite de novos computadores e baixe o ZIP.

Extraia o pacote inteiro no computador de destino. Na pasta extraída, abra PowerShell **como administrador** e execute:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\instalar.ps1
```

O mesmo ZIP pode ser usado em vários computadores autorizados pelo lote. Cada PC recebe sua própria credencial. Também é possível executar o instalador por um compartilhamento de rede confiável, usando o caminho completo do arquivo.

Após a instalação, confirme a chegada da primeira coleta no dashboard. Ao terminar a distribuição, revogue o lote para encerrar novos cadastros; isso não desativa os agentes já instalados.

## Portas e persistência

Portas externas padrão de uma instalação nova:

| Endereço | Finalidade |
| --- | --- |
| `127.0.0.1:5173` | Dashboard |
| `127.0.0.1:8000` | API local |
| `IP_DO_SERVIDOR:8001` | Comunicação dos agentes na LAN |

Se já houver aplicações nessas portas, informe `-PortaDashboard`, `-PortaApi` e `-PortaAgentes` ao preparador. Os instaladores passam a anunciar a porta configurada para aquela empresa. A rede deve permitir a comunicação TCP dos agentes com o servidor.

Os dados ficam separados por instalação:

```text
instancias/
└── empresa-exemplo/
    ├── .env       # Parâmetros e caminhos usados pelo Docker Compose
    ├── config/    # Configurações, chaves e primeiro acesso
    └── data/      # Banco, histórico, pacotes e backups
```

Essas pastas persistem fora da imagem do container e não fazem parte do versionamento. A recriação do container reutiliza os dados existentes.

## Operação e atualização

Na raiz do projeto, use o arquivo `.env` da empresa para operar sua instalação:

```powershell
# Consultar o estado
docker compose --env-file .\instancias\empresa-exemplo\.env -f .\compose.yaml ps

# Consultar os logs
docker compose --env-file .\instancias\empresa-exemplo\.env -f .\compose.yaml logs --tail 100 inventory

# Reconstruir e aplicar alterações da aplicação
docker compose --env-file .\instancias\empresa-exemplo\.env -f .\compose.yaml up -d --build --wait inventory
```

Faça backup antes de atualizar. Atualizar a aplicação no servidor não distribui automaticamente uma nova versão aos PCs: a publicação e o envio do coletor são feitos na aba **Agentes**.

O container tem política de reinício automático. Para atender os computadores, o servidor precisa permanecer ligado e o Docker Desktop deve estar em execução.

> Use sempre o `.env` da instalação. Executar o Compose sem selecionar uma empresa utiliza os parâmetros legados do ambiente em que o projeto foi desenvolvido.

## Segurança e limites atuais

- **Transporte:** os agentes usam HTTP com mensagens assinadas. A assinatura autentica o envio e verifica sua integridade, mas **não criptografa o inventário na rede**. O uso previsto é em LAN/VPN, sem exposição direta à internet.
- **Acesso:** novas instalações exigem login também para consultar inventários. Ações administrativas usam permissões por perfil e proteção CSRF. Instalações legadas podem ter uma política de leitura diferente.
- **Credenciais:** banco, backups, chaves e ZIPs de instalação precisam de acesso restrito. Um ZIP de lote ainda válido autoriza novos cadastros até seu prazo e limite.
- **Atualizações dos agentes:** exigem uma base compatível. Agentes antigos podem precisar de reparo local do atualizador. Valide instalação, atualização e nova coleta em um PC piloto antes de ampliar a distribuição.
- **Dados apresentados:** especificações, IPs, MACs e espaço livre refletem a última coleta. O dashboard não é um monitor de disponibilidade em tempo real.
- **Separação por empresa:** cada instalação tem banco e chaves próprios. Os administradores do host Docker continuam tendo controle sobre as instalações hospedadas nele.

O projeto está em desenvolvimento. Avalie a configuração da rede, o controle de acesso e a rotina de backup no ambiente de destino.

## Estrutura do projeto

```text
collector/   # Coleta, envio, instalação e atualização dos agentes Windows
server/      # API, persistência, autenticação e administração
dashboard/   # Interface React/TypeScript
docker/      # Servidor web, inicialização e verificação de saúde
docs/        # Guias técnicos e registros de implementação
```

Para validar o frontend localmente, com Node.js e npm instalados:

```powershell
cd dashboard
npm.cmd ci
npm.cmd run build
npm.cmd run lint
```

Os testes Python ficam em `server/tests/`; os testes PowerShell, em `collector/tests/`. Alguns testes de integração exigem Windows. Consulte os guias técnicos para preparação do ambiente e limitações conhecidas.

## Documentação

| Assunto | Guia |
| --- | --- |
| Instalações independentes, portas e AD opcional | [Outras empresas](docs/OUTRAS-EMPRESAS.md) |
| Gerar e usar o pacote de instalação | [Instalador único](docs/INSTALADOR-UNICO.md) |
| Docker, backup e recuperação | [Operação no Docker](docs/DOCKER.md) |
| Contas e permissões | [Autenticação do dashboard](docs/AUTENTICACAO-DASHBOARD.md) |
| Solicitar uma nova coleta | [Coleta manual](docs/ATUALIZACAO-MANUAL.md) |
| Distribuir versões do coletor | [Atualização pela rede](docs/ATUALIZACAO-REDE.md) |
| Visualizar hardware e armazenamento | [Detalhes das especificações](docs/DETALHES-ESPECIFICACOES.md) |
| Coletar IPs e MACs; limitações de atualização | [Informações de rede](docs/COLETA-IPS.md) |
| Apelidos e registros de manutenção | [Apelidos](docs/APELIDOS.md) · [Última limpeza](docs/LIMPEZAS.md) |

Os documentos técnicos também preservam registros do ambiente original de desenvolvimento. Endereços, nomes de computadores e caminhos citados nesses registros se referem àquele ambiente; para uma instalação nova, siga os parâmetros definidos no preparador da empresa.
