-- IPL trimestral - implantação inicial no schema de produção.
-- Este arquivo já contém a estrutura final, inclusive múltiplos participantes Tradimaq.
-- Em uma base sem o módulo IPL, execute somente este script.
CREATE TABLE IF NOT EXISTS ipl_avaliacoes (
  id INT AUTO_INCREMENT PRIMARY KEY,
  centro_custos_id INT NOT NULL,
  data_avaliacao DATE NOT NULL,
  ano SMALLINT NOT NULL,
  trimestre TINYINT NOT NULL,
  avaliador VARCHAR(255) NOT NULL,
  participantes_cliente TEXT NULL,
  referencia VARCHAR(120) NULL,
  observacoes TEXT NULL,
  versao_catalogo VARCHAR(30) NOT NULL DEFAULT 'IPL-2026',
  meta_percentual DECIMAL(5,2) NOT NULL DEFAULT 85.00,
  pontos_obtidos DECIMAL(8,2) NOT NULL DEFAULT 0,
  pontos_possiveis DECIMAL(8,2) NOT NULL DEFAULT 0,
  percentual DECIMAL(6,2) NOT NULL DEFAULT 0,
  itens_abaixo_meta INT NOT NULL DEFAULT 0,
  status VARCHAR(30) NOT NULL DEFAULT 'rascunho',
  ativo TINYINT(1) NOT NULL DEFAULT 1,
  criado_por INT NOT NULL,
  criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  atualizado_em DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  INDEX idx_ipl_periodo (ano,trimestre), INDEX idx_ipl_status (status),
  CONSTRAINT fk_ipl_cc FOREIGN KEY (centro_custos_id) REFERENCES centros_custos(id),
  CONSTRAINT fk_ipl_criador FOREIGN KEY (criado_por) REFERENCES usuarios(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS ipl_respostas (
  id INT AUTO_INCREMENT PRIMARY KEY,
  avaliacao_id INT NOT NULL,
  pratica_codigo VARCHAR(10) NOT NULL,
  pratica_nome VARCHAR(255) NOT NULL,
  nivel VARCHAR(30) NOT NULL,
  pontos DECIMAL(5,2) NULL,
  consideracoes TEXT NULL,
  UNIQUE KEY uk_ipl_resposta (avaliacao_id,pratica_codigo),
  CONSTRAINT fk_ipl_resposta_avaliacao FOREIGN KEY (avaliacao_id) REFERENCES ipl_avaliacoes(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS ipl_participantes_tradimaq (
  id INT AUTO_INCREMENT PRIMARY KEY,
  avaliacao_id INT NOT NULL,
  usuario_id INT NOT NULL,
  UNIQUE KEY uk_ipl_participante (avaliacao_id,usuario_id),
  CONSTRAINT fk_ipl_part_avaliacao FOREIGN KEY (avaliacao_id) REFERENCES ipl_avaliacoes(id) ON DELETE CASCADE,
  CONSTRAINT fk_ipl_part_usuario FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS ipl_evidencias (
  id INT AUTO_INCREMENT PRIMARY KEY,
  avaliacao_id INT NOT NULL, resposta_id INT NULL,
  nome_original VARCHAR(255) NOT NULL, nome_armazenado VARCHAR(255) NOT NULL,
  mime_type VARCHAR(120) NULL, tamanho_bytes BIGINT NOT NULL, hash_sha256 CHAR(64) NOT NULL,
  ativo TINYINT(1) NOT NULL DEFAULT 1, criado_por INT NOT NULL,
  criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_ipl_evid_avaliacao FOREIGN KEY (avaliacao_id) REFERENCES ipl_avaliacoes(id) ON DELETE CASCADE,
  CONSTRAINT fk_ipl_evid_resposta FOREIGN KEY (resposta_id) REFERENCES ipl_respostas(id) ON DELETE CASCADE,
  CONSTRAINT fk_ipl_evid_usuario FOREIGN KEY (criado_por) REFERENCES usuarios(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS ipl_resposta_acoes (
  id INT AUTO_INCREMENT PRIMARY KEY, resposta_id INT NOT NULL, acao_id INT NOT NULL,
  UNIQUE KEY uk_ipl_resposta_acao (resposta_id,acao_id),
  CONSTRAINT fk_ipl_ra_resposta FOREIGN KEY (resposta_id) REFERENCES ipl_respostas(id) ON DELETE CASCADE,
  CONSTRAINT fk_ipl_ra_acao FOREIGN KEY (acao_id) REFERENCES acoes(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS ipl_historico (
  id INT AUTO_INCREMENT PRIMARY KEY, avaliacao_id INT NOT NULL, usuario_id INT NOT NULL,
  evento VARCHAR(50) NOT NULL, descricao TEXT NULL, criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_ipl_hist_avaliacao FOREIGN KEY (avaliacao_id) REFERENCES ipl_avaliacoes(id) ON DELETE CASCADE,
  CONSTRAINT fk_ipl_hist_usuario FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
