import unittest
from decimal import Decimal
from pathlib import Path

from app.views.pcpm_abastecimentos import TURNOS, _decimal_br


ROOT = Path(__file__).resolve().parents[1]


class ControleDieselTest(unittest.TestCase):
    def test_turnos_definidos(self):
        self.assertEqual(len(TURNOS), 5)
        self.assertIn("08:00 às 20:00", TURNOS)
        self.assertIn("17:00 às 00:00", TURNOS)

    def test_decimal_aceita_formato_brasileiro_e_decimal(self):
        self.assertEqual(_decimal_br("3.428,60"), Decimal("3428.60"))
        self.assertEqual(_decimal_br("42,5"), Decimal("42.5"))
        self.assertEqual(_decimal_br("42.5"), Decimal("42.5"))
        self.assertIsNone(_decimal_br("invalido"))

    def test_template_nao_preenche_data_automaticamente(self):
        template = (ROOT / "app/templates/pcpm_abastecimento_novo.html").read_text(encoding="utf-8")
        self.assertIn('name="data_abastecimento" value=', template)
        self.assertIn("if mapa else ''", template)
        self.assertNotIn('value="{{ data_atual', template)
        self.assertIn("1º abastecimento", template)
        self.assertIn("2º abastecimento", template)

    def test_migracao_cria_cabecalho_e_itens(self):
        migration = (ROOT / "docs/criar_modulo_controle_diesel.sql").read_text(encoding="utf-8")
        self.assertIn("pcpm_abastecimento_mapas", migration)
        self.assertIn("pcpm_abastecimento_itens", migration)
        self.assertIn("numero_abastecimento", migration)
        self.assertIn("observacao VARCHAR(500)", migration)

    def test_rascunho_reabre_e_atualiza_mesmo_mapa(self):
        view = (ROOT / "app/views/pcpm_abastecimentos.py").read_text(encoding="utf-8")
        template = (ROOT / "app/templates/pcpm_abastecimento_novo.html").read_text(encoding="utf-8")
        self.assertIn('request.args.get("mapa_id", type=int)', view)
        self.assertIn("DELETE FROM pcpm_abastecimento_itens", view)
        self.assertIn('url_for("main.novo_mapa_abastecimento", mapa_id=mapa_id)', view)
        self.assertIn('name="mapa_id"', template)
        self.assertIn("Observações", template)

    def test_layout_e_numeros_seguem_padrao_visual(self):
        template = (ROOT / "app/templates/pcpm_abastecimento_novo.html").read_text(encoding="utf-8")
        self.assertIn("--trackplan-orange", template)
        self.assertIn("group-first,.group-second", template)
        self.assertIn('<col style="width:32%">', template)
        self.assertIn("minimumFractionDigits:1,maximumFractionDigits:1", template)
        self.assertIn('class="btn btn-cinza">Voltar</a>', template)
        self.assertNotIn("bi-arrow-left", template)


if __name__ == "__main__":
    unittest.main()
