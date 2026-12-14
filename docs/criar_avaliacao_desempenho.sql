-- Avaliação de Desempenho v1 — homologação
-- Execute uma única vez antes da publicação da aplicação.

SET @sql = IF(
    EXISTS(
        SELECT 1 FROM information_schema.columns
         WHERE table_schema=DATABASE() AND table_name='usuarios'
           AND column_name='gestor_rh'
    ),
    'SELECT 1',
    'ALTER TABLE usuarios ADD COLUMN gestor_rh TINYINT(1) NOT NULL DEFAULT 0'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @sql = IF(
    EXISTS(
        SELECT 1 FROM information_schema.columns
         WHERE table_schema=DATABASE() AND table_name='usuarios'
           AND column_name='pode_ser_lider_avaliacao'
    ),
    'SELECT 1',
    'ALTER TABLE usuarios ADD COLUMN pode_ser_lider_avaliacao TINYINT(1) NOT NULL DEFAULT 0'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

CREATE TABLE IF NOT EXISTS avaliacao_desempenho_ciclos (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nome VARCHAR(150) NOT NULL,
    periodo_inicio DATE NOT NULL,
    periodo_fim DATE NOT NULL,
    prazo DATE NOT NULL,
    status ENUM('aberto','encerrado','cancelado') NOT NULL DEFAULT 'aberto',
    criado_por INT NOT NULL,
    criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_avaliacao_ciclo_criador
        FOREIGN KEY (criado_por) REFERENCES usuarios(id),
    INDEX idx_avaliacao_ciclo_status_prazo (status, prazo)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS avaliacoes_desempenho (
    id INT AUTO_INCREMENT PRIMARY KEY,
    ciclo_id INT NOT NULL,
    avaliador_id INT NOT NULL,
    avaliado_id INT NOT NULL,
    status ENUM('pendente','em_andamento','concluida') NOT NULL DEFAULT 'pendente',
    recomendacao ENUM('manter','plano_desenvolvimento','avaliar_desligamento') NULL,
    fundamentacao TEXT NULL,
    atribuido_por INT NOT NULL,
    atribuido_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    iniciado_em DATETIME NULL,
    concluido_em DATETIME NULL,
    atualizado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_avaliacao_desempenho_ciclo
        FOREIGN KEY (ciclo_id) REFERENCES avaliacao_desempenho_ciclos(id),
    CONSTRAINT fk_avaliacao_desempenho_avaliador
        FOREIGN KEY (avaliador_id) REFERENCES usuarios(id),
    CONSTRAINT fk_avaliacao_desempenho_avaliado
        FOREIGN KEY (avaliado_id) REFERENCES usuarios(id),
    CONSTRAINT fk_avaliacao_desempenho_atribuido_por
        FOREIGN KEY (atribuido_por) REFERENCES usuarios(id),
    UNIQUE KEY uq_avaliacao_ciclo_avaliado (ciclo_id, avaliado_id),
    INDEX idx_avaliacao_lider_status (avaliador_id, status),
    INDEX idx_avaliacao_ciclo_status (ciclo_id, status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS avaliacao_desempenho_respostas (
    id INT AUTO_INCREMENT PRIMARY KEY,
    avaliacao_id INT NOT NULL,
    criterio_codigo VARCHAR(50) NOT NULL,
    criterio_nome VARCHAR(120) NOT NULL,
    classificacao ENUM(
        'otimo','bom','regular','ruim','pessimo','nao_observado'
    ) NOT NULL,
    justificativa TEXT NULL,
    criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_avaliacao_resposta_avaliacao
        FOREIGN KEY (avaliacao_id) REFERENCES avaliacoes_desempenho(id)
        ON DELETE CASCADE,
    UNIQUE KEY uq_avaliacao_criterio (avaliacao_id, criterio_codigo)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
