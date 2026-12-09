import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class IplTests(unittest.TestCase):
    def test_rotas_e_sidebar(self):
        routes = (ROOT / "app" / "routes.py").read_text(encoding="utf-8")
        sidebar = (ROOT / "app" / "templates" / "components" / "sidebar.html").read_text(encoding="utf-8")
        self.assertIn("register_ipl_routes", routes)
        self.assertIn("main.listar_ipl", sidebar)

    def test_catalogo_e_pontuacao(self):
        source = (ROOT / "app" / "utils" / "ipl_catalogo.py").read_text(encoding="utf-8")
        for trecho in ('"nao_atende": 0', '"insatisfatorio": 1', '"basico": 4', '"pleno": 5'):
            self.assertIn(trecho, source)
        self.assertEqual(source.count('"codigo":'), 10)

    def test_layout_e_funcionalidades(self):
        listar = (ROOT / "app" / "templates" / "listar_ipl.html").read_text(encoding="utf-8")
        novo = (ROOT / "app" / "templates" / "novo_ipl.html").read_text(encoding="utf-8")
        for texto in ("Período", "Situação", "bi-funnel", "bi-arrow-clockwise", "bi-plus-circle"):
            self.assertIn(texto, listar)
        self.assertIn('class="th-label text-nowrap">Práticas abaixo</span>', listar)
        self.assertIn('style="table-layout:fixed"', listar)
        self.assertIn("Plano de ação", listar)
        self.assertIn("btn-group btn-group-sm", listar)
        self.assertIn('thead class="table-light"', listar)
        self.assertIn("<span class=\"th-label\">Data</span>", listar)
        self.assertNotIn("<span class=\"th-label\">Avaliador</span>", listar)
        self.assertIn('colspan="7"', listar)
        self.assertEqual(listar.count('<col style="width:15%">'), 4)
        self.assertNotIn("Evidência da prática", novo)
        self.assertIn('title="Incluir ação"', novo)
        self.assertIn('name="trimestre"', novo)
        self.assertIn('name="ano_referencia"', novo)
        self.assertIn('name="participantes_tradimaq_json"', novo)
        self.assertIn("participantesTradimaqSelecionados", novo)
        self.assertIn('name="participantes_cliente"', novo)
        self.assertIn('.xlsx', novo)
        self.assertNotIn("Salvar rascunho", novo)
        self.assertNotIn("Finalizar IPL", novo)
        self.assertIn('>Salvar</button>', novo)
        self.assertIn(".ipl-pratica-abaixo{border-left:4px solid #ea6a23}", novo)
        self.assertIn('>Ação</label>', novo)
        self.assertNotIn("col-md-1 d-flex align-items-end justify-content-end", novo)

    def test_competencia_nao_e_inferida_da_data(self):
        view = (ROOT / "app" / "views" / "ipl.py").read_text(encoding="utf-8")
        self.assertIn('request.form.get("trimestre")', view)
        self.assertIn('request.form.get("ano_referencia")', view)
        self.assertNotIn('(data_avaliacao.month - 1) // 3 + 1', view)
        self.assertIn('f",i.trimestre {direcao}"', view)

    def test_migracao(self):
        sql = (ROOT / "docs" / "criar_ipl.sql").read_text(encoding="utf-8")
        for tabela in ("ipl_avaliacoes", "ipl_respostas", "ipl_evidencias", "ipl_resposta_acoes", "ipl_historico"):
            self.assertIn("CREATE TABLE IF NOT EXISTS " + tabela, sql)
        self.assertIn("CREATE TABLE IF NOT EXISTS ipl_participantes_tradimaq", sql)
        self.assertNotIn("participante_tradimaq_id", sql)

    def test_ipl_upload_e_persistente(self):
        upload = (ROOT / "app" / "upload_security.py").read_text(encoding="utf-8")
        view = (ROOT / "app" / "views" / "ipl.py").read_text(encoding="utf-8")
        self.assertIn('"ipl",', upload)
        self.assertIn('"xlsx"', view)

    def test_multiplos_participantes_tradimaq(self):
        view = (ROOT / "app" / "views" / "ipl.py").read_text(encoding="utf-8")
        sql = (ROOT / "docs" / "adicionar_multiplos_participantes_ipl.sql").read_text(encoding="utf-8")
        self.assertIn("participantes_tradimaq_json", view)
        self.assertIn("ipl_participantes_tradimaq", view)
        self.assertIn("CREATE TABLE IF NOT EXISTS ipl_participantes_tradimaq", sql)
        self.assertIn("INSERT IGNORE", sql)

if __name__ == "__main__":
    unittest.main()
