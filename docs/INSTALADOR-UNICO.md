# Instalar o mesmo pacote em vários computadores

Implementado em 14/12/2026. No dashboard do TI, entre como **administrador**,
abra **Agentes → Instalador único**, informe o limite de novos computadores
e a validade e clique em **Gerar instalador → Baixar ZIP**. Os padrões são
50 novos PCs e 8 horas; limites permitidos: 1–200 PCs e 1–24 horas.

Copie **o mesmo ZIP** para cada computador e extraia inteiro. Abra PowerShell
**como administrador**, dentro da pasta extraída, e execute:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\instalar.ps1
```

O PC precisa alcançar `http://192.168.0.109:8001` pela LAN ou VPN durante
o primeiro cadastro. O instalador lê o nome real do Windows, obtém uma
credencial exclusiva e instala a base v4. Funciona com conta local e em
notebooks; não instala Python nem exige domínio. Solicita a coleta inicial,
configura a inicialização com o Windows e permite futuras atualizações
do coletor pela aba Agentes. Confirme a chegada da coleta no dashboard.

O lote preparado inicialmente está em
`data/pacotes/instaladores-unicos/c7e5e27cc1f74ce69fea5f3eb1bc7568/Lanobrasil-Instalador.zip`,
com 50 novos PCs, válido até **14/12/2026 às 17:59:58, horário de Brasília**.
Depois disso, gere outro lote no dashboard. Não há necessidade de gerar
um pacote por nome de computador.

## Repetição, falha de conexão e instalações existentes

- Uma instalação reconhecida reaproveita sua credencial e configuração,
  preserva a fila de inventários e não cria outro agente.
- Se o cadastro funcionar e a conexão cair antes da resposta, execute o
  mesmo comando novamente. A identidade e a chave RSA persistidas permitem
  recuperar a mesma credencial, sem consumir outra vaga.
- O estado de retomada fica em `%ProgramData%\LanobrasilInventory-Instalacao`,
  protegido para SYSTEM e administradores. Após sucesso, o instalador remove
  o pacote preparado, a credencial temporária e a chave RSA privada. A pasta
  protegida e o arquivo de trava podem permanecer, sem essas credenciais.
- Se o lote expirar durante uma retomada, baixe um novo ZIP e execute no mesmo
  computador, preservando essa pasta de retomada.
- Um nome já cadastrado sem a credencial instalada gera conflito. Isso evita
  substituir a identidade de outra máquina. Use o pacote individual anterior
  ou faça a recuperação com o TI; o instalador não rotaciona chaves sozinho.
- Uma instalação com código mais recente não é rebaixada. O agente legado
  do servidor TI também não é substituído automaticamente.

## Autorização e transporte

O ZIP contém uma **autorização temporária de cadastro**, compartilhada dentro
do lote. Quem possuir o ZIP pode cadastrar PCs até o prazo/limite: entregue-o
somente às pessoas que farão a instalação. Ao terminar, use **Revogar lote**.
Isso bloqueia novos cadastros sem desativar agentes já instalados.
Copie o ZIP por um meio confiável; o instalador não baixa nem executa código
arbitrário de uma URL HTTP. `ExecutionPolicy Bypass` não verifica sua origem.

Criação, download e revogação exigem JWT de administrador no listener local;
as mutações também exigem CSRF. A LAN expõe apenas o cadastro por lote,
sem essas rotas administrativas. O segredo de lote não autoriza coleta ou
atualização em nome de agentes existentes. Cada agente recebe sua própria
credencial, vinculada ao nome real.

Pedidos de cadastro têm HMAC-SHA256, horário e nonce; respostas são assinadas
e vinculadas ao pedido. A credencial individual é cifrada com RSA de 3072 bits
e OAEP-SHA256 para a chave pública gerada no PC. A chave privada fica no PC,
em pasta administrativa, e permite retomar uma resposta perdida. O servidor
armazena a chave derivada do agente e a resposta cifrada de recuperação.
Banco, backups e ZIPs devem continuar restritos ao TI.

O transporte continua HTTP: nomes e inventários não são cifrados. A proteção
RSA aplica-se à entrega da credencial de cadastro. Não há certificadora,
alteração de firewall, WinRM, Docker ou portas adicionais.
Referências da primitiva usada: [RSA/OAEP no cryptography](https://cryptography.io/en/latest/hazmat/primitives/asymmetric/rsa/)
e [RSACng no .NET](https://learn.microsoft.com/en-us/dotnet/api/system.security.cryptography.rsacng.encrypt).

## Verificação

Oito testes novos passaram em bancos temporários: autenticação, perfis,
CSRF, isolamento da LAN, assinatura e alteração do corpo, replay, horário,
cifra por PC, retomada, conflitos de identidade, limite concorrente,
expiração/revogação e integridade do ZIP. Um cliente Windows PowerShell
real cadastrou uma máquina fictícia em servidor temporário, recuperou a
mesma credencial e rejeitou uma resposta falsa. A validação do ZIP roda sem
instalar tarefas ou coletar hardware (`.\instalar.ps1 -ValidarSomente`).

Build e lint passaram. Suíte completa: 147 testes, 144 aprovados e as mesmas
três falhas anteriores dos certificados fictícios dos testes legados HTTPS
(Authority Key Identifier ausente). Esses testes não fazem parte do fluxo
HTTP usado no ambiente. A instalação completa com criação de tarefas SYSTEM
ainda precisa ser confirmada em um PC piloto. Não houve instalação de teste
nem cadastro fictício no banco real.

Backup anterior à migração:
`data/backup/inventory-antes-instalador-unico-20261214-095923.db`.
O servidor foi reiniciado pelas tarefas existentes, mantendo os listeners
8000 local e 8001 na LAN. O download real foi conferido com login de
administrador e hash SHA-256; a sessão de verificação foi encerrada.
