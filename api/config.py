"""api/config.py - configuracao via variaveis de ambiente."""
import os

AMBIENTE = os.environ.get("AMBIENTE", "dev")  # dev | prod
DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./auditoria_api.db")
JWT_SECRET = os.environ.get("JWT_SECRET", "")
JWT_EXPIRA_HORAS = int(os.environ.get("JWT_EXPIRA_HORAS", "12"))
CORS_ORIGINS = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
TZ_EXPORTACAO = os.environ.get("TZ_EXPORTACAO", "America/Sao_Paulo")
LIMITE_UPLOAD_BYTES = int(os.environ.get("LIMITE_UPLOAD_MB", "10")) * 1024 * 1024

# Textos que, se aparecerem na descricao, descartam a linha da planilha (rodapes/assinaturas).
# Ex.: IGNORAR_TEXTOS_PLANILHA="Estel Servicos,Total geral"
IGNORAR_TEXTOS_PLANILHA = [t.strip() for t in os.environ.get("IGNORAR_TEXTOS_PLANILHA", "").split(",") if t.strip()]

# Login: bloqueio apos N falhas dentro da janela (por e-mail + IP)
LOGIN_MAX_FALHAS = int(os.environ.get("LOGIN_MAX_FALHAS", "5"))
LOGIN_JANELA_SEGUNDOS = int(os.environ.get("LOGIN_JANELA_SEGUNDOS", "900"))

# Planos (limites por empresa). Pagamento real: ver api/planos.py
TRIAL_DIAS = int(os.environ.get("TRIAL_DIAS", "14"))
PLANOS = {
    "trial":  {"obras": 3,    "itens": 2000,   "usuarios": 3},
    "basico": {"obras": 10,   "itens": 20000,  "usuarios": 10},
    "pro":    {"obras": 1000, "itens": 500000, "usuarios": 200},
}

# OCR no servidor (EasyOCR). Desligado por padrao: exige PyTorch (~1 GB) e CPU.
# O app tem OCR proprio no aparelho (ML Kit); este e o reforco para casos dificeis (ex.: placa de inox).
OCR_HABILITADO = os.environ.get("OCR_HABILITADO", "0") == "1"
LIMITE_FOTO_BYTES = int(os.environ.get("LIMITE_FOTO_MB", "8")) * 1024 * 1024
