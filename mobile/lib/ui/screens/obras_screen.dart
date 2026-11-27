import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/api_client.dart';
import '../../core/local_db.dart';
import '../../core/models.dart';
import '../../state/auth_state.dart';
import '../../state/obra_controller.dart';
import '../theme.dart';
import '../widgets/comuns.dart';
import 'obra_screen.dart';

class ObrasScreen extends StatefulWidget {
  const ObrasScreen({super.key});
  @override
  State<ObrasScreen> createState() => _ObrasScreenState();
}

class _ObrasScreenState extends State<ObrasScreen> {
  List<Obra>? _obras;
  bool _offline = false;
  String? _erro;

  @override
  void initState() {
    super.initState();
    _carregar();
  }

  Future<void> _carregar() async {
    final api = context.read<ApiClient>();
    final db = context.read<LocalDb>();
    try {
      final j = await api.get('/obras') as List;
      final obras = j
          .map((e) => Obra.fromJson(e as Map<String, dynamic>))
          .toList();
      await db.salvarObras(obras);
      if (mounted) {
        setState(() {
          _obras = obras;
          _offline = false;
          _erro = null;
        });
      }
    } on ApiException catch (e) {
      final cache = e.offline ? await db.obras() : null;
      if (!mounted) return;
      setState(() {
        if (cache != null) {
          _obras = cache;
          _offline = true;
          _erro = null;
        } else {
          _erro = e.message;
        }
      });
    }
  }

  Future<void> _novaObra() async {
    final nome = TextEditingController();
    final criar = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Nova obra'),
        content: TextField(
          controller: nome,
          autofocus: true,
          textCapitalization: TextCapitalization.sentences,
          decoration: campo(
            ctx,
            'Nome da obra ou local',
            dica: 'Ex.: Almoxarifado Central',
          ),
          onSubmitted: (_) => Navigator.pop(ctx, true),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Cancelar'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(minimumSize: const Size(64, 44)),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Criar'),
          ),
        ],
      ),
    );
    final texto = nome.text.trim();
    nome.dispose();
    if (criar != true || texto.isEmpty || !mounted) return;
    try {
      await context.read<ApiClient>().post('/obras', {'nome': texto});
      await _carregar();
    } on ApiException catch (e) {
      if (mounted)
        avisar(
          context,
          e.offline ? 'Conecte-se à internet para criar uma obra.' : e.message,
          erro: true,
        );
    }
  }

  void _abrir(Obra obra) {
    final auth = context.read<AuthState>();
    Navigator.of(context)
        .push(
          MaterialPageRoute(
            builder: (_) => ChangeNotifierProvider(
              create: (c) => ObraController(
                obra: obra,
                usuario: auth.usuario!,
                api: c.read<ApiClient>(),
                db: c.read<LocalDb>(),
              ),
              child: const ObraScreen(),
            ),
          ),
        )
        .then((_) => _carregar());
  }

  void _perfil() {
    showModalBottomSheet(
      context: context,
      showDragHandle: true,
      isScrollControlled: true,
      builder: (_) => const _PerfilSheet(),
    );
  }

  @override
  Widget build(BuildContext context) {
    final usuario = context.watch<AuthState>().usuario!;
    final cs = Theme.of(context).colorScheme;
    final obras = _obras;

    Widget corpo;
    if (obras == null && _erro == null) {
      corpo = const Center(child: CircularProgressIndicator());
    } else if (_erro != null && obras == null) {
      corpo = EstadoVazio(
        icone: Icons.cloud_off,
        titulo: 'Não foi possível carregar',
        mensagem: _erro!,
        acao: FilledButton.icon(
          style: FilledButton.styleFrom(minimumSize: const Size(160, 48)),
          onPressed: _carregar,
          icon: const Icon(Icons.refresh),
          label: const Text('Tentar de novo'),
        ),
      );
    } else if (obras!.isEmpty) {
      corpo = EstadoVazio(
        icone: Icons.inventory_2_outlined,
        titulo: 'Nenhuma obra ainda',
        mensagem: usuario.admin
            ? 'Crie a primeira obra e importe a planilha do inventário para começar a auditar.'
            : 'Peça a um administrador para criar uma obra para você.',
        acao: usuario.admin
            ? FilledButton.icon(
                style: FilledButton.styleFrom(minimumSize: const Size(200, 52)),
                onPressed: _novaObra,
                icon: const Icon(Icons.add),
                label: const Text('Criar primeira obra'),
              )
            : null,
      );
    } else {
      corpo = ListView.separated(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 96),
        itemCount: obras.length,
        separatorBuilder: (_, __) => const SizedBox(height: 12),
        itemBuilder: (_, i) =>
            _CartaoObra(obra: obras[i], aoTocar: () => _abrir(obras[i])),
      );
    }

    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Obras',
              style: Theme.of(context).textTheme.titleLarge
                  ?.copyWith(fontWeight: FontWeight.w800),
            ),
            Text(
              'Olá, ${usuario.nome.split(' ').first}',
              style: Theme.of(context).textTheme.bodySmall
                  ?.copyWith(color: cs.onSurfaceVariant),
            ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Minha conta',
            icon: const Icon(Icons.account_circle_outlined, size: 28),
            onPressed: _perfil,
          ),
          const SizedBox(width: 4),
        ],
      ),
      floatingActionButton: usuario.admin && (obras?.isNotEmpty ?? false)
          ? FloatingActionButton.extended(
              onPressed: _novaObra,
              icon: const Icon(Icons.add),
              label: const Text('Nova obra'),
            )
          : null,
      body: Column(
        children: [
          if (_offline)
            Container(
              width: double.infinity,
              color: Cores.of(context).alerta.withAlpha(28),
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
              child: Row(
                children: [
                  Icon(
                    Icons.cloud_off,
                    size: 18,
                    color: Cores.of(context).alerta,
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      'Sem conexão • mostrando obras salvas no aparelho',
                      style: TextStyle(
                        color: Cores.of(context).alerta,
                        fontWeight: FontWeight.w600,
                        fontSize: 13,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          Expanded(
            child: RefreshIndicator(onRefresh: _carregar, child: corpo),
          ),
        ],
      ),
    );
  }
}

class _CartaoObra extends StatelessWidget {
  const _CartaoObra({required this.obra, required this.aoTocar});
  final Obra obra;
  final VoidCallback aoTocar;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final pct = (obra.progresso * 100).round();
    return Semantics(
      button: true,
      label: '${obra.nome}, ${obra.auditados} de ${obra.total} auditados',
      child: Material(
        color: Theme.of(context).brightness == Brightness.light
            ? Colors.white
            : cs.surfaceContainer,
        borderRadius: BorderRadius.circular(20),
        child: InkWell(
          borderRadius: BorderRadius.circular(20),
          onTap: aoTocar,
          child: Padding(
            padding: const EdgeInsets.all(18),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        obra.nome,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: Theme.of(context).textTheme.titleMedium
                            ?.copyWith(fontWeight: FontWeight.w700),
                      ),
                    ),
                    if (obra.fechada)
                      StatusChip(
                        texto: 'Fechada',
                        icone: Icons.lock_outline,
                        cor: cs.onSurfaceVariant,
                      ),
                    const Icon(Icons.chevron_right),
                  ],
                ),
                const SizedBox(height: 14),
                ClipRRect(
                  borderRadius: BorderRadius.circular(8),
                  child: LinearProgressIndicator(
                    value: obra.progresso,
                    minHeight: 10,
                  ),
                ),
                const SizedBox(height: 10),
                Text(
                  obra.total == 0
                      ? 'Sem itens importados'
                      : '${obra.auditados} de ${obra.total} auditados • $pct%',
                  style: TextStyle(color: cs.onSurfaceVariant, fontSize: 13),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _PerfilSheet extends StatelessWidget {
  const _PerfilSheet();

  @override
  Widget build(BuildContext context) {
    final auth = context.read<AuthState>();
    final u = auth.usuario!;
    final cs = Theme.of(context).colorScheme;
    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                CircleAvatar(
                  radius: 26,
                  backgroundColor: cs.primaryContainer,
                  child: Text(
                    u.nome.isEmpty ? '?' : u.nome[0].toUpperCase(),
                    style: TextStyle(
                      fontSize: 22,
                      fontWeight: FontWeight.w800,
                      color: cs.onPrimaryContainer,
                    ),
                  ),
                ),
                const SizedBox(width: 14),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        u.nome,
                        style: Theme.of(context).textTheme.titleMedium
                            ?.copyWith(fontWeight: FontWeight.w700),
                      ),
                      Text(
                        u.email,
                        style: TextStyle(color: cs.onSurfaceVariant),
                      ),
                    ],
                  ),
                ),
                StatusChip(
                  texto: u.papel[0].toUpperCase() + u.papel.substring(1),
                  icone: Icons.badge_outlined,
                  cor: cs.primary,
                ),
              ],
            ),
            const SizedBox(height: 20),
            FutureBuilder<Map<String, dynamic>>(
              future: auth.empresa(),
              builder: (context, s) {
                if (!s.hasData) {
                  return s.hasError
                      ? const SizedBox.shrink()
                      : const LinearProgressIndicator();
                }
                final e = s.data!;
                final lim = Map<String, dynamic>.from(e['limites'] as Map);
                final uso = Map<String, dynamic>.from(e['uso'] as Map);
                final plano = e['plano'] as String;
                String? restante;
                final ate = DateTime.tryParse(
                  (plano == 'trial' ? e['trial_ate'] : e['assinatura_ate'])
                          as String? ??
                      '',
                );
                if (ate != null) {
                  final dias = ate.difference(DateTime.now().toUtc()).inDays;
                  restante = dias < 0 ? 'Expirado' : 'Restam $dias dia(s)';
                }
                Widget barra(String rotulo, String chave) {
                  final usado = (uso[chave] as num).toInt(),
                      max = (lim[chave] as num).toInt();
                  return Padding(
                    padding: const EdgeInsets.only(top: 10),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          mainAxisAlignment: MainAxisAlignment.spaceBetween,
                          children: [
                            Text(rotulo, style: const TextStyle(fontSize: 13)),
                            Text(
                              '$usado / $max',
                              style: TextStyle(
                                fontSize: 13,
                                color: cs.onSurfaceVariant,
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 4),
                        ClipRRect(
                          borderRadius: BorderRadius.circular(6),
                          child: LinearProgressIndicator(
                            value: max == 0
                                ? 0
                                : (usado / max).clamp(0, 1).toDouble(),
                            minHeight: 6,
                          ),
                        ),
                      ],
                    ),
                  );
                }

                return Container(
                  padding: const EdgeInsets.all(16),
                  decoration: BoxDecoration(
                    color: cs.surfaceContainerHighest,
                    borderRadius: BorderRadius.circular(16),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Expanded(
                            child: Text(
                              '${e['nome']}',
                              style: const TextStyle(
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                          StatusChip(
                            texto:
                                'Plano ${plano[0].toUpperCase()}${plano.substring(1)}${restante == null ? '' : ' • $restante'}',
                            icone: Icons.workspace_premium_outlined,
                            cor: cs.primary,
                          ),
                        ],
                      ),
                      barra('Obras', 'obras'),
                      barra('Itens', 'itens'),
                      barra('Usuários', 'usuarios'),
                    ],
                  ),
                );
              },
            ),
            const SizedBox(height: 20),
            BotaoLargo(
              contorno: true,
              onPressed: () async {
                final nav = Navigator.of(context);
                final db = context.read<LocalDb>();
                final pend = await db.contarFila();
                if (!context.mounted) return;
                final ok = await confirmar(
                  context,
                  titulo: 'Sair da conta?',
                  mensagem: pend > 0
                      ? 'Há $pend leitura(s) que ainda não foram enviadas. Se sair agora, elas serão perdidas. Conecte-se e sincronize antes.'
                      : 'Os dados salvos neste aparelho serão removidos.',
                  botao: pend > 0 ? 'Sair e perder' : 'Sair',
                  destrutivo: pend > 0,
                );
                if (ok) {
                  nav.pop();
                  await auth.sair();
                }
              },
              child: const Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Icon(Icons.logout),
                  SizedBox(width: 8),
                  Text('Sair'),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
