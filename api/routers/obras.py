"""Obras: CRUD, resumo, importacao e exportacao de Excel."""
import hashlib
import io
import json
from zoneinfo import ZoneInfo

import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import case, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api import config, ocr, planos, schemas
from api.db import get_db
from api.deps import (admin_escrita, item_out, obra_atual, obra_editavel, pode_auditar, registrar_log,
                      so_admin, usuario_atual)
from api.models import Importacao, Item, LogAuditoria, Obra, Usuario, agora
from src import transform  # regras de negocio ja existentes (puras, sem Streamlit)

router = APIRouter(prefix="/obras", tags=["obras"])


@router.get("", response_model=list[schemas.ObraOut])
def listar_obras(usuario: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    contagens = {
        r.obra_id: (r.total, r.auditados)
        for r in db.execute(
            select(Item.obra_id, func.count().label("total"),
                   func.sum(case((Item.status == "Auditado", 1), else_=0)).label("auditados"))
            .where(Item.empresa_id == usuario.empresa_id).group_by(Item.obra_id)
        )
    }
    obras = db.scalars(select(Obra).where(Obra.empresa_id == usuario.empresa_id).order_by(Obra.nome)).all()
    return [schemas.ObraOut(id=o.id, nome=o.nome, criado_em=o.criado_em, fechada=o.fechada,
                            total=int(contagens.get(o.id, (0, 0))[0] or 0),
                            auditados=int(contagens.get(o.id, (0, 0))[1] or 0)) for o in obras]


@router.post("", response_model=schemas.ObraOut, status_code=201)
def criar_obra(dados: schemas.ObraIn, admin: Usuario = Depends(admin_escrita), db: Session = Depends(get_db)):
    planos.checar_limite(db, admin.empresa_id, "obras")
    obra = Obra(empresa_id=admin.empresa_id, nome=dados.nome.strip())
    db.add(obra)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Ja existe uma obra com esse nome")
    registrar_log(db, admin, "obra_criada", obra.id, detalhe=obra.nome)
    db.commit()
    return schemas.ObraOut(id=obra.id, nome=obra.nome, criado_em=obra.criado_em)


@router.delete("/{obra_id}", status_code=204)
def excluir_obra(obra: Obra = Depends(obra_atual), admin: Usuario = Depends(so_admin),
                 db: Session = Depends(get_db)):
    """Exclui UMA obra da empresa do admin (nunca atinge outras empresas)."""
    n = db.execute(delete(Item).where(Item.obra_id == obra.id)).rowcount
    db.execute(delete(Importacao).where(Importacao.obra_id == obra.id))
    registrar_log(db, admin, "obra_excluida", obra.id, detalhe=f"{obra.nome}: {n} itens")
    db.delete(obra)
    db.commit()


@router.get("/{obra_id}/resumo", response_model=schemas.ResumoOut)
def resumo(obra: Obra = Depends(obra_atual), db: Session = Depends(get_db)):
    cont = {(t, s): n for t, s, n in db.execute(
        select(Item.tipo, Item.status, func.count()).where(Item.obra_id == obra.id)
        .group_by(Item.tipo, Item.status))}
    aud = cont.get(("normal", "Auditado"), 0)
    pend = cont.get(("normal", "Pendente"), 0)
    total = aud + pend
    sobras = sum(n for (t, _), n in cont.items() if t == "sobra")
    sem_pat = sum(n for (t, _), n in cont.items() if t == "sem_patrimonio")
    return schemas.ResumoOut(total_planilha=total, auditados=aud, pendentes=pend, sobras=sobras,
                             sem_patrimonio=sem_pat, percentual=round(aud / total * 100, 1) if total else 0.0)


@router.post("/{obra_id}/importar", response_model=schemas.ImportacaoOut)
async def importar_excel(arquivo: UploadFile = File(...), forcar: bool = Query(False),
                         obra: Obra = Depends(obra_editavel), admin: Usuario = Depends(admin_escrita),
                         db: Session = Depends(get_db)):
    nome = (arquivo.filename or "").lower()
    if not nome.endswith((".xlsx", ".xls")):
        raise HTTPException(422, "Envie um arquivo .xlsx ou .xls")
    motor = "xlrd" if nome.endswith(".xls") else "openpyxl"
    conteudo = await arquivo.read(config.LIMITE_UPLOAD_BYTES + 1)
    if len(conteudo) > config.LIMITE_UPLOAD_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Arquivo maior que o limite")

    h = hashlib.md5(conteudo).hexdigest()
    if not forcar and db.scalar(select(Importacao.id).where(
            Importacao.obra_id == obra.id, Importacao.hash_md5 == h)):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Esta planilha ja foi importada nesta obra (use forcar=true para reimportar)")

    try:
        bruto = pd.read_excel(io.BytesIO(conteudo), header=None, engine=motor, dtype=str)
        limpo = transform.limpar_excel(bruto, ignorar_textos=config.IGNORAR_TEXTOS_PLANILHA)
    except KeyError:
        raise HTTPException(422,
                            "A planilha precisa das colunas 'Codigo do Bem' e 'Descricao do Bem'")
    except Exception:
        raise HTTPException(422, "Nao foi possivel ler a planilha")
    if limpo.empty:
        raise HTTPException(422, "Nenhum item valido na planilha")

    limpo["Codigo do Bem"] = limpo["Codigo do Bem"].str.replace(r"\.0$", "", regex=True)
    antes = len(limpo)
    limpo = limpo.drop_duplicates(subset="Codigo do Bem", keep="first")
    duplicados = antes - len(limpo)
    limpo = transform.preparar_df_importacao(limpo)

    existentes = {i.codigo: i for i in db.scalars(select(Item).where(Item.obra_id == obra.id))}
    existentes_dict = {c: {"descricao": i.descricao, "status": i.status} for c, i in existentes.items()}
    novos = alterados = iguais = 0
    for codigo, descricao, st in zip(limpo["Codigo do Bem"], limpo["Descricao do Bem"], limpo["Status"]):
        descricao = str(descricao).strip()
        classe, status_manter = transform.classificar_item_importado(codigo, descricao, st, existentes_dict)
        if classe == "novo":
            db.add(Item(empresa_id=obra.empresa_id, obra_id=obra.id, codigo=codigo,
                        codigo_norm=transform.normalizar(codigo), descricao=descricao))
            novos += 1
        elif classe == "alterado":
            item = existentes[codigo]
            item.descricao, item.status = descricao, status_manter
            alterados += 1
        else:
            iguais += 1

    try:
        planos.checar_limite(db, obra.empresa_id, "itens", novos)
    except HTTPException:
        db.rollback()
        raise
    db.add(Importacao(empresa_id=obra.empresa_id, obra_id=obra.id, usuario_id=admin.id, hash_md5=h,
                      arquivo=(arquivo.filename or "")[:300], novos=novos, alterados=alterados, iguais=iguais))
    registrar_log(db, admin, "importacao", obra.id,
                  detalhe=json.dumps({"novos": novos, "alterados": alterados, "iguais": iguais}))
    db.commit()
    return schemas.ImportacaoOut(novos=novos, alterados=alterados, iguais=iguais,
                                 duplicados_na_planilha=duplicados)


@router.get("/{obra_id}/exportar")
def exportar_excel(obra: Obra = Depends(obra_atual), db: Session = Depends(get_db)):
    tz = ZoneInfo(config.TZ_EXPORTACAO)
    rotulo = {"normal": "Planilha", "sobra": "Sobra", "sem_patrimonio": "Sem patrimonio"}
    itens = db.scalars(select(Item).where(Item.obra_id == obra.id).order_by(Item.codigo)).all()

    def _data(d):
        return d.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz).strftime("%d/%m/%Y %H:%M") if d else ""

    df = pd.DataFrame([{
        "Codigo do Bem": i.codigo, "Descricao do Bem": i.descricao, "Status": i.status,
        "Data Auditoria": _data(i.data_auditoria), "Observacoes": i.observacoes,
        "Quantidade": i.quantidade, "Local": i.local, "Tipo": rotulo[i.tipo],
        "Auditor": i.auditor_nome or "",
    } for i in itens], columns=["Codigo do Bem", "Descricao do Bem", "Status", "Data Auditoria",
                                "Observacoes", "Quantidade", "Local", "Tipo", "Auditor"])
    saida = io.BytesIO()
    with pd.ExcelWriter(saida, engine="openpyxl") as w:
        df.to_excel(w, index=False, sheet_name="Inventario")
    saida.seek(0)
    return StreamingResponse(
        saida, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="inventario.xlsx"'})


@router.get("/{obra_id}/log", response_model=list[schemas.LogOut])
def ver_log(limite: int = Query(100, ge=1, le=1000), obra: Obra = Depends(obra_atual),
            admin: Usuario = Depends(so_admin), db: Session = Depends(get_db)):
    linhas = db.scalars(select(LogAuditoria).where(
        LogAuditoria.empresa_id == admin.empresa_id, LogAuditoria.obra_id == obra.id)
        .order_by(LogAuditoria.criado_em.desc()).limit(limite)).all()
    return [schemas.LogOut(acao=l.acao, usuario_id=l.usuario_id, item_id=l.item_id,
                           detalhe=l.detalhe, criado_em=l.criado_em) for l in linhas]


@router.post("/{obra_id}/fechar", response_model=schemas.ObraOut)
def fechar_inventario(obra: Obra = Depends(obra_atual), admin: Usuario = Depends(so_admin),
                      db: Session = Depends(get_db)):
    """Trava a obra: nenhuma auditoria/importacao/cadastro ate ser reaberta."""
    obra.fechada, obra.fechada_em = True, agora()
    registrar_log(db, admin, "inventario_fechado", obra.id, detalhe=obra.nome)
    db.commit()
    return schemas.ObraOut(id=obra.id, nome=obra.nome, criado_em=obra.criado_em, fechada=True)


@router.post("/{obra_id}/reabrir", response_model=schemas.ObraOut)
def reabrir_inventario(obra: Obra = Depends(obra_atual), admin: Usuario = Depends(so_admin),
                       db: Session = Depends(get_db)):
    obra.fechada, obra.fechada_em = False, None
    registrar_log(db, admin, "inventario_reaberto", obra.id, detalhe=obra.nome)
    db.commit()
    return schemas.ObraOut(id=obra.id, nome=obra.nome, criado_em=obra.criado_em, fechada=False)


@router.get("/{obra_id}/resumo-por-local", response_model=list[schemas.ResumoLocalOut])
def resumo_por_local(obra: Obra = Depends(obra_atual), db: Session = Depends(get_db)):
    linhas = db.execute(
        select(Item.local, func.count(), func.sum(case((Item.status == "Auditado", 1), else_=0)))
        .where(Item.obra_id == obra.id).group_by(Item.local).order_by(Item.local))
    saida = []
    for local, total, aud in linhas:
        aud = int(aud or 0)
        saida.append(schemas.ResumoLocalOut(local=local or "(sem local)", total=total,
                                            auditados=aud, pendentes=total - aud))
    return saida


@router.get("/{obra_id}/exportar-divergencias")
def exportar_divergencias(obra: Obra = Depends(obra_atual), db: Session = Depends(get_db)):
    """Relatorio de conciliacao: o que nao foi encontrado, o que sobrou e o que nao tem patrimonio."""
    colunas = ["Codigo do Bem", "Descricao do Bem", "Observacoes", "Quantidade", "Local"]

    def _tabela(filtro):
        itens = db.scalars(select(Item).where(Item.obra_id == obra.id, *filtro).order_by(Item.codigo)).unique().all()
        return pd.DataFrame([{"Codigo do Bem": i.codigo, "Descricao do Bem": i.descricao,
                              "Observacoes": i.observacoes, "Quantidade": i.quantidade,
                              "Local": i.local} for i in itens], columns=colunas)

    abas = {
        "Nao encontrados": _tabela([Item.tipo == "normal", Item.status == "Pendente"]),
        "Sobras": _tabela([Item.tipo == "sobra"]),
        "Sem patrimonio": _tabela([Item.tipo == "sem_patrimonio"]),
    }
    saida = io.BytesIO()
    with pd.ExcelWriter(saida, engine="openpyxl") as w:
        for nome, df in abas.items():
            df.to_excel(w, index=False, sheet_name=nome)
    saida.seek(0)
    return StreamingResponse(
        saida, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="divergencias.xlsx"'})


@router.post("/{obra_id}/ocr", response_model=schemas.OcrOut)
async def ler_etiqueta(foto: UploadFile = File(...), obra: Obra = Depends(obra_atual),
                       usuario: Usuario = Depends(pode_auditar), db: Session = Depends(get_db)):
    """Le o numero do patrimonio numa foto (EasyOCR) e diz qual item da obra bate.
    Nao grava nada: o cliente decide auditar. Usado como reforco do OCR do aparelho."""
    if not ocr.habilitado():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "OCR no servidor nao esta habilitado")
    conteudo = await foto.read(config.LIMITE_FOTO_BYTES + 1)
    if len(conteudo) > config.LIMITE_FOTO_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Foto maior que o limite")
    try:
        bruto, candidatos = ocr.ler(conteudo)
    except ValueError:
        raise HTTPException(422, "Envie uma imagem valida (JPG ou PNG)")
    except ocr.OcrIndisponivel:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "OCR no servidor indisponivel")

    item = None
    for c in candidatos:  # o primeiro candidato que existe na obra
        item = db.scalar(select(Item).where(Item.obra_id == obra.id, Item.codigo_norm == c,
                                            Item.tipo == "normal"))
        if item:
            break
    return schemas.OcrOut(texto=bruto, candidatos=candidatos[:8], item=item_out(item) if item else None)
