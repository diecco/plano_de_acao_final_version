-- Permite múltiplos participantes Tradimaq no IPL.
CREATE TABLE IF NOT EXISTS ipl_participantes_tradimaq (
  id INT AUTO_INCREMENT PRIMARY KEY,
  avaliacao_id INT NOT NULL,
  usuario_id INT NOT NULL,
  UNIQUE KEY uk_ipl_participante (avaliacao_id,usuario_id),
  CONSTRAINT fk_ipl_part_avaliacao FOREIGN KEY (avaliacao_id)
    REFERENCES ipl_avaliacoes(id) ON DELETE CASCADE,
  CONSTRAINT fk_ipl_part_usuario FOREIGN KEY (usuario_id)
    REFERENCES usuarios(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Preserva participantes únicos registrados antes deste ajuste.
INSERT IGNORE INTO ipl_participantes_tradimaq (avaliacao_id,usuario_id)
SELECT id,participante_tradimaq_id
FROM ipl_avaliacoes
WHERE participante_tradimaq_id IS NOT NULL;
