"""api/deps.py - autenticacao, papeis e isolamento por empresa."""
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from api import planos, schemas
from api.db import get_db
from api.models import Item, LogAuditoria, Obra, Usuario
from api.security import decodificar_token

_bearer = HTTPBearer(auto_error=False)


def usuario_atual(cred: HTTPAuthorizationCredentials = Depends(_bearer),
                  db: Session = Depends(get_db)) -> Usuario:
    erro = HTTPException(status.HTTP_401_UNAUTHORIZED, "Nao autenticado",
                         headers={"WWW-Authenticate": "Bearer"})
    if cred is None:
        raise erro
    try:
        dados = decodificar_token(cred.credentials)
    except jwt.PyJWTError:
        raise erro
    usuario = db.get(Usuario, dados.get("sub"))
    # papel e empresa vem SEMPRE do banco, nunca do token
    if usuario is None or not usuario.ativo:
        raise erro
    return usuario


def exigir_papel(*papeis: str, escrita: bool = False):
    """escrita=True tambem exige assinatura/trial ativos (leitura nunca e bloqueada)."""
    def _dep(usuario: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)) -> Usuario:
        if usuario.papel not in papeis:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Permissao insuficiente")
        if escrita:
            planos.verificar_assinatura(db, usuario.empresa_id)
        return usuario
    return _dep


so_admin = exigir_papel("admin")
admin_escrita = exigir_papel("admin", escrita=True)
pode_auditar = exigir_papel("admin", "auditor", escrita=True)


def obra_atual(obra_id: str, usuario: Usuario = Depends(usuario_atual),
               db: Session = Depends(get_db)) -> Obra:
    """Obra da empresa do usuario; de outra empresa => 404 (nao vaza existencia)."""
    obra = db.scalar(select(Obra).where(Obra.id == obra_id, Obra.empresa_id == usuario.empresa_id))
    if obra is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Obra nao encontrada")
    return obra


def obra_editavel(obra: Obra = Depends(obra_atual)) -> Obra:
    """Obra com inventario fechado nao aceita mais alteracoes."""
    if obra.fechada:
        raise HTTPException(status.HTTP_409_CONFLICT, "Inventario fechado. Reabra a obra para alterar.")
    return obra


def registrar_log(db: Session, usuario: Usuario, acao: str, obra_id: str | None = None,
                  item_id: str | None = None, detalhe: str = "") -> None:
    db.add(LogAuditoria(empresa_id=usuario.empresa_id, obra_id=obra_id, item_id=item_id,
                        usuario_id=usuario.id, acao=acao, detalhe=detalhe))


def item_out(i: Item) -> schemas.ItemOut:
    return schemas.ItemOut(
        id=i.id, codigo=i.codigo, descricao=i.descricao, tipo=i.tipo, status=i.status,
        data_auditoria=i.data_auditoria, auditor=i.auditor_nome, observacoes=i.observacoes,
        quantidade=i.quantidade, local=i.local, atualizado_em=i.atualizado_em,
    )
