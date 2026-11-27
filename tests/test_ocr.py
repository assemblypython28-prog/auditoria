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
    chamadas = iter([["12"], ["99999999"], ["0000 0333"]])
    monkeypatch.setattr(ocr, "motor", lambda img: next(chamadas))
    r = client.post(f"/obras/{ctx['obra']}/ocr", headers=_auth(ctx["ta"]), files={"foto": ("f.png", _png())})
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert "333" in corpo["candidatos"]
    assert corpo["item"]["codigo"] == "00000333"


def test_endpoint_sem_match_devolve_candidatos(client, ctx, monkeypatch):
    monkeypatch.setattr(config, "OCR_HABILITADO", True)
    monkeypatch.setattr(ocr, "motor", lambda img: ["5555"])
    r = client.post(f"/obras/{ctx['obra']}/ocr", headers=_auth(ctx["ta"]), files={"foto": ("f.png", _png())})
    assert r.json()["item"] is None and r.json()["candidatos"] == ["5555"]


def test_endpoint_imagem_invalida_422_e_isolamento(client, ctx, monkeypatch):
    monkeypatch.setattr(config, "OCR_HABILITADO", True)
    r = client.post(f"/obras/{ctx['obra']}/ocr", headers=_auth(ctx["ta"]), files={"foto": ("f.png", b"nao e imagem")})
    assert r.status_code == 422
    r = client.post(f"/obras/{ctx['obra']}/ocr", headers=_auth(ctx["tb"]), files={"foto": ("f.png", _png())})
    assert r.status_code == 404  # obra de outra empresa
