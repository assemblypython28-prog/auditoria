"""
src/extract.py
============================================================
Camada de EXTRACT do pipeline.

Contém as funções "puras" de leitura/ingestão de dados brutos:
- estabelecer e testar as conexões com o banco (local/nuvem);
- ler o inventário já persistido no banco;
- checar existência de registros (leitura);
- rodar o OCR bruto sobre uma imagem (extrai texto, sem interpretar);
- ler um arquivo Excel enviado pelo usuário (bytes -> DataFrame bruto);
- calcular o hash de um arquivo para detecção de duplicados na ingestão.

Nenhuma função aqui decide regra de negócio (isso é responsabilidade de
src/transform.py) nem grava dado nenhum (isso é responsabilidade de
src/load.py) — exceto pela criação da tabela local/tombstones, que é
tratada como parte do "load" (ver src/load.py) e é chamada a partir da
inicialização da conexão feita aqui.
"""
import hashlib
import io
import os
import time

import pandas as pd
import streamlit as st
from PIL import Image
from sqlalchemy import create_engine, text, event
from sqlalchemy.pool import QueuePool

from config import settings

# ============================================================
# CONFIGURAR OCR (EasyOCR)
# ============================================================
try:
    import easyocr
    _EASYOCR_READER = easyocr.Reader(['pt', 'en'], gpu=False, verbose=False)
    EASYOCR_DISPONIVEL = True
except Exception:
    EASYOCR_DISPONIVEL = False
    _EASYOCR_READER = None


# ============================================================
# CONEXAO COM O BANCO (LOCAL / NUVEM)
# ============================================================

def criar_engine_local():
    """Cria engine SQLite local (funciona sem internet)."""
    try:
        engine = create_engine(
            f"sqlite:///{settings.LOCAL_DB_PATH}",
            connect_args={"check_same_thread": False}
        )
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return engine, None
    except Exception as e:
        return None, f"Erro ao criar banco local: {str(e)}"


def obter_config_remota():
    """Le a connection string da nuvem (Neon/CockroachDB) do st.secrets ou da
    variavel de ambiente DATABASE_URL e monta os parametros de conexao.
    NAO tenta conectar de fato aqui - so monta a configuracao (operacao local,
    sem rede). Retorna None se nao houver nenhuma URL configurada.
    """
    db_url = ""
    try:
        db_config = st.secrets.get("database", {})
        db_url = db_config.get("url", "")
    except Exception:
        pass

    if not db_url:
        db_url = os.environ.get("DATABASE_URL", "")

    if not db_url:
        return None

    url_normalizada = db_url
    eh_cockroach = "cockroachlabs.cloud" in url_normalizada or url_normalizada.startswith("cockroachdb")
    eh_neon = "neon.tech" in url_normalizada
    usa_pooler = "-pooler" in url_normalizada or "pgbouncer=true" in url_normalizada

    if eh_cockroach:
        # CockroachDB Cloud: usa o dialeto especifico (sqlalchemy-cockroachdb)
        if url_normalizada.startswith("postgres://"):
            url_normalizada = url_normalizada.replace("postgres://", "cockroachdb://", 1)
        elif url_normalizada.startswith("postgresql+psycopg2://"):
            url_normalizada = url_normalizada.replace("postgresql+psycopg2://", "cockroachdb+psycopg2://", 1)
        elif url_normalizada.startswith("postgresql://"):
            url_normalizada = url_normalizada.replace("postgresql://", "cockroachdb://", 1)
    else:
        # Postgres padrao (Neon, Supabase, Railway, etc.): mantem postgresql:// normal
        if url_normalizada.startswith("postgres://"):
            url_normalizada = url_normalizada.replace("postgres://", "postgresql://", 1)

    # Tamanho do pool: app com varios usuarios simultaneos precisa de mais
    # conexoes disponiveis. Com o pooler do Neon (PgBouncer) isso e seguro;
    # sem pooler, o free tier do Neon tem poucas conexoes diretas disponiveis.
    if eh_cockroach:
        tam_pool, overflow = 1, 2
    elif eh_neon and usa_pooler:
        tam_pool, overflow = 10, 15
    elif eh_neon:
        tam_pool, overflow = 3, 5
    else:
        tam_pool, overflow = 5, 10

    aviso_pool = None
    if eh_neon and not usa_pooler:
        aviso_pool = (
            "⚠️ Voce esta usando a conexao DIRETA do Neon com varios usuarios simultaneos. "
            "Para evitar erro de 'too many connections', troque pela connection string com "
            "'-pooler' no host (disponivel no painel do Neon, opcao 'Pooled connection')."
        )

    connect_timeout = 10 if eh_neon else 30

    return {
        "url": url_normalizada,
        "pool_size": tam_pool,
        "max_overflow": overflow,
        "connect_timeout": connect_timeout,
        "aviso_pool": aviso_pool,
    }


@st.cache_resource(show_spinner=False)
def _criar_engine_remoto_cacheado(url, pool_size, max_overflow, connect_timeout):
    """Cria (uma unica vez por sessao de servidor) o engine/pool de conexoes
    com a nuvem. create_engine() NAO conecta de verdade - so monta o objeto -
    entao isso e barato de chamar a cada rerun do Streamlit.

    Importante: NAO usamos 'options': '-c statement_timeout=...' no connect_args
    porque o pooler do Neon (PgBouncer) rejeita esse parametro de startup
    ('unsupported startup parameter in options'). Em vez disso, aplicamos o
    statement_timeout via um comando SET logo apos cada conexao fisica ser
    aberta (evento 'connect' do SQLAlchemy), que e compativel com o pooler.
    """
    connect_args = {
        'connect_timeout': connect_timeout,
        'sslmode': 'require',
    }
    engine = create_engine(
        url,
        poolclass=QueuePool,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_pre_ping=True,
        pool_recycle=300,
        connect_args=connect_args,
    )

    @event.listens_for(engine, "connect")
    def _definir_statement_timeout(dbapi_connection, connection_record):
        try:
            cursor = dbapi_connection.cursor()
            cursor.execute("SET statement_timeout = 60000")
            cursor.close()
        except Exception:
            pass

    return engine


def obter_engine_remoto():
    """Retorna (engine_remoto, aviso_pool) sem testar a conexao. engine_remoto
    e None se nenhuma DATABASE_URL/neon estiver configurada."""
    cfg = obter_config_remota()
    if cfg is None:
        return None, None
    engine = _criar_engine_remoto_cacheado(
        cfg["url"], cfg["pool_size"], cfg["max_overflow"], cfg["connect_timeout"]
    )
    return engine, cfg["aviso_pool"]


def testar_remoto(engine_remoto):
    """Faz um SELECT 1 rapido para saber se a internet/nuvem esta disponivel agora.
    Retorna (ok, mensagem_erro) - a mensagem ajuda a diagnosticar por que a
    conexao com a nuvem esta falhando (credenciais erradas, driver faltando,
    rede bloqueada, etc.)."""
    if engine_remoto is None:
        return False, "Nenhuma DATABASE_URL configurada (verifique st.secrets / variavel de ambiente)."
    try:
        with engine_remoto.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, None
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def test_connection(engine):
    """Testa rapidamente se um engine especifico esta respondendo."""
    try:
        with engine.connect() as conn:
            result = conn.execute(text("SELECT 1 as test"))
            return result.fetchone()[0] == 1
    except Exception:
        return False


def inicializar_conexao():
    """Decide, a cada execucao do script, se o app deve usar a nuvem (Neon) ou
    o banco local (SQLite). Quando detecta que a internet/nuvem voltou depois de
    um periodo offline, sincroniza automaticamente os dados locais pendentes
    para a nuvem antes de passar a usa-la. Retorna (engine, erro, modo_offline).

    Depende de src.load para criar/migrar as tabelas e para sincronizar os
    dados locais pendentes para a nuvem (operacoes de escrita/DDL).
    """
    from src import load  # import local para evitar ciclo de import no topo do modulo

    if "modo_offline" not in st.session_state:
        st.session_state.modo_offline = None  # ainda nao determinado nesta sessao
    if "ultima_verificacao_conexao" not in st.session_state:
        st.session_state.ultima_verificacao_conexao = 0.0
    if "ultimo_sync_info" not in st.session_state:
        st.session_state.ultimo_sync_info = None
    if "forcar_verificacao_conexao" not in st.session_state:
        st.session_state.forcar_verificacao_conexao = False
    if "ultimo_erro_conexao" not in st.session_state:
        st.session_state.ultimo_erro_conexao = None

    engine_local, erro_local = criar_engine_local()
    if engine_local is not None:
        load.criar_tabela_inventario(engine_local)
        load.migrar_colunas_sync_local(engine_local)
        load.criar_tabela_tombstones_local(engine_local)

    engine_remoto, aviso_pool = obter_engine_remoto()
    st.session_state.aviso_pool = aviso_pool

    if engine_remoto is None:
        # Nenhuma DATABASE_URL configurada -> so existe modo local
        st.session_state.modo_offline = True
        st.session_state.ultimo_erro_conexao = (
            "Nenhuma DATABASE_URL encontrada em st.secrets['database']['url'] nem na "
            "variavel de ambiente DATABASE_URL. Configure os Secrets do deploy."
        )
        return engine_local, erro_local, True

    agora = time.time()
    deve_verificar = (
        st.session_state.modo_offline is None
        or (agora - st.session_state.ultima_verificacao_conexao) >= settings.INTERVALO_RECONEXAO_SEGUNDOS
        or st.session_state.forcar_verificacao_conexao
    )

    if deve_verificar:
        st.session_state.ultima_verificacao_conexao = agora
        st.session_state.forcar_verificacao_conexao = False
        estava_offline = st.session_state.modo_offline in (None, True)
        remoto_ok, erro_remoto = testar_remoto(engine_remoto)
        st.session_state.ultimo_erro_conexao = erro_remoto

        if remoto_ok:
            if estava_offline and engine_local is not None:
                # A internet/nuvem acabou de voltar -> sobe os dados locais pendentes
                load.criar_tabela_inventario(engine_remoto)
                resultado = load.sincronizar_local_para_nuvem(engine_local, engine_remoto)
                st.session_state.ultimo_sync_info = resultado
            st.session_state.modo_offline = False
        else:
            st.session_state.modo_offline = True

    if st.session_state.modo_offline:
        if engine_local is None:
            return None, erro_local or "Nenhuma DATABASE_URL encontrada e falha ao criar banco local.", True
        return engine_local, None, True

    return engine_remoto, None, False


# ============================================================
# LEITURA DO INVENTARIO (BANCO)
# ============================================================

def carregar_do_banco(obra_id="default"):
    """Le todos os itens do inventario de uma obra a partir do banco ativo."""
    try:
        def _carregar(conn):
            result = conn.execute(text("""
                SELECT codigo, descricao, status, data_auditoria, 
                       observacoes, quantidade, local
                FROM inventario
                WHERE obra_id = :obra_id
                ORDER BY codigo
            """), {"obra_id": obra_id})
            return result.mappings().all()

        dados = settings.execute_with_retry(_carregar)
        if not dados:
            return pd.DataFrame(columns=settings.COLUNAS_INVENTARIO)

        df = pd.DataFrame([dict(row) for row in dados])
        df = df.rename(columns={k: v for k, v in settings.MAPEAMENTO_COLUNAS_BANCO.items() if k in df.columns})
        for col in settings.COLUNAS_INVENTARIO:
            if col not in df.columns:
                df[col] = ""
        return df[settings.COLUNAS_INVENTARIO]
    except Exception as e:
        st.error(f"Erro ao carregar: {e}")
        return pd.DataFrame(columns=settings.COLUNAS_INVENTARIO)


def verificar_item_existe(codigo, obra_id="default"):
    """Verifica se um código já existe no banco para a obra."""
    try:
        def _verificar(conn):
            result = conn.execute(text("""
                SELECT COUNT(*) as total FROM inventario 
                WHERE obra_id = :obra_id AND codigo = :codigo
            """), {"obra_id": obra_id, "codigo": str(codigo)})
            return result.fetchone()[0] > 0
        return settings.execute_with_retry(_verificar)
    except Exception:
        return False


def verificar_descricao_existe(descricao, obra_id="default"):
    """Verifica se uma descrição SEM PATRIMONIO já existe na obra."""
    try:
        def _verificar(conn):
            result = conn.execute(text("""
                SELECT COUNT(*) as total FROM inventario 
                WHERE obra_id = :obra_id AND descricao = :descricao
            """), {"obra_id": obra_id, "descricao": str(descricao)})
            return result.fetchone()[0] > 0
        return settings.execute_with_retry(_verificar)
    except Exception:
        return False


def listar_obras_banco():
    """Lista os IDs de obra distintos ja cadastrados no banco."""
    try:
        def _listar(conn):
            result = conn.execute(text("SELECT DISTINCT obra_id FROM inventario ORDER BY obra_id"))
            return [row[0] for row in result.fetchall()]
        return settings.execute_with_retry(_listar)
    except Exception as e:
        st.error(f"Erro ao listar obras: {e}")
        return []


def contar_pendentes_sync(engine_local):
    """Conta quantos itens salvos localmente ainda nao subiram para a nuvem."""
    if engine_local is None:
        return 0
    try:
        with engine_local.connect() as conn:
            row = conn.execute(text("SELECT COUNT(*) FROM inventario WHERE pendente_sync = 1")).fetchone()
            return row[0] if row else 0
    except Exception:
        return 0


# ============================================================
# INGESTAO DE ARQUIVOS (EXCEL)
# ============================================================

def ler_excel_upload(arquivo_bytes):
    """Le os bytes brutos de um arquivo .xlsx/.xls enviado pelo usuario e
    retorna um DataFrame bruto (sem cabecalho interpretado), pronto para ser
    limpo em src/transform.py."""
    return pd.read_excel(arquivo_bytes, header=None, engine='openpyxl')


def calcular_hash_arquivo(arquivo_bytes):
    """Calcula hash MD5 dos bytes do arquivo para detectar duplicados na ingestao."""
    return hashlib.md5(arquivo_bytes).hexdigest()


# ============================================================
# OCR BRUTO (LEITURA DE IMAGEM -> TEXTO)
# ============================================================

def executar_ocr(imagem):
    """Roda o EasyOCR sobre uma imagem PIL e retorna a sequencia de digitos
    bruta com maior confianca detectada (sem interpretar/normalizar codigo -
    isso e responsabilidade de src.transform.extrair_codigo_ocr)."""
    if not EASYOCR_DISPONIVEL or _EASYOCR_READER is None:
        return ""
    try:
        import numpy as np
        img = imagem.convert('RGB')
        img = img.resize((img.width * 2, img.height * 2), Image.LANCZOS)
        img_array = np.array(img)
        resultados = _EASYOCR_READER.readtext(img_array, detail=1, allowlist='0123456789', paragraph=False)
        numeros = []
        for (bbox, texto, conf) in resultados:
            if conf < 0.3:
                continue
            nums = "".join([c for c in texto if c.isdigit()])
            if nums:
                numeros.append((nums, conf))
        numeros.sort(key=lambda x: x[1], reverse=True)
        melhor = ""
        for nums, conf in numeros:
            if len(nums) > len(melhor):
                melhor = nums
        return melhor
    except Exception as e:
        st.error(f"Erro no OCR: {e}")
        return ""

