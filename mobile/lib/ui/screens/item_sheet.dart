import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../../core/api_client.dart';
import '../../core/models.dart';
import '../../state/obra_controller.dart';
import '../theme.dart';
import '../widgets/comuns.dart';

/// Resultado de uma leitura/toque: item pendente, ja auditado ou nao encontrado.
Future<void> mostrarItemSheet(
  BuildContext context,
  ObraController ctrl, {
  Item? item,
  required String codigoLido,
}) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    useSafeArea: true,
    builder: (_) => ChangeNotifierProvider.value(
      value: ctrl,
      child: _ItemSheet(item: item, codigoLido: codigoLido),
    ),
  );
}

class _ItemSheet extends StatefulWidget {
  const _ItemSheet({required this.item, required this.codigoLido});
  final Item? item;
  final String codigoLido;
  @override
  State<_ItemSheet> createState() => _ItemSheetState();
}

class _ItemSheetState extends State<_ItemSheet> {
  final _obs = TextEditingController();
  final _local = TextEditingController();
  final _descricao = TextEditingController();
  bool _trabalhando = false;
  String? _erro;

  @override
  void initState() {
    super.initState();
    _local.text = widget.item?.local ?? '';
  }

  @override
  void dispose() {
    _obs.dispose();
    _local.dispose();
    _descricao.dispose();
    super.dispose();
  }

  void _concluir(String mensagem) {
    final messenger = ScaffoldMessenger.of(context);
    HapticFeedback.mediumImpact();
    Navigator.pop(context);
    messenger.hideCurrentSnackBar();
    messenger.showSnackBar(
      SnackBar(
        content: Row(
          children: [
            const Icon(Icons.check_circle, color: Colors.white),
            const SizedBox(width: 10),
            Expanded(child: Text(mensagem)),
          ],
        ),
      ),
    );
  }

  Future<void> _executar(Future<void> Function() acao, String ok) async {
    setState(() {
      _trabalhando = true;
      _erro = null;
    });
    try {
      await acao();
      if (mounted) _concluir(ok);
    } on ApiException catch (e) {
      if (mounted)
        setState(
          () =>
              _erro = e.offline ? 'Essa ação precisa de internet.' : e.message,
        );
    } finally {
      if (mounted) setState(() => _trabalhando = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final ctrl = context.watch<ObraController>();
    final item = widget.item;
    final cs = Theme.of(context).colorScheme;
    return Padding(
      padding: EdgeInsets.only(
        bottom: MediaQuery.of(context).viewInsets.bottom,
      ),
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (item == null)
              ..._naoEncontrado(ctrl, cs)
            else if (item.auditado)
              ..._jaAuditado(ctrl, item, cs)
            else
              ..._pendente(ctrl, item, cs),
            if (_erro != null) ...[
              const SizedBox(height: 12),
              Text(
                _erro!,
                style: TextStyle(color: cs.error, fontWeight: FontWeight.w600),
              ),
            ],
          ],
        ),
      ),
    );
  }

  // ---------------- item da planilha ainda pendente ----------------
  List<Widget> _pendente(ObraController ctrl, Item item, ColorScheme cs) => [
    _Cabecalho(item: item),
    const SizedBox(height: 20),
    if (ctrl.podeEditar) ...[
      TextField(
        controller: _local,
        textCapitalization: TextCapitalization.sentences,
        decoration: campo(
          context,
          'Local (opcional)',
          icone: Icons.place_outlined,
        ),
      ),
      const SizedBox(height: 12),
      TextField(
        controller: _obs,
        maxLines: 2,
        textCapitalization: TextCapitalization.sentences,
        decoration: campo(
          context,
          'Observações (opcional)',
          icone: Icons.notes,
          dica: 'Ex.: bom estado',
        ),
      ),
      const SizedBox(height: 20),
      BotaoLargo(
        carregando: _trabalhando,
        onPressed: () => _executar(
          () => ctrl.auditar(item, obs: _obs.text.trim(), local: _local.text),
          'Auditado: ${item.descricao}',
        ),
        child: const Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(Icons.check_circle_outline),
            SizedBox(width: 8),
            Text('Confirmar auditoria'),
          ],
        ),
      ),
      const SizedBox(height: 4),
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('Cancelar'),
      ),
    ] else
      _AvisoSomenteLeitura(fechada: ctrl.obra.fechada),
  ];

  // ---------------- ja auditado ----------------
  List<Widget> _jaAuditado(ObraController ctrl, Item item, ColorScheme cs) => [
    _Cabecalho(item: item),
    const SizedBox(height: 16),
    Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: Cores.of(context).sucesso.withAlpha(24),
        borderRadius: BorderRadius.circular(14),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'Este item já foi auditado',
            style: TextStyle(
              fontWeight: FontWeight.w700,
              color: Cores.of(context).sucesso,
            ),
          ),
          const SizedBox(height: 6),
          Text('${item.auditor ?? 'Auditor'} • ${fmtData(item.dataAuditoria)}'),
          if (item.observacoes.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Text('Obs.: ${item.observacoes}'),
            ),
        ],
      ),
    ),
    const SizedBox(height: 20),
    if (ctrl.usuario.admin && !ctrl.obra.fechada && !item.ehLocalPendenteEnvio)
      BotaoLargo(
        contorno: true,
        carregando: _trabalhando,
        onPressed: () async {
          final ok = await confirmar(
            context,
            titulo: item.tipo == 'normal'
                ? 'Desfazer auditoria?'
                : 'Remover item?',
            mensagem: item.tipo == 'normal'
                ? 'O item volta para Pendente e a ação fica registrada no histórico.'
                : 'Este item extra será removido do inventário.',
            botao: item.tipo == 'normal' ? 'Desfazer' : 'Remover',
            destrutivo: true,
          );
          if (!ok || !mounted) return;
          await _executar(
            () => item.tipo == 'normal'
                ? ctrl.desfazerAuditoria(item)
                : ctrl.removerExtra(item),
            item.tipo == 'normal' ? 'Auditoria desfeita' : 'Item removido',
          );
        },
        child: Text(
          item.tipo == 'normal' ? 'Desfazer auditoria' : 'Remover item',
        ),
      ),
    TextButton(
      onPressed: () => Navigator.pop(context),
      child: const Text('Fechar'),
    ),
  ];

  // ---------------- nao encontrado ----------------
  List<Widget> _naoEncontrado(ObraController ctrl, ColorScheme cs) => [
    Row(
      children: [
        Container(
          width: 52,
          height: 52,
          decoration: BoxDecoration(
            color: cs.errorContainer,
            shape: BoxShape.circle,
          ),
          child: Icon(Icons.search_off, color: cs.onErrorContainer),
        ),
        const SizedBox(width: 14),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Item não encontrado',
                style: Theme.of(context).textTheme.titleLarge
                    ?.copyWith(fontWeight: FontWeight.w800),
              ),
              Text(
                widget.codigoLido,
                style: TextStyle(
                  color: cs.onSurfaceVariant,
                  fontFamily: 'monospace',
                  fontSize: 16,
                ),
              ),
            ],
          ),
        ),
      ],
    ),
    const SizedBox(height: 12),
    Text(
      'Esse código não está na planilha. Se o bem está fisicamente aqui, cadastre como sobra.',
      style: TextStyle(color: cs.onSurfaceVariant),
    ),
    const SizedBox(height: 16),
    if (ctrl.podeEditar) ...[
      TextField(
        controller: _descricao,
        autofocus: true,
        textCapitalization: TextCapitalization.sentences,
        decoration: campo(
          context,
          'Descrição do bem',
          icone: Icons.description_outlined,
          dica: 'Ex.: Computador Dell',
        ),
      ),
      const SizedBox(height: 12),
      TextField(
        controller: _local,
        textCapitalization: TextCapitalization.sentences,
        decoration: campo(
          context,
          'Local (opcional)',
          icone: Icons.place_outlined,
        ),
      ),
      const SizedBox(height: 20),
      BotaoLargo(
        carregando: _trabalhando,
        onPressed: () {
          if (_descricao.text.trim().isEmpty) {
            setState(() => _erro = 'Descreva o bem para cadastrar.');
            return;
          }
          _executar(
            () => ctrl.cadastrarSobra(
              codigo: widget.codigoLido,
              descricao: _descricao.text,
              local: _local.text,
            ),
            'Sobra cadastrada',
          );
        },
        child: const Text('Cadastrar como sobra'),
      ),
      const SizedBox(height: 4),
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('Ler outro código'),
      ),
    ] else
      _AvisoSomenteLeitura(fechada: ctrl.obra.fechada),
  ];
}

class _Cabecalho extends StatelessWidget {
  const _Cabecalho({required this.item});
  final Item item;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            ChipDoItem(item),
            const Spacer(),
            if (item.ehLocalPendenteEnvio)
              Text(
                'envio pendente',
                style: TextStyle(color: cs.onSurfaceVariant, fontSize: 12),
              ),
          ],
        ),
        const SizedBox(height: 12),
        Text(
          item.descricao,
          style: Theme.of(context).textTheme.titleLarge
              ?.copyWith(fontWeight: FontWeight.w800),
        ),
        const SizedBox(height: 4),
        Text(
          item.codigo,
          style: TextStyle(
            color: cs.onSurfaceVariant,
            fontFamily: 'monospace',
            fontSize: 16,
          ),
        ),
        if (item.local.isNotEmpty) ...[
          const SizedBox(height: 4),
          Row(
            children: [
              Icon(Icons.place_outlined, size: 16, color: cs.onSurfaceVariant),
              const SizedBox(width: 4),
              Text(item.local, style: TextStyle(color: cs.onSurfaceVariant)),
            ],
          ),
        ],
      ],
    );
  }
}

class _AvisoSomenteLeitura extends StatelessWidget {
  const _AvisoSomenteLeitura({required this.fechada});
  final bool fechada;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: cs.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(14),
      ),
      child: Row(
        children: [
          const Icon(Icons.lock_outline),
          const SizedBox(width: 10),
          Expanded(
            child: Text(
              fechada
                  ? 'Inventário fechado: não é possível alterar.'
                  : 'Seu perfil é somente leitura.',
            ),
          ),
        ],
      ),
    );
  }
}
