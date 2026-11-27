"""Autenticacao, cadastro de empresa e gestao de usuarios."""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api import planos, ratelimit, schemas
from api.db import get_db
from api.deps import admin_escrita, registrar_log, so_admin, usuario_atual
from api.models import Empresa, Usuario
from api.security import HASH_FALSO, criar_token, hash_senha, verificar_senha

router = APIRouter(tags=["auth"])


def _usuario_out(u: Usuario) -> schemas.UsuarioOut:
    return schemas.UsuarioOut(id=u.id, nome=u.nome, email=u.email, papel=u.papel,
                              ativo=u.ativo, empresa_id=u.empresa_id)


def _token_out(u: Usuario) -> schemas.TokenOut:
    return schemas.TokenOut(token=criar_token(u.id, u.empresa_id, u.papel), usuario=_usuario_out(u))


@router.post("/auth/registrar", response_model=schemas.TokenOut, status_code=201)
def registrar_empresa(dados: schemas.RegistrarEmpresaIn, db: Session = Depends(get_db)):
    """Cria a empresa (tenant) e o primeiro usuario administrador."""
    if db.scalar(select(Usuario.id).where(Usuario.email == dados.email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "E-mail ja cadastrado")
    empresa = Empresa(nome=dados.empresa.strip())
    db.add(empresa)
    db.flush()
    admin = Usuario(empresa_id=empresa.id, email=dados.email, nome=dados.nome.strip(),
                    senha_hash=hash_senha(dados.senha), papel="admin")
    db.add(admin)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "E-mail ja cadastrado")
    return _token_out(admin)


@router.post("/auth/login", response_model=schemas.TokenOut)
def login(dados: schemas.LoginIn, request: Request, db: Session = Depends(get_db)):
    chave = f"{dados.email}|{request.client.host if request.client else '?'}"
    ratelimit.checar(chave)
    usuario = db.scalar(select(Usuario).where(Usuario.email == dados.email))
    ok = verificar_senha(dados.senha, usuario.senha_hash if usuario else HASH_FALSO)
    if not usuario or not ok or not usuario.ativo:
        ratelimit.falhou(chave)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-mail ou senha invalidos")
    ratelimit.sucesso(chave)
    return _token_out(usuario)


@router.get("/auth/eu", response_model=schemas.UsuarioOut)
def eu(usuario: Usuario = Depends(usuario_atual)):
    return _usuario_out(usuario)


@router.get("/usuarios", response_model=list[schemas.UsuarioOut])
def listar_usuarios(admin: Usuario = Depends(so_admin), db: Session = Depends(get_db)):
    linhas = db.scalars(select(Usuario).where(Usuario.empresa_id == admin.empresa_id)
                        .order_by(Usuario.nome)).all()
    return [_usuario_out(u) for u in linhas]


@router.post("/usuarios", response_model=schemas.UsuarioOut, status_code=201)
def criar_usuario(dados: schemas.UsuarioIn, admin: Usuario = Depends(admin_escrita),
                  db: Session = Depends(get_db)):
    planos.checar_limite(db, admin.empresa_id, "usuarios")
    if db.scalar(select(Usuario.id).where(Usuario.email == dados.email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "E-mail ja cadastrado")
    novo = Usuario(empresa_id=admin.empresa_id, email=dados.email, nome=dados.nome.strip(),
                   senha_hash=hash_senha(dados.senha), papel=dados.papel)
    db.add(novo)
    db.flush()
    registrar_log(db, admin, "usuario_criado", detalhe=f"{novo.email} ({novo.papel})")
    db.commit()
    return _usuario_out(novo)


@router.patch("/usuarios/{usuario_id}", response_model=schemas.UsuarioOut)
def alterar_usuario(usuario_id: str, dados: schemas.UsuarioPatch,
                    admin: Usuario = Depends(so_admin), db: Session = Depends(get_db)):
    alvo = db.scalar(select(Usuario).where(Usuario.id == usuario_id,
                                           Usuario.empresa_id == admin.empresa_id))
    if alvo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario nao encontrado")
    if alvo.id == admin.id and (dados.ativo is False or (dados.papel and dados.papel != "admin")):
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Voce nao pode se desativar nem rebaixar o proprio acesso")
    if dados.ativo is not None:
        alvo.ativo = dados.ativo
    if dados.papel is not None:
        alvo.papel = dados.papel
    registrar_log(db, admin, "usuario_alterado", detalhe=f"{alvo.email}: {dados.model_dump(exclude_none=True)}")
    db.commit()
    return _usuario_out(alvo)


@router.get("/empresa", response_model=schemas.EmpresaOut)
def minha_empresa(usuario: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    from sqlalchemy import func
    from api import config
    from api.models import Item, Obra
    e = db.get(Empresa, usuario.empresa_id)
    uso = {
        "obras": db.scalar(select(func.count()).select_from(Obra).where(Obra.empresa_id == e.id)),
        "itens": db.scalar(select(func.count()).select_from(Item).where(Item.empresa_id == e.id)),
        "usuarios": db.scalar(select(func.count()).select_from(Usuario).where(
            Usuario.empresa_id == e.id, Usuario.ativo.is_(True))),
    }
    return schemas.EmpresaOut(nome=e.nome, plano=e.plano, trial_ate=e.trial_ate,
                              assinatura_ate=e.assinatura_ate, limites=config.PLANOS[e.plano], uso=uso)
