import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/api_client.dart';
import '../../state/obra_controller.dart';
import '../theme.dart';
import '../widgets/comuns.dart';

class PainelTab extends StatelessWidget {
  const PainelTab({super.key});

  @override
  Widget build(BuildContext context) {
    final ctrl = context.watch<ObraController>();
    final r = ctrl.resumo;
    final cs = Theme.of(context).colorScheme;
    final c = Cores.of(context);
    final locais = ctrl.porLocal();
    final pct = (r.progresso * 100).toStringAsFixed(
      r.progresso == 1 || r.progresso == 0 ? 0 : 1,
    );

    Widget cartao(IconData icone, String rotulo, int valor, Color cor) =>
        Expanded(
          child: Container(
            padding: const EdgeInsets.all(14),
            decoration: BoxDecoration(
              color: Theme.of(context).brightness == Brightness.light
                  ? Colors.white
                  : cs.surfaceContainer,
              borderRadius: BorderRadius.circular(18),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(icone, color: cor),
                const SizedBox(height: 10),
                Text(
                  '$valor',
                  style: Theme.of(context).textTheme.headlineSmall
                      ?.copyWith(fontWeight: FontWeight.w800),
                ),
                Text(
                  rotulo,
                  style: TextStyle(color: cs.onSurfaceVariant, fontSize: 13),
                ),
              ],
            ),
          ),
        );

    return RefreshIndicator(
      onRefresh: ctrl.sincronizar,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
        children: [
          // ---------- progresso geral ----------
          Container(
            padding: const EdgeInsets.all(20),
            decoration: BoxDecoration(
              color: Theme.of(context).brightness == Brightness.light
                  ? Colors.white
                  : cs.surfaceContainer,
              borderRadius: BorderRadius.circular(24),
            ),
            child: Row(
              children: [
                Semantics(
                  label: 'Progresso: $pct por cento',
                  child: SizedBox(
                    width: 112,
                    height: 112,
                    child: Stack(
                      alignment: Alignment.center,
                      children: [
                        SizedBox.expand(
                          child: CircularProgressIndicator(
                            value: r.progresso,
                            strokeWidth: 11,
                            strokeCap: StrokeCap.round,
                            backgroundColor: cs.surfaceContainerHighest,
                          ),
                        ),
                        Text(
                          '$pct%',
                          style: Theme.of(context).textTheme.headlineSmall
                              ?.copyWith(fontWeight: FontWeight.w800),
                        ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(width: 20),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Progresso da auditoria',
                        style: Theme.of(context).textTheme.titleMedium
                            ?.copyWith(fontWeight: FontWeight.w700),
                      ),
                      const SizedBox(height: 6),
                      Text(
                        r.total == 0
                            ? 'Nenhum item importado'
                            : '${r.auditados} de ${r.total} itens da planilha',
                        style: TextStyle(color: cs.onSurfaceVariant),
                      ),
                      if (r.total > 0 && r.pendentes == 0) ...[
                        const SizedBox(height: 8),
                        StatusChip(
                          texto: 'Tudo conferido',
                          icone: Icons.verified_outlined,
                          cor: c.sucesso,
                        ),
                      ],
                    ],
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              cartao(
                Icons.check_circle_outline,
                'Auditados',
                r.auditados,
                c.sucesso,
              ),
              const SizedBox(width: 12),
              cartao(Icons.schedule, 'Pendentes', r.pendentes, c.alerta),
            ],
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              cartao(Icons.add_circle_outline, 'Sobras', r.sobras, cs.primary),
              const SizedBox(width: 12),
              cartao(
                Icons.label_off_outlined,
                'Sem patrimônio',
                r.semPatrimonio,
                c.destaque,
              ),
            ],
          ),

          // ---------- por local ----------
          if (locais.length > 1 ||
              (locais.isNotEmpty && locais.first.local != '(sem local)')) ...[
            const SizedBox(height: 24),
            Text(
              'Por local',
              style: Theme.of(context).textTheme.titleMedium
                  ?.copyWith(fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 8),
            for (final l in locais)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Expanded(
                          child: Text(
                            l.local,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(fontWeight: FontWeight.w600),
                          ),
                        ),
                        Text(
                          '${l.auditados}/${l.total}',
                          style: TextStyle(color: cs.onSurfaceVariant),
                        ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    ClipRRect(
                      borderRadius: BorderRadius.circular(6),
                      child: LinearProgressIndicator(
                        value: l.progresso,
                        minHeight: 8,
                      ),
                    ),
                  ],
                ),
              ),
          ],

          // ---------- sincronizacao ----------
          const SizedBox(height: 24),
          BotaoLargo(
            contorno: true,
            carregando: ctrl.sincronizando,
            onPressed: ctrl.sincronizar,
            child: Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                const Icon(Icons.sync),
                const SizedBox(width: 8),
                Text(
                  ctrl.pendentesSync > 0
                      ? 'Sincronizar agora (${ctrl.pendentesSync} pendentes)'
                      : 'Sincronizar agora',
                ),
              ],
            ),
          ),
          if (ctrl.erroSync != null && ctrl.pendentesSync > 0)
            TextButton(
              onPressed: () async {
                final ok = await confirmar(
                  context,
                  titulo: 'Descartar leituras pendentes?',
                  mensagem:
                      'As ${ctrl.pendentesSync} leituras que não puderam ser enviadas serão apagadas deste aparelho.',
                  botao: 'Descartar',
                  destrutivo: true,
                );
                if (ok) await ctrl.descartarFila();
              },
              child: Text(
                'Descartar ${ctrl.pendentesSync} leituras que não puderam ser enviadas',
              ),
            ),

          // ---------- administrador ----------
          if (ctrl.usuario.admin) ...[
            const SizedBox(height: 24),
            Text(
              'Administração',
              style: Theme.of(context).textTheme.titleMedium
                  ?.copyWith(fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 8),
            BotaoLargo(
              contorno: true,
              onPressed: () async {
                final fechada = ctrl.obra.fechada;
                final ok = await confirmar(
                  context,
                  titulo: fechada
                      ? 'Reabrir inventário?'
                      : 'Fechar inventário?',
                  mensagem: fechada
                      ? 'Auditores poderão voltar a registrar leituras.'
                      : 'Ninguém poderá mais auditar ou cadastrar itens até você reabrir. Use ao concluir a contagem.',
                  botao: fechada ? 'Reabrir' : 'Fechar inventário',
                );
                if (!ok || !context.mounted) return;
                try {
                  await ctrl.alternarFechamento();
                } on ApiException catch (e) {
                  if (context.mounted)
                    avisar(
                      context,
                      e.offline
                          ? 'Conecte-se à internet para esta ação.'
                          : e.message,
                      erro: true,
                    );
                }
              },
              child: Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Icon(
                    ctrl.obra.fechada
                        ? Icons.lock_open_outlined
                        : Icons.lock_outline,
                  ),
                  const SizedBox(width: 8),
                  Text(
                    ctrl.obra.fechada
                        ? 'Reabrir inventário'
                        : 'Fechar inventário',
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
}
