-- Matriz de classificação do potencial nas Recusas à Tarefa.
-- Os registros históricos preservam o potencial A/B/C e permanecem com a
-- memória de cálculo nula até que sejam revisados.

ALTER TABLE recusa_tarefa
    ADD COLUMN matriz_exposicao VARCHAR(10) NULL AFTER potencial_severidade,
    ADD COLUMN matriz_controles VARCHAR(10) NULL AFTER matriz_exposicao,
    ADD COLUMN matriz_ocorrencia VARCHAR(10) NULL AFTER matriz_controles,
    ADD COLUMN probabilidade VARCHAR(10) NULL AFTER matriz_ocorrencia,
    ADD COLUMN nivel_risco VARCHAR(10) NULL AFTER probabilidade,
    ADD COLUMN justificativa_matriz VARCHAR(2000) NULL AFTER nivel_risco;

CREATE TABLE recusa_tarefa_matriz_historico (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    recusa_id INT NOT NULL,
    potencial_severidade CHAR(1) NOT NULL,
    matriz_exposicao VARCHAR(10) NOT NULL,
    matriz_controles VARCHAR(10) NOT NULL,
    matriz_ocorrencia VARCHAR(10) NOT NULL,
    probabilidade VARCHAR(10) NOT NULL,
    nivel_risco VARCHAR(10) NOT NULL,
    justificativa VARCHAR(2000) NULL,
    alterado_por INT NULL,
    alterado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_recusa_matriz_historico_recusa (recusa_id),
    CONSTRAINT fk_recusa_matriz_historico_recusa
        FOREIGN KEY (recusa_id) REFERENCES recusa_tarefa(id)
        ON DELETE CASCADE,
    CONSTRAINT fk_recusa_matriz_historico_usuario
        FOREIGN KEY (alterado_por) REFERENCES usuarios(id)
        ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SELECT COUNT(*) AS recusas_legadas_sem_matriz
FROM recusa_tarefa
WHERE matriz_exposicao IS NULL;
