import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../state/obra_controller.dart';
import '../widgets/comuns.dart';

Future<void> mostrarSemPatrimonioSheet(
  BuildContext context,
  ObraController ctrl,
) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    useSafeArea: true,
    builder: (_) => _SemPatrimonioSheet(ctrl: ctrl),
  );
}

class _SemPatrimonioSheet extends StatefulWidget {
  const _SemPatrimonioSheet({required this.ctrl});
  final ObraController ctrl;
  @override
  State<_SemPatrimonioSheet> createState() => _SemPatrimonioSheetState();
}

class _SemPatrimonioSheetState extends State<_SemPatrimonioSheet> {
  final _descricao = TextEditingController();
  final _local = TextEditingController();
  final _obs = TextEditingController();
  int _quantidade = 1;
  String? _erro;
  bool _salvando = false;

  @override
  void dispose() {
    _descricao.dispose();
    _local.dispose();
    _obs.dispose();
    super.dispose();
  }

  Future<void> _salvar() async {
    if (_descricao.text.trim().isEmpty || _local.text.trim().isEmpty) {
      setState(() => _erro = 'Preencha a descrição e o local.');
      return;
    }
    final duplicado = widget.ctrl.itens.any(
      (i) =>
          i.ehSemPatrimonio &&
          i.descricao.toLowerCase() == _descricao.text.trim().toLowerCase(),
    );
    if (duplicado) {
      setState(
        () => _erro = 'Já existe um item sem patrimônio com essa descrição.',
      );
      return;
    }
    setState(() {
      _salvando = true;
      _erro = null;
    });
    final messenger = ScaffoldMessenger.of(context);
    final nav = Navigator.of(context);
    await widget.ctrl.cadastrarSemPatrimonio(
      descricao: _descricao.text,
      local: _local.text,
      obs: _obs.text.trim(),
      quantidade: _quantidade,
    );
    HapticFeedback.mediumImpact();
    nav.pop();
    messenger.hideCurrentSnackBar();
    messenger.showSnackBar(
      const SnackBar(content: Text('Item sem patrimônio cadastrado')),
    );
  }

  @override
  Widget build(BuildContext context) {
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
            Text(
              'Item sem patrimônio',
              style: Theme.of(context).textTheme.titleLarge
                  ?.copyWith(fontWeight: FontWeight.w800),
            ),
            const SizedBox(height: 4),
            Text(
              'Para bens encontrados sem etiqueta.',
              style: TextStyle(color: cs.onSurfaceVariant),
            ),
            const SizedBox(height: 16),
            TextField(
              controller: _descricao,
              autofocus: true,
              textCapitalization: TextCapitalization.sentences,
              decoration: campo(
                context,
                'Descrição do item',
                icone: Icons.description_outlined,
                dica: 'Ex.: Mesa de escritório',
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _local,
              textCapitalization: TextCapitalization.sentences,
              decoration: campo(
                context,
                'Local / setor',
                icone: Icons.place_outlined,
                dica: 'Ex.: Escritório 3',
              ),
            ),
            const SizedBox(height: 12),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
              decoration: BoxDecoration(
                border: Border.all(color: cs.outlineVariant),
                borderRadius: BorderRadius.circular(14),
                color: Theme.of(context).brightness == Brightness.light
                    ? Colors.white
                    : cs.surfaceContainerHighest,
              ),
              child: Row(
                children: [
                  const SizedBox(width: 8),
                  const Icon(Icons.numbers),
                  const SizedBox(width: 12),
                  const Expanded(
                    child: Text('Quantidade', style: TextStyle(fontSize: 16)),
                  ),
                  IconButton.filledTonal(
                    tooltip: 'Diminuir',
                    onPressed: _quantidade > 1
                        ? () => setState(() => _quantidade--)
                        : null,
                    icon: const Icon(Icons.remove),
                  ),
                  SizedBox(
                    width: 44,
                    child: Text(
                      '$_quantidade',
                      textAlign: TextAlign.center,
                      style: const TextStyle(
                        fontSize: 18,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                  IconButton.filledTonal(
                    tooltip: 'Aumentar',
                    onPressed: () => setState(() => _quantidade++),
                    icon: const Icon(Icons.add),
                  ),
                ],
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
              ),
            ),
            if (_erro != null) ...[
              const SizedBox(height: 12),
              Text(
                _erro!,
                style: TextStyle(color: cs.error, fontWeight: FontWeight.w600),
              ),
            ],
            const SizedBox(height: 20),
            BotaoLargo(
              carregando: _salvando,
              onPressed: _salvar,
              child: const Text('Cadastrar item'),
            ),
          ],
        ),
      ),
    );
  }
}
