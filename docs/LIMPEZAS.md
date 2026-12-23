# Última limpeza dos computadores

Implementada em 10/12/2026. No menu lateral do dashboard, abra **Última limpeza**.
Escolha um computador, clique em **Registrar limpeza** ou **Editar data**, informe
a data e salve. A observação é opcional, com limite de 300 caracteres. A página
tem pesquisa, filtro de registros e paginação.

As datas são informadas por quem utiliza o dashboard. Não são coletadas pelo
Windows, não significam que o agente executou uma limpeza e não são alteradas
pelas coletas de hardware. Não se preenche uma data inicial automaticamente.
Datas futuras são rejeitadas, considerando o dia em São Paulo.

Uma correção acrescenta um registro a `historico_limpezas`, preservando os
anteriores. O último registro salvo representa a data atual, mesmo quando a
correção informa uma data mais antiga. O editor mostra os vinte registros mais
recentes. O histórico não identifica uma conta autenticada de usuário: o
dashboard continua com a sessão local existente, sem login multiusuário.

É possível registrar limpeza de computadores do AD mesmo sem inventário.
Computadores com registros anteriores continuam na lista de limpeza caso saiam
da lista do AD. Nomes desconhecidos não podem ser cadastrados por essa entrada.
Não há procedimento de exclusão nesta versão.

As rotas `GET /api/limpezas`, `GET /api/computadores/{nome}/limpezas` e
`POST /api/computadores/{nome}/limpezas` exigem sessão local e token CSRF e não
são expostas na porta dos agentes. A gravação confere a versão do registro
para evitar sobrescrita quando duas abas editam simultaneamente.

## Validação e implantação

Nove testes novos aprovados em SQLite temporário: sessão/CSRF, isolamento do
listener LAN, gravação e correção, preservação do inventário, migração repetida,
validação de datas, concorrência e suporte a computadores sem coleta.
Build e lint do dashboard aprovados. A suíte completa executou 108 testes,
com 105 aprovados e três falhas nos testes legados de HTTPS: o ambiente rejeitou
os certificados fictícios por ausência de Authority Key Identifier. Esses
testes e a configuração HTTPS não foram alterados nesta etapa. O projeto
continua operando por HTTP assinado.

Backup protegido criado antes da migração:
`data/backup/inventory-antes-limpezas-20261210-145547.db`.
Os dois inventários atuais, as dezesseis coletas anteriores e os dois cadastros
de agentes foram comparados integralmente com o backup e preservados. SQLite
íntegro. A validação no ambiente consultou a nova API e rejeitou uma data futura,
sem inserir registros de limpeza fictícios. Nenhuma máquina foi marcada como
limpa durante os testes. A inspeção visual no navegador não foi executada.

## Atualizações do agente

Atualização posterior de 10/12/2026: a distribuição de código pela rede foi
implementada na base v4. Consulte [ATUALIZACAO-REDE.md](ATUALIZACAO-REDE.md).
O texto abaixo registra a avaliação inicial da versão v3.

Esta funcionalidade altera somente servidor e dashboard. Não exige atualizar
ou reinstalar agentes em PCs e notebooks.

O agente v3 existente aguarda somente a ação fixa `coletar_inventario` e não
baixa nem substitui seus próprios arquivos. Atualização remota do agente ainda
não está implementada. Para acrescentá-la, é necessária uma atualização inicial
que instale um atualizador. Depois disso, o servidor pode distribuir versões
validadas, preservando credenciais, fila e uma cópia para recuperação, com
confirmação da versão instalada. Isso pode usar a comunicação de saída já
existente, sem habilitar WinRM ou abrir portas nos clientes.

As versões anteriores em `data/pacotes/` permanecem intactas. Mudanças no
dashboard e no backend continuam sendo implantadas apenas no servidor TI;
somente mudanças no código executado pelo agente exigem uma versão nova dele.
