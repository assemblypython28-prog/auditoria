import 'dart:async';
import 'dart:math';

import 'package:flutter/foundation.dart';

import '../core/api_client.dart';
import '../core/local_db.dart';
import '../core/models.dart';

/// Estado de uma obra aberta. Offline-first: toda acao grava no aparelho e entra
/// na fila; a sincronizacao envia a fila e baixa a versao atual do servidor.
class ObraController extends ChangeNotifier {
  ObraController({
    required this.obra,
    required this.usuario,
    required this.api,
    required this.db,
  }) {
    _iniciar();
  }

  Obra obra;
  final Usuario usuario;
  final ApiClient api;
  final LocalDb db;

  List<Item> _itens = [];
  Map<String, Item> _indice = {};
  Resumo resumo = Resumo(0, 0, 0, 0, 0);

  int pendentesSync = 0;
  bool offline = false;
  bool sincronizando = false;
  bool carregandoInicial = true;
  String? erroSync;

  /// Modo rapido: confirma a auditoria assim que o codigo e lido (com 'desfazer').
  bool modoRapido = false;

  Timer? _timer;
  bool _fechado = false;

  List<Item> get itens => _itens;
  bool get podeEditar => usuario.podeAuditar && !obra.fechada;

  Future<void> _iniciar() async {
    _definirItens(await db.itens(obra.id));
    pendentesSync = await db.contarFila(obra.id);
    carregandoInicial = false;
    _notificar();
    await sincronizar();
    _timer = Timer.periodic(const Duration(seconds: 30), (_) {
      if (pendentesSync > 0 || offline) sincronizar();
    });
  }

  void _definirItens(List<Item> itens) {
    _itens = itens;
    _indice = {};
    for (final i in itens) {
      _indice.putIfAbsent(
        normalizarCodigo(i.codigo),
        () => i,
      ); // ordenado por codigo => 1o vence
    }
    resumo = Resumo.de(itens);
  }

  void _notificar() {
    if (!_fechado) notifyListeners();
  }

  @override
  void dispose() {
    _fechado = true;
    _timer?.cancel();
    super.dispose();
  }

  void definirModoRapido(bool valor) {
    modoRapido = valor;
    _notificar();
  }

  // ---------------- busca ----------------

  Item? buscar(String codigo) {
    final alvo = normalizarCodigo(codigo);
    return alvo.isEmpty ? null : _indice[alvo];
  }

  /// Aceita leitura 'suja' (QR com URL/texto): tenta o texto todo e depois as
  /// sequencias de digitos, da mais longa para a mais curta.
  /// Reforco de OCR no servidor (EasyOCR) para fotos que o OCR do aparelho
  /// nao resolveu (ex.: placa de inox). Retorna os candidatos lidos, com o item
  /// da obra que bateu (se houver). Retorna null sem internet ou se o servidor
  /// nao tiver OCR habilitado - o app segue com a digitacao manual.
  Future<({List<String> candidatos, Item? item})?> ocrServidor(
    String caminhoFoto,
  ) async {
    try {
      final j = await api.enviarFoto(
        '/obras/${obra.id}/ocr',
        caminhoFoto,
      ) as Map<String, dynamic>;
      return (
        candidatos: (j['candidatos'] as List).cast<String>(),
        item: j['item'] == null
            ? null
            : Item.fromJson(j['item'] as Map<String, dynamic>),
      );
    } on ApiException {
      return null;
    }
  }

  Item? buscarFlex(String lido) {
    final direto = buscar(lido);
    if (direto != null) return direto;
    final numeros =
        RegExp(r'\d{3,}').allMatches(lido).map((m) => m.group(0)!).toList()
          ..sort((a, b) => b.length.compareTo(a.length));
    for (final n in numeros) {
      final achou = buscar(n);
      if (achou != null) return achou;
    }
    return null;
  }

  List<ResumoLocal> porLocal() {
    final total = <String, int>{};
    final aud = <String, int>{};
    for (final i in _itens) {
      final l = i.local.isEmpty ? '(sem local)' : i.local;
      total[l] = (total[l] ?? 0) + 1;
      if (i.auditado) aud[l] = (aud[l] ?? 0) + 1;
    }
    final lista =
        total.entries
            .map((e) => ResumoLocal(e.key, e.value, aud[e.key] ?? 0))
            .toList()
          ..sort((a, b) => a.local.compareTo(b.local));
    return lista;
  }

  // ---------------- acoes (sempre locais primeiro) ----------------

  Future<void> auditar(Item item, {String obs = '', String? local}) async {
    final payload = <String, dynamic>{
      'codigo': item.codigo,
      'auditado_em': DateTime.now().toUtc().toIso8601String(),
      'observacoes': obs,
      if (local != null && local.trim().isNotEmpty) 'local': local.trim(),
    };
    await _registrar('auditoria', payload);
  }

  Future<void> cadastrarSobra({
    required String codigo,
    required String descricao,
    String local = '',
    String obs = '',
    int quantidade = 1,
  }) {
    return _registrar('sobra', {
      'codigo': codigo.trim(),
      'descricao': descricao.trim(),
      'local': local.trim(),
      'observacoes': obs,
      'quantidade': quantidade,
    });
  }

  Future<void> cadastrarSemPatrimonio({
    required String descricao,
    required String local,
    String obs = '',
    int quantidade = 1,
  }) {
    return _registrar('sem_patrimonio', {
      'descricao': descricao.trim(),
      'local': local.trim(),
      'observacoes': obs,
      'quantidade': quantidade,
    });
  }

  Future<void> _registrar(String tipo, Map<String, dynamic> payload) async {
    await db.enfileirar(obra.id, tipo, payload);
    await _aplicarLocal(tipo, payload);
    _definirItens(await db.itens(obra.id));
    pendentesSync = await db.contarFila(obra.id);
    _notificar();
    unawaited(sincronizar());
  }

  Future<void> _aplicarLocal(String tipo, Map<String, dynamic> p) async {
    final agora = DateTime.now().toUtc();
    final idLocal =
        'local-${agora.microsecondsSinceEpoch}-${Random().nextInt(9999)}';
    switch (tipo) {
      case 'auditoria':
        await db.marcarAuditado(
          obra.id,
          normalizarCodigo(p['codigo'] as String),
          auditor: usuario.nome,
          quandoIso: p['auditado_em'] as String,
          obs: (p['observacoes'] ?? '') as String,
          local: p['local'] as String?,
        );
      case 'sobra':
        await db.inserirItem(
          obra.id,
          Item(
            id: idLocal,
            codigo: p['codigo'] as String,
            descricao: p['descricao'] as String,
            tipo: 'sobra',
            status: 'Auditado',
            dataAuditoria: agora,
            auditor: usuario.nome,
            observacoes: (p['observacoes'] ?? '') as String,
            quantidade: (p['quantidade'] ?? 1) as int,
            local: (p['local'] ?? '') as String,
          ),
        );
      case 'sem_patrimonio':
        await db.inserirItem(
          obra.id,
          Item(
            id: idLocal,
            codigo: 'SEM_PAT_PENDENTE_${agora.millisecondsSinceEpoch}',
            descricao: p['descricao'] as String,
            tipo: 'sem_patrimonio',
            status: 'Auditado',
            dataAuditoria: agora,
            auditor: usuario.nome,
            observacoes: (p['observacoes'] ?? '') as String,
            quantidade: (p['quantidade'] ?? 1) as int,
            local: (p['local'] ?? '') as String,
          ),
        );
    }
  }

  // ---------------- acoes de administrador (exigem conexao) ----------------

  Future<void> desfazerAuditoria(Item item) async {
    await api.post('/obras/${obra.id}/itens/${item.id}/desfazer');
    await sincronizar();
  }

  Future<void> removerExtra(Item item) async {
    await api.delete('/obras/${obra.id}/itens/${item.id}');
    await sincronizar();
  }

  Future<void> alternarFechamento() async {
    final j = await api.post(
      '/obras/${obra.id}/${obra.fechada ? 'reabrir' : 'fechar'}',
    );
    obra = obra.copyWith(
      fechada: (j as Map<String, dynamic>)['fechada'] as bool,
    );
    _notificar();
  }

  Future<void> descartarFila() async {
    await db.limparFilaDaObra(obra.id);
    erroSync = null;
    await sincronizar();
  }

  // ---------------- sincronizacao ----------------

  Future<void> sincronizar() async {
    if (sincronizando || _fechado) return;
    sincronizando = true;
    erroSync = null;
    _notificar();
    try {
      await _enviarFila();
      await _baixar();
      offline = false;
    } on ApiException catch (e) {
      if (e.offline) {
        offline = true;
      } else {
        offline = false;
        erroSync = e.message;
      }
    } finally {
      sincronizando = false;
      pendentesSync = await db.contarFila(obra.id);
      _notificar();
    }
  }

  Future<void> _enviarFila() async {
    final fila = await db.fila(obra.id);
    if (fila.isEmpty) return;

    final auditorias = fila.where((f) => f.tipo == 'auditoria').toList();
    for (var i = 0; i < auditorias.length; i += 500) {
      final lote = auditorias.sublist(i, min(i + 500, auditorias.length));
      await api.post('/obras/${obra.id}/auditorias/lote', {
        'operacoes': lote.map((f) => f.payload).toList(),
      });
      await db.removerFila(lote.map((f) => f.id).toList());
    }

    for (final f in fila.where((f) => f.tipo != 'auditoria')) {
      final caminho = f.tipo == 'sobra' ? 'sobras' : 'sem-patrimonio';
      try {
        await api.post('/obras/${obra.id}/$caminho', f.payload);
      } on ApiException catch (e) {
        // 409 por duplicidade = ja foi enviado antes (resposta perdida). 409 de 'fechado' e erro real.
        final duplicado =
            e.status == 409 && !e.message.toLowerCase().contains('fechado');
        if (!duplicado) rethrow;
      }
      await db.removerFila([f.id]);
    }
  }

  Future<void> _baixar() async {
    final todos = <Item>[];
    var deslocamento = 0;
    var total = 0;
    do {
      final r = await api.get(
        '/obras/${obra.id}/itens',
        query: {'limite': '5000', 'deslocamento': '$deslocamento'},
      ) as Map<String, dynamic>;
      total = r['total'] as int;
      final lote = (r['itens'] as List)
          .map((e) => Item.fromJson(e as Map<String, dynamic>))
          .toList();
      if (lote.isEmpty) break;
      todos.addAll(lote);
      deslocamento += lote.length;
    } while (todos.length < total);

    await db.substituirItens(obra.id, todos);
    // o que ainda nao subiu continua valendo na tela
    for (final f in await db.fila(obra.id)) {
      await _aplicarLocal(f.tipo, f.payload);
    }
    _definirItens(await db.itens(obra.id));

    final obras = await api.get('/obras') as List;
    for (final o in obras) {
      if ((o as Map<String, dynamic>)['id'] == obra.id) {
        obra = obra.copyWith(fechada: o['fechada'] as bool);
      }
    }
  }
}
