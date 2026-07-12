"""
src/load.py
============================================================
Camada de LOAD do pipeline.

Contém todas as funções responsáveis por escrever/persistir/exportar o
dado tratado para o destino final:
- criação e migração de esquema (tabela `inventario`, tabela de
  tombstones, coluna de sincronização no SQLite local);
- inserção/atualização de itens e lotes no banco (usa
  src.transform.classificar_item_importado para decidir novo/alterado/
  igual, mas quem escreve é sempre esta camada);
- exclusão de obra / exclusão total;
- sincronização do banco local pendente para a nuvem;
- exportação do inventário para Excel (bytes);
- geração dos assets estáticos do PWA (ícones, manifest, service worker).
"""
import io
import json

import pandas as pd
import streamlit as st
from PIL import Image, ImageDraw
from sqlalchemy import text

from config import settings
from src import transform


# ============================================================
# ESQUEMA / DDL
# ============================================================

def criar_tabela_inventario(engine):
    """Cria a tabela 'inventario' no engine informado, se ainda nao existir,
    com o esquema adequado ao dialeto (SQLite local, Postgres/Neon ou
    CockroachDB)."""
    is_sqlite = engine.dialect.name == "sqlite"
    is_cockroach = engine.dialect.name == "cockroachdb"
    is_postgres_generico = (not is_sqlite) and (not is_cockroach)
    try:
        with engine.begin() as conn:
            if is_sqlite:
                result = conn.execute(text("""
                    SELECT name FROM sqlite_master WHERE type='table' AND name='inventario'
                """))
            else:
                result = conn.execute(text("""
                    SELECT table_name 
                    FROM information_schema.tables 
                    WHERE table_schema = 'public' AND table_name = 'inventario'
                """))
            if result.fetchone():
                return True

            if is_sqlite:
                conn.execute(text("""
                    CREATE TABLE inventario (
                        id TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
                        obra_id TEXT NOT NULL,
                        codigo TEXT NOT NULL,
                        descricao TEXT NOT NULL,
                        status TEXT DEFAULT 'Pendente',
                        data_auditoria TEXT DEFAULT '',
                        observacoes TEXT DEFAULT '',
                        quantidade TEXT DEFAULT '1',
                        local TEXT DEFAULT '',
                        created_at TEXT DEFAULT (datetime('now')),
                        updated_at TEXT DEFAULT (datetime('now')),
                        pendente_sync INTEGER DEFAULT 1,
                        UNIQUE (obra_id, codigo)
                    )
                """))
            elif is_postgres_generico:
                # Postgres padrao (Neon, Supabase, Railway, RDS, etc.)
                # gen_random_uuid() precisa da extensao pgcrypto nesses provedores
                try:
                    conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto"))
                except Exception:
                    pass  # alguns provedores ja vem com a extensao habilitada por padrao
                conn.execute(text("""
                    CREATE TABLE inventario (
                        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                        obra_id TEXT NOT NULL,
                        codigo TEXT NOT NULL,
                        descricao TEXT NOT NULL,
                        status TEXT DEFAULT 'Pendente',
                        data_auditoria TEXT DEFAULT '',
                        observacoes TEXT DEFAULT '',
                        quantidade TEXT DEFAULT '1',
                        local TEXT DEFAULT '',
                        created_at TIMESTAMP DEFAULT now(),
                        updated_at TIMESTAMP DEFAULT now(),
                        CONSTRAINT unique_codigo_obra UNIQUE (obra_id, codigo)
                    )
                """))
            else:
                conn.execute(text("""
                    CREATE TABLE inventario (
                        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                        obra_id STRING NOT NULL,
                        codigo STRING NOT NULL,
                        descricao STRING NOT NULL,
                        status STRING DEFAULT 'Pendente',
                        data_auditoria STRING DEFAULT '',
                        observacoes STRING DEFAULT '',
                        quantidade STRING DEFAULT '1',
                        local STRING DEFAULT '',
                        created_at TIMESTAMP DEFAULT now(),
                        updated_at TIMESTAMP DEFAULT now(),
                        CONSTRAINT unique_codigo_obra UNIQUE (obra_id, codigo)
                    )
                """))
            conn.execute(text("CREATE INDEX idx_inventario_obra_id ON inventario (obra_id)"))
            conn.execute(text("CREATE INDEX idx_inventario_codigo ON inventario (obra_id, codigo)"))
            return True
    except Exception as e:
        st.error(f"Erro ao criar tabela: {e}")
        return False


def migrar_colunas_sync_local(engine_local):
    """Garante que a tabela local (SQLite) tenha a coluna 'pendente_sync', usada
    para saber quais registros ainda precisam subir para a nuvem. E seguro
    chamar varias vezes (so faz ALTER TABLE se a coluna ainda nao existir) -
    isso cobre bancos locais criados por uma versao anterior do app."""
    if engine_local is None:
        return
    try:
        with engine_local.begin() as conn:
            colunas = [row[1] for row in conn.execute(text("PRAGMA table_info(inventario)")).fetchall()]
            if colunas and "pendente_sync" not in colunas:
                conn.execute(text("ALTER TABLE inventario ADD COLUMN pendente_sync INTEGER DEFAULT 1"))
    except Exception:
        pass


def criar_tabela_tombstones_local(engine_local):
    """Cria (se nao existir) a tabela local que registra exclusoes feitas
    offline (apagar uma obra inteira ou apagar tudo), para que essas exclusoes
    sejam replicadas na nuvem quando a internet voltar."""
    if engine_local is None:
        return
    try:
        with engine_local.begin() as conn:
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS sync_tombstones (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tipo TEXT NOT NULL,
                    obra_id TEXT,
                    created_at TEXT DEFAULT (datetime('now'))
                )
            """))
    except Exception:
        pass


def _registrar_tombstone(engine_local, tipo, obra_id=None):
    """Registra localmente que algo foi excluido enquanto offline, para
    replicar a exclusao na nuvem na proxima sincronizacao."""
    if engine_local is None:
        return
    try:
        with engine_local.begin() as conn:
            if tipo == "tudo":
                # Exclusao total torna irrelevantes tombstones de obra anteriores
                # (a exclusao total ja cobre tudo).
                conn.execute(text("DELETE FROM sync_tombstones"))
            elif tipo == "obra":
                conn.execute(text("DELETE FROM sync_tombstones WHERE tipo = 'obra' AND obra_id = :obra_id"), {"obra_id": obra_id})
            conn.execute(text("INSERT INTO sync_tombstones (tipo, obra_id) VALUES (:tipo, :obra_id)"),
                         {"tipo": tipo, "obra_id": obra_id})
    except Exception:
        pass


# ============================================================
# SINCRONIZACAO LOCAL -> NUVEM
# ============================================================

def sincronizar_local_para_nuvem(engine_local, engine_remoto):
    """Envia para a nuvem (Neon) tudo que foi feito localmente enquanto o app
    estava offline: primeiro replica as exclusoes (apagar obra / apagar tudo),
    depois envia os itens criados/editados. Estrategia para itens: 'ultima
    escrita vence' - como os itens pendentes so existem porque foram editados
    offline, eles sobrescrevem o que estiver na nuvem para o mesmo
    (obra_id, codigo). Chave unica obra_id+codigo evita duplicacao."""
    if engine_local is None or engine_remoto is None:
        return {"status": "erro", "mensagem": "Banco local ou remoto indisponivel."}
    try:
        exclusoes_aplicadas = 0
        exclusao_total = False

        with engine_local.connect() as conn_local:
            tombstones = conn_local.execute(text(
                "SELECT id, tipo, obra_id FROM sync_tombstones ORDER BY id"
            )).mappings().all()

        for tb in tombstones:
            try:
                with engine_remoto.begin() as conn_remoto:
                    if tb["tipo"] == "tudo":
                        conn_remoto.execute(text("DELETE FROM inventario WHERE TRUE"))
                        exclusao_total = True
                    elif tb["tipo"] == "obra" and tb["obra_id"]:
                        conn_remoto.execute(text("DELETE FROM inventario WHERE obra_id = :obra_id"), {"obra_id": tb["obra_id"]})
                exclusoes_aplicadas += 1
            except Exception:
                continue

        if tombstones:
            with engine_local.begin() as conn_local:
                conn_local.execute(text("DELETE FROM sync_tombstones"))

        with engine_local.connect() as conn_local:
            pendentes = conn_local.execute(text("""
                SELECT obra_id, codigo, descricao, status, data_auditoria, observacoes, quantidade, local
                FROM inventario
                WHERE pendente_sync = 1
            """)).mappings().all()

        if not pendentes:
            if exclusoes_aplicadas:
                return {"status": "ok", "enviados": 0, "erros": 0, "exclusoes": exclusoes_aplicadas}
            return {"status": "nada_a_sincronizar", "enviados": 0, "erros": 0}

        enviados = 0
        erros = 0
        sincronizados = []

        for row in pendentes:
            try:
                with engine_remoto.begin() as conn_remoto:
                    conn_remoto.execute(text("""
                        INSERT INTO inventario
                        (obra_id, codigo, descricao, status, data_auditoria, observacoes, quantidade, local)
                        VALUES (:obra_id, :codigo, :descricao, :status, :data_aud, :obs, :qtd, :local)
                        ON CONFLICT (obra_id, codigo) DO UPDATE SET
                            descricao = EXCLUDED.descricao,
                            status = EXCLUDED.status,
                            data_auditoria = EXCLUDED.data_auditoria,
                            observacoes = EXCLUDED.observacoes,
                            quantidade = EXCLUDED.quantidade,
                            local = EXCLUDED.local,
                            updated_at = now()
                    """), {
                        "obra_id": row["obra_id"], "codigo": row["codigo"], "descricao": row["descricao"],
                        "status": row["status"], "data_aud": row["data_auditoria"], "obs": row["observacoes"],
                        "qtd": row["quantidade"], "local": row["local"]
                    })
                enviados += 1
                sincronizados.append((row["obra_id"], row["codigo"]))
            except Exception:
                erros += 1
                continue

        if sincronizados:
            with engine_local.begin() as conn_local:
                for obra_id, codigo in sincronizados:
                    conn_local.execute(text("""
                        UPDATE inventario SET pendente_sync = 0 WHERE obra_id = :obra_id AND codigo = :codigo
                    """), {"obra_id": obra_id, "codigo": codigo})

        return {"status": "ok", "enviados": enviados, "erros": erros, "exclusoes": exclusoes_aplicadas}
    except Exception as e:
        return {"status": "erro", "mensagem": str(e)}


# ============================================================
# ESCRITA DE ITENS / LOTES
# ============================================================

def salvar_lote_banco(df, obra_id="default"):
    """Recebe um DataFrame ja limpo (src.transform.preparar_df_importacao) e
    grava no banco, item a item, decidindo novo/alterado/igual atraves de
    src.transform.classificar_item_importado."""
    try:
        engine = settings.get_engine_atual()
        total_excel = len(df)

        def _contar(conn):
            result = conn.execute(text("""
                SELECT COUNT(*) as total FROM inventario WHERE obra_id = :obra_id
            """), {"obra_id": obra_id})
            return result.fetchone()[0]

        total_banco = settings.execute_with_retry(_contar)
        if total_banco > 0 and total_banco == total_excel:
            return {"status": "carregar", "mensagem": f"{total_excel} itens ja carregados."}

        if total_banco == 0:
            def _inserir_tudo(conn):
                for _, row in df.iterrows():
                    conn.execute(text("""
                        INSERT INTO inventario 
                        (obra_id, codigo, descricao, status, data_auditoria, observacoes, quantidade, local)
                        VALUES (:obra_id, :codigo, :descricao, :status, :data_aud, :obs, :qtd, :local)
                        ON CONFLICT (obra_id, codigo) DO NOTHING
                    """), {
                        "obra_id": obra_id,
                        "codigo": str(row["Codigo do Bem"]),
                        "descricao": str(row["Descricao do Bem"]),
                        "status": str(row.get("Status", "Pendente")),
                        "data_aud": str(row.get("Data Auditoria", "")),
                        "obs": str(row.get("Observacoes", "")),
                        "qtd": str(row.get("Quantidade", "1")),
                        "local": str(row.get("Local", ""))
                    })
                return True
            settings.execute_with_retry(_inserir_tudo)
            return {"status": "sucesso", "novos": total_excel, "alterados": 0, "iguais": 0}

        def _buscar_existentes(conn):
            result = conn.execute(text("""
                SELECT codigo, descricao, status 
                FROM inventario 
                WHERE obra_id = :obra_id
            """), {"obra_id": obra_id})
            return result.mappings().all()

        existentes = settings.execute_with_retry(_buscar_existentes)
        existentes_dict = {str(item["codigo"]): dict(item) for item in existentes}
        novos = 0
        alterados = 0
        iguais = 0

        def _processar(conn):
            nonlocal novos, alterados, iguais
            is_sqlite = engine.dialect.name == "sqlite"
            campo_sync = ", pendente_sync = 1" if is_sqlite else ""
            for _, row in df.iterrows():
                codigo = str(row["Codigo do Bem"])
                descricao = str(row["Descricao do Bem"])
                status_importado = str(row.get("Status", "Pendente"))

                classificacao, status_a_manter = transform.classificar_item_importado(
                    codigo, descricao, status_importado, existentes_dict
                )

                if classificacao == "alterado":
                    conn.execute(text(f"""
                        UPDATE inventario 
                        SET descricao = :descricao, status = :status, updated_at = :updated_at{campo_sync}
                        WHERE obra_id = :obra_id AND codigo = :codigo
                    """), {"descricao": descricao, "status": status_a_manter, "obra_id": obra_id, "codigo": codigo,
                           "updated_at": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S")})
                    alterados += 1
                elif classificacao == "igual":
                    iguais += 1
                else:  # "novo"
                    conn.execute(text("""
                        INSERT INTO inventario 
                        (obra_id, codigo, descricao, status, data_auditoria, observacoes, quantidade, local)
                        VALUES (:obra_id, :codigo, :descricao, :status, :data_aud, :obs, :qtd, :local)
                    """), {
                        "obra_id": obra_id, "codigo": codigo, "descricao": descricao,
                        "status": status_importado,
                        "data_aud": str(row.get("Data Auditoria", "")),
                        "obs": str(row.get("Observacoes", "")),
                        "qtd": str(row.get("Quantidade", "1")),
                        "local": str(row.get("Local", ""))
                    })
                    novos += 1
            return True

        settings.execute_with_retry(_processar)
        if novos == 0 and alterados == 0:
            return {"status": "carregar", "mensagem": f"{total_excel} itens ja atualizados."}
        return {"status": "sucesso", "novos": novos, "alterados": alterados, "iguais": iguais}
    except Exception as e:
        st.error(f"Erro ao salvar lote: {e}")
        return {"status": "erro", "mensagem": str(e)}


def salvar_item_banco(codigo, descricao, status="Pendente", data_aud="", obs="", qtd="1", local="", obra_id="default"):
    """Insere ou atualiza um unico item do inventario (auditoria manual/OCR,
    cadastro de sobra ou cadastro sem patrimonio)."""
    try:
        engine = settings.get_engine_atual()

        def _salvar(conn):
            is_sqlite = engine.dialect.name == "sqlite"
            campo_sync = ", pendente_sync = 1" if is_sqlite else ""
            result = conn.execute(text("""
                SELECT id FROM inventario 
                WHERE obra_id = :obra_id AND codigo = :codigo
            """), {"obra_id": obra_id, "codigo": str(codigo)})
            existe = result.fetchone()
            if existe:
                conn.execute(text(f"""
                    UPDATE inventario 
                    SET status = :status, data_auditoria = :data_aud, observacoes = :obs, 
                        quantidade = :qtd, local = :local, updated_at = :updated_at{campo_sync}
                    WHERE obra_id = :obra_id AND codigo = :codigo
                """), {"status": status, "data_aud": data_aud, "obs": obs, "qtd": qtd, 
                       "local": local, "obra_id": obra_id, "codigo": str(codigo),
                       "updated_at": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S")})
            else:
                conn.execute(text("""
                    INSERT INTO inventario 
                    (obra_id, codigo, descricao, status, data_auditoria, observacoes, quantidade, local)
                    VALUES (:obra_id, :codigo, :descricao, :status, :data_aud, :obs, :qtd, :local)
                """), {"obra_id": obra_id, "codigo": str(codigo), "descricao": str(descricao),
                       "status": status, "data_aud": data_aud, "obs": obs, "qtd": qtd, "local": local})
            return True
        settings.execute_with_retry(_salvar)
        return True
    except Exception as e:
        st.error(f"Erro ao salvar item: {e}")
        return False


# ============================================================
# EXCLUSAO
# ============================================================

def deletar_obra_banco(obra_id):
    """Exclui todos os itens de uma obra. Se o banco ativo for o local
    (SQLite), registra um tombstone para replicar a exclusao na nuvem depois."""
    try:
        engine = settings.get_engine_atual()
        is_sqlite = engine.dialect.name == "sqlite"

        def _deletar(conn):
            conn.execute(text("DELETE FROM inventario WHERE obra_id = :obra_id"), {"obra_id": obra_id})
            return True
        settings.execute_with_retry(_deletar)
        if is_sqlite:
            _registrar_tombstone(engine, "obra", obra_id)
        return True
    except Exception as e:
        st.error(f"Erro ao deletar obra: {e}")
        return False


def deletar_tudo_banco():
    """Deleta TODOS os registros do banco (compativel com CockroachDB)."""
    try:
        engine = settings.get_engine_atual()
        is_sqlite = engine.dialect.name == "sqlite"

        def _deletar(conn):
            conn.execute(text("DELETE FROM inventario WHERE TRUE"))
            return True
        settings.execute_with_retry(_deletar)
        if is_sqlite:
            _registrar_tombstone(engine, "tudo")
        return True
    except Exception as e:
        st.error(f"Erro ao deletar tudo: {e}")
        return False


def limpar_tudo_app_e_banco():
    """Limpa TUDO: banco de dados, session_state, memoria do app."""
    sucesso_banco = deletar_tudo_banco()
    chaves_para_remover = []
    for chave in list(st.session_state.keys()):
        if chave not in ['_is_running_with_streamlit', 'previous_query_params']:
            chaves_para_remover.append(chave)
    for chave in chaves_para_remover:
        if chave in st.session_state:
            del st.session_state[chave]
    st.session_state.obra_id = "obra_001"
    st.session_state.db = pd.DataFrame(columns=settings.COLUNAS_INVENTARIO)
    st.session_state.codigo_ocr = ""
    st.session_state.arquivo_processado = False
    return sucesso_banco


# ============================================================
# EXPORTACAO
# ============================================================

def exportar_excel(df):
    """Exporta o DataFrame do inventario para um arquivo Excel em memoria
    (bytes), pronto para download."""
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Inventario")
    output.seek(0)
    return output


# ============================================================
# GERACAO DOS ASSETS DO PWA (ICONES, MANIFEST, SERVICE WORKER)
# ============================================================

def _gerar_icone_png(size: int) -> Image.Image:
    """Redesenha o ICONE_SVG como PNG real (prancheta + checklist + selo)."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    s = size / 512.0
    d = ImageDraw.Draw(img)

    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(100 * s), fill=(30, 41, 59, 255))

    cx, cy, r = 256 * s, 256 * s, 170 * s
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([cx - r, cy - r, cx + r, cy + r], fill=(59, 130, 246, 60))
    img = Image.alpha_composite(img, glow)
    d = ImageDraw.Draw(img)

    d.rounded_rectangle([140 * s, 110 * s, 372 * s, 420 * s], radius=int(24 * s), fill=(241, 245, 249, 255))

    clip_w, clip_h = 100 * s, 46 * s
    d.rounded_rectangle(
        [256 * s - clip_w / 2, 110 * s - clip_h / 2, 256 * s + clip_w / 2, 110 * s + clip_h / 2],
        radius=int(12 * s), fill=(59, 130, 246, 255),
    )

    for y1, x1, x2 in ((190, 180, 332), (250, 180, 300), (310, 180, 332)):
        d.line([(x1 * s, y1 * s), (x2 * s, y1 * s)], fill=(100, 116, 139, 255), width=max(2, int(14 * s)))
        box = [155 * s, y1 * s - 10 * s, 155 * s + 20 * s, y1 * s + 10 * s]
        d.rounded_rectangle(box, radius=int(4 * s), outline=(148, 163, 184, 255), width=max(1, int(4 * s)))

    badge_r = 70 * s
    bx, by = 372 * s, 380 * s
    d.ellipse([bx - badge_r, by - badge_r, bx + badge_r, by + badge_r], fill=(16, 185, 129, 255))
    check_pts = [(bx - 30 * s, by), (bx - 8 * s, by + 26 * s), (bx + 35 * s, by - 30 * s)]
    d.line(check_pts, fill=(255, 255, 255, 255), width=max(2, int(14 * s)), joint="curve")

    return img


def gerar_assets_pwa():
    """Gera (grava em disco) os icones PNG, o manifest.json e o service
    worker do PWA em settings.STATIC_DIR. Idempotente: pode ser chamado a
    cada rerun do Streamlit sem problema (sobrescreve os mesmos arquivos)."""
    settings.STATIC_DIR.mkdir(exist_ok=True)

    for _size in settings.PWA_ICON_SIZES:
        _gerar_icone_png(_size).save(settings.STATIC_DIR / f"icon-{_size}.png")

    (settings.STATIC_DIR / "manifest.json").write_text(
        json.dumps(settings.MANIFEST_TEMPLATE), encoding="utf-8"
    )
    (settings.STATIC_DIR / "sw.js").write_text(
        settings.SERVICE_WORKER_JS, encoding="utf-8"
    )
