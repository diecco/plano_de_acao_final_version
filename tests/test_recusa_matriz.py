import unittest

from app import create_app
from app.views.recusa_tarefa import _calcular_matriz_recusa


class RecusaMatrizTests(unittest.TestCase):
    def test_calcula_risco_alto_para_severidade_a_e_probabilidade_media(self):
        resultado = _calcular_matriz_recusa({
            "potencial": "A",
            "matriz_exposicao": "media",
            "matriz_controles": "media",
            "matriz_ocorrencia": "baixa",
            "justificativa_matriz": "Cenário avaliado.",
        })

        self.assertEqual(resultado["probabilidade"], "media")
        self.assertEqual(resultado["nivel_risco"], "alto")
        self.assertEqual(resultado["justificativa_matriz"], "Cenário avaliado.")

    def test_calcula_risco_baixo_para_severidade_c_e_probabilidade_baixa(self):
        resultado = _calcular_matriz_recusa({
            "potencial": "C",
            "matriz_exposicao": "baixa",
            "matriz_controles": "baixa",
            "matriz_ocorrencia": "baixa",
        })

        self.assertEqual(resultado["probabilidade"], "baixa")
        self.assertEqual(resultado["nivel_risco"], "baixo")
        self.assertIsNone(resultado["justificativa_matriz"])

    def test_rejeita_matriz_incompleta(self):
        with self.assertRaisesRegex(ValueError, "três critérios"):
            _calcular_matriz_recusa({
                "potencial": "B",
                "matriz_exposicao": "baixa",
                "matriz_controles": "media",
            })

    def test_templates_da_recusa_compilam(self):
        app = create_app()
        with app.app_context():
            for nome in (
                "lancar_recusa.html",
                "editar_recusa.html",
                "listar_recusa.html",
                "visualizar_recusa_perfil_seguranca.html",
            ):
                app.jinja_env.get_template(nome)


if __name__ == "__main__":
    unittest.main()
