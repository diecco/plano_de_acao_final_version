-- Controle de diesel do PCP-M. Executar uma vez no schema da homologação.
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
