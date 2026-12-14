# Release do módulo Avaliação de Desempenho em produção

## Escopo

- abertura e administração de ciclos de avaliação pelo Gestor de RH;
- atribuição em lote de colaboradores a um líder avaliador;
- formulário estático com nove critérios, classificações e justificativas;
- comentários e observações gerais da avaliação;
- edição de avaliações concluídas até a data limite do ciclo;
- fila **Minhas Avaliações**, liberada somente para quem possui atribuições;
- menus **Gestão de Pessoas** e **Gestão RH** reorganizados por permissão;
- atividade consolidada no **Meu Calendário**, exibida somente na data do prazo;
- progresso por líder e ciclo com acesso direto às avaliações pendentes.
- encerramento automático da sessão após 30 minutos sem interação do usuário;
- correção das sessões abandonadas no painel de monitoramento.

## Ordem da implantação

1. Confirmar o backup mais recente do banco de produção.
2. Suspender temporariamente o serviço no Render.
3. Executar **somente** `docs/criar_avaliacao_desempenho.sql` no schema de produção.
4. Confirmar a criação das colunas em `usuarios`:
   - `gestor_rh`;
   - `pode_ser_lider_avaliacao`.
5. Confirmar a criação das tabelas:
   - `avaliacao_desempenho_ciclos`;
   - `avaliacoes_desempenho`;
   - `avaliacao_desempenho_respostas`.
6. Publicar a branch `release/avaliacao-desempenho-producao` em `main`.
7. Aguardar o deploy terminar e reativar o serviço.

Não há carga inicial obrigatória. As permissões novas começam desabilitadas e
podem ser configuradas no cadastro de usuários após o deploy.

## Validação pós-deploy

1. Entrar como administrador e confirmar **Gestão RH > Ciclos de avaliação**.
2. Marcar um usuário como Gestor de RH e outro como possível líder avaliador.
3. Criar um ciclo de teste com prazo futuro.
4. Atribuir dois colaboradores ao líder de teste.
5. Entrar como o líder e confirmar:
   - **Gestão de Pessoas > Minhas avaliações**;
   - uma única atividade de Avaliação de desempenho no dia do prazo em
     **SSMA > Meu calendário**;
   - progresso inicial `0 de 2 concluídas`.
6. Concluir uma avaliação e confirmar o progresso `1 de 2 concluídas`.
7. Abrir novamente a avaliação concluída e confirmar que ela permanece editável
   enquanto estiver dentro do prazo.
8. Concluir a segunda avaliação e confirmar o progresso `2 de 2 concluídas`.
9. Confirmar que um usuário sem atribuições não visualiza **Minhas avaliações**.
10. Deixar uma sessão de teste sem interação e confirmar que, após 30 minutos,
    o próximo acesso retorna ao login com aviso de expiração.
11. Confirmar no monitoramento o motivo de encerramento `inatividade`.

## Reversão

Se houver falha antes da geração de avaliações reais, reverter o código para o
commit anterior da branch `main`. As colunas e tabelas podem permanecer no banco
sem afetar os demais módulos. Depois que houver dados reais, não remover as
tabelas sem backup e estratégia formal de preservação.
