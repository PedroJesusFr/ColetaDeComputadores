# Apelidos exclusivos do dashboard

Implementado em 14/12/2026. Na lista **Computadores**, use **Apelido** na linha
do equipamento. Nos detalhes, use **Editar apelido**. Informe um nome de até
80 caracteres e salve. Para remover o apelido, deixe o campo vazio e salve.

O apelido aparece na lista, nos detalhes, na tela de limpeza e na tela de
agentes. O nome real continua visível. A pesquisa da lista de computadores
e a pesquisa de limpeza aceitam tanto o nome original quanto o apelido.
Computadores ainda sem coleta também podem receber apelidos quando constam
no AD. Apelidos repetidos são permitidos: cada registro continua vinculado ao
nome real do computador.

## Identidade e permissões

Os apelidos ficam em `apelidos_computadores`, no SQLite central, separados dos
inventários enviados pelos agentes. Não há comando de renomeação do Windows,
alteração do Active Directory ou mudança de nome na rede. URLs de coleta,
atualização e credenciais continuam usando o identificador original.
Novas coletas não sobrescrevem o apelido.

Operadores e administradores podem editar, com JWT e proteção CSRF. Contas de
consulta podem visualizar. As alterações são registradas na auditoria do
dashboard. Edições concorrentes conferem uma versão do registro e retornam
409 se outra aba já o alterou, evitando sobrescrita silenciosa.

A API usa `GET /api/apelidos` e `POST /api/computadores/{nome}/apelido` apenas
na entrada local do dashboard. Essas rotas não são expostas no listener dos
agentes. Não é preciso reinstalar ou atualizar os agentes para usar apelidos.

## Instalar agentes em novos computadores

A opção atual para distribuição em vários computadores é o
[instalador único](INSTALADOR-UNICO.md): o mesmo ZIP identifica cada PC e
prepara sua credencial automaticamente. O procedimento individual abaixo
continua disponível para provisionamento específico e recuperação.

No computador de destino, confirme o nome real:

```powershell
$env:COMPUTERNAME
```

No TI, na raiz do projeto, gere um pacote para esse nome:

```powershell
.\.venv\Scripts\python.exe server/preparar_pacote_agente.py NOME-REAL-DO-PC
```

O gerador informa onde criou o ZIP exclusivo, organizado em
`data/pacotes/agentes/v4-atualizacao-rede/NOME-REAL-DO-PC/`.
Copie o ZIP para o destino, extraia inteiro e abra PowerShell **como
administrador** na pasta extraída:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\collector\instalar-agente.ps1
```

A instalação v4 permite as próximas atualizações de código pela rede, sem
reinstalação manual a cada alteração do coletor. O mesmo comando de instalação
serve para atualizar uma instalação reconhecida com a mesma credencial.
Não reutilize o pacote do computador `PC` em outras máquinas. Para nomes já
cadastrados, use o pacote existente ou planeje uma preparação que reutilize a
credencial correta; não crie outra credencial para contornar esse controle.

## Validação

Sete testes novos aprovados: gravação e remoção, persistência após novas
coletas, integridade dos nomes reais, JWT/CSRF/perfis, validação de campos,
PC do AD sem inventário, apelidos iguais, concorrência e isolamento da LAN.
Um pedido de coleta em banco temporário confirmou que o alvo continua sendo
o nome original depois de cadastrar um apelido.

Build e lint aprovados. Suíte completa: 139 executados, 136 aprovados e as
mesmas três falhas preexistentes de certificados fictícios nos testes legados
de HTTPS. A inspeção visual do diálogo no navegador não foi executada.

Backup protegido anterior à migração:
`data/backup/inventory-antes-apelidos-20261214-093811.db`.
Os nomes reais, dezessete coletas, cadastros e demais registros anteriores
foram comparados com o backup e preservados; SQLite íntegro. Os ZIPs de agentes
continuam com os hashes originais do catálogo. A verificação no ambiente real
consultou a API com login e confirmou bloqueio sem login. Nenhum apelido ou
pedido de coleta fictício foi cadastrado no ambiente real.
