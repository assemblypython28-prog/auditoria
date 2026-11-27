/// Modelos de dominio. Espelham os contratos da API (api/schemas.py).

/// Mesma regra do servidor (src/transform.normalizar): ignora sufixo apos '-' e zeros a esquerda.
String normalizarCodigo(String codigo) =>
    codigo.trim().split('-').first.replaceFirst(RegExp(r'^0+'), '');

DateTime? _data(dynamic v) =>
    v == null ? null : DateTime.parse(v as String).toUtc();

class Usuario {
  Usuario({
    required this.id,
    required this.nome,
    required this.email,
    required this.papel,
  });
  final String id, nome, email, papel;

  bool get admin => papel == 'admin';
  bool get podeAuditar => papel != 'leitor';

  factory Usuario.fromJson(Map<String, dynamic> j) => Usuario(
    id: j['id'],
    nome: j['nome'],
    email: j['email'],
    papel: j['papel'],
  );

  Map<String, dynamic> toJson() => {
    'id': id,
    'nome': nome,
    'email': email,
    'papel': papel,
  };
}

class Obra {
  Obra({
    required this.id,
    required this.nome,
    this.fechada = false,
    this.total = 0,
    this.auditados = 0,
  });
  final String id, nome;
  final bool fechada;
  final int total, auditados;

  double get progresso => total == 0 ? 0 : auditados / total;

  factory Obra.fromJson(Map<String, dynamic> j) => Obra(
    id: j['id'],
    nome: j['nome'],
    fechada: j['fechada'] ?? false,
    total: j['total'] ?? 0,
    auditados: j['auditados'] ?? 0,
  );

  Obra copyWith({bool? fechada}) => Obra(
    id: id,
    nome: nome,
    fechada: fechada ?? this.fechada,
    total: total,
    auditados: auditados,
  );
}

class Item {
  Item({
    required this.id,
    required this.codigo,
    required this.descricao,
    required this.tipo,
    required this.status,
    this.dataAuditoria,
    this.auditor,
    this.observacoes = '',
    this.quantidade = 1,
    this.local = '',
  });

  final String id, codigo, descricao;
  final String tipo; // normal | sobra | sem_patrimonio
  final String status; // Pendente | Auditado
  final DateTime? dataAuditoria;
  final String? auditor;
  final String observacoes, local;
  final int quantidade;

  bool get auditado => status == 'Auditado';
  bool get ehSobra => tipo == 'sobra';
  bool get ehSemPatrimonio => tipo == 'sem_patrimonio';
  bool get ehLocalPendenteEnvio => id.startsWith('local-');

  factory Item.fromJson(Map<String, dynamic> j) => Item(
    id: j['id'],
    codigo: j['codigo'],
    descricao: j['descricao'],
    tipo: j['tipo'],
    status: j['status'],
    dataAuditoria: _data(j['data_auditoria']),
    auditor: j['auditor'],
    observacoes: j['observacoes'] ?? '',
    quantidade: j['quantidade'] ?? 1,
    local: j['local'] ?? '',
  );

  factory Item.fromRow(Map<String, Object?> r) => Item(
    id: r['id'] as String,
    codigo: r['codigo'] as String,
    descricao: r['descricao'] as String,
    tipo: r['tipo'] as String,
    status: r['status'] as String,
    dataAuditoria: _data(r['data_auditoria']),
    auditor: r['auditor'] as String?,
    observacoes: r['observacoes'] as String,
    quantidade: r['quantidade'] as int,
    local: r['local'] as String,
  );

  Map<String, Object?> toRow(String obraId) => {
    'id': id,
    'obra_id': obraId,
    'codigo': codigo,
    'codigo_norm': normalizarCodigo(codigo),
    'descricao': descricao,
    'tipo': tipo,
    'status': status,
    'data_auditoria': dataAuditoria?.toUtc().toIso8601String(),
    'auditor': auditor,
    'observacoes': observacoes,
    'quantidade': quantidade,
    'local': local,
  };
}

class ItemFila {
  ItemFila(this.id, this.tipo, this.payload);
  final int id;
  final String tipo; // auditoria | sobra | sem_patrimonio
  final Map<String, dynamic> payload;
}

/// Totais calculados localmente (mesma regra de /obras/{id}/resumo).
class Resumo {
  Resumo(
    this.total,
    this.auditados,
    this.pendentes,
    this.sobras,
    this.semPatrimonio,
  );
  final int total, auditados, pendentes, sobras, semPatrimonio;
  double get progresso => total == 0 ? 0 : auditados / total;

  factory Resumo.de(List<Item> itens) {
    var aud = 0, pend = 0, sobras = 0, semPat = 0;
    for (final i in itens) {
      if (i.ehSobra) {
        sobras++;
      } else if (i.ehSemPatrimonio) {
        semPat++;
      } else if (i.auditado) {
        aud++;
      } else {
        pend++;
      }
    }
    return Resumo(aud + pend, aud, pend, sobras, semPat);
  }
}

class ResumoLocal {
  ResumoLocal(this.local, this.total, this.auditados);
  final String local;
  final int total, auditados;
  double get progresso => total == 0 ? 0 : auditados / total;
}
