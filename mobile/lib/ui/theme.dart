import 'package:flutter/material.dart';

const _semente = Color(0xFF2563EB);

ThemeData tema(Brightness brilho) {
  final cs = ColorScheme.fromSeed(seedColor: _semente, brightness: brilho);
  final claro = brilho == Brightness.light;
  final fundo = claro ? const Color(0xFFF6F8FB) : cs.surface;
  return ThemeData(
    useMaterial3: true,
    colorScheme: cs,
    scaffoldBackgroundColor: fundo,
    appBarTheme: AppBarTheme(
      backgroundColor: fundo,
      surfaceTintColor: Colors.transparent,
      scrolledUnderElevation: 0,
      centerTitle: false,
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(64, 54), // alvo de toque confortavel
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        textStyle: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: const Size(64, 54),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        textStyle: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
      ),
    ),
    navigationBarTheme: NavigationBarThemeData(
      height: 70,
      labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
      backgroundColor: claro ? Colors.white : cs.surfaceContainer,
    ),
    snackBarTheme: SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
    ),
  );
}

/// Cores semanticas (status). Nunca usadas sozinhas: sempre com icone + texto.
class Cores {
  const Cores._(this.sucesso, this.alerta, this.perigo, this.destaque);
  final Color sucesso, alerta, perigo, destaque;

  static const _claro = Cores._(
    Color(0xFF047857),
    Color(0xFFB45309),
    Color(0xFFB91C1C),
    Color(0xFF7E22CE),
  );
  static const _escuro = Cores._(
    Color(0xFF34D399),
    Color(0xFFFBBF24),
    Color(0xFFF87171),
    Color(0xFFC084FC),
  );

  static Cores of(BuildContext c) =>
      Theme.of(c).brightness == Brightness.dark ? _escuro : _claro;
}

String fmtData(DateTime? d) {
  if (d == null) return '-';
  final l = d.toLocal();
  String p(int n) => n.toString().padLeft(2, '0');
  return '${p(l.day)}/${p(l.month)}/${l.year} ${p(l.hour)}:${p(l.minute)}';
}
