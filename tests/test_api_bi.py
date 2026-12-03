import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ApiBiStructureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.view = (ROOT / "app" / "views" / "api_bi.py").read_text(
            encoding="utf-8"
        )
        cls.routes = (ROOT / "app" / "routes.py").read_text(encoding="utf-8")
        cls.docs = (ROOT / "docs" / "API_POWER_BI.md").read_text(encoding="utf-8")

    def test_registra_recursos_somente_get(self):
        for recurso in (
            "ocorrencias", "observacoes-comportamentais",
            "observacoes-comportamentais-itens",
            "recusas-tarefa",
            "auditorias-padrao", "ifs", "ifs-itens",
        ):
            self.assertIn(f'/api/bi/v1/{recurso}', self.view)
        self.assertNotIn('methods=["POST"]', self.view)
        self.assertIn("register_api_bi_routes(main_routes)", self.routes)

    def test_itens_observacao_expoem_estratificacao_para_o_bi(self):
        inicio = self.view.index(
            '@blueprint.route("/api/bi/v1/observacoes-comportamentais-itens")'
        )
        fim = self.view.index(
            '@blueprint.route("/api/bi/v1/auditorias-padrao")', inicio
        )
        endpoint = self.view[inicio:fim]
        for campo in (
            "registro_id", "categoria_codigo", "categoria_nome",
            "item_codigo", "item_descricao", "descricao_estratificacao",
            "fr.quantidade", "pessoas_observadas",
        ):
            self.assertIn(campo, endpoint)
        self.assertIn("fr.quantidade > 0", endpoint)
        self.assertIn("oc_fluig_respostas", endpoint)

    def test_observacoes_expoem_classificacao_para_ics_e_icc(self):
        inicio = self.view.index(
            '@blueprint.route("/api/bi/v1/observacoes-comportamentais")'
        )
        fim = self.view.index(
            '@blueprint.route("/api/bi/v1/observacoes-comportamentais-itens")',
            inicio,
        )
        endpoint = self.view[inicio:fim]
        self.assertIn("SUM(quantidade) total_desvios", endpoint)
        self.assertIn("tem_desvio", endpoint)
        self.assertIn("classificacao_observacao", endpoint)
        self.assertIn("'Com desvio'", endpoint)
        self.assertIn("'Sem desvio'", endpoint)

    def test_ocorrencias_expoem_envolvidos_sem_duplicar_ocorrencia(self):
        inicio = self.view.index(
            '@blueprint.route("/api/bi/v1/ocorrencias")'
        )
        fim = self.view.index(
            '@blueprint.route("/api/bi/v1/observacoes-comportamentais")', inicio
        )
        endpoint = self.view[inicio:fim]
        self.assertIn("relatos_ocorrencias_envolvidos", endpoint)
        self.assertIn("envolvidos", endpoint)
        self.assertIn("quantidade_envolvidos", endpoint)
        self.assertIn("GROUP_CONCAT", endpoint)
        self.assertNotIn("JOIN relatos_ocorrencias_envolvidos", endpoint)

    def test_recusas_expoem_dimensoes_para_indicadores(self):
        inicio = self.view.index(
            '@blueprint.route("/api/bi/v1/recusas-tarefa")'
        )
        fim = self.view.index(
            '@blueprint.route("/api/bi/v1/auditorias-padrao")', inicio
        )
        endpoint = self.view[inicio:fim]
        for campo in (
            "data_recusa", "hora_recusa", "usuario_nome",
            "usuario_matricula", "centro_custos_codigo",
            "centro_custos_descricao", "classificacao",
            "potencial_severidade", "causa_nome", "criado_por_nome",
        ):
            self.assertIn(campo, endpoint)
        self.assertIn("FROM recusa_tarefa", endpoint)
        self.assertIn("JOIN causas_recusa", endpoint)

    def test_exige_credencial_tecnica_sem_segredo_no_codigo(self):
        self.assertIn('os.getenv("POWER_BI_API_KEY")', self.view)
        self.assertIn('os.getenv("POWER_BI_API_USER")', self.view)
        self.assertIn("hmac.compare_digest", self.view)
        self.assertIn("basic ", self.view.lower())
        self.assertNotIn("POWER_BI_API_KEY =", self.view)

    def test_paginacao_e_filtros_tem_limites(self):
        self.assertIn("TAMANHO_PAGINA_MAXIMO = 2000", self.view)
        for filtro in (
            "data_inicio", "data_fim", "centro_custos", "atualizado_apos",
            "pagina", "tamanho_pagina",
        ):
            self.assertIn(filtro, self.view)
        self.assertIn("LIMIT %s OFFSET %s", self.view)

    def test_ifs_unifica_as_duas_origens(self):
        self.assertIn("'IFS Tradimaq' origem_ifs", self.view)
        self.assertIn("'IFS do Cliente'", self.view)
        self.assertIn("UNION ALL", self.view)
        for campo in ("nota", "potencial_a", "potencial_b", "potencial_c"):
            self.assertIn(campo, self.view)

    def test_ifs_expoe_itens_nao_conformes_sem_mudar_granularidade(self):
        inicio = self.view.index('@blueprint.route("/api/bi/v1/ifs")')
        endpoint = self.view[inicio:]
        self.assertIn("itens_nao_conformes", endpoint)
        self.assertIn("desvios_observados", endpoint)
        self.assertIn("GROUP_CONCAT", endpoint)
        self.assertIn("FROM ifs_respostas r", endpoint)
        self.assertIn("FROM ifs_cliente_desvios GROUP BY inspecao_id", endpoint)
        self.assertIn('"base.*"', endpoint)
        self.assertIn("SET SESSION group_concat_max_len = 65535", self.view)

    def test_ifs_itens_unifica_respostas_das_duas_origens(self):
        inicio = self.view.index('@blueprint.route("/api/bi/v1/ifs-itens")')
        endpoint = self.view[inicio:]
        for campo in (
            "ifs_id", "origem_ifs", "bloco_nome", "item_codigo",
            "item_descricao", "potencial_severidade", "resultado_codigo",
            "resultado", "nao_conforme", "desvio_observado",
        ):
            self.assertIn(campo, endpoint)
        self.assertIn("FROM ifs_respostas r", endpoint)
        self.assertIn("FROM ifs_cliente_respostas r", endpoint)
        self.assertIn("UNION ALL", endpoint)
        self.assertIn("base.*", endpoint)

    def test_documentacao_nao_inclui_segredo(self):
        self.assertIn("POWER_BI_API_KEY", self.docs)
        self.assertIn("Web.Contents", self.docs)
        self.assertIn("Não salve o segredo", self.docs)

    def test_serializa_time_do_mysql_como_horario(self):
        self.assertIn("isinstance(valor, timedelta)", self.view)
        self.assertIn("valor.total_seconds()", self.view)
        self.assertIn('f"{sinal}{horas:02d}:{minutos:02d}:{segundos:02d}"', self.view)


if __name__ == "__main__":
    unittest.main()
