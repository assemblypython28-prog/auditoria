import 'package:auditoria_ativos/core/models.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('normalizarCodigo segue a regra do servidor', () {
    expect(normalizarCodigo('00000333'), '333');
    expect(normalizarCodigo('333-A'), '333');
    expect(normalizarCodigo('  0123 '), '123');
    expect(normalizarCodigo('000'), '');
  });

  test('Resumo conta cada tipo separadamente', () {
    Item i(String tipo, String status) => Item(
      id: '$tipo$status',
      codigo: '1',
      descricao: 'x',
      tipo: tipo,
      status: status,
    );
    final r = Resumo.de([
      i('normal', 'Auditado'),
      i('normal', 'Pendente'),
      i('sobra', 'Auditado'),
      i('sem_patrimonio', 'Auditado'),
    ]);
    expect(
      [r.total, r.auditados, r.pendentes, r.sobras, r.semPatrimonio],
      [2, 1, 1, 1, 1],
    );
  });
}
