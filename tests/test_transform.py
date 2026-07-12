"""
tests/test_transform.py
============================================================
Testes unitários da camada de TRANSFORM (src/transform.py).

Cobrem apenas lógica pura (sem banco, sem Streamlit, sem OCR real),
que é justamente o motivo de transform.py ter sido isolado do resto:
garantir que uma regra de negócio (ex.: como decidir se um item
importado é novo/alterado/igual) não quebre silenciosamente quando o
resto do app mudar.

Rodar com:
    python -m unittest discover -s tests
ou, se tiver pytest instalado:
    pytest tests/
"""
import os
import sys
import unittest

import pandas as pd

# Garante que a raiz do projeto (onde ficam config/ e src/) esteja no path,
# independente de onde os testes sejam executados.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import transform


class TestExtrairCodigoOcr(unittest.TestCase):

    def test_padrao_cpbe_extrai_sufixo_sem_zeros_a_esquerda(self):
        self.assertEqual(transform.extrair_codigo_ocr("CPBE001000333"), "333")

    def test_numero_solto_de_6_a_8_digitos(self):
        self.assertEqual(transform.extrair_codigo_ocr("ABC 000123 XYZ"), "123")

    def test_sem_numeros_retorna_none(self):
        self.assertIsNone(transform.extrair_codigo_ocr("sem numero nenhum"))

    def test_ignora_espacos_e_hifens(self):
        self.assertEqual(transform.extrair_codigo_ocr("00-04-44"), "444")


class TestNormalizar(unittest.TestCase):

    def test_remove_sufixo_apos_hifen_e_zeros_a_esquerda(self):
        self.assertEqual(transform.normalizar("00000333-A"), "333")

    def test_codigo_ausente_retorna_string_vazia(self):
        self.assertEqual(transform.normalizar(pd.NA), "")

    def test_codigo_sem_hifen(self):
        self.assertEqual(transform.normalizar("045"), "45")


class TestLimparExcel(unittest.TestCase):

    def test_filtra_linhas_invalidas(self):
        df_raw = pd.DataFrame({
            "Codigo do Bem": ["001", "", "abc", "045"],
            "Descricao do Bem": ["Mesa", "Sem codigo", "Estel Servicos ltda", "Cadeira"],
        })
        df_clean = transform.limpar_excel(df_raw)

        self.assertListEqual(list(df_clean["Codigo do Bem"]), ["001", "045"])
        self.assertListEqual(list(df_clean["Descricao do Bem"]), ["Mesa", "Cadeira"])

    def test_promove_primeira_linha_a_cabecalho_quando_necessario(self):
        df_raw = pd.DataFrame([
            ["Codigo do Bem", "Descricao do Bem"],
            ["010", "Notebook"],
        ])
        df_clean = transform.limpar_excel(df_raw)
        self.assertEqual(len(df_clean), 1)
        self.assertEqual(df_clean.iloc[0]["Codigo do Bem"], "010")


class TestPrepararDfImportacao(unittest.TestCase):

    def test_adiciona_colunas_de_controle_com_valores_padrao(self):
        df_clean = pd.DataFrame({
            "Codigo do Bem": ["001"],
            "Descricao do Bem": ["Mesa"],
        })
        df_pronto = transform.preparar_df_importacao(df_clean)

        self.assertEqual(df_pronto.iloc[0]["Status"], "Pendente")
        self.assertEqual(df_pronto.iloc[0]["Data Auditoria"], "")
        self.assertEqual(df_pronto.iloc[0]["Observacoes"], "")
        self.assertEqual(df_pronto.iloc[0]["Quantidade"], "1")
        self.assertEqual(df_pronto.iloc[0]["Local"], "")


class TestClassificarItemImportado(unittest.TestCase):

    def setUp(self):
        self.existentes = {
            "001": {"descricao": "Mesa", "status": "Pendente"},
            "002": {"descricao": "Cadeira Velha", "status": "Auditado"},
        }

    def test_item_igual_ao_banco(self):
        classificacao, status = transform.classificar_item_importado(
            "001", "Mesa", "Pendente", self.existentes
        )
        self.assertEqual(classificacao, "igual")
        self.assertIsNone(status)

    def test_item_alterado_mantem_status_auditado_existente(self):
        classificacao, status = transform.classificar_item_importado(
            "002", "Cadeira Nova", "Pendente", self.existentes
        )
        self.assertEqual(classificacao, "alterado")
        self.assertEqual(status, "Auditado")

    def test_item_alterado_sem_estar_auditado_usa_status_importado(self):
        existentes = {"001": {"descricao": "Mesa", "status": "Pendente"}}
        classificacao, status = transform.classificar_item_importado(
            "001", "Mesa Nova", "Pendente", existentes
        )
        self.assertEqual(classificacao, "alterado")
        self.assertEqual(status, "Pendente")

    def test_item_novo(self):
        classificacao, status = transform.classificar_item_importado(
            "003", "Impressora", "Pendente", self.existentes
        )
        self.assertEqual(classificacao, "novo")
        self.assertIsNone(status)


if __name__ == "__main__":
    unittest.main()
