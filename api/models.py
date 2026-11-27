"""api/models.py - esquema multi-empresa (tenant).

Toda tabela de dados carrega empresa_id; toda consulta da API filtra por ele.
"""
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import (
    Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api import config
from api.db import Base


def novo_id() -> str:
    return uuid.uuid4().hex


def agora() -> datetime:
    """UTC 'naive' (igual em SQLite/Postgres/Cockroach)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Empresa(Base):
    __tablename__ = "empresas"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=novo_id)
    nome: Mapped[str] = mapped_column(String(200))
    plano: Mapped[str] = mapped_column(String(20), default="trial")  # trial|basico|pro
    trial_ate: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True, default=lambda: agora() + timedelta(days=config.TRIAL_DIAS))
    assinatura_ate: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # plano pago
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=agora)


class Usuario(Base):
    __tablename__ = "usuarios"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=novo_id)
    empresa_id: Mapped[str] = mapped_column(ForeignKey("empresas.id"), index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    nome: Mapped[str] = mapped_column(String(200))
    senha_hash: Mapped[str] = mapped_column(String(300))
    papel: Mapped[str] = mapped_column(String(10), default="auditor")  # admin|auditor|leitor
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=agora)


class Obra(Base):
    __tablename__ = "obras"
    __table_args__ = (UniqueConstraint("empresa_id", "nome", name="uq_obra_empresa_nome"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=novo_id)
    empresa_id: Mapped[str] = mapped_column(ForeignKey("empresas.id"), index=True)
    nome: Mapped[str] = mapped_column(String(200))
    fechada: Mapped[bool] = mapped_column(Boolean, default=False)
    fechada_em: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=agora)


class Item(Base):
    __tablename__ = "itens"
    __table_args__ = (
        UniqueConstraint("obra_id", "codigo", name="uq_item_obra_codigo"),
        Index("ix_item_obra_norm", "obra_id", "codigo_norm"),
    )
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=novo_id)
    empresa_id: Mapped[str] = mapped_column(ForeignKey("empresas.id"), index=True)
    obra_id: Mapped[str] = mapped_column(ForeignKey("obras.id"), index=True)
    codigo: Mapped[str] = mapped_column(String(100))
    codigo_norm: Mapped[str] = mapped_column(String(100))
    descricao: Mapped[str] = mapped_column(Text)
    tipo: Mapped[str] = mapped_column(String(20), default="normal")  # normal|sobra|sem_patrimonio
    status: Mapped[str] = mapped_column(String(10), default="Pendente")  # Pendente|Auditado
    data_auditoria: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    auditor_id: Mapped[Optional[str]] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    observacoes: Mapped[str] = mapped_column(Text, default="")
    quantidade: Mapped[int] = mapped_column(Integer, default=1)
    local: Mapped[str] = mapped_column(String(200), default="")
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=agora)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, default=agora, onupdate=agora, index=True)

    auditor: Mapped[Optional[Usuario]] = relationship(lazy="joined")

    @property
    def auditor_nome(self) -> Optional[str]:
        return self.auditor.nome if self.auditor else None


class Importacao(Base):
    """Registro persistente de planilhas importadas (anti-duplicado real)."""
    __tablename__ = "importacoes"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=novo_id)
    empresa_id: Mapped[str] = mapped_column(ForeignKey("empresas.id"), index=True)
    obra_id: Mapped[str] = mapped_column(String(32), index=True)
    usuario_id: Mapped[str] = mapped_column(String(32))
    hash_md5: Mapped[str] = mapped_column(String(32))
    arquivo: Mapped[str] = mapped_column(String(300), default="")
    novos: Mapped[int] = mapped_column(Integer, default=0)
    alterados: Mapped[int] = mapped_column(Integer, default=0)
    iguais: Mapped[int] = mapped_column(Integer, default=0)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=agora)


class LogAuditoria(Base):
    """Trilha imutavel: quem fez o que e quando (sem FK p/ sobreviver a exclusoes)."""
    __tablename__ = "log_auditoria"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=novo_id)
    empresa_id: Mapped[str] = mapped_column(String(32), index=True)
    obra_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)
    item_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    usuario_id: Mapped[str] = mapped_column(String(32))
    acao: Mapped[str] = mapped_column(String(40))
    detalhe: Mapped[str] = mapped_column(Text, default="")
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=agora, index=True)
