import 'dart:convert';

import 'package:sqflite/sqflite.dart';

import 'models.dart';

/// Banco local (SQLite do aparelho): copia do inventario + fila de envio offline.
class LocalDb {
  Database? _db;

  Future<Database> get _conn async => _db ??= await openDatabase(
    '${await getDatabasesPath()}/auditoria.db',
    version: 1,
    onCreate: (d, _) async {
      await d.execute('''CREATE TABLE itens (
            id TEXT PRIMARY KEY, obra_id TEXT NOT NULL, codigo TEXT NOT NULL, codigo_norm TEXT NOT NULL,
            descricao TEXT NOT NULL, tipo TEXT NOT NULL, status TEXT NOT NULL, data_auditoria TEXT,
            auditor TEXT, observacoes TEXT NOT NULL DEFAULT '', quantidade INTEGER NOT NULL DEFAULT 1,
            local TEXT NOT NULL DEFAULT '')''');
      await d.execute(
        'CREATE INDEX ix_itens_obra_norm ON itens (obra_id, codigo_norm)',
      );
      await d.execute('''CREATE TABLE fila (
            id INTEGER PRIMARY KEY AUTOINCREMENT, obra_id TEXT NOT NULL, tipo TEXT NOT NULL,
            payload TEXT NOT NULL, criado_em TEXT NOT NULL)''');
      await d.execute(
        'CREATE TABLE obras (id TEXT PRIMARY KEY, nome TEXT NOT NULL, fechada INTEGER NOT NULL, total INTEGER NOT NULL, auditados INTEGER NOT NULL)',
      );
    },
  );

  // ---------- obras (cache para abrir sem internet) ----------
  Future<void> salvarObras(List<Obra> obras) async {
    final d = await _conn;
    await d.transaction((t) async {
      await t.delete('obras');
      for (final o in obras) {
        await t.insert('obras', {
          'id': o.id,
          'nome': o.nome,
          'fechada': o.fechada ? 1 : 0,
          'total': o.total,
          'auditados': o.auditados,
        });
      }
    });
  }

  Future<List<Obra>> obras() async {
    final d = await _conn;
    final rows = await d.query('obras', orderBy: 'nome');
    return rows
        .map(
          (r) => Obra(
            id: r['id'] as String,
            nome: r['nome'] as String,
            fechada: (r['fechada'] as int) == 1,
            total: r['total'] as int,
            auditados: r['auditados'] as int,
          ),
        )
        .toList();
  }

  // ---------- itens ----------
  Future<List<Item>> itens(String obraId) async {
    final d = await _conn;
    final rows = await d.query(
      'itens',
      where: 'obra_id = ?',
      whereArgs: [obraId],
      orderBy: 'codigo',
    );
    return rows.map(Item.fromRow).toList();
  }

  Future<void> substituirItens(String obraId, List<Item> itens) async {
    final d = await _conn;
    await d.transaction((t) async {
      await t.delete('itens', where: 'obra_id = ?', whereArgs: [obraId]);
      final lote = t.batch();
      for (final i in itens) {
        lote.insert('itens', i.toRow(obraId));
      }
      await lote.commit(noResult: true);
    });
  }

  Future<void> inserirItem(String obraId, Item item) async {
    final d = await _conn;
    await d.insert(
      'itens',
      item.toRow(obraId),
      conflictAlgorithm: ConflictAlgorithm.replace,
    );
  }

  /// Audita o primeiro item (por codigo) com o codigo normalizado informado, se ainda pendente.
  Future<void> marcarAuditado(
    String obraId,
    String codigoNorm, {
    required String auditor,
    required String quandoIso,
    required String obs,
    String? local,
  }) async {
    final d = await _conn;
    await d.rawUpdate(
      '''
      UPDATE itens SET status = 'Auditado', data_auditoria = ?, auditor = ?, observacoes = ?,
             local = COALESCE(?, local)
      WHERE status = 'Pendente' AND id = (
        SELECT id FROM itens WHERE obra_id = ? AND codigo_norm = ? ORDER BY codigo LIMIT 1)
    ''',
      [quandoIso, auditor, obs, local, obraId, codigoNorm],
    );
  }

  // ---------- fila de envio ----------
  Future<void> enfileirar(
    String obraId,
    String tipo,
    Map<String, dynamic> payload,
  ) async {
    final d = await _conn;
    await d.insert('fila', {
      'obra_id': obraId,
      'tipo': tipo,
      'payload': jsonEncode(payload),
      'criado_em': DateTime.now().toUtc().toIso8601String(),
    });
  }

  Future<List<ItemFila>> fila(String obraId) async {
    final d = await _conn;
    final rows = await d.query(
      'fila',
      where: 'obra_id = ?',
      whereArgs: [obraId],
      orderBy: 'id',
    );
    return rows
        .map(
          (r) => ItemFila(
            r['id'] as int,
            r['tipo'] as String,
            Map<String, dynamic>.from(
              jsonDecode(r['payload'] as String) as Map,
            ),
          ),
        )
        .toList();
  }

  Future<void> removerFila(List<int> ids) async {
    if (ids.isEmpty) return;
    final d = await _conn;
    await d.delete(
      'fila',
      where: 'id IN (${List.filled(ids.length, '?').join(',')})',
      whereArgs: ids,
    );
  }

  Future<void> limparFilaDaObra(String obraId) async {
    final d = await _conn;
    await d.delete('fila', where: 'obra_id = ?', whereArgs: [obraId]);
  }

  Future<int> contarFila([String? obraId]) async {
    final d = await _conn;
    final r = obraId == null
        ? await d.rawQuery('SELECT COUNT(*) AS n FROM fila')
        : await d.rawQuery('SELECT COUNT(*) AS n FROM fila WHERE obra_id = ?', [
            obraId,
          ]);
    return Sqflite.firstIntValue(r) ?? 0;
  }

  /// Usado no logout: o aparelho pode ser compartilhado entre usuarios/empresas.
  Future<void> limparTudo() async {
    final d = await _conn;
    await d.transaction((t) async {
      await t.delete('itens');
      await t.delete('fila');
      await t.delete('obras');
    });
  }
}
