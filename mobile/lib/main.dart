import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import 'core/api_client.dart';
import 'core/local_db.dart';
import 'state/auth_state.dart';
import 'ui/screens/login_screen.dart';
import 'ui/screens/obras_screen.dart';
import 'ui/theme.dart';

/// Endereco da API. Emulador Android -> http://10.0.2.2:8000
/// Em producao:  flutter build apk --dart-define=API_URL=https://api.seudominio.com.br
const _apiUrl = String.fromEnvironment(
  'API_URL',
  defaultValue: 'http://10.0.2.2:8000',
);

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const AuditoriaApp());
}

class AuditoriaApp extends StatefulWidget {
  const AuditoriaApp({super.key});
  @override
  State<AuditoriaApp> createState() => _AuditoriaAppState();
}

class _AuditoriaAppState extends State<AuditoriaApp> {
  final _navKey = GlobalKey<NavigatorState>();
  final _api = ApiClient(_apiUrl);
  final _db = LocalDb();
  late final AuthState _auth = AuthState(_api, _db)
    ..aoSair = (() => _navKey.currentState?.popUntil((r) => r.isFirst))
    ..restaurar();

  @override
  Widget build(BuildContext context) {
    return MultiProvider(
      providers: [
        Provider<ApiClient>.value(value: _api),
        Provider<LocalDb>.value(value: _db),
        ChangeNotifierProvider<AuthState>.value(value: _auth),
      ],
      child: MaterialApp(
        title: 'Auditoria de Ativos',
        debugShowCheckedModeBanner: false,
        navigatorKey: _navKey,
        theme: tema(Brightness.light),
        darkTheme: tema(Brightness.dark),
        themeMode: ThemeMode.system,
        home: const _Raiz(),
      ),
    );
  }
}

class _Raiz extends StatelessWidget {
  const _Raiz();

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthState>();
    final Widget tela = auth.iniciando
        ? const Scaffold(
            key: ValueKey('splash'),
            body: Center(child: CircularProgressIndicator()),
          )
        : auth.usuario == null
        ? const LoginScreen(key: ValueKey('login'))
        : const ObrasScreen(key: ValueKey('obras'));
    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 220),
      child: tela,
    );
  }
}
