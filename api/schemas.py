"""api/schemas.py - contratos de entrada/saida (Pydantic v2)."""
import re
from datetime import datetime, timezone
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field, PlainSerializer, field_validator

# datas saem sempre em ISO-8601 UTC com sufixo Z
UTC = Annotated[datetime, PlainSerializer(lambda d: d.isoformat() + "Z", return_type=str)]

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
Papel = Literal["admin", "auditor", "leitor"]


def a_utc_naive(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


class _Email(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def _valida_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not _EMAIL.match(v):
            raise ValueError("e-mail invalido")
        return v


class RegistrarEmpresaIn(_Email):
    empresa: str = Field(min_length=2, max_length=200)
    nome: str = Field(min_length=2, max_length=200)
    senha: str = Field(min_length=8, max_length=128)


class LoginIn(_Email):
    senha: str = Field(min_length=1, max_length=128)


class UsuarioIn(_Email):
    nome: str = Field(min_length=2, max_length=200)
    senha: str = Field(min_length=8, max_length=128)
    papel: Papel = "auditor"


class UsuarioPatch(BaseModel):
    ativo: Optional[bool] = None
    papel: Optional[Papel] = None


class UsuarioOut(BaseModel):
    id: str
    nome: str
    email: str
    papel: str
    ativo: bool
    empresa_id: str


class TokenOut(BaseModel):
    token: str
    tipo: str = "bearer"
    usuario: UsuarioOut


class ObraIn(BaseModel):
    nome: str = Field(min_length=1, max_length=200)


class ObraOut(BaseModel):
    id: str
    nome: str
    criado_em: UTC
    fechada: bool = False
    total: int = 0
    auditados: int = 0


class ResumoLocalOut(BaseModel):
    local: str
    total: int
    auditados: int
    pendentes: int


class EmpresaOut(BaseModel):
    nome: str
    plano: str
    trial_ate: Optional[UTC] = None
    assinatura_ate: Optional[UTC] = None
    limites: dict[str, int]
    uso: dict[str, int]


class ResumoOut(BaseModel):
    total_planilha: int
    auditados: int
    pendentes: int
    sobras: int
    sem_patrimonio: int
    percentual: float


class ItemOut(BaseModel):
    id: str
    codigo: str
    descricao: str
    tipo: str
    status: str
    data_auditoria: Optional[UTC] = None
    auditor: Optional[str] = None
    observacoes: str
    quantidade: int
    local: str
    atualizado_em: UTC


class ListaItensOut(BaseModel):
    total: int
    itens: list[ItemOut]


class AuditarIn(BaseModel):
    observacoes: str = Field("", max_length=2000)
    quantidade: Optional[int] = Field(None, ge=1, le=100000)
    local: Optional[str] = Field(None, max_length=200)
    auditado_em: Optional[datetime] = None  # para coleta offline (hora real da leitura)


class SobraIn(BaseModel):
    codigo: str = Field(min_length=1, max_length=100)
    descricao: str = Field(min_length=1, max_length=500)
    observacoes: str = Field("", max_length=2000)
    local: str = Field("", max_length=200)
    quantidade: int = Field(1, ge=1, le=100000)


class SemPatrimonioIn(BaseModel):
    descricao: str = Field(min_length=1, max_length=500)
    local: str = Field(min_length=1, max_length=200)
    quantidade: int = Field(1, ge=1, le=100000)
    observacoes: str = Field("", max_length=2000)


class OperacaoLoteIn(AuditarIn):
    codigo: str = Field(min_length=1, max_length=100)


class LoteIn(BaseModel):
    operacoes: list[OperacaoLoteIn] = Field(max_length=500)


class ResultadoLoteOut(BaseModel):
    codigo: str
    resultado: Literal["auditado", "ja_auditado", "nao_encontrado"]
    item_id: Optional[str] = None


class ImportacaoOut(BaseModel):
    novos: int
    alterados: int
    iguais: int
    duplicados_na_planilha: int


class LogOut(BaseModel):
    acao: str
    usuario_id: str
    item_id: Optional[str]
    detalhe: str
    criado_em: UTC


class OcrOut(BaseModel):
    texto: str
    candidatos: list[str]
    item: Optional[ItemOut] = None
