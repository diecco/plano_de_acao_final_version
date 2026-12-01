-- Rastreabilidade da exclusão lógica dos mapas de abastecimento.
-- Script idempotente para MySQL 8.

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
