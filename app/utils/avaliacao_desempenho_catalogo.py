"""Catálogo estático da primeira versão da Avaliação de Desempenho."""

CRITERIOS_AVALIACAO_DESEMPENHO = (
    (
        "disciplina",
        "Disciplina",
        "Cumprimento de normas internas, horários, procedimentos e orientações legítimas da liderança.",
    ),
    (
        "comprometimento",
        "Comprometimento",
        "Responsabilidade, cumprimento das atividades assumidas, iniciativa e confiabilidade na execução.",
    ),
    (
        "seguranca",
        "Segurança",
        "Cumprimento dos procedimentos de segurança, identificação e comunicação de riscos e exercício responsável da recusa.",
    ),
    (
        "competencia_tecnica",
        "Competência técnica",
        "Domínio do equipamento, habilidade operacional, qualidade técnica e autonomia compatível com a função.",
    ),
    (
        "produtividade",
        "Produtividade",
        "Eficiência, qualidade e cumprimento das demandas, considerando condições operacionais e segurança.",
    ),
    (
        "relacionamento_interpessoal",
        "Relacionamento interpessoal",
        "Respeito, cooperação, comunicação e convivência com colegas e liderança.",
    ),
    (
        "atendimento_cliente",
        "Atendimento ao cliente",
        "Cordialidade, postura profissional, agilidade, comunicação e resolução de demandas dentro dos limites contratuais e de segurança.",
    ),
    (
        "zelo_patrimonio",
        "Zelo pelo patrimônio",
        "Conservação dos equipamentos, inspeções, uso adequado dos recursos e comunicação de anomalias.",
    ),
    (
        "capacidade_evolucao",
        "Capacidade de evolução",
        "Receptividade a feedbacks, aprendizado, aplicação de orientações e melhoria demonstrada ao longo do tempo.",
    ),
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
