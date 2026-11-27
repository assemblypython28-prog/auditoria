import 'dart:io';

import 'package:google_mlkit_text_recognition/google_mlkit_text_recognition.dart';
import 'package:image_picker/image_picker.dart';

import 'ocr.dart';

class ResultadoOcr {
  ResultadoOcr({required this.textoBruto, required this.candidatos});
  final String textoBruto;
  final List<String> candidatos;
}

/// OCR no proprio aparelho (Google ML Kit): funciona offline e nao envia fotos
/// a nenhum servidor. Se nao achar o item, o app pode reforcar com o OCR do
/// servidor (EasyOCR) usando a mesma foto - ver ObraController.ocrServidor.
class OcrService {
  final _reconhecedor = TextRecognizer(script: TextRecognitionScript.latin);
  final _camera = ImagePicker();

  /// Abre a camera (ou a galeria) e devolve o caminho da foto; null se cancelar.
  /// Quem chama deve apagar a foto com [apagar] ao terminar.
  Future<String?> capturar({bool galeria = false}) async {
    final foto = await _camera.pickImage(
      source: galeria ? ImageSource.gallery : ImageSource.camera,
      imageQuality: 90,
      maxWidth: 2000,
    );
    return foto?.path;
  }

  Future<ResultadoOcr> lerLocal(String caminho) async {
    final r = await _reconhecedor.processImage(
      InputImage.fromFilePath(caminho),
    );
    final bruto = r.text;
    final candidatos = <String>[
      ...extrairCandidatos(bruto),
      ...extrairCandidatos(corrigirConfusoes(bruto.toUpperCase())),
    ].toSet().toList();
    return ResultadoOcr(textoBruto: bruto, candidatos: candidatos);
  }

  Future<void> apagar(String caminho, {required bool veioDaGaleria}) async {
    if (veioDaGaleria) return; // nunca apaga a foto original do usuario
    try {
      await File(caminho).delete();
    } catch (_) {}
  }

  void dispose() => _reconhecedor.close();
}
