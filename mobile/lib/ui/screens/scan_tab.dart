import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:mobile_scanner/mobile_scanner.dart';
import 'package:provider/provider.dart';

import '../../core/models.dart';
import '../../core/ocr_service.dart';
import '../../state/obra_controller.dart';
import '../widgets/comuns.dart';
import 'item_sheet.dart';
import 'sem_patrimonio_sheet.dart';

class ScanTab extends StatefulWidget {
  const ScanTab({super.key});
  @override
  State<ScanTab> createState() => _ScanTabState();
}

class _ScanTabState extends State<ScanTab> with WidgetsBindingObserver {
  final _scanner = MobileScannerController(
    detectionSpeed: DetectionSpeed.noDuplicates,
    facing: CameraFacing.back,
  );
  final _manual = TextEditingController();
  final _ocr = OcrService();
  bool _lendoOcr = false;

  bool _ocupado = false; // enquanto um sheet esta aberto, ignora novas leituras
  bool _lanterna = false;
  String? _ultimo;
  DateTime _ultimoEm = DateTime.fromMillisecondsSinceEpoch(0);

  // modo rapido: auditoria so e gravada apos 4s, permitindo 'DESFAZER'
  Timer? _timerRapido;
  Item? _itemRapido;
  ObraController? _ctrlRapido;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState estado) {
    if (estado == AppLifecycleState.resumed) {
      unawaited(_scanner.start().catchError((_) {}));
    } else if (estado == AppLifecycleState.inactive ||
        estado == AppLifecycleState.paused) {
      unawaited(_scanner.stop().catchError((_) {}));
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _confirmarRapido(); // nao perde a ultima leitura ao trocar de aba
    _scanner.dispose();
    _ocr.dispose();
    _manual.dispose();
    super.dispose();
  }

  /// OCR em duas etapas: 1) no aparelho (ML Kit, offline); 2) se nenhum numero
  /// bater com a obra e houver internet, reforco no servidor (EasyOCR) com a
  /// mesma foto - util para placas de inox. Se nada resolver, o usuario escolhe
  /// entre os numeros lidos ou digita.
  Future<void> _lerPorOcr({bool galeria = false}) async {
    if (_ocupado || _lendoOcr) return;
    final ctrl = context.read<ObraController>();
    final messenger = ScaffoldMessenger.of(context);
    setState(() => _lendoOcr = true);
    await _scanner.stop().catchError((_) {});
    String? foto;
    ResultadoOcr? r;
    var candidatos = <String>[];
    Item? itemServidor;
    try {
      foto = await _ocr.capturar(galeria: galeria);
      if (foto != null) {
        r = await _ocr.lerLocal(foto);
        candidatos = [...r.candidatos];
        final achouLocal = candidatos.any((c) => ctrl.buscarFlex(c) != null);
        if (!achouLocal) {
          final srv = await ctrl.ocrServidor(foto);
          if (srv != null) {
            itemServidor = srv.item;
            candidatos = {...srv.candidatos, ...candidatos}.toList();
          }
        }
      }
    } catch (_) {
      messenger.showSnackBar(
        const SnackBar(
          content: Text(
            'Não foi possível ler a foto. Tente de novo ou digite o número.',
          ),
        ),
      );
    } finally {
      if (foto != null) await _ocr.apagar(foto, veioDaGaleria: galeria);
    }
    if (!mounted) return;
    setState(() => _lendoOcr = false);
    unawaited(_scanner.start().catchError((_) {}));
    if (foto == null) return;
    if (candidatos.isEmpty) {
      messenger.showSnackBar(
        const SnackBar(
          content: Text(
            'Nenhum número encontrado na foto. Aproxime, use luz difusa (sem reflexo) ou digite.',
          ),
        ),
      );
      return;
    }
    final achado =
        itemServidor?.codigo ??
        candidatos.where((c) => ctrl.buscarFlex(c) != null).firstOrNull;
    if (achado != null) {
      HapticFeedback.mediumImpact();
      _processar(achado);
      return;
    }
    // nada bateu com a obra: mostra o que foi lido para o usuario confirmar/corrigir
    final escolhido = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(20, 4, 20, 20),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Número lido na etiqueta',
                style: Theme.of(ctx).textTheme.titleMedium,
              ),
              const SizedBox(height: 4),
              const Text(
                'Nenhum bate com a obra. Toque para buscar mesmo assim ou registrar como sobra.',
              ),
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final c in candidatos.take(6))
                    ActionChip(
                      label: Text(c),
                      onPressed: () => Navigator.pop(ctx, c),
                    ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
    if (escolhido != null && mounted) _processar(escolhido);
  }

  void _aoDetectar(BarcodeCapture cap) {
    if (_ocupado) return;
    final valor = cap.barcodes
        .map((b) => b.rawValue)
        .whereType<String>()
        .firstOrNull
        ?.trim();
    if (valor == null || valor.isEmpty) return;
    final agora = DateTime.now();
    if (valor == _ultimo && agora.difference(_ultimoEm).inSeconds < 3) return;
    _ultimo = valor;
    _ultimoEm = agora;
    HapticFeedback.mediumImpact();
    _processar(valor);
  }

  Future<void> _processar(String lido) async {
    final ctrl = context.read<ObraController>();
    final item = ctrl.buscarFlex(lido);

    if (item != null && !item.auditado && ctrl.modoRapido && ctrl.podeEditar) {
      _auditarRapido(ctrl, item);
      return;
    }
    setState(() => _ocupado = true);
    await mostrarItemSheet(
      context,
      ctrl,
      item: item,
      codigoLido: item?.codigo ?? lido,
    );
    if (mounted) setState(() => _ocupado = false);
  }

  void _auditarRapido(ObraController ctrl, Item item) {
    _confirmarRapido(); // grava a anterior, se ainda estava no periodo de desfazer
    _itemRapido = item;
    _ctrlRapido = ctrl;
    final messenger = ScaffoldMessenger.of(context);
    messenger.hideCurrentSnackBar();
    messenger.showSnackBar(
      SnackBar(
        duration: const Duration(seconds: 4),
        content: Row(
          children: [
            const Icon(Icons.check_circle, color: Colors.white),
            const SizedBox(width: 10),
            Expanded(
              child: Text(
                item.descricao,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
              ),
            ),
          ],
        ),
        action: SnackBarAction(
          label: 'DESFAZER',
          onPressed: () {
            _timerRapido?.cancel();
            _itemRapido = null;
          },
        ),
      ),
    );
    _timerRapido = Timer(const Duration(seconds: 4), _confirmarRapido);
  }

  void _confirmarRapido() {
    _timerRapido?.cancel();
    final item = _itemRapido, ctrl = _ctrlRapido;
    _itemRapido = null;
    if (item != null && ctrl != null) ctrl.auditar(item);
  }

  Future<void> _buscarManual() async {
    final texto = _manual.text.trim();
    if (texto.isEmpty) return;
    FocusScope.of(context).unfocus();
    _manual.clear();
    await _processar(texto);
  }

  @override
  Widget build(BuildContext context) {
    final ctrl = context.watch<ObraController>();
    final cs = Theme.of(context).colorScheme;
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
      children: [
        // ---------- camera ----------
        ClipRRect(
          borderRadius: BorderRadius.circular(24),
          child: SizedBox(
            height: 300,
            child: Stack(
              fit: StackFit.expand,
              children: [
                MobileScanner(
                  controller: _scanner,
                  onDetect: _aoDetectar,
                  errorBuilder: (context, erro, _) => ColoredBox(
                    color: cs.surfaceContainerHighest,
                    child: const EstadoVazio(
                      icone: Icons.no_photography_outlined,
                      titulo: 'Câmera indisponível',
                      mensagem: 'Permita o acesso à câmera nas configurações ou digite o número do ativo abaixo.',
                    ),
                  ),
                ),
                IgnorePointer(
                  child: CustomPaint(painter: _MolduraPainter(cs.primary)),
                ),
                Positioned(
                  left: 0,
                  right: 0,
                  bottom: 14,
                  child: Center(
                    child: Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 14,
                        vertical: 8,
                      ),
                      decoration: BoxDecoration(
                        color: Colors.black54,
                        borderRadius: BorderRadius.circular(20),
                      ),
                      child: const Text(
                        'Aponte para o código da etiqueta',
                        style: TextStyle(
                          color: Colors.white,
                          fontSize: 13,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                  ),
                ),
                Positioned(
                  top: 10,
                  right: 10,
                  child: Column(
                    children: [
                      _BotaoRedondo(
                        tooltip: _lanterna
                            ? 'Desligar lanterna'
                            : 'Ligar lanterna',
                        icone: _lanterna ? Icons.flash_on : Icons.flash_off,
                        aoTocar: () async {
                          await _scanner.toggleTorch();
                          setState(() => _lanterna = !_lanterna);
                        },
                      ),
                      const SizedBox(height: 8),
                      _BotaoRedondo(
                        tooltip: 'Ler número da etiqueta (OCR)',
                        icone: _lendoOcr
                            ? Icons.hourglass_top
                            : Icons.document_scanner_outlined,
                        aoTocar: _lerPorOcr,
                      ),
                      const SizedBox(height: 8),
                      _BotaoRedondo(
                        tooltip: 'Ler número de uma foto da galeria',
                        icone: Icons.photo_library_outlined,
                        aoTocar: () => _lerPorOcr(galeria: true),
                      ),
                      const SizedBox(height: 8),
                      _BotaoRedondo(
                        tooltip: 'Trocar câmera',
                        icone: Icons.cameraswitch_outlined,
                        aoTocar: _scanner.switchCamera,
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),

        // ---------- modo rapido ----------
        if (ctrl.podeEditar)
          Container(
            decoration: BoxDecoration(
              color: Theme.of(context).brightness == Brightness.light
                  ? Colors.white
                  : cs.surfaceContainer,
              borderRadius: BorderRadius.circular(16),
            ),
            child: SwitchListTile(
              value: ctrl.modoRapido,
              onChanged: ctrl.definirModoRapido,
              secondary: const Icon(Icons.bolt),
              title: const Text(
                'Modo rápido',
                style: TextStyle(fontWeight: FontWeight.w700),
              ),
              subtitle: const Text('Confirma ao ler, com 4 s para desfazer'),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(16),
              ),
            ),
          ),
        const SizedBox(height: 16),

        // ---------- digitar ----------
        TextField(
          controller: _manual,
          keyboardType: TextInputType.text,
          textInputAction: TextInputAction.search,
          onSubmitted: (_) => _buscarManual(),
          decoration: campo(
            context,
            'Digitar número do ativo',
            icone: Icons.keyboard_outlined,
            dica: 'Ex.: 00000333 ou 333',
            sufixo: IconButton(
              tooltip: 'Buscar',
              icon: const Icon(Icons.search),
              onPressed: _buscarManual,
            ),
          ),
        ),
        const SizedBox(height: 12),
        if (ctrl.podeEditar)
          BotaoLargo(
            contorno: true,
            onPressed: () => mostrarSemPatrimonioSheet(context, ctrl),
            child: const Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Icon(Icons.label_off_outlined),
                SizedBox(width: 8),
                Text('Item sem etiqueta de patrimônio'),
              ],
            ),
          ),
      ],
    );
  }
}

class _BotaoRedondo extends StatelessWidget {
  const _BotaoRedondo({
    required this.tooltip,
    required this.icone,
    required this.aoTocar,
  });
  final String tooltip;
  final IconData icone;
  final VoidCallback aoTocar;

  @override
  Widget build(BuildContext context) => Material(
    color: Colors.black54,
    shape: const CircleBorder(),
    child: IconButton(
      tooltip: tooltip,
      icon: Icon(icone, color: Colors.white),
      onPressed: aoTocar,
      iconSize: 24,
    ),
  );
}

/// Cantos da moldura de leitura.
class _MolduraPainter extends CustomPainter {
  _MolduraPainter(this.cor);
  final Color cor;

  @override
  void paint(Canvas canvas, Size s) {
    final p = Paint()
      ..color = Colors.white
      ..style = PaintingStyle.stroke
      ..strokeWidth = 4
      ..strokeCap = StrokeCap.round;
    final w = s.width * 0.7, h = s.height * 0.5;
    final r = Rect.fromCenter(
      center: s.center(Offset.zero),
      width: w,
      height: h,
    );
    const c = 28.0;
    for (final (dx, dy, sx, sy) in [
      (r.left, r.top, 1.0, 1.0),
      (r.right, r.top, -1.0, 1.0),
      (r.left, r.bottom, 1.0, -1.0),
      (r.right, r.bottom, -1.0, -1.0),
    ]) {
      canvas.drawLine(Offset(dx, dy), Offset(dx + c * sx, dy), p);
      canvas.drawLine(Offset(dx, dy), Offset(dx, dy + c * sy), p);
    }
  }

  @override
  bool shouldRepaint(covariant _MolduraPainter old) => old.cor != cor;
}
