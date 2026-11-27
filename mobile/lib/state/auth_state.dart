import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import '../core/api_client.dart';
import '../core/local_db.dart';
import '../core/models.dart';

/// O aparelho guarda leituras ainda nao enviadas de OUTRA conta: entrar agora
/// as misturaria ou apagaria. O usuario escolhe: voltar a conta de origem ou descartar.
class PendentesDeOutraConta extends ApiException {
  PendentesDeOutraConta(this.quantidade)
    : super(
        409,
        'Este aparelho tem $quantidade leitura(s) não enviada(s) de outra conta. '
        'Entre com a conta de origem para enviá-las, ou descarte-as para continuar.',
      );
  final int quantidade;
}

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

  Future<void> entrar(
    String email,
    String senha, {
    bool descartarPendentes = false,
  }) async {
    final j = await api.post('/auth/login', {
      'email': email.trim(),
      'senha': senha,
    });
    await _aceitar(
      j as Map<String, dynamic>,
      descartarPendentes: descartarPendentes,
    );
  }

  Future<void> criarConta(
    String empresa,
    String nome,
    String email,
    String senha, {
    bool descartarPendentes = false,
  }) async {
    final j = await api.post('/auth/registrar', {
      'empresa': empresa.trim(),
      'nome': nome.trim(),
      'email': email.trim(),
      'senha': senha,
    });
    await _aceitar(
      j as Map<String, dynamic>,
      descartarPendentes: descartarPendentes,
    );
  }

  Future<void> _aceitar(
    Map<String, dynamic> j, {
    bool descartarPendentes = false,
  }) async {
    final novo = Usuario.fromJson(j['usuario'] as Map<String, dynamic>);
    // Dados locais pertencem a quem os baixou. Outra conta entrando no mesmo
    // aparelho nao herda o inventario (nem as leituras pendentes) de ninguem.
    final dono = await _storage.read(key: 'dono');
    if (dono != null && dono != novo.id) {
      final pendentes = await db.contarFila();
      if (pendentes > 0 && !descartarPendentes) {
        throw PendentesDeOutraConta(pendentes);
      }
      await db.limparTudo();
    }
    api.token = j['token'] as String;
    usuario = novo;
    aviso = null;
    await _storage.write(key: 'dono', value: novo.id);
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
    if (sessaoExpirada) {
      // Sessao vencida NAO e saida voluntaria: preserva o inventario local e a fila
      // de leituras (o mesmo usuario entra de novo e elas sao enviadas). Se outra
      // conta entrar neste aparelho, _aceitar protege/limpa os dados.
      aviso = 'Sua sessão expirou. Entre novamente para enviar suas leituras.';
      await _storage.delete(key: 'token');
      await _storage.delete(key: 'usuario');
    } else {
      aviso = null;
      await _storage.deleteAll();
      await db
          .limparTudo(); // saida voluntaria: aparelho pode ser compartilhado
    }
    aoSair?.call();
    notifyListeners();
  }
}
