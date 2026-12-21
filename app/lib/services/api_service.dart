import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:path/path.dart' as p;

import '../models/drive_models.dart';

class ApiService {
  static const String localBaseUrl = 'http://127.0.0.1:8765';
  String _baseUrl = localBaseUrl;
  Future<bool>? _startingFuture;

  ApiService() {
    _loadSavedUrl();
  }

  String get baseUrl => _baseUrl;
  bool get isRemote => _baseUrl != localBaseUrl;

  File get _configFile {
    final appData = Platform.environment['APPDATA'] ?? Directory.current.path;
    return File(p.join(appData, 'TeleDriveStudio', 'server_url.txt'));
  }

  void _loadSavedUrl() {
    try {
      if (_configFile.existsSync()) {
        final saved = _configFile.readAsStringSync().trim();
        if (saved.startsWith('http://') || saved.startsWith('https://')) {
          _baseUrl = saved.replaceAll(RegExp(r'/+$'), '');
        }
      }
    } catch (_) {}
  }

  void setServerUrl(String? url) {
    final cleaned = (url ?? '').trim().replaceAll(RegExp(r'/+$'), '');
    if (cleaned.isEmpty) {
      _baseUrl = localBaseUrl;
      if (_configFile.existsSync()) _configFile.deleteSync();
    } else {
      _baseUrl = cleaned;
      _configFile.parent.createSync(recursive: true);
      _configFile.writeAsStringSync(_baseUrl);
    }
  }

  String thumbUrl(int itemId) => '$baseUrl/api/media/$itemId/thumb';
  String streamUrl(int itemId) => '$baseUrl/api/media/$itemId/stream';
  String downloadUrl(int itemId) => '$baseUrl/api/media/$itemId/download';
  String downloadZipUrl(int albumId, {int? setId, bool favoritesOnly = false}) {
    final params = <String, String>{};
    if (setId != null) params['set_id'] = setId.toString();
    if (favoritesOnly) params['favorites'] = 'true';
    final uri = Uri.parse('$baseUrl/api/albums/$albumId/download-zip')
        .replace(queryParameters: params.isEmpty ? null : params);
    return uri.toString();
  }
  String galleryUrl(String slug) => '$baseUrl/gallery/$slug';

  Future<bool> isHealthy() async {
    try {
      final res = await http
          .get(Uri.parse('$baseUrl/api/health'))
          .timeout(const Duration(seconds: 2));
      return res.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  Future<bool> ensureBackendRunning() {
    if (_startingFuture != null) return _startingFuture!;
    _startingFuture = _doEnsureBackendRunning().whenComplete(() {
      _startingFuture = null;
    });
    return _startingFuture!;
  }

  Future<bool> _doEnsureBackendRunning() async {
    if (await isHealthy()) return true;
    if (isRemote) return false;

    // Locate backend folder relative to workspace or executable
    final candidates = [
      p.join(Directory.current.path, 'backend'),
      p.join(Directory.current.parent.path, 'backend'),
      r'd:\tele drive\backend',
    ];

    String? backendDir;
    for (final c in candidates) {
      if (Directory(c).existsSync() && File(p.join(c, 'main.py')).existsSync()) {
        backendDir = c;
        break;
      }
    }
    if (backendDir == null) return false;

    final venvPythonW = p.join(backendDir, '.venv', 'Scripts', 'pythonw.exe');
    final venvPython = p.join(backendDir, '.venv', 'Scripts', 'python.exe');
    final pythonExe = File(venvPythonW).existsSync()
        ? venvPythonW
        : (File(venvPython).existsSync() ? venvPython : 'pythonw');

    try {
      await Process.start(
        pythonExe,
        ['main.py'],
        workingDirectory: backendDir,
        mode: ProcessStartMode.detached,
      );
    } catch (_) {
      return false;
    }

    for (int i = 0; i < 20; i++) {
      await Future.delayed(const Duration(milliseconds: 400));
      if (await isHealthy()) return true;
    }
    return false;
  }

  Future<TelegramStatus> getTelegramStatus() async {
    final res = await http.get(Uri.parse('$baseUrl/api/telegram/status'));
    _check(res);
    return TelegramStatus.fromJson(jsonDecode(res.body));
  }

  Future<Map<String, dynamic>> startLogin({
    required int apiId,
    required String apiHash,
    required String phone,
  }) async {
    final res = await http.post(
      Uri.parse('$baseUrl/api/telegram/login'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'api_id': apiId,
        'api_hash': apiHash,
        'phone': phone,
      }),
    );
    _check(res);
    return jsonDecode(res.body);
  }

  Future<Map<String, dynamic>> verifyCode({
    required String code,
    String? password,
  }) async {
    final res = await http.post(
      Uri.parse('$baseUrl/api/telegram/verify'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'code': code,
        'password': password,
      }),
    );
    _check(res);
    return jsonDecode(res.body);
  }

  Future<void> logout() async {
    final res = await http.post(Uri.parse('$baseUrl/api/telegram/logout'));
    _check(res);
  }

  Future<Map<String, dynamic>> getGDriveStatus() async {
    final res = await http.get(Uri.parse('$baseUrl/api/gdrive/status'));
    _check(res);
    return jsonDecode(res.body);
  }

  Future<Map<String, dynamic>> connectGDrive({String? clientSecretsJson}) async {
    await ensureBackendRunning();
    final res = await http.post(
      Uri.parse('$baseUrl/api/gdrive/connect'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({'client_secrets_json': clientSecretsJson}),
    );
    _check(res);
    return jsonDecode(res.body);
  }

  Future<void> disconnectGDrive() async {
    final res = await http.post(Uri.parse('$baseUrl/api/gdrive/disconnect'));
    _check(res);
  }

  Future<List<Album>> listAlbums() async {
    final res = await http.get(Uri.parse('$baseUrl/api/albums'));
    _check(res);
    final list = jsonDecode(res.body) as List<dynamic>;
    return list.map((e) => Album.fromJson(e)).toList();
  }

  Future<Album> getAlbum(int albumId) async {
    final res = await http.get(Uri.parse('$baseUrl/api/albums/$albumId'));
    _check(res);
    return Album.fromJson(jsonDecode(res.body));
  }

  Future<Album> createAlbum({
    required String title,
    String subtitle = '',
    String eventDate = '',
    String photographerName = 'Studio Gallery',
    String sharePin = '',
    bool allowDownload = true,
  }) async {
    await ensureBackendRunning();
    final res = await http.post(
      Uri.parse('$baseUrl/api/albums'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'title': title,
        'subtitle': subtitle,
        'event_date': eventDate,
        'photographer_name': photographerName,
        'share_pin': sharePin,
        'allow_download': allowDownload,
      }),
    );
    _check(res);
    return Album.fromJson(jsonDecode(res.body));
  }

  Future<Album> updateAlbum(int albumId, Map<String, dynamic> fields) async {
    await ensureBackendRunning();
    final res = await http.patch(
      Uri.parse('$baseUrl/api/albums/$albumId'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode(fields),
    );
    _check(res);
    return Album.fromJson(jsonDecode(res.body));
  }

  Future<void> deleteAlbum(int albumId) async {
    await ensureBackendRunning();
    final res = await http.delete(Uri.parse('$baseUrl/api/albums/$albumId'));
    _check(res);
  }

  Future<AlbumSet> createSet(int albumId, String name) async {
    await ensureBackendRunning();
    final res = await http.post(
      Uri.parse('$baseUrl/api/albums/$albumId/sets'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({'name': name}),
    );
    _check(res);
    return AlbumSet.fromJson(jsonDecode(res.body));
  }

  Future<List<MediaItem>> listMedia(
    int albumId, {
    int? setId,
    bool favoritesOnly = false,
  }) async {
    final params = <String, String>{};
    if (setId != null) params['set_id'] = setId.toString();
    if (favoritesOnly) params['favorites'] = 'true';
    final uri = Uri.parse('$baseUrl/api/albums/$albumId/media')
        .replace(queryParameters: params.isEmpty ? null : params);
    final res = await http.get(uri);
    _check(res);
    final list = jsonDecode(res.body) as List<dynamic>;
    return list.map((e) => MediaItem.fromJson(e)).toList();
  }

  Future<void> uploadLocalPaths(
    int albumId,
    List<String> filePaths, {
    int? setId,
  }) async {
    if (isRemote) {
      for (final filePath in filePaths) {
        final req = http.MultipartRequest(
          'POST',
          Uri.parse('$baseUrl/api/albums/$albumId/upload'),
        );
        if (setId != null) req.fields['set_id'] = setId.toString();
        req.files.add(await http.MultipartFile.fromPath('file', filePath));
        final streamed = await req.send();
        if (streamed.statusCode >= 400) {
          final body = await streamed.stream.bytesToString();
          throw Exception('Upload failed (${streamed.statusCode}): $body');
        }
      }
      return;
    }

    await ensureBackendRunning();
    final res = await http.post(
      Uri.parse('$baseUrl/api/albums/$albumId/upload-local'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'file_paths': filePaths,
        'set_id': setId,
      }),
    );
    _check(res);
  }

  Future<void> syncLocalToRemote(String remoteBaseUrl) async {
    final target = remoteBaseUrl.trim().replaceAll(RegExp(r'/+$'), '');
    final wasRemote = _baseUrl;
    _baseUrl = localBaseUrl;
    final ok = await ensureBackendRunning();
    _baseUrl = wasRemote;
    if (!ok) throw Exception('Local backend is not running to export.');

    final exportRes = await http.get(Uri.parse('$localBaseUrl/api/sync/export-bundle'));
    _check(exportRes);

    final req = http.MultipartRequest(
      'POST',
      Uri.parse('$target/api/sync/import-bundle'),
    );
    req.files.add(http.MultipartFile.fromBytes(
      'file',
      exportRes.bodyBytes,
      filename: 'teledrive_sync_bundle.zip',
    ));
    final streamed = await req.send();
    if (streamed.statusCode >= 400) {
      final body = await streamed.stream.bytesToString();
      throw Exception('Sync failed (${streamed.statusCode}): $body');
    }
  }

  Future<List<UploadTask>> getUploads() async {
    final res = await http.get(Uri.parse('$baseUrl/api/uploads'));
    _check(res);
    final list = jsonDecode(res.body) as List<dynamic>;
    return list.map((e) => UploadTask.fromJson(e)).toList();
  }

  Future<MediaItem> toggleFavorite(int itemId) async {
    final res = await http.post(Uri.parse('$baseUrl/api/media/$itemId/favorite'));
    _check(res);
    return MediaItem.fromJson(jsonDecode(res.body));
  }

  Future<void> deleteMedia(int itemId) async {
    final res = await http.delete(Uri.parse('$baseUrl/api/media/$itemId'));
    _check(res);
  }

  Future<Map<String, dynamic>> getNetworkInfo() async {
    await ensureBackendRunning();
    final res = await http.get(Uri.parse('$baseUrl/api/network-info'));
    _check(res);
    return jsonDecode(res.body);
  }

  Future<Map<String, dynamic>> startTunnel() async {
    await ensureBackendRunning();
    final res = await http
        .post(Uri.parse('$baseUrl/api/tunnel/start'))
        .timeout(const Duration(seconds: 35));
    _check(res);
    return jsonDecode(res.body);
  }

  Future<Map<String, dynamic>> startAltTunnel() async {
    await ensureBackendRunning();
    final res = await http
        .post(Uri.parse('$baseUrl/api/tunnel/start-alt'))
        .timeout(const Duration(seconds: 25));
    _check(res);
    return jsonDecode(res.body);
  }

  Future<Map<String, dynamic>> stopTunnel() async {
    final res = await http.post(Uri.parse('$baseUrl/api/tunnel/stop'));
    _check(res);
    return jsonDecode(res.body);
  }

  void _check(http.Response res) {
    if (res.statusCode >= 400) {
      try {
        final body = jsonDecode(res.body);
        throw Exception(body['detail'] ?? res.body);
      } catch (_) {
        throw Exception('HTTP ${res.statusCode}: ${res.body}');
      }
    }
  }
}
