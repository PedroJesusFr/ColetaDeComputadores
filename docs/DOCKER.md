# Inventário no Docker

Implantado em 15/12/2026 no Docker Desktop Linux do TI. Projeto Compose
`lanobrasil-inventory`, serviço `inventory`, imagem `lanobrasil-inventory:local`.
Não usa as redes nem altera o proxy das aplicações existentes. Na implantação,
os outros cinco containers mantiveram os mesmos IDs e horários de início.

## Uso

Abra **http://127.0.0.1:5173** ou **http://localhost:5173** no TI e entre com
os usuários já cadastrados. O frontend está compilado para produção e é
servido pelo Nginx; não depende de Vite, npm ou de uma janela do terminal.

Na raiz do projeto:

```powershell
docker compose up -d
docker compose ps
docker compose logs --tail 100 inventory
```

Para aplicar mudanças do servidor, dashboard ou arquivos distribuídos aos agentes:

```powershell
docker compose up -d --build --wait
```

Isso reconstrói somente este projeto. Não use comandos globais de parada ou
remoção do Docker. Atualizar a imagem do servidor não dispara atualização dos
PCs: publique e envie a versão pela aba Agentes quando desejar atualizar o coletor.

## Portas e autenticação

| Entrada no Windows | Destino interno | Uso |
| --- | --- | --- |
| `127.0.0.1:5173` | Nginx 5173 | Dashboard de produção e proxy `/api/` |
| `127.0.0.1:8000` | Nginx 8002 → API 127.0.0.1:8000 | Compatibilidade com a API local e o agente TI |
| `192.168.0.109:8001` | API dos agentes 8001 | Cadastro e comunicação assinada na LAN |

As portas 80, 8080, 18080, 3000 e 5433 das outras aplicações não foram alteradas.
O endereço e a porta já instalados nos PCs continuam válidos; não é necessário
reinstalar agentes para migrar o servidor. Instaladores gerados no container
continuam anunciando `192.168.0.109:8001`, conforme `server-settings.json`.
`LANO_CONTAINER=1` altera somente o bind interno do listener dos agentes.

A API administrativa continua ouvindo em loopback dentro do container.
O proxy normaliza o Host interno depois de validar o Host externo como
localhost/127.0.0.1. Ele não adiciona cabeçalhos de encaminhamento; a API mantém
a rejeição de cabeçalhos `Forwarded`/`X-Forwarded-*`, origens externas e ausência
de JWT/CSRF. A entrada 8001 não expõe consultas ou gerenciamento do dashboard.

## Dados e funções do Windows

Os volumes são bind mounts das pastas existentes:

- `data/` → `/app/data`: SQLite, histórico, apelidos, limpeza, AD exportado,
  lotes, versões e ZIPs. Permanece fora da imagem e sobrevive à recriação.
- `config/` → `/app/config`, somente leitura: chaves existentes, configuração
  dos agentes e do servidor. Não há credenciais embutidas na imagem.

O `.dockerignore` usa uma lista de diretórios de código permitidos e exclui
configuração, dados, logs, dependências locais e arquivos de ambiente.
O container executa como usuário sem privilégios, com filesystem de sistema
somente leitura, capacidades removidas e arquivos temporários em `/tmp`.
Os logs têm rotação de três arquivos de até 10 MB.

O diretório `data/` no NTFS foi protegido com acesso para Expol, SYSTEM e
administradores, incluindo herança para novos ZIPs criados pelo Linux.
A ACL anterior foi exportada no diretório do backup da implantação.
As permissões protegidas dos arquivos existentes continuam preservadas.

Coleta de hardware, execução do agente TI e descoberta pelo módulo Windows
ActiveDirectory continuam no Windows. O JSON do AD é compartilhado pelo volume.
O ambiente do container mantém `COMPUTERNAME=TI` para preservar a identificação
do envio legado local. Os agentes remotos continuam usando suas próprias chaves.
O container não instala nem tenta executar PowerShell de coleta no Linux.

Para administrar contas com o modo Docker ativo, execute a CLI no container,
por exemplo:

```powershell
docker compose exec inventory python server/gerenciar_usuarios.py --help
```

Evite iniciar outro servidor ou rodar ferramentas Windows que gravem no SQLite
ao mesmo tempo. Use a API ou as CLIs dentro do container para as gravações.

## Reinício e disponibilidade

O Compose usa `restart: unless-stopped`, com healthcheck para API local, entrada
dos agentes e frontend. Um supervisor acompanha os dois processos; se API ou
Nginx encerrar, finaliza o container para o Docker reiniciá-lo. O teste isolado
encerrou o Nginx e confirmou recuperação automática com um reinício e saúde OK.
A política não reinicia algo que foi parado intencionalmente, e o estado
`unhealthy`, sozinho, não é um gatilho de reinício.
Veja a [referência de serviços do Docker Compose](https://docs.docker.com/reference/compose-file/services/).

O Docker Desktop deste TI já está configurado com `AutoStart=true` para iniciar
no login do Windows. **O computador precisa estar ligado e o Docker Desktop em
execução.** Essa configuração não garante serviço antes do login; disponibilidade
sem sessão Windows requer um host Docker de servidor apropriado. Não foi feito
reboot do TI ou reinício global do Docker para testar esse cenário.

A tarefa `Lanobrasil Inventory Server` foi parada. A sessão atual não tem
permissão para desativar sua configuração; por isso, `iniciar-servidor.ps1`
encerra imediatamente quando encontra `config/docker-ativo.json`. Isso evita
que a tarefa antiga inicie outro servidor ao entrar no Windows. As duas tarefas
do agente TI continuam cadastradas e a escuta do TI permaneceu conectada.

## Backup e retorno ao Windows

Backup SQLite consistente anterior à implantação:
`data/backup/docker-20261215-153138/inventory-antes-docker.db`.
O mesmo diretório contém o XML da tarefa Windows e a ACL anterior de `data/`.
A pasta `validacao/` é uma cópia usada exclusivamente pelos testes com dados
fictícios. Não substitua o banco real por essa cópia.

Para criar um backup novo com o banco em uso pelo Docker, use o próprio SQLite
dentro do container, no PowerShell da raiz:

```powershell
@'
import sqlite3, os
from datetime import datetime, timezone
from pathlib import Path
p = Path('/app/data/backup') / ('inventory-' + datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S') + '.db')
p.parent.mkdir(exist_ok=True)
os.close(os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
with sqlite3.connect('/app/data/inventory.db') as origem, sqlite3.connect(p) as copia:
    origem.backup(copia)
print(p)
'@ | docker compose exec -T inventory python -
```

Para retornar ao servidor Windows mantendo os dados mais recentes:

```powershell
docker compose stop inventory
Remove-Item -LiteralPath .\config\docker-ativo.json
Start-ScheduledTask -TaskName 'Lanobrasil Inventory Server'
```

Feche qualquer Vite independente antes de reusar 5173. O dashboard no Windows
pode então ser iniciado com `npm.cmd run dev` na pasta `dashboard`.
Não restaure automaticamente o backup antigo: isso perderia coletas recebidas
depois da migração. Enquanto o marcador Docker existir, não inicie o backend
Python diretamente; `up -d` é o caminho normal.

## Verificação da implantação

Build de produção passou dentro da imagem. Dois testes novos verificaram a
separação de bind/URL pública e a preservação do modo Windows. No Linux,
os testes de HTTP, JWT, SQLite, apelidos, limpeza, lotes e atualizações passaram;
cinco testes específicos do Windows foram ignorados. A preparação da suíte
legada HTTPS falhou com os comandos OpenSSL desse Linux; TLS não está habilitado
no ambiente e essa suíte não foi considerada aprovada.

A integração em portas temporárias e banco copiado confirmou login, CSRF,
rejeição de Host/origem/encaminhamento, separação da LAN, ZIP anunciando o IP
correto, entrega RSA/HMAC de credencial individual, inventário assinado, apelido,
limpeza e coleta manual por conexão contínua. O script de repetição está em
`server/tests/verificar_docker.py`; usa somente 55173/58000/58001 e precisa de
um container de validação com banco copiado. Não deve apontar ao banco real.

No ambiente real foram conferidos login pelo frontend, listas de computadores
e AD, apelidos, limpeza e lotes, saúde dos listeners e contato recente do TI.
As 30 coletas, 14 credenciais de agentes, uma conta, um apelido, versões,
lotes e cadastros presentes no backup foram preservados, sem agentes fictícios
no banco real. SQLite íntegro, hashes dos pacotes anteriores preservados.
