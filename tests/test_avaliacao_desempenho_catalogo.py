import importlib.util
from pathlib import Path
import unittest


CAMINHO_CATALOGO = (
    Path(__file__).resolve().parents[1]
    / "app"
    / "utils"
    / "avaliacao_desempenho_catalogo.py"
)
spec = importlib.util.spec_from_file_location("avaliacao_desempenho_catalogo", CAMINHO_CATALOGO)
catalogo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(catalogo)

CLASSIFICACOES_COM_JUSTIFICATIVA = catalogo.CLASSIFICACOES_COM_JUSTIFICATIVA
CLASSIFICACOES_VALIDAS = catalogo.CLASSIFICACOES_VALIDAS
CRITERIOS_AVALIACAO_DESEMPENHO = catalogo.CRITERIOS_AVALIACAO_DESEMPENHO


class AvaliacaoDesempenhoCatalogoTest(unittest.TestCase):
    def test_formulario_estatico_possui_nove_criterios_unicos(self):
        codigos = [codigo for codigo, _nome, _descricao in CRITERIOS_AVALIACAO_DESEMPENHO]
        self.assertEqual(9, len(codigos))
        self.assertEqual(len(codigos), len(set(codigos)))

    def test_todos_os_criterios_possuem_orientacao(self):
        for _codigo, _nome, descricao in CRITERIOS_AVALIACAO_DESEMPENHO:
            self.assertTrue(descricao.strip())

    def test_classificacoes_reproduzem_a_planilha_base(self):
        self.assertEqual(
            {"otimo", "bom", "regular", "ruim", "pessimo", "nao_observado"},
            CLASSIFICACOES_VALIDAS,
        )
        self.assertEqual({"otimo", "ruim", "pessimo"}, CLASSIFICACOES_COM_JUSTIFICATIVA)

    def test_gestor_rh_esta_disponivel_no_cadastro_e_na_edicao(self):
        raiz = Path(__file__).resolve().parents[1]
        for template in ("usuarios.html", "editar_usuario.html"):
            conteudo = (raiz / "app" / "templates" / template).read_text(
                encoding="utf-8"
            )
            self.assertIn('name="gestor_rh"', conteudo)
            self.assertIn("Gestor de RH?", conteudo)

        usuarios_view = (raiz / "app" / "views" / "usuarios.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("request.form.get('gestor_rh') == '1'", usuarios_view)
        self.assertIn("gestor_rh = %s", usuarios_view)

if __name__ == "__main__":
    unittest.main()
