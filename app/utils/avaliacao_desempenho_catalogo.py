"""Catálogo estático da primeira versão da Avaliação de Desempenho."""

CRITERIOS_AVALIACAO_DESEMPENHO = (
    ("disciplina", "Disciplina"),
    ("comprometimento", "Comprometimento"),
    ("seguranca", "Segurança"),
    ("competencia_tecnica", "Competência técnica"),
    ("produtividade", "Produtividade"),
    ("relacionamento_interpessoal", "Relacionamento interpessoal"),
    ("atendimento_cliente", "Atendimento ao cliente"),
    ("zelo_patrimonio", "Zelo pelo patrimônio"),
    ("capacidade_evolucao", "Capacidade de evolução"),
)

CLASSIFICACOES_AVALIACAO_DESEMPENHO = (
    ("otimo", "Ótimo", "Supera consistentemente as expectativas."),
    ("bom", "Bom", "Atende plenamente às expectativas."),
    ("regular", "Regular", "Atende parcialmente; necessita de melhorias."),
    ("ruim", "Ruim", "Apresenta deficiências recorrentes."),
    ("pessimo", "Péssimo", "Desempenho significativamente abaixo do esperado."),
    ("nao_observado", "Não observado", "Não há evidência suficiente para classificar."),
)

CLASSIFICACOES_VALIDAS = {item[0] for item in CLASSIFICACOES_AVALIACAO_DESEMPENHO}
CLASSIFICACOES_COM_JUSTIFICATIVA = {"otimo", "ruim", "pessimo"}

RECOMENDACOES_AVALIACAO_DESEMPENHO = (
    ("manter", "Manter no quadro"),
    ("plano_desenvolvimento", "Plano de desenvolvimento"),
    ("avaliar_desligamento", "Avaliar possível desligamento"),
)

RECOMENDACOES_VALIDAS = {item[0] for item in RECOMENDACOES_AVALIACAO_DESEMPENHO}
