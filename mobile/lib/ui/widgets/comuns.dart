import 'package:flutter/material.dart';

import '../../core/models.dart';
import '../../state/obra_controller.dart';
import '../theme.dart';

class StatusChip extends StatelessWidget {
  const StatusChip({
    super.key,
    required this.texto,
    required this.icone,
    required this.cor,
  });
  final String texto;
  final IconData icone;
  final Color cor;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
        color: cor.withAlpha(32),
        borderRadius: BorderRadius.circular(20),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icone, size: 14, color: cor),
          const SizedBox(width: 4),
          Text(
            texto,
            style: TextStyle(
              color: cor,
              fontSize: 12,
              fontWeight: FontWeight.w700,
            ),
          ),
        ],
      ),
    );
  }
}

/// Status do item: icone + texto + cor (acessivel para daltonicos).
class ChipDoItem extends StatelessWidget {
  const ChipDoItem(this.item, {super.key});
  final Item item;

  @override
  Widget build(BuildContext context) {
    final c = Cores.of(context);
    if (item.ehSobra) {
      return StatusChip(
        texto: 'Sobra',
        icone: Icons.add_circle_outline,
        cor: Theme.of(context).colorScheme.primary,
      );
    }
    if (item.ehSemPatrimonio) {
      return StatusChip(
        texto: 'Sem patrimônio',
        icone: Icons.label_off_outlined,
        cor: c.destaque,
      );
    }
    return item.auditado
        ? StatusChip(
            texto: 'Auditado',
            icone: Icons.check_circle,
            cor: c.sucesso,
          )
        : StatusChip(texto: 'Pendente', icone: Icons.schedule, cor: c.alerta);
  }
}

class EstadoVazio extends StatelessWidget {
  const EstadoVazio({
    super.key,
    required this.icone,
    required this.titulo,
    required this.mensagem,
    this.acao,
  });
  final IconData icone;
  final String titulo, mensagem;
  final Widget? acao;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 88,
              height: 88,
              decoration: BoxDecoration(
                color: cs.primaryContainer,
                shape: BoxShape.circle,
              ),
              child: Icon(icone, size: 40, color: cs.onPrimaryContainer),
            ),
            const SizedBox(height: 20),
            Text(
              titulo,
              style: Theme.of(context).textTheme.titleLarge,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 8),
            Text(
              mensagem,
              style: Theme.of(context).textTheme.bodyMedium
                  ?.copyWith(color: cs.onSurfaceVariant),
              textAlign: TextAlign.center,
            ),
            if (acao != null) ...[const SizedBox(height: 24), acao!],
          ],
        ),
      ),
    );
  }
}

/// Mostra sempre o estado real do sistema: offline, enviando, erro, pendencias.
class FaixaSync extends StatelessWidget {
  const FaixaSync({super.key, required this.ctrl});
  final ObraController ctrl;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final c = Cores.of(context);
    String? texto;
    IconData icone = Icons.cloud_off;
    Color cor = c.alerta;
    var acao = false;

    if (ctrl.erroSync != null) {
      texto = ctrl.erroSync!;
      icone = Icons.error_outline;
      cor = c.perigo;
      acao = true;
    } else if (ctrl.offline) {
      texto = ctrl.pendentesSync > 0
          ? 'Sem conexão • ${ctrl.pendentesSync} leitura(s) aguardando envio'
          : 'Sem conexão • você pode continuar auditando';
    } else if (ctrl.sincronizando && ctrl.pendentesSync > 0) {
      texto = 'Enviando ${ctrl.pendentesSync} leitura(s)…';
      icone = Icons.cloud_upload_outlined;
      cor = cs.primary;
    } else if (ctrl.obra.fechada) {
      texto = 'Inventário fechado • somente leitura';
      icone = Icons.lock_outline;
      cor = cs.onSurfaceVariant;
    }
    if (texto == null) return const SizedBox.shrink();

    return Semantics(
      liveRegion: true,
      child: Container(
        width: double.infinity,
        color: cor.withAlpha(28),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
        child: Row(
          children: [
            Icon(icone, size: 18, color: cor),
            const SizedBox(width: 10),
            Expanded(
              child: Text(
                texto,
                style: TextStyle(
                  color: cor,
                  fontWeight: FontWeight.w600,
                  fontSize: 13,
                ),
              ),
            ),
            if (acao) ...[
              TextButton(
                onPressed: ctrl.sincronizar,
                child: const Text('Tentar de novo'),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

void avisar(BuildContext context, String mensagem, {bool erro = false}) {
  final m = ScaffoldMessenger.of(context);
  m.hideCurrentSnackBar();
  m.showSnackBar(
    SnackBar(
      content: Text(mensagem),
      backgroundColor: erro ? Theme.of(context).colorScheme.error : null,
    ),
  );
}

Future<bool> confirmar(
  BuildContext context, {
  required String titulo,
  required String mensagem,
  required String botao,
  bool destrutivo = false,
}) async {
  final r = await showDialog<bool>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: Text(titulo),
      content: Text(mensagem),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(ctx, false),
          child: const Text('Cancelar'),
        ),
        FilledButton(
          style: destrutivo
              ? FilledButton.styleFrom(
                  backgroundColor: Theme.of(ctx).colorScheme.error,
                  foregroundColor: Theme.of(ctx).colorScheme.onError,
                  minimumSize: const Size(64, 44),
                )
              : FilledButton.styleFrom(minimumSize: const Size(64, 44)),
          onPressed: () => Navigator.pop(ctx, true),
          child: Text(botao),
        ),
      ],
    ),
  );
  return r ?? false;
}

InputDecoration campo(
  BuildContext context,
  String rotulo, {
  IconData? icone,
  String? dica,
  Widget? sufixo,
}) {
  final cs = Theme.of(context).colorScheme;
  OutlineInputBorder borda(Color cor, [double largura = 1]) =>
      OutlineInputBorder(
        borderRadius: BorderRadius.circular(14),
        borderSide: BorderSide(color: cor, width: largura),
      );
  return InputDecoration(
    labelText: rotulo,
    hintText: dica,
    prefixIcon: icone == null ? null : Icon(icone),
    suffixIcon: sufixo,
    filled: true,
    fillColor: Theme.of(context).brightness == Brightness.light
        ? Colors.white
        : cs.surfaceContainerHighest,
    enabledBorder: borda(cs.outlineVariant),
    focusedBorder: borda(cs.primary, 2),
    errorBorder: borda(cs.error),
    focusedErrorBorder: borda(cs.error, 2),
    contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 16),
  );
}

class BotaoLargo extends StatelessWidget {
  const BotaoLargo({
    super.key,
    required this.onPressed,
    required this.child,
    this.carregando = false,
    this.contorno = false,
  });
  final VoidCallback? onPressed;
  final Widget child;
  final bool carregando, contorno;

  @override
  Widget build(BuildContext context) {
    final conteudo = carregando
        ? const SizedBox(
            width: 22,
            height: 22,
            child: CircularProgressIndicator(strokeWidth: 2.5),
          )
        : child;
    return SizedBox(
      width: double.infinity,
      child: contorno
          ? OutlinedButton(
              onPressed: carregando ? null : onPressed,
              child: conteudo,
            )
          : FilledButton(
              onPressed: carregando ? null : onPressed,
              child: conteudo,
            ),
    );
  }
}
