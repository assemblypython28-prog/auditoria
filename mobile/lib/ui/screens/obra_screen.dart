import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../state/obra_controller.dart';
import '../widgets/comuns.dart';
import 'lista_tab.dart';
import 'painel_tab.dart';
import 'scan_tab.dart';

class ObraScreen extends StatefulWidget {
  const ObraScreen({super.key});
  @override
  State<ObraScreen> createState() => _ObraScreenState();
}

class _ObraScreenState extends State<ObraScreen> {
  int _aba = 0;

  @override
  Widget build(BuildContext context) {
    final ctrl = context.watch<ObraController>();
    final cs = Theme.of(context).colorScheme;

    // so a aba ativa e construida: a camera nao fica ligada fora da aba Auditar
    final conteudo = switch (_aba) {
      0 => const ScanTab(),
      1 => const ListaTab(),
      _ => const PainelTab(),
    };

    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              ctrl.obra.nome,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 20),
            ),
            Text(
              '${ctrl.resumo.auditados} de ${ctrl.resumo.total} auditados',
              style: TextStyle(
                fontSize: 12,
                color: cs.onSurfaceVariant,
                fontWeight: FontWeight.w500,
              ),
            ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: ctrl.offline
                ? 'Sem conexão'
                : (ctrl.pendentesSync > 0
                      ? '${ctrl.pendentesSync} pendentes de envio'
                      : 'Sincronizado'),
            onPressed: ctrl.sincronizando ? null : ctrl.sincronizar,
            icon: ctrl.sincronizando
                ? const SizedBox(
                    width: 22,
                    height: 22,
                    child: CircularProgressIndicator(strokeWidth: 2.5),
                  )
                : Badge(
                    isLabelVisible: ctrl.pendentesSync > 0,
                    label: Text('${ctrl.pendentesSync}'),
                    child: Icon(
                      ctrl.offline
                          ? Icons.cloud_off_outlined
                          : Icons.cloud_done_outlined,
                    ),
                  ),
          ),
          const SizedBox(width: 4),
        ],
      ),
      body: Column(
        children: [
          FaixaSync(ctrl: ctrl),
          Expanded(
            child: AnimatedSwitcher(
              duration: const Duration(milliseconds: 180),
              child: KeyedSubtree(key: ValueKey(_aba), child: conteudo),
            ),
          ),
        ],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _aba,
        onDestinationSelected: (i) => setState(() => _aba = i),
        destinations: [
          const NavigationDestination(
            icon: Icon(Icons.qr_code_scanner_outlined),
            selectedIcon: Icon(Icons.qr_code_scanner),
            label: 'Auditar',
          ),
          NavigationDestination(
            icon: Badge(
              isLabelVisible: ctrl.resumo.pendentes > 0,
              label: Text('${ctrl.resumo.pendentes}'),
              child: const Icon(Icons.checklist_outlined),
            ),
            selectedIcon: const Icon(Icons.checklist),
            label: 'Lista',
          ),
          const NavigationDestination(
            icon: Icon(Icons.insights_outlined),
            selectedIcon: Icon(Icons.insights),
            label: 'Painel',
          ),
        ],
      ),
    );
  }
}
