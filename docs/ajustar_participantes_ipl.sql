-- Ajusta os participantes do IPL no schema de homologação.
ALTER TABLE ipl_avaliacoes
  ADD COLUMN participante_tradimaq_id INT NULL AFTER avaliador,
  ADD COLUMN participantes_cliente TEXT NULL AFTER participante_tradimaq_id,
  ADD CONSTRAINT fk_ipl_participante_tradimaq
    FOREIGN KEY (participante_tradimaq_id) REFERENCES usuarios(id);
