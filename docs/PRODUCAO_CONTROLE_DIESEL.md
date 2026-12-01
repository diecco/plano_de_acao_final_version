# Controle de Diesel — implantação em produção

## Escopo isolado

Esta release parte do `origin/main` e contém exclusivamente o módulo de mapas de abastecimento:

- lançamento e rascunho do mapa;
- listagem, filtros e ordenação;
- visualização e edição;
- exclusão lógica com justificativa e auditoria;
- capacidade do tanque no cadastro de equipamentos;
- validações de horímetro, preenchimento conjunto e capacidade do tanque.

## Ordem de implantação

1. Suspender temporariamente o serviço de produção.
2. Confirmar backup recente da base.
3. Executar `docs/release_producao_controle_diesel.sql` no schema de produção.
4. Publicar o branch `release/controle-diesel-producao` em `main`.
5. Reativar o serviço e aguardar o deploy ficar `Live`.
6. Validar login, menu PCP-M > Controle de diesel e cadastro de equipamentos.

## Teste rápido após o deploy

1. Informar a capacidade do tanque de um equipamento de teste.
2. Criar e salvar um mapa como rascunho.
3. Reabrir, finalizar e conferir a listagem.
4. Confirmar o bloqueio de horímetro inferior ao histórico.
5. Confirmar o bloqueio de litros acima da capacidade.
6. Visualizar e editar o mapa.
7. Excluir logicamente um mapa com justificativa e confirmar sua retirada da listagem.

## Reversão

Em caso de falha, reimplantar o commit anterior do `main`. As tabelas e colunas novas podem permanecer no banco sem interferir nos módulos anteriores; não apagar registros durante a reversão.
