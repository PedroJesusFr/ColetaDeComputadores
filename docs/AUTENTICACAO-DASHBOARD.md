# Acesso autorizado ao dashboard

Implementado em 11/12/2026. O dashboard exige login para abrir a interface e os
pedidos de coleta exigem uma conta autorizada, mesmo quando enviados diretamente
à API. A sessão automática anterior foi retirada: pedir
`GET /api/gerenciamento/sessao` sem login retorna HTTP 401.

## Primeiro acesso

Abra `http://127.0.0.1:5173` no TI. O usuário inicial é `admin`; sua senha
aleatória está no arquivo local protegido `config/primeiro-acesso.json`.
A senha não foi impressa no terminal nem no chat. Esse arquivo permite acesso
administrativo e deve ser mantido privado. Ele não é distribuído com os agentes.

As contas são locais da aplicação. Não são as contas do Windows nem uma
integração de login com o Active Directory. Não há cadastro público de usuários.

## Perfis

| Perfil | Consultar | Solicitar coleta | Editar limpeza/apelido | Publicar/enviar agente |
| --- | --- | --- | --- | --- |
| consulta | Sim | Não | Não | Não |
| operador | Sim | Sim | Sim | Não |
| administrador | Sim | Sim | Sim | Sim |

O servidor consulta o usuário ativo e suas permissões a cada operação protegida.
Ocultar ou desabilitar botões é apenas a apresentação dessas regras. Alterar o
perfil no navegador ou ter uma credencial HMAC de agente não concede permissão
de solicitar coletas humanas.

## Criar e administrar contas

No TI, em PowerShell, na raiz do projeto:

```powershell
.\.venv\Scripts\python.exe server/gerenciar_usuarios.py criar joao --perfil operador
.\.venv\Scripts\python.exe server/gerenciar_usuarios.py criar maria --perfil consulta
.\.venv\Scripts\python.exe server/gerenciar_usuarios.py listar
.\.venv\Scripts\python.exe server/gerenciar_usuarios.py perfil joao consulta
.\.venv\Scripts\python.exe server/gerenciar_usuarios.py bloquear joao
.\.venv\Scripts\python.exe server/gerenciar_usuarios.py ativar joao
.\.venv\Scripts\python.exe server/gerenciar_usuarios.py senha admin
```

Criação e troca de senha solicitam a senha sem eco, duas vezes. Ela precisa ter
de 12 a 128 caracteres. Nunca coloque senhas em argumentos de comandos ou URLs.
As operações são locais, por contas do Windows autorizadas a administrar o
diretório e o banco do servidor. Não é permitido remover ou rebaixar o último
administrador ativo. Não há exclusão de usuário nesta versão.

Trocar senha, perfil ou ativação invalida imediatamente todas as sessões
anteriores daquela conta. Esses comandos não reiniciam o servidor.

Para uma instalação nova, com banco sem usuários, o comando abaixo cria a
chave JWT e um primeiro administrador com senha aleatória em arquivo protegido:

```powershell
.\.venv\Scripts\python.exe server/gerenciar_usuarios.py inicializar
```

O comando se recusa a substituir um primeiro acesso existente. Não é preciso
executá-lo novamente neste ambiente, onde o administrador já foi criado.

## JWT e proteção das sessões

- PyJWT verifica somente **HS256**, com chave aleatória própria em
  `config/auth-jwt.key`, separada das chaves HMAC dos agentes.
- Tokens duram **15 minutos**, com emissor e audiência fixos e os campos
  `sub`, `jti`, `ver`, `iat`, `nbf` e `exp` obrigatórios. Depois disso, é
  necessário entrar novamente; não existe renovação automática nesta versão.
- O JWT fica em cookie **HttpOnly**, **SameSite=Strict**, restrito a `/api`.
  Não é retornado no JSON de login nem salvo no localStorage/sessionStorage.
- Tokens também dependem de uma sessão registrada no SQLite. Logout revoga a
  sessão de fato, inclusive para uma cópia do mesmo token, e não apenas apaga
  o cookie do navegador. A revogação persiste após reiniciar o servidor.
- O token CSRF é vinculado à sessão. Cookies sozinhos não autorizam as
  operações protegidas. Origem, Host, endereço local e cabeçalhos continuam
  sendo conferidos; não se confia em cabeçalhos encaminhados por proxies.
- Senhas são armazenadas como hashes **Argon2id**, com salt gerenciado pela
  biblioteca pwdlib. Não se armazena senha em texto no banco.
- Há limite de cinco falhas por usuário e trinta falhas globais em uma janela
  de cinco minutos. A resposta de usuário inexistente, senha incorreta ou conta
  bloqueada é genérica. Os limites ficam no SQLite e não somem ao reiniciar.
- Login, logout, falhas de login e pedidos de coleta são registrados em
  `auditoria_dashboard`. Uma coleta autorizada registra o identificador da
  conta e o identificador do pedido na mesma transação que cria/reutiliza o
  pedido. Logout e bloqueio não cancelam pedidos que já foram autorizados.
- Erros de validação do formulário de login não devolvem a senha no corpo da
  resposta. Senhas, tokens e chaves não são colocados nos logs de acesso.

O desenho segue as recomendações de bibliotecas do
[FastAPI](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/) e a
orientação de validação e revogação de JWT da
[OWASP](https://cheatsheetseries.owasp.org/cheatsheets/JSON_Web_Token_Cheat_Sheet).

## Limites do ambiente atual

O dashboard continua local: API em `127.0.0.1:8000` e front em
`127.0.0.1:5173`. JWT assinado não cifra o tráfego. Como o transporte escolhido
é HTTP local, o cookie não usa Secure; acesso humano por LAN/internet não foi
habilitado. Não reutilize essa configuração como publicação remota de login.

As rotas históricas de **leitura** de inventário e AD continuam acessíveis
diretamente na API de loopback para compatibilidade. A interface exige login;
a nova autorização na API cobre sessões, gerenciamento, edição de limpeza e
pedidos de coleta. Este trabalho não anuncia proteção JWT de todas as leituras
legadas nem de acesso direto aos arquivos do servidor.

Agentes continuam por HTTP assinado na porta 8001, sem receber senhas humanas
ou JWTs. Coleta semanal, fila, atualização remota e coleta manual autorizada
continuam funcionando. Não é preciso reinstalar o agente para esta alteração.
Os endpoints de login e gerenciamento não são expostos na entrada dos agentes.

A chave JWT e o primeiro acesso têm DACL NTFS protegida: somente o usuário
executor, SYSTEM e administradores locais. Banco, backups e diretório do
servidor também precisam permanecer restritos às contas de TI autorizadas.

## Validação e implantação

Quatorze testes novos aprovados: acesso anônimo, sessão antiga, cookie e
claims JWT, algoritmo none/HS512, expiração, adulteração, perfis, CSRF,
duplicidade de cookie, origem externa, logout, revogação por bloqueio/senha/
perfil, tentativas de login, hashes, inicialização e ausência de senha em erros.

Suíte completa: 132 testes executados, 129 aprovados e as mesmas três falhas
preexistentes dos certificados fictícios nos testes antigos de HTTPS.
Build e lint do dashboard aprovados. Os testes anteriores de agente/HMAC,
coleta manual, atualização pela rede e limpeza foram mantidos.

Servidor reiniciado. Verificação real pela API do frontend: sessão e coleta sem
login rejeitadas com 401; login administrativo, consulta protegida e logout
com sucesso. A sessão de verificação foi encerrada e nenhuma coleta fictícia
foi solicitada. A inspeção visual do formulário no navegador não foi executada.

Backup protegido anterior à implantação:
`data/backup/inventory-antes-jwt-20261211-123911.db`.
Os dois inventários, dezessete coletas, dois agentes, sete pedidos de coleta,
registros de limpeza e versões/pedidos de software anteriores foram comparados
com o backup e preservados integralmente. SQLite íntegro.

Dependências reproduzíveis em `requirements.txt`. O arquivo de senha inicial,
a chave JWT, bancos e backups ficam fora do versionamento, sob `config/` e
`data/`, conforme `.gitignore`.
