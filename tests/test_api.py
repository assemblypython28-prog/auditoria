"""Testes de integracao da API (SQLite temporario)."""
import io
import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/teste.db"
os.environ["AMBIENTE"] = "dev"

import pandas as pd  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from api.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _xlsx(linhas):
    buf = io.BytesIO()
    pd.DataFrame(linhas, columns=["Codigo do Bem", "Descricao do Bem"]).to_excel(buf, index=False)
    return buf.getvalue()


PLANILHA = _xlsx([("00000333", "Notebook Dell"), ("00000444", "Mesa"), ("123", "Cadeira"),
                  ("00000333", "Duplicado"), ("ab", "Invalido")])


def _registrar(client, empresa, email):
    r = client.post("/auth/registrar", json={"empresa": empresa, "nome": "Admin", "email": email,
                                             "senha": "senha-forte-1"})
    assert r.status_code == 201, r.text
    return r.json()["token"]


@pytest.fixture(scope="module")
def ctx(client):
    ta = _registrar(client, "Empresa A", "a@a.com")
    tb = _registrar(client, "Empresa B", "b@b.com")
    obra = client.post("/obras", json={"nome": "obra_001"}, headers=_auth(ta)).json()
    r = client.post(f"/obras/{obra['id']}/importar", headers=_auth(ta),
                    files={"arquivo": ("inv.xlsx", PLANILHA)})
    assert r.status_code == 200, r.text
    return {"ta": ta, "tb": tb, "obra": obra["id"], "import": r.json()}


def test_importacao_conta_e_remove_duplicados(ctx):
    assert ctx["import"] == {"novos": 3, "alterados": 0, "iguais": 0, "duplicados_na_planilha": 1}


def test_reimportar_mesma_planilha_bloqueia(client, ctx):
    r = client.post(f"/obras/{ctx['obra']}/importar", headers=_auth(ctx["ta"]),
                    files={"arquivo": ("inv.xlsx", PLANILHA)})
    assert r.status_code == 409


def test_reimportar_com_alteracao_atualiza(client, ctx):
    nova = _xlsx([("00000333", "Notebook Dell i7"), ("00000444", "Mesa"), ("123", "Cadeira"), ("999", "Armario")])
    r = client.post(f"/obras/{ctx['obra']}/importar", headers=_auth(ctx["ta"]),
                    files={"arquivo": ("inv2.xlsx", nova)})
    assert r.json() == {"novos": 1, "alterados": 1, "iguais": 2, "duplicados_na_planilha": 0}


def test_sem_token_401(client, ctx):
    assert client.get("/obras").status_code == 401
    assert client.get("/obras", headers=_auth("lixo")).status_code == 401


def test_isolamento_entre_empresas(client, ctx):
    hb = _auth(ctx["tb"])
    assert client.get("/obras", headers=hb).json() == []
    assert client.get(f"/obras/{ctx['obra']}/itens", headers=hb).status_code == 404
    assert client.get(f"/obras/{ctx['obra']}/exportar", headers=hb).status_code == 404
    assert client.delete(f"/obras/{ctx['obra']}", headers=hb).status_code == 404
    # a obra da A continua intacta
    assert client.get(f"/obras/{ctx['obra']}/resumo", headers=_auth(ctx["ta"])).json()["total_planilha"] == 4


def test_busca_tolera_zeros_e_auditoria_com_auditor(client, ctx):
    h = _auth(ctx["ta"])
    item = client.get(f"/obras/{ctx['obra']}/itens/buscar", params={"codigo": "333"}, headers=h).json()
    assert item["codigo"] == "00000333" and item["status"] == "Pendente"
    r = client.post(f"/obras/{ctx['obra']}/itens/{item['id']}/auditar", json={"observacoes": "ok"}, headers=h)
    assert r.status_code == 200
    assert r.json()["status"] == "Auditado" and r.json()["auditor"] == "Admin"
    assert r.json()["data_auditoria"].endswith("Z")
    # segunda auditoria do mesmo item
    r2 = client.post(f"/obras/{ctx['obra']}/itens/{item['id']}/auditar", json={}, headers=h)
    assert r2.status_code == 409


def test_sobra_e_sem_patrimonio(client, ctx):
    h, o = _auth(ctx["ta"]), ctx["obra"]
    assert client.post(f"/obras/{o}/sobras", json={"codigo": "777", "descricao": "Monitor"}, headers=h).status_code == 201
    assert client.post(f"/obras/{o}/sobras", json={"codigo": "777", "descricao": "Monitor"}, headers=h).status_code == 409
    # codigo que ja existe na planilha (com zeros) nao vira sobra
    assert client.post(f"/obras/{o}/sobras", json={"codigo": "444", "descricao": "x"}, headers=h).status_code == 409
    corpo = {"descricao": "Mesa antiga", "local": "Sala 3"}
    assert client.post(f"/obras/{o}/sem-patrimonio", json=corpo, headers=h).status_code == 201
    assert client.post(f"/obras/{o}/sem-patrimonio", json={**corpo, "descricao": "MESA ANTIGA"}, headers=h).status_code == 409
    resumo = client.get(f"/obras/{o}/resumo", headers=h).json()
    assert resumo["sobras"] == 1 and resumo["sem_patrimonio"] == 1
    assert resumo["total_planilha"] == 4 and resumo["auditados"] == 1


def test_lote_offline_idempotente(client, ctx):
    h, o = _auth(ctx["ta"]), ctx["obra"]
    corpo = {"operacoes": [{"codigo": "444", "auditado_em": "2026-11-18T10:00:00-03:00"},
                           {"codigo": "333"}, {"codigo": "000999999"}]}
    r1 = [x["resultado"] for x in client.post(f"/obras/{o}/auditorias/lote", json=corpo, headers=h).json()]
    assert r1 == ["auditado", "ja_auditado", "nao_encontrado"]
    r2 = [x["resultado"] for x in client.post(f"/obras/{o}/auditorias/lote", json=corpo, headers=h).json()]
    assert r2 == ["ja_auditado", "ja_auditado", "nao_encontrado"]
    item = client.get(f"/obras/{o}/itens/buscar", params={"codigo": "444"}, headers=h).json()
    assert item["data_auditoria"] == "2026-11-18T13:00:00Z"  # hora do aparelho convertida p/ UTC


def test_filtros_e_sync_incremental(client, ctx):
    h, o = _auth(ctx["ta"]), ctx["obra"]
    pend = client.get(f"/obras/{o}/itens", params={"status": "Pendente", "tipo": "normal"}, headers=h).json()
    assert pend["total"] == 2
    busca = client.get(f"/obras/{o}/itens", params={"q": "cadeira"}, headers=h).json()
    assert busca["total"] == 1
    futuro = client.get(f"/obras/{o}/itens", params={"atualizado_desde": "2999-01-01T00:00:00Z"}, headers=h).json()
    assert futuro["total"] == 0


def test_papeis(client, ctx):
    ha = _auth(ctx["ta"])
    o = ctx["obra"]
    for papel in ("auditor", "leitor"):
        r = client.post("/usuarios", json={"nome": papel.title(), "email": f"{papel}@a.com",
                                           "senha": "outra-senha-1", "papel": papel}, headers=ha)
        assert r.status_code == 201
    aud = client.post("/auth/login", json={"email": "auditor@a.com", "senha": "outra-senha-1"}).json()["token"]
    lei = client.post("/auth/login", json={"email": "leitor@a.com", "senha": "outra-senha-1"}).json()["token"]
    # auditor audita, mas nao importa, nao cria obra, nao exclui
    assert client.post(f"/obras/{o}/sobras", json={"codigo": "888", "descricao": "Cofre"}, headers=_auth(aud)).status_code == 201
    assert client.post(f"/obras/{o}/importar", headers=_auth(aud), files={"arquivo": ("x.xlsx", PLANILHA)}).status_code == 403
    assert client.post("/obras", json={"nome": "x"}, headers=_auth(aud)).status_code == 403
    assert client.delete(f"/obras/{o}", headers=_auth(aud)).status_code == 403
    # leitor so le
    assert client.get(f"/obras/{o}/itens", headers=_auth(lei)).status_code == 200
    assert client.post(f"/obras/{o}/sobras", json={"codigo": "889", "descricao": "x"}, headers=_auth(lei)).status_code == 403
    assert client.get("/usuarios", headers=_auth(lei)).status_code == 403
    # usuario desativado perde o acesso mesmo com token valido
    uid = next(u["id"] for u in client.get("/usuarios", headers=ha).json() if u["email"] == "auditor@a.com")
    assert client.patch(f"/usuarios/{uid}", json={"ativo": False}, headers=ha).status_code == 200
    assert client.get("/auth/eu", headers=_auth(aud)).status_code == 401
    assert client.post("/auth/login", json={"email": "auditor@a.com", "senha": "outra-senha-1"}).status_code == 401


def test_login_errado_e_email_duplicado(client, ctx):
    assert client.post("/auth/login", json={"email": "a@a.com", "senha": "errada"}).status_code == 401
    assert client.post("/auth/login", json={"email": "nao@existe.com", "senha": "x"}).status_code == 401
    r = client.post("/auth/registrar", json={"empresa": "Outra", "nome": "Zé", "email": "A@A.com", "senha": "12345678"})
    assert r.status_code == 409


def test_exportar_e_log(client, ctx):
    h, o = _auth(ctx["ta"]), ctx["obra"]
    r = client.get(f"/obras/{o}/exportar", headers=h)
    assert r.status_code == 200
    df = pd.read_excel(io.BytesIO(r.content))
    assert {"Codigo do Bem", "Tipo", "Auditor", "Data Auditoria"} <= set(df.columns)
    assert set(df["Tipo"]) == {"Planilha", "Sobra", "Sem patrimonio"}
    log = client.get(f"/obras/{o}/log", headers=h).json()
    assert {"importacao", "auditoria", "sobra_cadastrada"} <= {x["acao"] for x in log}


def test_excluir_obra_so_afeta_a_propria_empresa(client, ctx):
    ha, hb = _auth(ctx["ta"]), _auth(ctx["tb"])
    ob = client.post("/obras", json={"nome": "obra_001"}, headers=hb).json()  # mesmo nome, outra empresa
    assert client.delete(f"/obras/{ob['id']}", headers=hb).status_code == 204
    assert client.get(f"/obras/{ctx['obra']}/resumo", headers=ha).status_code == 200


# ---------------- novidades: login, planos, fechamento, desfazer, divergencias ----------------

def test_bloqueio_de_forca_bruta(client):
    _registrar(client, "Empresa C", "c@c.com")
    for _ in range(5):
        assert client.post("/auth/login", json={"email": "c@c.com", "senha": "errada"}).status_code == 401
    r = client.post("/auth/login", json={"email": "c@c.com", "senha": "senha-forte-1"})
    assert r.status_code == 429 and "Retry-After" in r.headers  # bloqueia ate com a senha certa


def test_trial_limites_e_expiracao(client):
    from api.db import SessionLocal
    from api.models import Empresa, agora
    from datetime import timedelta
    tk = _registrar(client, "Empresa D", "d@d.com")
    h = _auth(tk)
    emp = client.get("/empresa", headers=h).json()
    assert emp["plano"] == "trial" and emp["limites"]["obras"] == 3
    for n in range(3):
        assert client.post("/obras", json={"nome": f"o{n}"}, headers=h).status_code == 201
    assert client.post("/obras", json={"nome": "o4"}, headers=h).status_code == 402  # limite do trial
    # trial vencido: leitura ok, escrita bloqueada
    with SessionLocal() as db:
        e = db.query(Empresa).filter_by(nome="Empresa D").one()
        e.trial_ate = agora() - timedelta(days=1)
        db.commit()
    assert client.get("/obras", headers=h).status_code == 200
    assert client.post("/obras", json={"nome": "x"}, headers=h).status_code == 402
    # pagamento confirmado reativa
    from api import planos
    with SessionLocal() as db:
        e = db.query(Empresa).filter_by(nome="Empresa D").one()
        planos.ativar_plano(db, e.id, "basico")
    assert client.post("/obras", json={"nome": "x"}, headers=h).status_code == 201


def test_fechar_desfazer_remover_e_relatorios(client):
    h = _auth(_registrar(client, "Empresa E", "e@e.com"))
    obra = client.post("/obras", json={"nome": "o"}, headers=h).json()["id"]
    client.post(f"/obras/{obra}/importar", headers=h, files={"arquivo": ("i.xlsx", PLANILHA)})
    item = client.get(f"/obras/{obra}/itens/buscar", params={"codigo": "123"}, headers=h).json()
    client.post(f"/obras/{obra}/itens/{item['id']}/auditar", json={"local": "Sala 1"}, headers=h)
    sobra = client.post(f"/obras/{obra}/sobras", json={"codigo": "555", "descricao": "Extra", "local": "Sala 1"}, headers=h).json()

    por_local = {x["local"]: x for x in client.get(f"/obras/{obra}/resumo-por-local", headers=h).json()}
    assert por_local["Sala 1"]["auditados"] == 2 and por_local["(sem local)"]["pendentes"] == 2

    # desfazer so vale para item da planilha; sobra e removida
    r = client.post(f"/obras/{obra}/itens/{item['id']}/desfazer", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "Pendente" and r.json()["auditor"] is None
    assert client.post(f"/obras/{obra}/itens/{sobra['id']}/desfazer", headers=h).status_code == 400
    assert client.delete(f"/obras/{obra}/itens/{item['id']}", headers=h).status_code == 400
    assert client.delete(f"/obras/{obra}/itens/{sobra['id']}", headers=h).status_code == 204

    # divergencias: 3 pendentes da planilha, nenhuma sobra
    df = pd.read_excel(io.BytesIO(client.get(f"/obras/{obra}/exportar-divergencias", headers=h).content), sheet_name=None)
    assert len(df["Nao encontrados"]) == 3 and len(df["Sobras"]) == 0

    # fechar trava tudo (auditar, importar, cadastrar); reabrir libera
    assert client.post(f"/obras/{obra}/fechar", headers=h).json()["fechada"] is True
    assert client.post(f"/obras/{obra}/itens/{item['id']}/auditar", json={}, headers=h).status_code == 409
    assert client.post(f"/obras/{obra}/sobras", json={"codigo": "556", "descricao": "x"}, headers=h).status_code == 409
    assert client.post(f"/obras/{obra}/importar?forcar=true", headers=h, files={"arquivo": ("i.xlsx", PLANILHA)}).status_code == 409
    assert client.get(f"/obras/{obra}/itens", headers=h).status_code == 200  # leitura continua
    client.post(f"/obras/{obra}/reabrir", headers=h)
    assert client.post(f"/obras/{obra}/itens/{item['id']}/auditar", json={}, headers=h).status_code == 200


def test_texto_de_rodape_configuravel_e_xls_invalido(client):
    from api import config
    h = _auth(_registrar(client, "Empresa F", "f@f.com"))
    obra = client.post("/obras", json={"nome": "o"}, headers=h).json()["id"]
    plan = _xlsx([("111", "Item bom"), ("222", "Estel Servicos - rodape")])
    r = client.post(f"/obras/{obra}/importar", headers=h, files={"arquivo": ("a.xlsx", plan)})
    assert r.json()["novos"] == 2  # por padrao a API nao tem filtro de cliente nenhum
    config.IGNORAR_TEXTOS_PLANILHA.append("Estel Servicos")
    try:
        r = client.post(f"/obras/{obra}/importar?forcar=true", headers=h, files={"arquivo": ("b.xlsx", plan)})
        assert r.json() == {"novos": 0, "alterados": 0, "iguais": 1, "duplicados_na_planilha": 0}
    finally:
        config.IGNORAR_TEXTOS_PLANILHA.clear()
    assert client.post(f"/obras/{obra}/importar", headers=h, files={"arquivo": ("c.xls", b"lixo")}).status_code == 422
