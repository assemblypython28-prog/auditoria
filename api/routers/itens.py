"""Itens da obra: listagem, busca, auditoria, sobras, sem patrimonio e lote offline."""
import os
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from api import planos, schemas
from api.db import get_db
from api.deps import admin_escrita, item_out, obra_atual, obra_editavel, pode_auditar, registrar_log, usuario_atual
from api.models import Item, Obra, Usuario, agora
from api.schemas import a_utc_naive
from src import transform

router = APIRouter(prefix="/obras/{obra_id}", tags=["itens"])


def _achar_por_codigo(db: Session, obra: Obra, codigo: str) -> Optional[Item]:
    alvo = transform.normalizar(codigo)
    if not alvo:
        return None
    return db.scalar(select(Item).where(Item.obra_id == obra.id, Item.codigo_norm == alvo)
                     .order_by(Item.codigo).limit(1))


def _marcar_auditado(db: Session, item: Item, usuario: Usuario, dados: schemas.AuditarIn) -> bool:
    """UPDATE atomico: so audita se ainda estiver Pendente (protege contra 2 auditores)."""
    valores = {"status": "Auditado", "auditor_id": usuario.id, "observacoes": dados.observacoes,
               "data_auditoria": a_utc_naive(dados.auditado_em) or agora(), "atualizado_em": agora()}
    if dados.quantidade is not None:
        valores["quantidade"] = dados.quantidade
    if dados.local is not None:
        valores["local"] = dados.local
    res = db.execute(update(Item).where(Item.id == item.id, Item.status == "Pendente").values(**valores))
    if res.rowcount != 1:
        return False
    registrar_log(db, usuario, "auditoria", item.obra_id, item.id, item.codigo)
    return True


@router.get("/itens", response_model=schemas.ListaItensOut)
def listar_itens(
    obra: Obra = Depends(obra_atual), db: Session = Depends(get_db),
    status_: Optional[str] = Query(None, alias="status", pattern="^(Pendente|Auditado)$"),
    tipo: Optional[str] = Query(None, pattern="^(normal|sobra|sem_patrimonio)$"),
    q: Optional[str] = Query(None, max_length=100), local: Optional[str] = None,
    atualizado_desde: Optional[datetime] = None,
    limite: int = Query(500, ge=1, le=5000), deslocamento: int = Query(0, ge=0),
):
    """`atualizado_desde` permite sincronizacao incremental no app mobile."""
    filtros = [Item.obra_id == obra.id]
    if status_:
        filtros.append(Item.status == status_)
    if tipo:
        filtros.append(Item.tipo == tipo)
    if local:
        filtros.append(Item.local == local)
    if atualizado_desde:
        filtros.append(Item.atualizado_em > a_utc_naive(atualizado_desde))
    if q:
        t = q.lower()
        filtros.append(func.lower(Item.descricao).contains(t, autoescape=True)
                       | func.lower(Item.codigo).contains(t, autoescape=True))
    total = db.scalar(select(func.count()).select_from(Item).where(*filtros))
    itens = db.scalars(select(Item).where(*filtros).order_by(Item.codigo)
                       .limit(limite).offset(deslocamento)).unique().all()
    return schemas.ListaItensOut(total=total, itens=[item_out(i) for i in itens])


@router.get("/itens/buscar", response_model=schemas.ItemOut)
def buscar_por_codigo(codigo: str = Query(min_length=1, max_length=100),
                      obra: Obra = Depends(obra_atual), db: Session = Depends(get_db)):
    """Busca tolerante a zeros a esquerda e sufixo (mesma regra do app atual)."""
    item = _achar_por_codigo(db, obra, codigo)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item nao encontrado")
    return item_out(item)


@router.post("/itens/{item_id}/auditar", response_model=schemas.ItemOut)
def auditar(item_id: str, dados: schemas.AuditarIn, obra: Obra = Depends(obra_editavel),
            usuario: Usuario = Depends(pode_auditar), db: Session = Depends(get_db)):
    item = db.get(Item, item_id)
    if item is None or item.obra_id != obra.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item nao encontrado")
    if not _marcar_auditado(db, item, usuario, dados):
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Item ja auditado")
    db.commit()
    db.refresh(item)
    return item_out(item)


@router.post("/sobras", response_model=schemas.ItemOut, status_code=201)
def cadastrar_sobra(dados: schemas.SobraIn, obra: Obra = Depends(obra_editavel),
                    usuario: Usuario = Depends(pode_auditar), db: Session = Depends(get_db)):
    planos.checar_limite(db, obra.empresa_id, "itens")
    codigo = dados.codigo.strip()
    if not transform.normalizar(codigo):
        raise HTTPException(422, "Codigo invalido")
    if _achar_por_codigo(db, obra, codigo) or db.scalar(
            select(Item.id).where(Item.obra_id == obra.id, Item.codigo == codigo)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Ja existe item com esse codigo nesta obra")
    item = Item(empresa_id=obra.empresa_id, obra_id=obra.id, codigo=codigo,
                codigo_norm=transform.normalizar(codigo), descricao=dados.descricao.strip(),
                tipo="sobra", status="Auditado", data_auditoria=agora(), auditor_id=usuario.id,
                observacoes=dados.observacoes, local=dados.local, quantidade=dados.quantidade)
    db.add(item)
    db.flush()
    registrar_log(db, usuario, "sobra_cadastrada", obra.id, item.id, codigo)
    db.commit()
    db.refresh(item)
    return item_out(item)


@router.post("/sem-patrimonio", response_model=schemas.ItemOut, status_code=201)
def cadastrar_sem_patrimonio(dados: schemas.SemPatrimonioIn, obra: Obra = Depends(obra_editavel),
                             usuario: Usuario = Depends(pode_auditar), db: Session = Depends(get_db)):
    planos.checar_limite(db, obra.empresa_id, "itens")
    descricao = dados.descricao.strip()
    if db.scalar(select(Item.id).where(Item.obra_id == obra.id, Item.tipo == "sem_patrimonio",
                                       func.lower(Item.descricao) == descricao.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Ja existe item sem patrimonio com essa descricao")
    codigo = f"SEM_PAT_{agora():%Y%m%d%H%M%S}_{os.urandom(2).hex().upper()}"
    item = Item(empresa_id=obra.empresa_id, obra_id=obra.id, codigo=codigo, codigo_norm=codigo,
                descricao=descricao, tipo="sem_patrimonio", status="Auditado",
                data_auditoria=agora(), auditor_id=usuario.id, observacoes=dados.observacoes,
                local=dados.local.strip(), quantidade=dados.quantidade)
    db.add(item)
    db.flush()
    registrar_log(db, usuario, "sem_patrimonio_cadastrado", obra.id, item.id, descricao)
    db.commit()
    db.refresh(item)
    return item_out(item)


@router.post("/auditorias/lote", response_model=list[schemas.ResultadoLoteOut])
def auditar_em_lote(dados: schemas.LoteIn, obra: Obra = Depends(obra_editavel),
                    usuario: Usuario = Depends(pode_auditar), db: Session = Depends(get_db)):
    """Sincroniza leituras feitas offline. Idempotente: reenviar nao duplica nem erra."""
    saida = []
    for op in dados.operacoes:
        item = _achar_por_codigo(db, obra, op.codigo)
        if item is None:
            saida.append(schemas.ResultadoLoteOut(codigo=op.codigo, resultado="nao_encontrado"))
        elif _marcar_auditado(db, item, usuario, op):
            saida.append(schemas.ResultadoLoteOut(codigo=op.codigo, resultado="auditado", item_id=item.id))
        else:
            saida.append(schemas.ResultadoLoteOut(codigo=op.codigo, resultado="ja_auditado", item_id=item.id))
    db.commit()
    return saida


@router.post("/itens/{item_id}/desfazer", response_model=schemas.ItemOut)
def desfazer_auditoria(item_id: str, obra: Obra = Depends(obra_editavel),
                       admin: Usuario = Depends(admin_escrita), db: Session = Depends(get_db)):
    """Admin volta um item da planilha para Pendente (a acao fica no log)."""
    item = db.get(Item, item_id)
    if item is None or item.obra_id != obra.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item nao encontrado")
    if item.tipo != "normal":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Sobras/sem patrimonio devem ser removidos, nao desfeitos")
    if item.status != "Auditado":
        raise HTTPException(status.HTTP_409_CONFLICT, "Item ja esta pendente")
    registrar_log(db, admin, "auditoria_desfeita", obra.id, item.id,
                  f"{item.codigo} (auditor anterior: {item.auditor_nome})")
    item.status, item.data_auditoria, item.auditor_id, item.observacoes = "Pendente", None, None, ""
    db.commit()
    db.refresh(item)
    return item_out(item)


@router.delete("/itens/{item_id}", status_code=204)
def remover_item_extra(item_id: str, obra: Obra = Depends(obra_editavel),
                       admin: Usuario = Depends(admin_escrita), db: Session = Depends(get_db)):
    """Remove uma sobra ou item sem patrimonio cadastrado por engano."""
    item = db.get(Item, item_id)
    if item is None or item.obra_id != obra.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item nao encontrado")
    if item.tipo == "normal":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Itens da planilha nao podem ser removidos")
    registrar_log(db, admin, "item_removido", obra.id, item.id, f"{item.tipo}: {item.codigo} {item.descricao}")
    db.delete(item)
    db.commit()
