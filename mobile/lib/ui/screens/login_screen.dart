import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../../core/api_client.dart';
import '../../state/auth_state.dart';
import '../widgets/comuns.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});
  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _form = GlobalKey<FormState>();
  final _empresa = TextEditingController();
  final _nome = TextEditingController();
  final _email = TextEditingController();
  final _senha = TextEditingController();
  bool _criandoConta = false, _verSenha = false, _carregando = false;
  String? _erro;
  int _pendentesOutraConta = 0;

  @override
  void dispose() {
    for (final c in [_empresa, _nome, _email, _senha]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _enviar({bool descartarPendentes = false}) async {
    if (!_form.currentState!.validate()) return;
    setState(() {
      _carregando = true;
      _erro = null;
      _pendentesOutraConta = 0;
    });
    final auth = context.read<AuthState>();
    try {
      if (_criandoConta) {
        await auth.criarConta(
          _empresa.text,
          _nome.text,
          _email.text,
          _senha.text,
          descartarPendentes: descartarPendentes,
        );
      } else {
        await auth.entrar(
          _email.text,
          _senha.text,
          descartarPendentes: descartarPendentes,
        );
      }
    } on PendentesDeOutraConta catch (e) {
      if (mounted) {
        setState(() {
          _erro = e.message;
          _pendentesOutraConta = e.quantidade;
        });
      }
    } on ApiException catch (e) {
      if (mounted)
        setState(
          () => _erro = e.offline
              ? 'Sem conexão. Verifique sua internet para entrar.'
              : e.message,
        );
    } finally {
      if (mounted) setState(() => _carregando = false);
    }
  }

  String? _obrigatorio(
    String? v, {
    int min = 1,
    String msg = 'Preencha este campo',
  }) => (v == null || v.trim().length < min) ? msg : null;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final aviso = context.watch<AuthState>().aviso;
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 420),
              child: Form(
                key: _form,
                child: AutofillGroup(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Center(
                        child: Semantics(
                          label: 'Auditoria de Ativos',
                          image: true,
                          child: ClipRRect(
                            borderRadius: BorderRadius.circular(22),
                            child: Image.asset(
                              'assets/icon/icon_512.png',
                              width: 84,
                              height: 84,
                            ),
                          ),
                        ),
                      ),
                      const SizedBox(height: 24),
                      Text(
                        _criandoConta
                            ? 'Criar conta da empresa'
                            : 'Bem-vindo de volta',
                        style: Theme.of(context).textTheme.headlineSmall
                            ?.copyWith(fontWeight: FontWeight.w800),
                        textAlign: TextAlign.center,
                      ),
                      const SizedBox(height: 6),
                      Text(
                        _criandoConta
                            ? 'Teste grátis por 14 dias. Sem cartão.'
                            : 'Entre para continuar sua auditoria.',
                        style: TextStyle(color: cs.onSurfaceVariant),
                        textAlign: TextAlign.center,
                      ),
                      const SizedBox(height: 28),
                      if (aviso != null && !_criandoConta) ...[
                        _Mensagem(
                          texto: aviso,
                          cor: cs.primary,
                          icone: Icons.info_outline,
                        ),
                        const SizedBox(height: 16),
                      ],
                      if (_criandoConta) ...[
                        TextFormField(
                          controller: _empresa,
                          textCapitalization: TextCapitalization.words,
                          textInputAction: TextInputAction.next,
                          decoration: campo(
                            context,
                            'Nome da empresa',
                            icone: Icons.business_outlined,
                          ),
                          validator: (v) => _obrigatorio(v, min: 2),
                        ),
                        const SizedBox(height: 14),
                        TextFormField(
                          controller: _nome,
                          textCapitalization: TextCapitalization.words,
                          textInputAction: TextInputAction.next,
                          autofillHints: const [AutofillHints.name],
                          decoration: campo(
                            context,
                            'Seu nome',
                            icone: Icons.person_outline,
                          ),
                          validator: (v) => _obrigatorio(v, min: 2),
                        ),
                        const SizedBox(height: 14),
                      ],
                      TextFormField(
                        controller: _email,
                        keyboardType: TextInputType.emailAddress,
                        textInputAction: TextInputAction.next,
                        autofillHints: const [AutofillHints.email],
                        decoration: campo(
                          context,
                          'E-mail',
                          icone: Icons.mail_outline,
                        ),
                        validator: (v) =>
                            (v == null || !v.contains('@') || !v.contains('.'))
                            ? 'Informe um e-mail válido'
                            : null,
                      ),
                      const SizedBox(height: 14),
                      TextFormField(
                        controller: _senha,
                        obscureText: !_verSenha,
                        textInputAction: TextInputAction.done,
                        onFieldSubmitted: (_) => _enviar(),
                        autofillHints: [
                          _criandoConta
                              ? AutofillHints.newPassword
                              : AutofillHints.password,
                        ],
                        decoration: campo(
                          context,
                          'Senha',
                          icone: Icons.lock_outline,
                          dica: _criandoConta ? 'Mínimo de 8 caracteres' : null,
                          sufixo: IconButton(
                            tooltip: _verSenha
                                ? 'Ocultar senha'
                                : 'Mostrar senha',
                            icon: Icon(
                              _verSenha
                                  ? Icons.visibility_off_outlined
                                  : Icons.visibility_outlined,
                            ),
                            onPressed: () =>
                                setState(() => _verSenha = !_verSenha),
                          ),
                        ),
                        validator: (v) => _obrigatorio(
                          v,
                          min: _criandoConta ? 8 : 1,
                          msg: _criandoConta
                              ? 'Use pelo menos 8 caracteres'
                              : 'Informe sua senha',
                        ),
                      ),
                      if (_erro != null) ...[
                        const SizedBox(height: 16),
                        _Mensagem(
                          texto: _erro!,
                          cor: cs.error,
                          icone: Icons.error_outline,
                        ),
                        if (_pendentesOutraConta > 0)
                          TextButton(
                            onPressed: _carregando
                                ? null
                                : () => _enviar(descartarPendentes: true),
                            child: Text(
                              'Descartar $_pendentesOutraConta leitura(s) e entrar',
                              style: TextStyle(color: cs.error),
                            ),
                          ),
                      ],
                      const SizedBox(height: 24),
                      BotaoLargo(
                        carregando: _carregando,
                        onPressed: () {
                          HapticFeedback.selectionClick();
                          _enviar();
                        },
                        child: Text(_criandoConta ? 'Criar conta' : 'Entrar'),
                      ),
                      const SizedBox(height: 8),
                      TextButton(
                        onPressed: _carregando
                            ? null
                            : () => setState(() {
                                _criandoConta = !_criandoConta;
                                _erro = null;
                              }),
                        child: Text(
                          _criandoConta
                              ? 'Já tenho conta'
                              : 'Quero testar com minha empresa',
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _Mensagem extends StatelessWidget {
  const _Mensagem({
    required this.texto,
    required this.cor,
    required this.icone,
  });
  final String texto;
  final Color cor;
  final IconData icone;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      liveRegion: true,
      child: Container(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: cor.withAlpha(24),
          borderRadius: BorderRadius.circular(14),
        ),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(icone, color: cor, size: 20),
            const SizedBox(width: 10),
            Expanded(
              child: Text(
                texto,
                style: TextStyle(color: cor, fontWeight: FontWeight.w600),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
