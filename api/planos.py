"""api/planos.py - trial, limites por plano e checagem de assinatura.

A cobranca em si (Asaas/Mercado Pago/Stripe) deve apenas chamar `ativar_plano`
a partir de um webhook confirmado; o restante da API ja respeita o resultado.
"""
from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api import config
from api.models import Empresa, Item, Obra, Usuario, agora


def _empresa(db: Session, empresa_id: str) -> Empresa:
    return db.get(Empresa, empresa_id)


def verificar_assinatura(db: Session, empresa_id: str) -> None:
    """402 quando o trial acabou ou a assinatura paga venceu (leitura continua liberada)."""
    e = _empresa(db, empresa_id)
    limite = e.trial_ate if e.plano == "trial" else e.assinatura_ate
    if limite is not None and limite < agora():
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED,
                            "Periodo de teste/assinatura expirado. Ative um plano para continuar editando.")


def checar_limite(db: Session, empresa_id: str, recurso: str, adicionar: int = 1) -> None:
    e = _empresa(db, empresa_id)
    maximo = config.PLANOS[e.plano][recurso]
    if recurso == "obras":
        atual = db.scalar(select(func.count()).select_from(Obra).where(Obra.empresa_id == empresa_id))
    elif recurso == "usuarios":
        atual = db.scalar(select(func.count()).select_from(Usuario).where(
            Usuario.empresa_id == empresa_id, Usuario.ativo.is_(True)))
    else:
        atual = db.scalar(select(func.count()).select_from(Item).where(Item.empresa_id == empresa_id))
    if atual + adicionar > maximo:
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED,
                            f"Limite do plano '{e.plano}' atingido para {recurso} ({maximo}). Faca upgrade.")


def ativar_plano(db: Session, empresa_id: str, plano: str, dias: int = 31) -> None:
    """Chamar a partir do webhook de pagamento confirmado."""
    if plano not in config.PLANOS or plano == "trial":
        raise ValueError("plano invalido")
    e = _empresa(db, empresa_id)
    base = max(agora(), e.assinatura_ate or agora())
    e.plano, e.assinatura_ate = plano, base + timedelta(days=dias)
    db.commit()
