# Auditoria de Ativos - app mobile (Flutter)

App de coleta em campo, **offline-first**, que conversa com a API em `../api`.

## Rodar

```bash
cd mobile
flutter create . --org br.com.suaempresa --project-name auditoria_ativos   # gera android/ e ios/ (uma vez)
flutter pub get
flutter run --dart-define=API_URL=http://10.0.2.2:8000     # emulador Android -> API na sua maquina
```

API local: na raiz do repo, `pip install -r requirements-api.txt` e `uvicorn api.main:app --host 0.0.0.0 --reload`.

### Ajustes de plataforma (depois do `flutter create`)

* **Android** `android/app/src/main/AndroidManifest.xml`
  * dentro de `<manifest>`: `<uses-permission android:name="android.permission.CAMERA"/>` e `<uses-permission android:name="android.permission.INTERNET"/>`
  * so para desenvolvimento com `http://`: `android:usesCleartextTraffic="true"` na tag `<application>` (em producao use HTTPS)
  * `android/app/build.gradle`: `minSdkVersion 23`
* **iOS** `ios/Runner/Info.plist`: `NSCameraUsageDescription` = "Usamos a camera para ler as etiquetas dos bens."
* Producao: `flutter build apk --release --dart-define=API_URL=https://api.seudominio.com.br`

## Como funciona o offline

1. Toda leitura/cadastro grava **primeiro no aparelho** (SQLite) e entra numa fila.
2. A fila e enviada em lote (`POST /obras/{id}/auditorias/lote`, idempotente) assim que houver internet — ao abrir a obra, a cada 30 s e no botao de sincronizar.
3. Depois do envio o app baixa a versao atual do servidor; o que ainda nao subiu continua aparecendo na tela.
4. O aparelho mostra sempre o estado real: faixa "Sem conexao / enviando / inventario fechado" e contador de pendencias.
5. No logout os dados do aparelho sao apagados (ele pode ser compartilhado); o app avisa se ha leituras nao enviadas.

## Principios de UX aplicados

| Principio | Onde |
|---|---|
| Visibilidade do estado do sistema | Faixa de sincronizacao, badge de pendentes, chips Pendente/Auditado com **icone + texto** (nao so cor) |
| Prevencao de erros / controle do usuario | Confirmacao em acoes destrutivas, "Desfazer" de 4 s no modo rapido, bloqueio de duplicados, inventario pode ser fechado |
| Reconhecimento em vez de memorizacao | Busca tolerante a zeros e sufixo (`333` acha `00000333`), leitura "suja" de QR (extrai os digitos), filtros com contagem |
| Eficiencia | Modo rapido (le e confirma), scanner continuo, lanterna, botao principal sempre grande e na zona do polegar |
| Alvos de toque | Botoes >= 54 dp, chips e linhas de lista >= 48 dp |
| Acessibilidade | Contraste AA claro/escuro, `Semantics` nos cards e no progresso, `liveRegion` nas mensagens, tooltips nos icones |
| Estados vazios e erros uteis | Cada tela explica o que fazer em seguida; mensagens em portugues, sem codigo tecnico |
| Tema | Material 3, claro/escuro automatico |

## O que **nao** esta aqui (de proposito)

* Importar/baixar Excel: continua no painel web (Streamlit) ou direto pela API (`POST /obras/{id}/importar`, `GET /obras/{id}/exportar`).
* Cobranca: a API ja tem trial e limites por plano; falta ligar o webhook do gateway de pagamento em `api/planos.ativar_plano`.

> Este codigo foi escrito sem acesso ao SDK do Flutter. A sintaxe foi validada com o Dart SDK e a logica pura (`core/models.dart`) foi executada, mas **rode `flutter analyze` e teste em um aparelho** antes de publicar.

## Leitura por OCR (foto do número da etiqueta)

Botão no canto da câmera da aba Scan. Usa Google ML Kit **no aparelho** (offline, a foto é apagada após a leitura). Regras de extração em `lib/core/ocr.dart` (porta de `src/transform.extrair_codigo_ocr`).

Depois de `flutter create .`:
- **Android:** `minSdkVersion 21` (ou superior) em `android/app/build.gradle`.
- **iOS:** `platform :ios, '15.5'` no `ios/Podfile` e, no `Info.plist`, `NSCameraUsageDescription` (já necessário para o scanner).

### Reforço no servidor (EasyOCR) e galeria
Se o OCR do aparelho não achar nenhum número que exista na obra e houver internet, o app envia a **mesma foto** a `POST /obras/{id}/ocr` (EasyOCR, o mesmo motor do app Streamlit; testa a imagem original, com contraste/nitidez e invertida, o que ajuda em placas de inox). Sem internet, ou com o OCR do servidor desligado, o app segue com os números lidos no aparelho ou a digitação manual. Há também um botão para ler o número de uma foto da galeria.

No servidor: `OCR_HABILITADO=1` e `pip install easyocr` (≈1 GB, PyTorch). Recomendado rodar como serviço separado.
