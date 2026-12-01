-- Capacidade nominal do tanque para futura validação dos mapas de abastecimento.
-- Campo opcional para permitir o preenchimento gradual dos equipamentos existentes.

SET @coluna_existe = (
    SELECT COUNT(*)
      FROM information_schema.columns
     WHERE table_schema = DATABASE()
       AND table_name = 'pcpm_equipamentos'
       AND column_name = 'capacidade_tanque_litros'
);

SET @sql = IF(
    @coluna_existe = 0,
    'ALTER TABLE pcpm_equipamentos ADD COLUMN capacidade_tanque_litros DECIMAL(12,2) NULL AFTER modelo',
    'SELECT ''A coluna capacidade_tanque_litros já existe.'' AS mensagem'
);

PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;
