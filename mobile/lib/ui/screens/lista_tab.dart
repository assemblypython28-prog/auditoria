import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/models.dart';
import '../../state/obra_controller.dart';
import '../theme.dart';
import '../widgets/comuns.dart';
import 'item_sheet.dart';

enum _Filtro { todos, pendentes, auditados, sobras, semPatrimonio }

class ListaTab extends StatefulWidget {
  const ListaTab({super.key});
  @override
  State<ListaTab> createState() => _ListaTabState();
}

class _ListaTabState extends State<ListaTab> {
  final _busca = TextEditingController();
  _Filtro _filtro = _Filtro.todos;

  @override
  void dispose() {
    _busca.dispose();
    super.dispose();
  }

  bool _passa(Item i) {
    switch (_filtro) {
      case _Filtro.todos:
        return true;
      case _Filtro.pendentes:
        return !i.auditado && i.tipo == 'normal';
      case _Filtro.auditados:
        return i.auditado && i.tipo == 'normal';
      case _Filtro.sobras:
        return i.ehSobra;
      case _Filtro.semPatrimonio:
        return i.ehSemPatrimonio;
    }
  }

  @override
  Widget build(BuildContext context) {
    final ctrl = context.watch<ObraController>();
    final cs = Theme.of(context).colorScheme;
    final termo = _busca.text.trim().toLowerCase();
    final visiveis = ctrl.itens
        .where(_passa)
        .where(
          (i) =>
              termo.isEmpty ||
              i.descricao.toLowerCase().contains(termo) ||
              i.codigo.toLowerCase().contains(termo),
        )
        .toList();

    final r = ctrl.resumo;
    final chips = <(_Filtro, String, int)>[
      (_Filtro.todos, 'Todos', ctrl.itens.length),
      (_Filtro.pendentes, 'Pendentes', r.pendentes),
      (_Filtro.auditados, 'Auditados', r.auditados),
      (_Filtro.sobras, 'Sobras', r.sobras),
      (_Filtro.semPatrimonio, 'Sem patrimônio', r.semPatrimonio),
    ];

    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
          child: TextField(
            controller: _busca,
            onChanged: (_) => setState(() {}),
            decoration: campo(
              context,
              'Buscar por código ou descrição',
              icone: Icons.search,
              sufixo: _busca.text.isEmpty
                  ? null
                  : IconButton(
                      tooltip: 'Limpar busca',
                      icon: const Icon(Icons.close),
                      onPressed: () => setState(_busca.clear),
                    ),
            ),
          ),
        ),
        SizedBox(
          height: 48,
          child: ListView.separated(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 16),
            itemCount: chips.length,
            separatorBuilder: (_, __) => const SizedBox(width: 8),
            itemBuilder: (_, i) {
              final (filtro, rotulo, n) = chips[i];
              return ChoiceChip(
                label: Text('$rotulo · $n'),
                selected: _filtro == filtro,
                onSelected: (_) => setState(() => _filtro = filtro),
              );
            },
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 6, 20, 2),
          child: Align(
            alignment: Alignment.centerLeft,
            child: Text(
              'Mostrando ${visiveis.length} de ${ctrl.itens.length}',
              style: TextStyle(color: cs.onSurfaceVariant, fontSize: 12),
            ),
          ),
        ),
        Expanded(
          child: RefreshIndicator(
            onRefresh: ctrl.sincronizar,
            child: ctrl.carregandoInicial
                ? const Center(child: CircularProgressIndicator())
                : visiveis.isEmpty
                ? ListView(
                    children: [
                      SizedBox(
                        height: 360,
                        child: EstadoVazio(
                          icone: ctrl.itens.isEmpty
                              ? Icons.upload_file_outlined
                              : Icons.filter_alt_off_outlined,
                          titulo: ctrl.itens.isEmpty
                              ? 'Inventário vazio'
                              : 'Nada encontrado',
                          mensagem: ctrl.itens.isEmpty
                              ? 'Importe a planilha desta obra pelo painel web ou pela API para começar.'
                              : 'Ajuste a busca ou o filtro.',
                        ),
                      ),
                    ],
                  )
                : ListView.builder(
                    padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
                    itemCount: visiveis.length,
                    itemBuilder: (_, i) => _LinhaItem(
                      item: visiveis[i],
                      aoTocar: () => mostrarItemSheet(
                        context,
                        ctrl,
                        item: visiveis[i],
                        codigoLido: visiveis[i].codigo,
                      ),
                    ),
                  ),
          ),
        ),
      ],
    );
  }
}

class _LinhaItem extends StatelessWidget {
  const _LinhaItem({required this.item, required this.aoTocar});
  final Item item;
  final VoidCallback aoTocar;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final c = Cores.of(context);
    final (icone, cor) = item.auditado
        ? (Icons.check_circle, c.sucesso)
        : (Icons.schedule, c.alerta);
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Material(
        color: Theme.of(context).brightness == Brightness.light
            ? Colors.white
            : cs.surfaceContainer,
        borderRadius: BorderRadius.circular(16),
        child: InkWell(
          borderRadius: BorderRadius.circular(16),
          onTap: aoTocar,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
            child: Row(
              children: [
                Container(
                  width: 42,
                  height: 42,
                  decoration: BoxDecoration(
                    color: cor.withAlpha(30),
                    shape: BoxShape.circle,
                  ),
                  child: Icon(icone, color: cor),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        item.descricao,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontWeight: FontWeight.w600,
                          fontSize: 15,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        item.local.isEmpty
                            ? item.codigo
                            : '${item.codigo} • ${item.local}',
                        style: TextStyle(
                          color: cs.onSurfaceVariant,
                          fontSize: 13,
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(width: 8),
                if (item.tipo != 'normal') ChipDoItem(item),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
