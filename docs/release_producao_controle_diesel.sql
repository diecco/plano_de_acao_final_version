-- Release de produção: Controle de Diesel / Mapas de Abastecimento.
-- MySQL 8. Script idempotente: pode ser executado novamente sem duplicar estruturas.

CREATE TABLE IF NOT EXISTS pcpm_abastecimento_mapas (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    data_abastecimento DATE NOT NULL,
    responsavel_id INT NOT NULL,
    turno VARCHAR(30) NOT NULL,
    status ENUM('rascunho','finalizado','cancelado') NOT NULL DEFAULT 'rascunho',
    criado_por_id INT NULL,
    criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    excluido_em DATETIME NULL,
    excluido_por INT NULL,
    exclusao_justificativa VARCHAR(500) NULL,
    CONSTRAINT fk_abast_mapa_responsavel FOREIGN KEY (responsavel_id) REFERENCES usuarios(id),
    CONSTRAINT fk_abast_mapa_criador FOREIGN KEY (criado_por_id) REFERENCES usuarios(id),
    CONSTRAINT fk_abast_mapa_excluido_por FOREIGN KEY (excluido_por) REFERENCES usuarios(id),
    INDEX idx_abast_mapa_data (data_abastecimento),
    INDEX idx_abast_mapa_status (status),
    INDEX idx_abast_mapa_exclusao (excluido_em)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS pcpm_abastecimento_itens (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    mapa_id BIGINT NOT NULL,
    equipamento_id INT NOT NULL,
    numero_abastecimento TINYINT UNSIGNED NOT NULL,
    horimetro DECIMAL(12,2) NOT NULL,
    litros DECIMAL(12,2) NOT NULL,
    observacao VARCHAR(500) NULL,
    criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_abast_item_mapa FOREIGN KEY (mapa_id) REFERENCES pcpm_abastecimento_mapas(id) ON DELETE CASCADE,
    CONSTRAINT fk_abast_item_equip FOREIGN KEY (equipamento_id) REFERENCES pcpm_equipamentos(id),
    CONSTRAINT uq_abast_item_numero UNIQUE (mapa_id, equipamento_id, numero_abastecimento),
    INDEX idx_abast_item_equipamento (equipamento_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET @existe_capacidade = (
    SELECT COUNT(*) FROM information_schema.columns
     WHERE table_schema = DATABASE() AND table_name = 'pcpm_equipamentos'
       AND column_name = 'capacidade_tanque_litros'
);
SET @sql = IF(@existe_capacidade = 0,
    'ALTER TABLE pcpm_equipamentos ADD COLUMN capacidade_tanque_litros DECIMAL(12,2) NULL AFTER modelo',
    'SELECT ''A coluna capacidade_tanque_litros já existe.'' AS mensagem');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @existe_observacao = (
    SELECT COUNT(*) FROM information_schema.columns
     WHERE table_schema = DATABASE() AND table_name = 'pcpm_abastecimento_itens'
       AND column_name = 'observacao'
);
SET @sql = IF(@existe_observacao = 0,
    'ALTER TABLE pcpm_abastecimento_itens ADD COLUMN observacao VARCHAR(500) NULL AFTER litros',
    'SELECT ''A coluna observacao já existe.'' AS mensagem');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @existe_excluido_em = (
    SELECT COUNT(*) FROM information_schema.columns
     WHERE table_schema = DATABASE() AND table_name = 'pcpm_abastecimento_mapas'
       AND column_name = 'excluido_em'
);
SET @sql = IF(@existe_excluido_em = 0,
    'ALTER TABLE pcpm_abastecimento_mapas ADD COLUMN excluido_em DATETIME NULL AFTER atualizado_em',
    'SELECT ''A coluna excluido_em já existe.'' AS mensagem');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @existe_excluido_por = (
    SELECT COUNT(*) FROM information_schema.columns
     WHERE table_schema = DATABASE() AND table_name = 'pcpm_abastecimento_mapas'
       AND column_name = 'excluido_por'
);
SET @sql = IF(@existe_excluido_por = 0,
    'ALTER TABLE pcpm_abastecimento_mapas ADD COLUMN excluido_por INT NULL AFTER excluido_em',
    'SELECT ''A coluna excluido_por já existe.'' AS mensagem');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @existe_justificativa = (
    SELECT COUNT(*) FROM information_schema.columns
     WHERE table_schema = DATABASE() AND table_name = 'pcpm_abastecimento_mapas'
       AND column_name = 'exclusao_justificativa'
);
SET @sql = IF(@existe_justificativa = 0,
    'ALTER TABLE pcpm_abastecimento_mapas ADD COLUMN exclusao_justificativa VARCHAR(500) NULL AFTER excluido_por',
    'SELECT ''A coluna exclusao_justificativa já existe.'' AS mensagem');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @existe_indice = (
    SELECT COUNT(*) FROM information_schema.statistics
     WHERE table_schema = DATABASE() AND table_name = 'pcpm_abastecimento_mapas'
       AND index_name = 'idx_abast_mapa_exclusao'
);
SET @sql = IF(@existe_indice = 0,
    'ALTER TABLE pcpm_abastecimento_mapas ADD INDEX idx_abast_mapa_exclusao (excluido_em)',
    'SELECT ''O índice idx_abast_mapa_exclusao já existe.'' AS mensagem');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @existe_fk = (
    SELECT COUNT(*) FROM information_schema.table_constraints
     WHERE constraint_schema = DATABASE() AND table_name = 'pcpm_abastecimento_mapas'
       AND constraint_name = 'fk_abast_mapa_excluido_por'
);
SET @sql = IF(@existe_fk = 0,
    'ALTER TABLE pcpm_abastecimento_mapas ADD CONSTRAINT fk_abast_mapa_excluido_por FOREIGN KEY (excluido_por) REFERENCES usuarios(id)',
    'SELECT ''A chave fk_abast_mapa_excluido_por já existe.'' AS mensagem');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- Conferência final esperada: 3 colunas de rastreabilidade, capacidade e observação.
SELECT table_name, column_name, column_type, is_nullable
  FROM information_schema.columns
 WHERE table_schema = DATABASE()
   AND (
        (table_name = 'pcpm_equipamentos' AND column_name = 'capacidade_tanque_litros')
     OR (table_name = 'pcpm_abastecimento_itens' AND column_name = 'observacao')
     OR (table_name = 'pcpm_abastecimento_mapas' AND column_name IN
         ('excluido_em', 'excluido_por', 'exclusao_justificativa'))
   )
 ORDER BY table_name, ordinal_position;
