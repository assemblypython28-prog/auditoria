import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import '../core/api_client.dart';
import '../core/local_db.dart';
import '../core/models.dart';

class AuthState extends ChangeNotifier {
  AuthState(this.api, this.db) {
    api.onSessaoExpirada = () => sair(sessaoExpirada: true);
  }

  final ApiClient api;
  final LocalDb db;
  final _storage = const FlutterSecureStorage();

  /// Chamado ao sair, para a UI voltar a raiz da navegacao.
  VoidCallback? aoSair;

  Usuario? usuario;
  bool iniciando = true;
  String? aviso;

  Future<void> restaurar() async {
    try {
      final token = await _storage.read(key: 'token');
      if (token == null) return;
      api.token = token;
      try {
        usuario = Usuario.fromJson(
          await api.get('/auth/eu') as Map<String, dynamic>,
        );
        await _guardarUsuario();
      } on ApiException catch (e) {
        if (!e.offline) {
          api.token = null;
          return;
        }
        // sem internet: segue com o usuario salvo no aparelho
        final salvo = await _storage.read(key: 'usuario');
        if (salvo != null) {
          usuario = Usuario.fromJson(jsonDecode(salvo) as Map<String, dynamic>);
        } else {
          api.token = null;
        }
      }
    } finally {
      iniciando = false;
      notifyListeners();
    }
  }

  Future<void> entrar(String email, String senha) async {
    final j = await api.post('/auth/login', {
      'email': email.trim(),
      'senha': senha,
    });
    await _aceitar(j as Map<String, dynamic>);
  }

  Future<void> criarConta(
    String empresa,
    String nome,
    String email,
    String senha,
  ) async {
    final j = await api.post('/auth/registrar', {
      'empresa': empresa.trim(),
      'nome': nome.trim(),
      'email': email.trim(),
      'senha': senha,
    });
    await _aceitar(j as Map<String, dynamic>);
  }

  Future<void> _aceitar(Map<String, dynamic> j) async {
    api.token = j['token'] as String;
    usuario = Usuario.fromJson(j['usuario'] as Map<String, dynamic>);
    aviso = null;
    await _storage.write(key: 'token', value: api.token);
    await _guardarUsuario();
    notifyListeners();
  }

  Future<void> _guardarUsuario() =>
      _storage.write(key: 'usuario', value: jsonEncode(usuario!.toJson()));

  Future<Map<String, dynamic>> empresa() async =>
      await api.get('/empresa') as Map<String, dynamic>;

  Future<void> sair({bool sessaoExpirada = false}) async {
    if (usuario == null && api.token == null) return;
    api.token = null;
    usuario = null;
    aviso = sessaoExpirada ? 'Sua sessão expirou. Entre novamente.' : null;
    await _storage.deleteAll();
    await db.limparTudo(); // aparelho pode ser compartilhado
    aoSair?.call();
    notifyListeners();
  }
}
