"""OCR do servidor: regras de extracao + endpoint (motor EasyOCR simulado)."""
import io

from PIL import Image

from api import config, ocr
import pytest

from tests.test_api import PLANILHA, _auth, _registrar, client  # noqa: F401


@pytest.fixture(scope="module")
def ctx(client):  # empresas proprias (e-mails distintos dos de test_api)
    ta = _registrar(client, "Empresa OCR A", "ocr-a@a.com")
    tb = _registrar(client, "Empresa OCR B", "ocr-b@b.com")
    obra = client.post("/obras", json={"nome": "obra_ocr"}, headers=_auth(ta)).json()
    r = client.post(f"/obras/{obra['id']}/importar", headers=_auth(ta), files={"arquivo": ("i.xlsx", PLANILHA)})
    assert r.status_code == 200, r.text
    return {"ta": ta, "tb": tb, "obra": obra["id"]}


def _png(cor=(120, 120, 120)):
    buf = io.BytesIO()
    Image.new("RGB", (64, 32), cor).save(buf, "PNG")
    return buf.getvalue()


def test_candidatos_seguem_regras_do_streamlit():
    assert ocr.extrair_candidatos("CPBE 001 000333")[0] == "333"
    assert ocr.extrair_candidatos("PATRIMONIO 00000333")[0] == "333"
    assert ocr.extrair_candidatos("sem numero") == []


def test_variantes_geram_tres_imagens():
    assert len(ocr.variantes(Image.new("RGB", (3000, 1000), "gray"))) == 3


def test_endpoint_desligado_503(client, ctx, monkeypatch):
    monkeypatch.setattr(config, "OCR_HABILITADO", False)
    r = client.post(f"/obras/{ctx['obra']}/ocr", headers=_auth(ctx["ta"]), files={"foto": ("f.png", _png())})
    assert r.status_code == 503


def test_endpoint_acha_item_da_obra(client, ctx, monkeypatch):
    monkeypatch.setattr(config, "OCR_HABILITADO", True)
    # 1a variante le lixo; a invertida (placa de inox) le o numero certo
    chamadas = iter([[("12", 0.9)], [("99999999", 0.4)], [("0000 0333", 0.97)]])
    monkeypatch.setattr(ocr, "motor", lambda img: next(chamadas))
    r = client.post(f"/obras/{ctx['obra']}/ocr", headers=_auth(ctx["ta"]), files={"foto": ("f.png", _png())})
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert "333" in corpo["candidatos"]
    assert corpo["item"]["codigo"] == "00000333"


def test_endpoint_sem_match_devolve_candidatos(client, ctx, monkeypatch):
    monkeypatch.setattr(config, "OCR_HABILITADO", True)
    monkeypatch.setattr(ocr, "motor", lambda img: [("5555", 0.99)])
    r = client.post(f"/obras/{ctx['obra']}/ocr", headers=_auth(ctx["ta"]), files={"foto": ("f.png", _png())})
    assert r.json()["item"] is None and r.json()["candidatos"] == ["5555"]


def test_endpoint_imagem_invalida_422_e_isolamento(client, ctx, monkeypatch):
    monkeypatch.setattr(config, "OCR_HABILITADO", True)
    r = client.post(f"/obras/{ctx['obra']}/ocr", headers=_auth(ctx["ta"]), files={"foto": ("f.png", b"nao e imagem")})
    assert r.status_code == 422
    r = client.post(f"/obras/{ctx['obra']}/ocr", headers=_auth(ctx["tb"]), files={"foto": ("f.png", _png())})
    assert r.status_code == 404  # obra de outra empresa


def test_ranking_por_confianca_e_parada_antecipada(monkeypatch):
    # foto real: numero certo com confianca 1.0 entre lixo de 1 digito; nao deve testar as outras variantes
    chamadas = []

    def falso(img):
        chamadas.append(1)
        return [("9", 0.58), ("253", 0.31), ("36243", 1.0), ("1", 0.99), ("81501", 0.4)]

    monkeypatch.setattr(ocr, "motor", falso)
    _, cand = ocr.ler(_png())
    assert cand[0] == "36243" and len(chamadas) == 1


def test_numero_quebrado_em_caixas_continua_funcionando(monkeypatch):
    monkeypatch.setattr(ocr, "motor", lambda img: [("CPBE", 0.9), ("001", 0.9), ("000333", 0.5)])
    _, cand = ocr.ler(_png())
    assert "333" in cand
