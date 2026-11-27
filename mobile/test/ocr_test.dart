import 'package:auditoria_ativos/core/ocr.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('prefixo CPBE extrai o numero', () {
    expect(extrairCandidatos('CPBE 001 000333').first, '333');
  });
  test('codigo de 8 digitos perde zeros a esquerda', () {
    expect(extrairCandidatos('PATRIMONIO\n00000333').first, '333');
  });
  test('sem numero devolve vazio', () {
    expect(extrairCandidatos('ESTEL SERVICOS'), isEmpty);
  });
  test('confusao de letra por digito', () {
    expect(extrairCandidatos(corrigirConfusoes('4O512')), contains('40512'));
  });
}
