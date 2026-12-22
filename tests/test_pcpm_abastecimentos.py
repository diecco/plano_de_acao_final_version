import unittest
from decimal import Decimal
from pathlib import Path

from datetime import date

from app.views.pcpm_abastecimentos import TURNOS, _calcular_consumos, _decimal_br, _horas_maximas_entre_datas, _limites_horimetro, _resolver_periodo
from app.views.pcpm_equipamentos import _decimal_positivo_opcional


ROOT = Path(__file__).resolve().parents[1]


class ControleDieselTest(unittest.TestCase):
    def test_edicao_historica_usa_registros_anterior_e_posterior(self):
        registros = [
            {"equipamento_id": 1, "mapa_id": 10, "data_abastecimento": date(2026, 12, 1), "horimetro": 100},
            {"equipamento_id": 1, "mapa_id": 30, "data_abastecimento": date(2026, 12, 3), "horimetro": 140},
        ]
        limites = _limites_horimetro(registros, date(2026, 12, 2), 20)
        self.assertEqual(limites[1]["anterior"], Decimal("100"))
        self.assertEqual(limites[1]["posterior"], Decimal("140"))
        self.assertEqual(limites[1]["anterior_data"], date(2026, 12, 1))
        self.assertEqual(limites[1]["posterior_data"], date(2026, 12, 3))

    def test_limite_de_avanco_e_de_vinte_e_quatro_horas_por_dia(self):
        self.assertEqual(_horas_maximas_entre_datas(date(2026, 12, 14), date(2026, 12, 14)), Decimal("24"))
        self.assertEqual(_horas_maximas_entre_datas(date(2026, 12, 14), date(2026, 12, 16)), Decimal("48"))

    def test_consumo_por_hora_e_classificacao_usam_historico_anterior(self):
        base = []
        for indice, (horimetro, litros) in enumerate(((100, 50), (110, 50), (120, 50), (130, 80)), 1):
            base.append({"id": indice, "equipamento_id": 1, "tipo_id": 1, "modelo": "X", "horimetro": Decimal(horimetro), "litros": Decimal(litros)})
        calculados = _calcular_consumos(base)
        self.assertIsNone(calculados[0]["consumo_lh"])
        self.assertEqual(calculados[1]["consumo_lh"], Decimal("5"))
        self.assertEqual(calculados[3]["referencia_lh"], Decimal("5"))
        self.assertEqual(calculados[3]["classificacao"], "verificar")

    def test_tela_de_monitoramento_esta_disponivel(self):
        view = (ROOT / "app/views/pcpm_abastecimentos.py").read_text(encoding="utf-8")
        template = (ROOT / "app/templates/pcpm_abastecimento_monitoramento.html").read_text(encoding="utf-8")
        self.assertIn('/pcpm/abastecimentos/monitoramento', view)
        self.assertIn('Consumo por abastecimento', template)
        self.assertIn('Verificações recomendadas', template)
        self.assertIn('Modelo do equipamento', template)
        self.assertIn('{% macro ordem(campo) %}', template)
        self.assertIn('table table-bordered table-sm align-middle text-center', template)
        self.assertIn('monitor-filter-row', template)
        self.assertIn('rotulos_grafico|tojson', template)
        self.assertIn('align-middle text-center', template)
        self.assertIn('abs(x["desvio_medio"])', view)
        self.assertIn('por_pagina = 50', view)
        self.assertIn('consumos_paginados', view)
        self.assertIn('paginacao.total_paginas', template)
        self.assertIn('Litros abastecidos no período', template)
        self.assertNotIn('Limite superior (+2σ)', template)

    def test_formulario_consulta_limites_pela_data_do_mapa(self):
        view = (ROOT / "app/views/pcpm_abastecimentos.py").read_text(encoding="utf-8")
        template = (ROOT / "app/templates/pcpm_abastecimento_novo.html").read_text(encoding="utf-8")
        self.assertIn('/pcpm/abastecimentos/limites-horimetro', view)
        self.assertIn('updateHourmeterLimits', template)
        self.assertIn('Máximo pela data', template)
        self.assertIn('_horas_maximas_entre_datas(anterior_data, data_abastecimento)', view)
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

    def test_listagem_e_entrada_do_menu(self):
        view = (ROOT / "app/views/pcpm_abastecimentos.py").read_text(encoding="utf-8")
        template = (ROOT / "app/templates/pcpm_abastecimentos.html").read_text(encoding="utf-8")
        sidebar = (ROOT / "app/templates/components/sidebar.html").read_text(encoding="utf-8")
        self.assertIn('@blueprint.route("/pcpm/abastecimentos", methods=["GET"])', view)
        self.assertIn('aria-label="Lançar novo mapa"', template)
        self.assertNotIn('me-1"></i>Lançar novo mapa', template)
        self.assertIn('class="col-lg-auto ms-lg-auto"', template)
        self.assertNotIn('class="col-12"><div class="d-flex justify-content-end gap-2"', template)
        self.assertIn("{% macro ordem(campo) %}", template)
        self.assertIn("Mapa {{ ordem('id') }}", template)
        self.assertIn("Situação {{ ordem('status') }}", template)
        self.assertIn('"equipamentos": "total_equipamentos"', view)
        self.assertIn('filtros["order"] not in {"asc", "desc"}', view)
        self.assertIn("Total de litros", template)
        self.assertIn("main.listar_mapas_abastecimento", sidebar)
        self.assertIn("Controle de diesel", sidebar)

    def test_periodo_personalizado_inverte_datas(self):
        inicio, fim = _resolver_periodo("personalizado", "2026-12-31", "2026-12-01")
        self.assertEqual(inicio, date(2026, 12, 1).isoformat())
        self.assertEqual(fim, date(2026, 12, 31).isoformat())

    def test_validacoes_de_horimetro_e_preenchimento_conjunto(self):
        view = (ROOT / "app/views/pcpm_abastecimentos.py").read_text(encoding="utf-8")
        template = (ROOT / "app/templates/pcpm_abastecimento_novo.html").read_text(encoding="utf-8")
        self.assertIn("preencha horímetro e litros", view)
        self.assertIn("_limites_horimetro", view)
        self.assertIn("primeiro < anterior", view)
        self.assertIn("segundo <= primeiro", view)
        self.assertIn("próximo registro cronológico", view)
        self.assertIn("informe o 1º abastecimento antes de preencher o 2º", view)
        self.assertIn("AS ultimo_horimetro", view)
        self.assertIn('data-last-hour=', template)
        self.assertIn("function setFieldError", template)
        self.assertIn("scrollIntoView", template)

    def test_capacidade_do_tanque_no_cadastro_de_equipamento(self):
        self.assertEqual(_decimal_positivo_opcional("1.250,5"), Decimal("1250.5"))
        self.assertIsNone(_decimal_positivo_opcional(""))
        with self.assertRaises(ValueError):
            _decimal_positivo_opcional("0")
        view = (ROOT / "app/views/pcpm_equipamentos.py").read_text(encoding="utf-8")
        template = (ROOT / "app/templates/equipamentos.html").read_text(encoding="utf-8")
        migration = (ROOT / "docs/adicionar_capacidade_tanque_equipamentos.sql").read_text(encoding="utf-8")
        self.assertIn("capacidade_tanque_litros", view)
        self.assertIn("Capacidade do tanque (L)", template)
        self.assertIn("DECIMAL(12,2) NULL", migration)

    def test_mapa_bloqueia_litros_acima_da_capacidade(self):
        view = (ROOT / "app/views/pcpm_abastecimentos.py").read_text(encoding="utf-8")
        template = (ROOT / "app/templates/pcpm_abastecimento_novo.html").read_text(encoding="utf-8")
        self.assertIn("litros > Decimal(str(capacidade))", view)
        self.assertIn("não podem superar a capacidade do tanque", view)
        self.assertIn("data-tank-capacity", template)
        self.assertIn("Máximo:", template)

    def test_acoes_de_visualizacao_edicao_e_exclusao_logica(self):
        view = (ROOT / "app/views/pcpm_abastecimentos.py").read_text(encoding="utf-8")
        listing = (ROOT / "app/templates/pcpm_abastecimentos.html").read_text(encoding="utf-8")
        detail = (ROOT / "app/templates/pcpm_abastecimento_detalhe.html").read_text(encoding="utf-8")
        migration = (ROOT / "docs/adicionar_exclusao_logica_mapas_abastecimento.sql").read_text(encoding="utf-8")
        self.assertIn("def visualizar_mapa_abastecimento", view)
        self.assertIn("def excluir_mapa_abastecimento", view)
        self.assertIn("m.excluido_em IS NULL", view)
        self.assertIn("exclusao_justificativa = %s", view)
        self.assertIn('aria-label="Visualizar mapa"', listing)
        self.assertIn('aria-label="Editar mapa"', listing)
        self.assertIn('aria-label="Excluir mapa"', listing)
        self.assertIn('name="justificativa"', listing)
        self.assertIn("Mapa de abastecimento #", detail)
        self.assertIn("fk_abast_mapa_excluido_por", migration)


if __name__ == "__main__":
    unittest.main()
