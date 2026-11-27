"""
src/transform.py
============================================================
Camada de TRANSFORM do pipeline.

Contém a lógica de negócio e as transformações/limpezas aplicadas aos
dados brutos vindos de src/extract.py, antes de serem persistidos por
src/load.py:
- interpretar/normalizar o código de patrimônio a partir do texto bruto
  do OCR;
- normalizar códigos para comparação (remove zeros à esquerda, sufixos);
- limpar a planilha Excel bruta, filtrando linhas inválidas;
- montar o payload de comparação usado ao decidir se um item importado é
  novo, alterado ou igual ao que já existe no banco (lógica de diff usada
  por src.load.salvar_lote_banco).
"""
import re

import pandas as pd

# ============================================================
# INTERPRETACAO DO CODIGO DE PATRIMONIO (OCR)
# ============================================================

def extrair_codigo_ocr(texto):
    """A partir do texto bruto detectado pelo OCR (src.extract.executar_ocr),
    aplica as regras de negocio para extrair o codigo de patrimonio mais
    provavel."""
    texto_limpo = texto.upper().replace(" ", "").replace("-", "")
    padroes = [r"CPBE[0-9]{3}([0-9]{3,6})", r"([0-9]{6,8})", r"([0-9]{3,6})"]
    for padrao in padroes:
        match = re.search(padrao, texto_limpo)
        if match:
            return match.group(1).lstrip("0")
    numeros = re.findall(r"[0-9]+", texto_limpo)
    if numeros:
        return max(numeros, key=len).lstrip("0")
    return None


def normalizar(codigo):
    """Normaliza um codigo de patrimonio para fins de comparacao: remove
    sufixo apos '-' e zeros a esquerda."""
    if pd.isna(codigo):
        return ""
    return str(codigo).split("-")[0].lstrip("0")


# ============================================================
# LIMPEZA DA PLANILHA EXCEL IMPORTADA
# ============================================================

def limpar_excel(df_raw, ignorar_textos=("Estel Servicos",)):
    """Recebe o DataFrame bruto lido do Excel (src.extract.ler_excel_upload)
    e aplica as regras de limpeza/validacao de negocio:
    - promove a primeira linha a cabecalho, se necessario;
    - mantem apenas linhas com codigo numerico valido (>= 3 digitos);
    - descarta linhas sem descricao ou com descricao vazia;
    - descarta linhas cuja descricao contenha algum dos `ignorar_textos`
      (rodape/assinatura; default preserva o comportamento original "Estel Servicos").
    """
    if "Codigo do Bem" not in df_raw.columns:
        df_raw.columns = df_raw.iloc[0]
        df_raw = df_raw.iloc[1:].reset_index(drop=True)
    mask = (
        df_raw["Codigo do Bem"].astype(str).str.match(r"^[0-9]{3,}", na=False) &
        df_raw["Descricao do Bem"].notna() &
        (df_raw["Descricao do Bem"].astype(str).str.strip() != "")
    )
    for texto in ignorar_textos:
        mask &= ~df_raw["Descricao do Bem"].astype(str).str.contains(texto, regex=False, na=False)
    df_clean = df_raw.loc[mask, ["Codigo do Bem", "Descricao do Bem"]].copy()
    df_clean["Codigo do Bem"] = df_clean["Codigo do Bem"].astype(str).str.strip()
    return df_clean


def preparar_df_importacao(df_clean):
    """Enriquece o DataFrame ja limpo (limpar_excel) com as colunas de
    controle do inventario, no estado inicial esperado para uma importacao:
    Status 'Pendente', sem data de auditoria/observacoes e quantidade 1."""
    df_clean = df_clean.copy()
    df_clean["Status"] = "Pendente"
    df_clean["Data Auditoria"] = ""
    df_clean["Observacoes"] = ""
    df_clean["Quantidade"] = "1"
    df_clean["Local"] = ""
    return df_clean


# ============================================================
# LOGICA DE DIFF (NOVOS / ALTERADOS / IGUAIS)
# ============================================================

def classificar_item_importado(codigo, descricao, status_importado, existentes_dict):
    """Decide, para um item vindo da planilha, se ele e 'novo', 'alterado'
    (descricao mudou em relacao ao banco) ou 'igual' (nada mudou).

    Retorna a tupla (classificacao, status_a_manter), onde status_a_manter
    so e relevante quando classificacao == 'alterado': mantem 'Auditado' se
    o item ja estava auditado no banco, senao usa o status vindo da
    planilha (`status_importado`, tipicamente 'Pendente')."""
    if codigo not in existentes_dict:
        return "novo", None

    item_existente = existentes_dict[codigo]
    if item_existente["descricao"] != descricao:
        status_a_manter = (
            item_existente["status"] if item_existente["status"] == "Auditado" else status_importado
        )
        return "alterado", status_a_manter

    return "igual", None
