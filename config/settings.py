"""
config/settings.py
============================================================
Configurações centrais do Sistema de Auditoria de Ativos.

Concentra tudo que, no script monolítico original, estava espalhado
pelo topo do arquivo: constantes, caminhos de arquivos, parâmetros de
conexão/pool, esquema de colunas, textos/CSS/SVG da interface e o
"estado global" (engine ativo, modo offline etc.) que era mantido em
variáveis soltas no módulo principal.

Também concentra `execute_with_retry`, usada tanto por src/extract.py
quanto por src/load.py, para evitar import circular entre eles.
"""
import os
import pathlib
import time

from sqlalchemy.exc import OperationalError, IntegrityError

# ============================================================
# CAMINHOS E ARQUIVOS
# ============================================================

# Caminho do banco local (usado quando nao ha internet/DATABASE_URL)
LOCAL_DB_PATH = os.path.join(os.path.expanduser("~"), ".auditoria_ativos_local.db")

# Diretorio de assets estaticos (icones PWA, manifest, service worker),
# equivalente ao `pathlib.Path(__file__).parent / "static"` do script original
# (que ficava ao lado do app.py) — aqui fica ao lado da pasta raiz do projeto.
STATIC_DIR = pathlib.Path(__file__).resolve().parent.parent / "static"

# ============================================================
# PARAMETROS DE CONEXAO / SINCRONIZACAO
# ============================================================

# Intervalo minimo (segundos) entre tentativas automaticas de reconexao com a
# nuvem. Evita ficar testando a rede a cada interacao do usuario (o Streamlit
# reexecuta o script inteiro a cada clique).
INTERVALO_RECONEXAO_SEGUNDOS = 15

# Parametros de retry para operacoes de banco (usado por execute_with_retry)
RETRY_MAX_TENTATIVAS = 5
RETRY_DELAY_BASE = 0.5
RETRY_CODES = ['40001', '40003', '08006', '08001', 'retry', 'serialization', 'restart transaction']

# ============================================================
# ESQUEMA DE DADOS
# ============================================================

COLUNAS_INVENTARIO = [
    "Codigo do Bem", "Descricao do Bem", "Status",
    "Data Auditoria", "Observacoes", "Quantidade", "Local"
]

MAPEAMENTO_COLUNAS_BANCO = {
    "codigo": "Codigo do Bem",
    "descricao": "Descricao do Bem",
    "status": "Status",
    "data_auditoria": "Data Auditoria",
    "observacoes": "Observacoes",
    "quantidade": "Quantidade",
    "local": "Local",
}

# ============================================================
# CONFIGURACAO VISUAL / PWA
# ============================================================

APP_PAGE_TITLE = "Auditoria de Ativos"

# 1. DESENHO DO ICONE (prancheta com checklist + selo de "check")
ICONE_SVG = """
<svg viewBox="0 0 512 512" xmlns="http://www.w3.org/2000/svg">
  <rect width="512" height="512" rx="100" fill="#1E293B"/>
  <circle cx="256" cy="256" r="170" fill="#3B82F6" opacity="0.24"/>
  <rect x="140" y="110" width="232" height="310" rx="24" fill="#F1F5F9"/>
  <rect x="206" y="87" width="100" height="46" rx="12" fill="#3B82F6"/>
  <rect x="155" y="180" width="20" height="20" rx="4" fill="none" stroke="#94A3B8" stroke-width="4"/>
  <line x1="180" y1="190" x2="332" y2="190" stroke="#64748B" stroke-width="14" stroke-linecap="round"/>
  <rect x="155" y="240" width="20" height="20" rx="4" fill="none" stroke="#94A3B8" stroke-width="4"/>
  <line x1="180" y1="250" x2="300" y2="250" stroke="#64748B" stroke-width="14" stroke-linecap="round"/>
  <rect x="155" y="300" width="20" height="20" rx="4" fill="none" stroke="#94A3B8" stroke-width="4"/>
  <line x1="180" y1="310" x2="332" y2="310" stroke="#64748B" stroke-width="14" stroke-linecap="round"/>
  <circle cx="372" cy="380" r="70" fill="#10B981"/>
  <polyline points="342,380 364,406 402,350" fill="none" stroke="white" stroke-width="14"
            stroke-linecap="round" stroke-linejoin="round"/>
</svg>
"""

CSS_STYLES = """
    <style>
    @import url("https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap");
    html, body, [class*="css"] { font-family: "Inter", sans-serif; background-color: #F8FAFC; }
    .stButton>button { width: 100%; border-radius: 8px; height: 48px; background-color: #1E293B; color: white; font-weight: 600; border: none; }
    .stButton>button:hover { background-color: #334155; }
    .success-box { background: #ECFDF5; border-left: 4px solid #10B981; padding: 16px; border-radius: 8px; margin: 12px 0; }
    .error-box { background: #FEF2F2; border-left: 4px solid #EF4444; padding: 16px; border-radius: 8px; margin: 12px 0; }
    .warning-box { background: #FFFBEB; border-left: 4px solid #F59E0B; padding: 16px; border-radius: 8px; margin: 12px 0; }
    .ocr-box { background: #EFF6FF; border: 2px solid #3B82F6; border-radius: 12px; padding: 16px; margin: 12px 0; }
    .sem-pat-box { background: #F3E8FF; border: 2px solid #9333EA; border-radius: 12px; padding: 16px; margin: 12px 0; }
    .info-box { background: #DBEAFE; border-left: 4px solid #3B82F6; padding: 16px; border-radius: 8px; margin: 12px 0; }

    /* Oculta a barra de ferramentas do Streamlit Cloud:
       Share, estrela (favoritar), lápis (editar), GitHub, Deploy e o menu (⋮).
       Importante: NAO escondemos o [data-testid="stToolbar"] inteiro, pois em
       versoes recentes do Streamlit a setinha de abrir/fechar a sidebar fica
       dentro desse mesmo container. Se escondermos o container todo, a seta
       some junto. Por isso escondemos so os botoes de acao (stToolbarActions)
       e mantemos explicitamente a seta da sidebar visivel. */
    [data-testid="stToolbarActions"] {display: none !important;}
    [data-testid="stDecoration"] {display: none !important;}
    [data-testid="stStatusWidget"] {display: none !important;}
    #MainMenu {visibility: hidden !important;}
    .stDeployButton {display: none !important;}
    .stAppDeployButton {display: none !important;}
    footer {visibility: hidden !important;}

    /* Garante que o botao de abrir/fechar a sidebar continue visivel,
       mesmo escondendo os outros icones da toolbar (compatibilidade com
       varias versoes do Streamlit). */
    [data-testid="collapsedControl"],
    [data-testid="stSidebarCollapseButton"],
    [data-testid="baseButton-headerNoPadding"] {
        visibility: visible !important;
        display: flex !important;
    }
    </style>
    """

MANIFEST_TEMPLATE = {
    "name": "Auditoria de Ativos",
    "short_name": "Auditoria",
    "start_url": ".",
    "scope": ".",
    "display": "standalone",
    "background_color": "#1E293B",
    "theme_color": "#1E293B",
    "icons": [
        {"src": "icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "maskable"},
        {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
}

SERVICE_WORKER_JS = (
    "self.addEventListener('install', () => self.skipWaiting());\n"
    "self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));\n"
    "self.addEventListener('fetch', () => {});\n"
)

PWA_ICON_SIZES = (192, 512)

# ============================================================
# ESTADO GLOBAL COMPARTILHADO (engine ativo da sessao)
# ============================================================
# Este modulo funciona como um pequeno "container" de estado
# compartilhado entre extract/transform/load, equivalente as variaveis
# globais 'engine', 'MODO_OFFLINE', 'erro_engine' e 'AVISO_POOL' que
# existiam soltas no topo do script monolitico original. Como
# create_engine() nao conecta de fato (so monta o objeto), guardar o
# engine aqui e barato mesmo com os reruns constantes do Streamlit.

_engine_atual = None
_modo_offline_atual = None
_erro_engine_atual = None
_aviso_pool_atual = None


def set_engine_atual(engine, modo_offline=False, erro=None, aviso_pool=None):
    """Define o engine SQLAlchemy ativo (local ou remoto) para o restante
    da aplicacao, junto com o estado de conexao associado a ele."""
    global _engine_atual, _modo_offline_atual, _erro_engine_atual, _aviso_pool_atual
    _engine_atual = engine
    _modo_offline_atual = modo_offline
    _erro_engine_atual = erro
    _aviso_pool_atual = aviso_pool


def get_engine_atual():
    """Retorna o engine SQLAlchemy ativo no momento (local ou remoto)."""
    return _engine_atual


def is_modo_offline():
    """True se a aplicacao esta operando no banco local (sem nuvem)."""
    return _modo_offline_atual


def get_erro_engine():
    """Ultimo erro registrado ao inicializar/testar a conexao com o banco."""
    return _erro_engine_atual


def get_aviso_pool():
    """Aviso (ex.: recomendar usar o pooler do Neon) definido na configuracao
    da conexao remota, se houver."""
    return _aviso_pool_atual


# ============================================================
# EXECUCAO COM RETRY (infra compartilhada entre extract e load)
# ============================================================

def execute_with_retry(query_func, max_retries=RETRY_MAX_TENTATIVAS, base_delay=RETRY_DELAY_BASE):
    """Executa `query_func(conn)` usando o engine ativo, com retry
    exponencial para erros transitorios (deadlocks, timeouts de conexao,
    reinicio de transacao em bancos distribuidos como o CockroachDB)."""
    engine = get_engine_atual()
    for attempt in range(max_retries):
        try:
            with engine.begin() as conn:
                result = query_func(conn)
                return result
        except (OperationalError, IntegrityError) as e:
            error_msg = str(e).lower()
            should_retry = any(code in error_msg for code in RETRY_CODES)
            if should_retry and attempt < max_retries - 1:
                delay = base_delay * (2 ** attempt)
                time.sleep(delay)
                continue
            else:
                raise
        except Exception:
            raise
    return None
