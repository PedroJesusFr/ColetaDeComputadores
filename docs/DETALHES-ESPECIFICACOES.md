# Visualização das especificações

Atualizada em 21/12/2026. Em **Computadores → Ver detalhes**, a aba
**Especificações** apresenta resumo superior e blocos de processador, memória,
armazenamento, identificação do computador e placa-mãe/BIOS. Os atalhos permitem
ir direto a cada seção; **Copiar resumo** envia os dados resumidos à área de
transferência quando acionado pelo usuário.

Cada processador mostra modelo, núcleos e threads. Os módulos de RAM aparecem
individualmente com capacidade, fabricante, tipo e velocidade informada.
Os tipos reconhecidos incluem DDR, DDR2, DDR3, DDR4 e DDR5; tipos desconhecidos
mantêm o código SMBIOS, sem tentar adivinhar. Referências dos códigos:
[Microsoft](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-physicalmemory)
e [ASUS](https://www.asus.com/ca-en/support/faq/1043136/).

O armazenamento separa discos físicos das unidades do Windows. Mostra capacidade,
interface e indicação de USB quando o modelo/interface contêm essa informação,
sem inferir SSD/HDD. As unidades exibem espaço livre e percentual utilizado,
com destaque a partir de 90% ocupado. Dados ausentes ou capacidades inválidas
não geram percentuais inventados. A coleta não relaciona unidades aos discos.
Números de série disponíveis ficam em seções expansíveis.

Os dados continuam sendo os da coleta recebida. O botão de coleta manual e a
aba de comparação continuam disponíveis. Não é necessário atualizar os agentes
para usar esta visualização. O layout se adapta a telas menores e usa os
mesmos tons de azul escuro do dashboard.

Build e lint passaram. A renderização foi conferida com dados fictícios de
RAM/USB/baixo espaço/campos ausentes e com os 13 inventários reais disponíveis,
sem gravar inventários ou disparar coleta. A inspeção visual automatizada não
foi possível porque o controle nativo do computador estava indisponível.

A imagem de produção foi reconstruída e ativada no projeto Docker existente;
24 testes de autenticação, novas empresas e configuração do container passaram
na imagem. Frontend servido e saúde do container conferidos. Os registros
anteriores de inventário, agentes, usuários, apelidos e limpeza foram comparados
ao backup e preservados; SQLite íntegro.

Backup anterior: `data/backup/inventory-antes-detalhes-20261221-121454.db`.
Imagem anterior preservada como `inventory-antes-detalhes:20261221`.
