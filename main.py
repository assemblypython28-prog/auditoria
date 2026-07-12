"""
main.py
============================================================
Ponto de entrada do Sistema de Auditoria de Ativos.

Importa as funções de config/settings.py, src/extract.py,
src/transform.py e src/load.py e orquestra o pipeline de ponta a ponta:
1. inicializa a conexão com o banco (extract.inicializar_conexao) e
   registra o engine ativo em config.settings;
2. gera os assets do PWA e configura a página (load + UI);
3. inicializa o estado de sessão multi-obra;
4. renderiza a interface (sidebar de importação/exportação/exclusão e as
   abas de Scanner/OCR, Lista Completa, Dashboard e Sobre), chamando
   extract/transform/load conforme cada ação do usuário.
"""
import base64
import os
import time

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from PIL import Image

from config import settings
from src import extract
from src import load
from src import transform

# ============================================================
# 1. CONEXAO COM O BANCO
# ============================================================
engine, erro_engine, MODO_OFFLINE = extract.inicializar_conexao()
settings.set_engine_atual(
    engine, modo_offline=MODO_OFFLINE, erro=erro_engine, aviso_pool=st.session_state.get("aviso_pool")
)
AVISO_POOL = st.session_state.get("aviso_pool")

# ============================================================
# 2. ICONE / PWA / CONFIGURACAO DA PAGINA
# ============================================================
img_base64 = base64.b64encode(settings.ICONE_SVG.encode()).decode()
data_url = f"data:image/svg+xml;base64,{img_base64}"

# Gera os icones PNG reais, manifest.json e service worker (necessarios
# para o Chrome/Android oferecerem "Instalar App" - SVG dentro do manifest
# nao e bem aceito).
load.gerar_assets_pwa()

st.set_page_config(page_title=settings.APP_PAGE_TITLE, page_icon=data_url, layout="wide")

# Injeta favicon + apple-touch-icon + manifest no <head> real da pagina
# (um <head> dentro de st.markdown nao funciona - o navegador descarta
# tags de <head> quando aparecem dentro do <body>).
components.html(f"""
<script>
    const head = window.parent.document.head;

    function setLink(rel, href, sizes) {{
        let link = head.querySelector(`link[rel="${{rel}}"]${{sizes ? `[sizes="${{sizes}}"]` : ''}}`);
        if (!link) {{
            link = window.parent.document.createElement('link');
            link.rel = rel;
            if (sizes) link.sizes = sizes;
            head.appendChild(link);
        }}
        link.href = href;
    }}

    function setMeta(name, content) {{
        let meta = head.querySelector(`meta[name="${{name}}"]`);
        if (!meta) {{
            meta = window.parent.document.createElement('meta');
            meta.name = name;
            head.appendChild(meta);
        }}
        meta.content = content;
    }}

    setLink('icon', '{data_url}');
    setLink('shortcut icon', '{data_url}');
    setLink('apple-touch-icon', '{data_url}');
    setLink('manifest', 'app/static/manifest.json');
    setMeta('apple-mobile-web-app-capable', 'yes');
    setMeta('mobile-web-app-capable', 'yes');
    setMeta('apple-mobile-web-app-status-bar-style', 'black-translucent');

    if ('serviceWorker' in window.parent.navigator) {{
        window.parent.navigator.serviceWorker.register('app/static/sw.js').catch(() => {{}});
    }}
</script>
""", height=0, width=0)

# Botao de instalacao do app (PWA).
# Android/Chrome: 1 clique ja mostra a confirmacao nativa de instalacao.
# iOS/Safari: a Apple nao expoe API para instalar programaticamente -
# mostramos instrucoes claras nesse caso (nao ha como automatizar).
components.html(f"""
<div id="pwa-btn-wrap" style="display:none; margin: 4px 0 12px 0;">
    <button id="pwa-install-btn" style="
        background:#3B82F6; color:white; border:none; border-radius:8px;
        padding:10px 18px; font-family:'Inter', sans-serif; font-weight:600;
        font-size:14px; cursor:pointer; display:inline-flex; align-items:center; gap:8px;">
        📲 Instalar App
    </button>
    <div id="pwa-ios-instrucoes" style="
        display:none; margin-top:10px; background:#EFF6FF; border:1px solid #BFDBFE;
        border-radius:8px; padding:12px; font-family:'Inter', sans-serif; font-size:13px; color:#1E3A8A;">
        Para instalar no iPhone: toque no ícone de <b>Compartilhar</b>
        <span style="font-size:16px;">⬆️</span> na barra do Safari e depois em
        <b>"Adicionar à Tela de Início"</b>.
    </div>
</div>
<script>
(function() {{
    const topWindow = window.parent;
    const btnWrap = document.getElementById('pwa-btn-wrap');
    const btn = document.getElementById('pwa-install-btn');
    const iosBox = document.getElementById('pwa-ios-instrucoes');
    let deferredPrompt = null;

    const isIOS = /iphone|ipad|ipod/i.test(topWindow.navigator.userAgent);

    topWindow.addEventListener('beforeinstallprompt', (e) => {{
        e.preventDefault();
        deferredPrompt = e;
        btnWrap.style.display = 'block';
    }});

    if (isIOS) {{
        btnWrap.style.display = 'block';
        btn.textContent = '📲 Instalar App (iPhone)';
    }}

    btn.addEventListener('click', async () => {{
        if (deferredPrompt) {{
            deferredPrompt.prompt();
            await deferredPrompt.userChoice;
            deferredPrompt = null;
            btnWrap.style.display = 'none';
        }} else if (isIOS) {{
            iosBox.style.display = iosBox.style.display === 'none' ? 'block' : 'none';
        }}
    }});

    topWindow.addEventListener('appinstalled', () => {{
        btnWrap.style.display = 'none';
    }});
}})();
</script>
""", height=110)

st.markdown(settings.CSS_STYLES, unsafe_allow_html=True)

# ============================================================
# 3. VERIFICACAO INICIAL DO BANCO
# ============================================================
if engine is None:
    st.error(f"❌ Nao foi possivel iniciar nenhum banco de dados (nem CockroachDB, nem local): {erro_engine}")
    st.stop()

with st.spinner("🔌 Conectando..."):
    if not extract.test_connection(engine):
        st.error("❌ Nao foi possivel conectar ao banco de dados!")
        st.stop()
    if not load.criar_tabela_inventario(engine):
        st.error("❌ Erro ao verificar tabela 'inventario'")
        st.stop()

if MODO_OFFLINE:
    pendentes_local = extract.contar_pendentes_sync(engine) if engine is not None else 0
    st.markdown(
        '<div class="warning-box">⚠️ <strong>Modo Local (sem internet)</strong> — os dados estao sendo salvos '
        f'no seu computador em <code>{settings.LOCAL_DB_PATH}</code> ({pendentes_local} item(ns) aguardando envio). '
        'Assim que a internet/banco em nuvem voltar, o app detecta automaticamente e envia esses dados '
        'para a nuvem.</div>',
        unsafe_allow_html=True
    )
else:
    sync_info = st.session_state.get("ultimo_sync_info")
    if sync_info and sync_info.get("status") == "ok" and (sync_info.get("enviados", 0) > 0 or sync_info.get("exclusoes", 0) > 0):
        partes = []
        if sync_info.get("enviados", 0) > 0:
            partes.append(f"{sync_info['enviados']} item(ns) salvos offline")
        if sync_info.get("exclusoes", 0) > 0:
            partes.append(f"{sync_info['exclusoes']} exclusao(oes)")
        msg = f"☁️ Conexao com a nuvem restabelecida! {' e '.join(partes)} sincronizado(s)."
        if sync_info.get("erros", 0) > 0:
            msg += f" ({sync_info['erros']} falharam e serao tentados novamente)."
        st.success(msg)
        st.session_state.ultimo_sync_info = None
    elif sync_info and sync_info.get("status") == "erro":
        st.warning(f"⚠️ Conexao com a nuvem restabelecida, mas houve erro ao sincronizar dados locais: {sync_info.get('mensagem', '')}")
        st.session_state.ultimo_sync_info = None

if AVISO_POOL:
    st.markdown(f'<div class="warning-box">{AVISO_POOL}</div>', unsafe_allow_html=True)

# ============================================================
# 4. INICIALIZACAO MULTISESSAO / MULTIOBRA
# ============================================================
if "obra_id" not in st.session_state:
    st.session_state.obra_id = "obra_001"

obra_id_atual = st.session_state.obra_id
db_key = f"db_{obra_id_atual}"

if db_key not in st.session_state:
    st.session_state[db_key] = extract.carregar_do_banco(obra_id_atual)

if "codigo_ocr" not in st.session_state:
    st.session_state.codigo_ocr = ""

if "busca_ativo" not in st.session_state:
    st.session_state.busca_ativo = st.session_state.codigo_ocr

if "arquivo_processado" not in st.session_state:
    st.session_state.arquivo_processado = False

if "arquivos_processados" not in st.session_state:
    st.session_state.arquivos_processados = set()

if "confirmar_excluir_obra" not in st.session_state:
    st.session_state.confirmar_excluir_obra = False

if "confirmar_excluir_tudo" not in st.session_state:
    st.session_state.confirmar_excluir_tudo = False

# ============================================================
# 5. INTERFACE PRINCIPAL
# ============================================================
st.markdown('<h1 style="color: #0F172A; margin-bottom: 8px;">Auditoria de Ativos</h1>', unsafe_allow_html=True)
st.markdown('<p style="color: #64748B; margin-bottom: 24px;">Sistema de auditoria com OCR</p>', unsafe_allow_html=True)

with st.sidebar:
    st.markdown("### Identificacao da Obra")
    obras_existentes = extract.listar_obras_banco()

    obra_input = st.text_input("ID da Obra:", value=obra_id_atual, key="obra_input_field", help="Use um ID unico para cada obra")

    if obras_existentes:
        obra_selecionada = st.selectbox("Ou selecione obra existente:", [""] + obras_existentes, key="obra_select")
        if obra_selecionada:
            obra_input = obra_selecionada

    if obra_input != obra_id_atual:
        st.session_state.obra_id = obra_input
        novo_db_key = f"db_{obra_input}"
        if novo_db_key not in st.session_state:
            st.session_state[novo_db_key] = extract.carregar_do_banco(obra_input)
        st.session_state.codigo_ocr = ""
        st.session_state.busca_ativo = ""
        st.rerun()

    st.markdown("---")
    st.markdown("### Importar Excel")
    arquivo = st.file_uploader("Selecionar ficheiro", type=["xlsx", "xls"], key=f"excel_uploader_{obra_id_atual}")

    if arquivo is not None:
        try:
            # Verificar se arquivo ja foi processado (anti-duplicado)
            arquivo_bytes = arquivo.getvalue()
            arquivo_hash = extract.calcular_hash_arquivo(arquivo_bytes)

            if arquivo_hash in st.session_state.arquivos_processados:
                st.warning("⚠️ Este arquivo ja foi importado anteriormente! Selecione outro arquivo.")
            else:
                with st.spinner("Lendo Excel..."):
                    df_raw = extract.ler_excel_upload(arquivo_bytes)
                    df_clean = transform.limpar_excel(df_raw)

                if df_clean.empty:
                    st.error("Nenhum item valido encontrado no Excel.")
                else:
                    df_clean = transform.preparar_df_importacao(df_clean)
                    total = len(df_clean)
                    status_text = st.empty()
                    status_text.text(f"Verificando {total} itens...")
                    resultado = load.salvar_lote_banco(df_clean, obra_id_atual)
                    status_text.empty()

                    if resultado == False:
                        st.error("Erro ao importar. Tente novamente.")
                    elif isinstance(resultado, dict) and resultado.get("status") == "erro":
                        st.error(f"❌ {resultado['mensagem']}")
                    elif isinstance(resultado, dict) and resultado.get("status") == "carregar":
                        st.session_state[db_key] = extract.carregar_do_banco(obra_id_atual)
                        st.success(f"📋 {resultado['mensagem']}")
                        st.session_state.arquivos_processados.add(arquivo_hash)
                    elif isinstance(resultado, dict) and resultado.get("status") == "sucesso":
                        st.session_state[db_key] = extract.carregar_do_banco(obra_id_atual)
                        msg = f"✅ Importacao concluida em '{obra_id_atual}':"
                        if resultado['novos'] > 0:
                            msg += f" **{resultado['novos']} novos**"
                        if resultado['alterados'] > 0:
                            msg += f" **{resultado['alterados']} atualizados**"
                        if resultado['iguais'] > 0:
                            msg += f" | {resultado['iguais']} sem alteracao"
                        st.success(msg)
                        st.session_state.arquivos_processados.add(arquivo_hash)
                    else:
                        st.session_state[db_key] = extract.carregar_do_banco(obra_id_atual)
                        st.success(f"✅ {total} itens processados em '{obra_id_atual}'")
                        st.session_state.arquivos_processados.add(arquivo_hash)
        except Exception as e:
            st.error(f"Erro ao importar: {e}")

    st.markdown("---")
    st.markdown("### Exportar Excel")
    df_export = st.session_state.get(db_key, pd.DataFrame())
    if df_export.empty:
        df_export = extract.carregar_do_banco(obra_id_atual)
        st.session_state[db_key] = df_export

    if not df_export.empty:
        try:
            excel_bytes = load.exportar_excel(df_export)
            timestamp = pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')
            st.download_button(
                label="Baixar Inventario", 
                data=excel_bytes, 
                file_name=f"inventario_{obra_id_atual}_{timestamp}.xlsx", 
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key=f"export_btn_{obra_id_atual}"
            )
        except Exception as e:
            st.error(f"Erro ao exportar: {e}")
    else:
        st.info("Nenhum dado para exportar")

    st.markdown("---")
    st.markdown("### Zona de Perigo")

    if st.button("Limpar Tela da Obra", type="secondary", key="limpar_tela"):
        st.session_state[db_key] = pd.DataFrame(columns=settings.COLUNAS_INVENTARIO)
        st.success(f"Tela da obra '{obra_id_atual}' limpa!")
        time.sleep(1)
        st.rerun()

    st.markdown("<br>", unsafe_allow_html=True)

    with st.expander("⚠️ Excluir Obra do Banco", expanded=False):
        st.warning(f"Isso vai APAGAR permanentemente todos os dados da obra '{obra_id_atual}'!")
        if not st.session_state.confirmar_excluir_obra:
            if st.button("EXCLUIR OBRA", type="primary", key="btn_excluir_obra_1"):
                st.session_state.confirmar_excluir_obra = True
                st.rerun()
        else:
            st.error("⚠️ CONFIRME NOVAMENTE PARA EXCLUIR")
            col1, col2 = st.columns(2)
            with col1:
                if st.button("✅ SIM, EXCLUIR", type="primary", key="btn_excluir_obra_2"):
                    sucesso = load.deletar_obra_banco(obra_id_atual)
                    if sucesso:
                        if db_key in st.session_state:
                            st.session_state[db_key] = pd.DataFrame(columns=settings.COLUNAS_INVENTARIO)
                        st.session_state.confirmar_excluir_obra = False
                        st.success(f"✅ Obra '{obra_id_atual}' excluida!")
                        time.sleep(1)
                        st.rerun()
                    else:
                        st.error("Erro ao excluir obra.")
                        st.session_state.confirmar_excluir_obra = False
            with col2:
                if st.button("❌ CANCELAR", type="secondary", key="btn_cancelar_obra"):
                    st.session_state.confirmar_excluir_obra = False
                    st.rerun()

    st.markdown("<br>", unsafe_allow_html=True)

    with st.expander("🚨 EXCLUIR TUDO (App + Banco)", expanded=False):
        st.error("⚠️ ATENCAO: Isso vai APAGAR TODOS os dados de TODAS as obras do BANCO e da MEMORIA do app!")
        if not st.session_state.confirmar_excluir_tudo:
            if st.button("🚨 APAGAR TUDO", type="primary", key="btn_excluir_tudo_1"):
                st.session_state.confirmar_excluir_tudo = True
                st.rerun()
        else:
            st.error("⚠️⚠️ CONFIRME NOVAMENTE - ESTA ACAO NAO PODE SER DESFEITA")
            col1, col2 = st.columns(2)
            with col1:
                if st.button("✅ SIM, APAGAR TUDO", type="primary", key="btn_excluir_tudo_2"):
                    try:
                        sucesso = load.limpar_tudo_app_e_banco()
                        if sucesso:
                            st.session_state.confirmar_excluir_tudo = False
                            st.success("🗑️ TODOS os dados foram excluidos do banco e da memoria!")
                            time.sleep(1)
                            st.rerun()
                        else:
                            st.error("Erro ao excluir do banco. Memoria limpa.")
                            st.session_state.confirmar_excluir_tudo = False
                    except Exception as e:
                        st.error(f"Erro: {e}")
                        st.session_state.confirmar_excluir_tudo = False
            with col2:
                if st.button("❌ CANCELAR", type="secondary", key="btn_cancelar_tudo"):
                    st.session_state.confirmar_excluir_tudo = False
                    st.rerun()

    st.markdown("---")
    st.markdown("**Resumo**")
    df_stats = st.session_state.get(db_key, pd.DataFrame())
    if df_stats.empty:
        df_stats = extract.carregar_do_banco(obra_id_atual)
        st.session_state[db_key] = df_stats
    total = len(df_stats)
    auditados = len(df_stats[df_stats["Status"] == "Auditado"]) if not df_stats.empty else 0
    st.metric("Total", total)
    st.metric("Auditados", auditados)
    if total > 0:
        st.progress(auditados / total, text=f"{auditados}/{total}")

# ============================================================
# 6. AREA PRINCIPAL
# ============================================================
df_atual = st.session_state.get(db_key, pd.DataFrame())
if df_atual.empty:
    df_atual = extract.carregar_do_banco(obra_id_atual)
    st.session_state[db_key] = df_atual

if df_atual.empty:
    st.warning("Nenhum inventario carregado. Importe um Excel ou selecione uma obra existente.")
    st.info("""
    Como usar:
    1. Digite um ID de obra (ex: obra_001)
    2. Importe o Excel pela barra lateral
    3. Use a aba "Scanner e OCR" para auditar com foto
    4. Os dados sao salvos automaticamente no CockroachDB
    """)
else:
    tab1, tab2, tab3, tab_sobre = st.tabs(["Scanner e OCR", "Lista Completa", "Dashboard", "Sobre"])

    with tab1:
        st.markdown("### Captura da Etiqueta com OCR")
        if not extract.EASYOCR_DISPONIVEL:
            st.warning("OCR nao disponivel. Verifique se 'easyocr' esta em requirements.txt.")
        else:
            st.info("Dica: Aponte a camera para a etiqueta e tire a foto.")

        foto = st.camera_input("Aponte a camera para a etiqueta e clique em 'Take Photo'")
        codigo_detectado = None

        if foto is not None:
            col1, col2 = st.columns([1, 1])
            with col1:
                st.image(foto, caption="Foto capturada", use_container_width=True)
            with col2:
                if extract.EASYOCR_DISPONIVEL:
                    with st.spinner("Analisando imagem com OCR..."):
                        img = Image.open(foto)
                        texto_ocr = extract.executar_ocr(img)
                        if texto_ocr:
                            st.markdown("**Texto detectado:**")
                            st.code(texto_ocr)
                            codigo_detectado = transform.extrair_codigo_ocr(texto_ocr)
                            if codigo_detectado:
                                st.markdown(f'<div class="ocr-box"><h4>Codigo Detectado: <code>{codigo_detectado}</code></h4></div>', unsafe_allow_html=True)
                                st.session_state.codigo_ocr = codigo_detectado
                                st.session_state.busca_ativo = codigo_detectado
                            else:
                                st.markdown('<div class="warning-box"><h4>Codigo nao reconhecido</h4></div>', unsafe_allow_html=True)
                        else:
                            st.warning("Nenhum texto detectado.")
                else:
                    st.info("OCR desabilitado.")

        st.markdown("---")
        st.markdown("### Confirmar ou Digitar Codigo Manualmente")
        if st.session_state.get("limpar_busca_ativo", False):
            # Tem que limpar o valor do widget ANTES dele ser instanciado nesta
            # execucao - o Streamlit nao permite alterar st.session_state de um
            # widget depois que ele ja foi criado na mesma execucao do script.
            st.session_state.busca_ativo = ""
            st.session_state.limpar_busca_ativo = False
        busca = st.text_input("Numero do Ativo:", placeholder="Ex: 00000333 ou 333", key="busca_ativo")
        col_btn1, col_btn2 = st.columns(2)
        with col_btn1:
            if st.button("Limpar OCR e Tentar Novamente", key="limpar_ocr"):
                st.session_state.codigo_ocr = ""
                st.session_state.limpar_busca_ativo = True
                st.rerun()

        if busca:
            alvo = transform.normalizar(busca)
            item = df_atual[df_atual["Codigo do Bem"].astype(str).apply(transform.normalizar) == alvo]
            if not item.empty:
                idx = item.index[0]
                status_atual = item.at[idx, "Status"]
                descricao = item.at[idx, "Descricao do Bem"]
                codigo_completo = item.at[idx, "Codigo do Bem"]
                cor_status = "#10B981" if status_atual == "Auditado" else "#F59E0B"
                st.markdown(f'<div class="success-box"><h4>Item Encontrado</h4><p><strong>Codigo:</strong> {codigo_completo}</p><p><strong>Descricao:</strong> {descricao}</p><p><strong>Status:</strong> <span style="color: {cor_status}; font-weight: bold;">{status_atual}</span></p></div>', unsafe_allow_html=True)
                if status_atual == "Auditado":
                    st.info("Este item ja foi auditado!")
                    st.write(f"Data: {item.at[idx, 'Data Auditoria']}")
                    if item.at[idx, "Observacoes"]:
                        st.write(f"Obs: {item.at[idx, 'Observacoes']}")
                else:
                    obs = st.text_area("Observacoes (opcional):", placeholder="Ex: Bom estado...", height=80, key="obs_auditoria")
                    if st.button("CONFIRMAR AUDITORIA", type="primary", key="btn_auditoria"):
                        data_agora = pd.Timestamp.now().strftime("%d/%m/%Y %H:%M")
                        sucesso = load.salvar_item_banco(codigo_completo, descricao, "Auditado", data_agora, obs, "1", "", obra_id_atual)
                        if sucesso:
                            st.session_state[db_key].at[idx, "Status"] = "Auditado"
                            st.session_state[db_key].at[idx, "Data Auditoria"] = data_agora
                            st.session_state[db_key].at[idx, "Observacoes"] = obs
                            st.balloons()
                            st.success(f'"{descricao}" auditado com sucesso!')
                            st.session_state.codigo_ocr = ""
                            st.session_state.limpar_busca_ativo = True
                            time.sleep(1.5)
                            st.rerun()
            else:
                st.markdown('<div class="error-box"><h4>Item Nao Encontrado</h4></div>', unsafe_allow_html=True)
                with st.expander("Cadastrar como Sobra"):
                    desc_sobra = st.text_input("Descricao da Sobra:", placeholder="Ex: Computador Dell", key="desc_sobra")
                    obs_sobra = st.text_area("Observacoes:", placeholder="Ex: Encontrado no escritorio...", height=60, key="obs_sobra")
                    if st.button("Salvar como Sobra", key="btn_sobra"):
                        if desc_sobra:
                            # BLOQUEIO ANTI-DUPLICADO: verificar se codigo ja existe
                            if extract.verificar_item_existe(busca, obra_id_atual):
                                st.error(f"⚠️ O codigo '{busca}' ja existe nesta obra! Nao e possivel cadastrar duplicado.")
                            else:
                                data_agora = pd.Timestamp.now().strftime("%d/%m/%Y %H:%M")
                                load.salvar_item_banco(busca, f"[SOBRA] {desc_sobra}", "Auditado", data_agora, obs_sobra, "1", "", obra_id_atual)
                                st.session_state[db_key] = extract.carregar_do_banco(obra_id_atual)
                                st.success("Sobra cadastrada!")
                                st.session_state.codigo_ocr = ""
                                st.session_state.limpar_busca_ativo = True
                                time.sleep(1)
                                st.rerun()
                        else:
                            st.warning("Digite uma descricao.")

        st.markdown("---")
        st.markdown("### Cadastrar Item Sem Patrimonio")
        st.markdown('<div class="sem-pat-box"><p>Cadastre itens <strong>sem etiqueta de patrimonio</strong>.</p></div>', unsafe_allow_html=True)

        with st.form("form_sem_patrimonio"):
            col_sp1, col_sp2 = st.columns(2)
            with col_sp1:
                desc_sem_pat = st.text_input("Descricao do Item:", placeholder="Ex: Mesa de escritorio...")
            with col_sp2:
                qtd_sem_pat = st.number_input("Quantidade:", min_value=1, value=1, step=1)
            local_sem_pat = st.text_input("Local / Setor:", placeholder="Ex: Escritorio 3...")
            obs_sem_pat = st.text_area("Observacoes:", placeholder="Ex: Item novo...", height=60)

            submitted = st.form_submit_button("CADASTRAR ITEM SEM PATRIMONIO", type="primary")
            if submitted:
                if desc_sem_pat and local_sem_pat:
                    descricao_final = f"[SEM PATRIMONIO] {desc_sem_pat}"
                    # BLOQUEIO ANTI-DUPLICADO: verificar se descricao ja existe
                    if extract.verificar_descricao_existe(descricao_final, obra_id_atual):
                        st.error(f"⚠️ Ja existe um item com a descricao '{desc_sem_pat}' nesta obra! Nao e possivel cadastrar duplicado.")
                    else:
                        data_agora = pd.Timestamp.now().strftime("%d/%m/%Y %H:%M")
                        codigo_gerado = f"SEM_PAT_{pd.Timestamp.now().strftime('%Y%m%d%H%M%S')}_{os.urandom(2).hex().upper()}"
                        sucesso = load.salvar_item_banco(
                            codigo_gerado, descricao_final,
                            "Auditado", data_agora, obs_sem_pat,
                            str(int(qtd_sem_pat)), local_sem_pat, obra_id_atual
                        )
                        if sucesso:
                            st.session_state[db_key] = extract.carregar_do_banco(obra_id_atual)
                            st.balloons()
                            st.success(f'Item cadastrado!')
                            time.sleep(1.5)
                            st.rerun()
                else:
                    st.warning("Preencha Descricao e Local.")

    with tab2:
        st.markdown("### Inventario Completo")
        df_lista = st.session_state.get(db_key, pd.DataFrame())
        if df_lista.empty:
            df_lista = extract.carregar_do_banco(obra_id_atual)
            st.session_state[db_key] = df_lista

        col_f1, col_f2 = st.columns(2)
        with col_f1:
            filtro_status = st.selectbox("Filtrar por Status:", ["Todos", "Pendente", "Auditado", "Sobra", "Sem Patrimonio"], key="filtro_status")
        with col_f2:
            busca_texto = st.text_input("Buscar:", placeholder="Digite para filtrar...", key="busca_lista")
        df_filtrado = df_lista.copy()
        is_sobra = df_filtrado["Descricao do Bem"].astype(str).str.contains("SOBRA", na=False)
        is_sem_pat = df_filtrado["Descricao do Bem"].astype(str).str.contains("SEM PATRIMONIO", na=False)
        if filtro_status != "Todos":
            if filtro_status == "Sobra":
                df_filtrado = df_filtrado[is_sobra]
            elif filtro_status == "Sem Patrimonio":
                df_filtrado = df_filtrado[is_sem_pat]
            elif filtro_status == "Pendente":
                # Pendente real: nunca inclui Sobra/Sem Patrimonio (esses sempre entram como "Auditado")
                df_filtrado = df_filtrado[(df_filtrado["Status"] == "Pendente") & (~is_sobra) & (~is_sem_pat)]
            elif filtro_status == "Auditado":
                # Auditado real: exclui Sobra/Sem Patrimonio, que tem categoria propria no filtro
                df_filtrado = df_filtrado[(df_filtrado["Status"] == "Auditado") & (~is_sobra) & (~is_sem_pat)]
            else:
                df_filtrado = df_filtrado[df_filtrado["Status"] == filtro_status]
        if busca_texto:
            df_filtrado = df_filtrado[df_filtrado["Descricao do Bem"].str.contains(busca_texto, case=False, na=False)]
        st.dataframe(df_filtrado, use_container_width=True, height=500)
        st.caption(f"Mostrando {len(df_filtrado)} de {len(df_lista)} itens")

    with tab3:
        st.markdown("### Dashboard da Auditoria")
        df_dash = st.session_state.get(db_key, pd.DataFrame())
        if df_dash.empty:
            df_dash = extract.carregar_do_banco(obra_id_atual)
            st.session_state[db_key] = df_dash

        total = len(df_dash)
        if total == 0:
            st.info("Importe dados para ver o dashboard.")
        else:
            col1, col2, col3, col4, col5 = st.columns(5)
            auditados = len(df_dash[df_dash["Status"] == "Auditado"])
            pendentes = len(df_dash[df_dash["Status"] == "Pendente"])
            sobras = len(df_dash[df_dash["Descricao do Bem"].astype(str).str.contains("SOBRA", na=False)])
            sem_pat = len(df_dash[df_dash["Descricao do Bem"].astype(str).str.contains("SEM PATRIMONIO", na=False)])
            with col1:
                st.metric("Total", total)
            with col2:
                st.metric("Auditados", auditados, f"{auditados/total*100:.1f}%")
            with col3:
                st.metric("Pendentes", pendentes, f"-{pendentes/total*100:.1f}%")
            with col4:
                st.metric("Sobras", sobras)
            with col5:
                st.metric("Sem Patrimonio", sem_pat)
            st.markdown("---")
            st.markdown("#### Progresso")
            progresso = auditados / total
            st.progress(progresso, text=f"{auditados}/{total} ({progresso*100:.1f}%)")
            st.markdown("---")
            st.markdown("#### Distribuicao por Status")
            st.bar_chart(df_dash["Status"].value_counts())
            st.markdown("---")
            st.markdown("#### Ultimos Auditados")
            ultimos = df_dash[df_dash["Status"] == "Auditado"].tail(5)
            if not ultimos.empty:
                st.dataframe(ultimos[["Codigo do Bem", "Descricao do Bem", "Data Auditoria", "Observacoes", "Quantidade", "Local"]], use_container_width=True)
            else:
                st.info("Nenhum item auditado.")

    with tab_sobre:
        st.markdown("### Sobre o Sistema")
        st.markdown("""
        <div style="background: linear-gradient(135deg, #0F172A 0%, #1E293B 100%); border-radius: 16px; padding: 32px; color: white; margin-bottom: 24px;">
            <h2 style="color: #38BDF8; margin-top: 0;">Sistema de Auditoria de Ativos</h2>
            <p style="font-size: 16px; line-height: 1.6; color: #CBD5E1;">
                Sistema completo com OCR.
            </p>
        </div>
        """, unsafe_allow_html=True)

        col_about1, col_about2 = st.columns(2)
        with col_about1:
            st.markdown("""
            <div style="background: #F1F5F9; border-radius: 12px; padding: 20px; border-left: 4px solid #3B82F6;">
                <h4 style="color: #1E293B; margin-top: 0;">🚀 Funcionalidades</h4>
                <ul style="color: #475569; line-height: 1.8;">
                    <li>Scanner OCR para leitura automatica</li>
                    <li>Importacao de Excel</li>
                    <li>Cadastro sem patrimonio</li>
                    <li>Cadastro de sobras</li>
                    <li>Dashboard em tempo real</li>
                    <li>Exportacao Excel</li>
                    <li>ACID Transactions (CockroachDB)</li>
                    <li>Sem conflitos multi-usuario</li>
                    <li>Auto-criacao de tabela</li>
                </ul>
            </div>
            """, unsafe_allow_html=True)

        st.markdown("---")
        st.markdown("""
        <div style="background: #ECFDF5; border-radius: 12px; padding: 24px; border: 2px solid #10B981; text-align: center;">
            <h3 style="color: #065F46; margin-top: 0;">👨‍💻 Desenvolvedor</h3>
            <p style="font-size: 20px; color: #047857; font-weight: 700; margin: 8px 0;">
                Robespierre Santana Silva
            </p>
            <p style="font-size: 16px; color: #059669; font-weight: 600; margin: 4px 0;">
                Desenvolvedor de Solucoes de Dados Logisticos
            </p>
        </div>
        """, unsafe_allow_html=True)

st.markdown("---")
st.caption("Sistema de Auditoria de Ativos")
