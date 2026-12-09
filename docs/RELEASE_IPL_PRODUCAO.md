# Release do módulo IPL em produção

## Escopo

- listagem com filtros trimestrais, indicadores, ordenação e exclusão lógica;
- lançamento das dez práticas do IPL e cálculo automático da nota;
- data da avaliação separada do trimestre e ano de referência;
- participantes Tradimaq múltiplos e participantes do cliente em texto livre;
- documento original em PDF, imagem ou XLSX;
- geração opcional de ações para práticas abaixo da meta de 85%;
- visualização do registro e integração das ações ao plano de ação;
- controle de acesso pelo perfil Gestor SSMA e pelo centro de custos.

## Ordem da implantação

1. Suspender temporariamente o serviço de produção.
2. Fazer backup do banco de dados.
3. Executar **somente** `docs/criar_ipl.sql` no schema de produção.
4. Confirmar a criação das tabelas:
   - `ipl_avaliacoes`;
   - `ipl_respostas`;
   - `ipl_participantes_tradimaq`;
   - `ipl_evidencias`;
   - `ipl_resposta_acoes`;
   - `ipl_historico`.
5. Publicar a branch `release/ipl-producao` em `main`.
6. Aguardar o deploy terminar e reativar o serviço.

Os arquivos `ajustar_participantes_ipl.sql` e
`adicionar_multiplos_participantes_ipl.sql` são migrações históricas da
homologação. Eles não devem ser executados em uma implantação nova de produção,
pois `criar_ipl.sql` já contém o modelo final.

## Validação pós-deploy

1. Entrar com um usuário administrador ou Gestor SSMA.
2. Confirmar o item **Gestão SSMA > IPL** na sidebar.
3. Abrir a listagem e conferir filtros, cards, tabela e ordenação.
4. Criar um IPL de teste com:
   - data de avaliação;
   - trimestre e ano de referência;
   - dois participantes Tradimaq;
   - participante do cliente;
   - um documento XLSX ou PDF;
   - ao menos uma prática abaixo de 85%;
   - uma ação associada à prática.
5. Confirmar a nota, o total de práticas abaixo da meta e a ação no plano de ação.
6. Abrir o detalhe e baixar o documento original.
7. Confirmar que outro centro de custos não visualiza o registro.
8. Excluir logicamente o IPL de teste e confirmar que ele saiu da listagem.

## Reversão

Se houver falha antes da geração de dados reais, reverter o código para o commit
anterior da branch `main`. As tabelas podem permanecer no banco sem afetar os
demais módulos. Não remover tabelas depois que houver lançamentos reais sem um
backup e uma estratégia formal de preservação dos dados.
