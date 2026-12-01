-- Ajuste incremental para bases onde o módulo de controle de diesel já foi criado.
SET @coluna_existe := (
    SELECT COUNT(*)
      FROM information_schema.columns
     WHERE table_schema = DATABASE()
       AND table_name = 'pcpm_abastecimento_itens'
       AND column_name = 'observacao'
);
SET @sql := IF(
    @coluna_existe = 0,
    'ALTER TABLE pcpm_abastecimento_itens ADD COLUMN observacao VARCHAR(500) NULL AFTER litros',
    'SELECT ''Coluna observacao já existe'' AS resultado'
);
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;
