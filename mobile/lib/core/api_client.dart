import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

class ApiException implements Exception {
  ApiException(this.status, this.message);

  /// 0 = sem conexao (timeout, DNS, rede caida).
  final int status;
  final String message;

  bool get offline => status == 0;
  @override
  String toString() => message;
}

class ApiClient {
  ApiClient(this.baseUrl);

  final String baseUrl;
  String? token;
  void Function()? onSessaoExpirada;
  final http.Client _http = http.Client();

  Future<dynamic> get(String path, {Map<String, String>? query}) =>
      _enviar('GET', path, query: query);
  Future<dynamic> post(String path, [Object? body]) =>
      _enviar('POST', path, body: body);
  Future<dynamic> patch(String path, Object body) =>
      _enviar('PATCH', path, body: body);
  Future<dynamic> delete(String path) => _enviar('DELETE', path);

  /// Envia uma foto (multipart) e devolve o JSON da resposta.
  Future<dynamic> enviarFoto(String path, String caminho) async {
    final req = http.MultipartRequest('POST', Uri.parse('$baseUrl$path'))
      ..headers['Accept'] = 'application/json'
      ..headers.addAll({if (token != null) 'Authorization': 'Bearer $token'})
      ..files.add(await http.MultipartFile.fromPath('foto', caminho));
    http.Response r;
    try {
      // OCR no servidor e mais lento que as demais chamadas
      final streamed = await _http
          .send(req)
          .timeout(const Duration(seconds: 60));
      r = await http.Response.fromStream(streamed);
    } on TimeoutException {
      throw ApiException(0, 'Sem conexão com o servidor.');
    } on SocketException {
      throw ApiException(0, 'Sem conexão com a internet.');
    } on http.ClientException {
      throw ApiException(0, 'Sem conexão com o servidor.');
    }
    if (r.statusCode >= 200 && r.statusCode < 300) {
      return jsonDecode(utf8.decode(r.bodyBytes));
    }
    if (r.statusCode == 401 && token != null) onSessaoExpirada?.call();
    throw ApiException(r.statusCode, _mensagem(r));
  }

  Future<dynamic> _enviar(
    String metodo,
    String path, {
    Map<String, String>? query,
    Object? body,
  }) async {
    final uri = Uri.parse('$baseUrl$path').replace(queryParameters: query);
    final req = http.Request(metodo, uri)
      ..headers['Accept'] = 'application/json'
      ..headers.addAll({if (token != null) 'Authorization': 'Bearer $token'});
    if (body != null) {
      req.headers['Content-Type'] = 'application/json';
      req.body = jsonEncode(body);
    }

    http.Response r;
    try {
      final streamed = await _http
          .send(req)
          .timeout(const Duration(seconds: 20));
      r = await http.Response.fromStream(streamed);
    } on TimeoutException {
      throw ApiException(0, 'Sem conexão com o servidor.');
    } on SocketException {
      throw ApiException(0, 'Sem conexão com a internet.');
    } on http.ClientException {
      throw ApiException(0, 'Sem conexão com o servidor.');
    }

    if (r.statusCode >= 200 && r.statusCode < 300) {
      if (r.bodyBytes.isEmpty) return null;
      return jsonDecode(utf8.decode(r.bodyBytes));
    }
    if (r.statusCode == 401 && token != null) onSessaoExpirada?.call();
    throw ApiException(r.statusCode, _mensagem(r));
  }

  String _mensagem(http.Response r) {
    try {
      final detalhe = jsonDecode(utf8.decode(r.bodyBytes))['detail'];
      if (detalhe is String) return detalhe;
      if (detalhe is List && detalhe.isNotEmpty) {
        final campo = (detalhe.first['loc'] as List).last;
        return 'Verifique o campo "$campo".';
      }
    } catch (_) {}
    if (r.statusCode >= 500)
      return 'Erro no servidor. Tente novamente em instantes.';
    return 'Não foi possível concluir (erro ${r.statusCode}).';
  }
}
