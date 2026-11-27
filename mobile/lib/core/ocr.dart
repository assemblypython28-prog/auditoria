import 'models.dart';

/// Porta de `src/transform.extrair_codigo_ocr` (app Streamlit), com uma melhoria:
/// em vez de devolver so o primeiro palpite, devolve candidatos em ordem de
/// probabilidade, para o app testar cada um contra os itens da obra.
///
/// Logica pura (sem plugins): testavel em `dart test`.
List<String> extrairCandidatos(String texto) {
  final limpo = texto.toUpperCase().replaceAll(RegExp(r'[\s\-]'), '');
  final saida = <String>[];

  void add(String? v) {
    if (v == null) return;
    final n = normalizarCodigo(v);
    if (n.length >= 3 && !saida.contains(n)) saida.add(n);
  }

  // 1) prefixo CPBE + 3 digitos de serie + numero (regra original)
  for (final m in RegExp(r'CPBE[0-9]{3}([0-9]{3,6})').allMatches(limpo)) {
    add(m.group(1));
  }
  // 2) sequencias de 6 a 8 digitos (codigo completo, ex.: 00000333)
  for (final m in RegExp(r'[0-9]{6,8}').allMatches(limpo)) {
    add(m.group(0));
  }
  // 3) sequencias de 3 a 6 digitos
  for (final m in RegExp(r'[0-9]{3,6}').allMatches(limpo)) {
    add(m.group(0));
  }
  // 4) qualquer numero, do maior para o menor (fallback original)
  final nums =
      RegExp(r'[0-9]+').allMatches(limpo).map((m) => m.group(0)!).toList()
        ..sort((a, b) => b.length.compareTo(a.length));
  for (final n in nums) {
    add(n);
  }
  return saida;
}

/// Confusoes tipicas de OCR em etiquetas: letras lidas no lugar de digitos.
String corrigirConfusoes(String texto) {
  const mapa = {
    'O': '0',
    'Q': '0',
    'D': '0',
    'I': '1',
    'L': '1',
    'S': '5',
    'B': '8',
    'Z': '2',
  };
  // so corrige letras coladas a digitos (ex.: 3O3 -> 303), nao palavras
  return texto.replaceAllMapped(
    RegExp(
      r'(?<=[0-9])[OQDILSBZ](?=[0-9])|(?<=[0-9])[OQDILSBZ](?=[OQDILSBZ0-9])',
    ),
    (m) => mapa[m.group(0)] ?? m.group(0)!,
  );
}
