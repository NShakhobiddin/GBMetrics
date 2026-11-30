// GBMetrics SDK — Gymbos Flutter ilovasi uchun.
//
// pubspec.yaml:
//   dependencies:
//     http: ^1.2.0
//     shared_preferences: ^2.2.0
//
// main.dart:
//   await GBMetrics.init(baseUrl: 'https://metrics.gymbos.uz', apiKey: 'pk_app_...');
//   runApp(MaterialApp(
//     navigatorObservers: [GBMetricsObserver()],   // ekranlar avtomatik yoziladi
//     ...
//   ));
//
// Ishlatish:
//   GBMetrics.instance.trackClick('Abonement sotib olish', screen: 'Narxlar');
//   GBMetrics.instance.track('workout_completed', {'type': 'kuch', 'duration_min': 55});
//   await GBMetrics.instance.identify('12345', traits: {'first_name': 'Aziz'});  // login'dan keyin
//   await GBMetrics.instance.reset();                                            // logout
//
// Eslatma: ilova kaliti ochiq. Telefon, Telegram ID, to'lov va abonementlarni Gymbos BACKEND'dan yuboring.

import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:flutter/widgets.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

class GBMetrics with WidgetsBindingObserver {
  GBMetrics._(this.baseUrl, this.apiKey, this._prefs, this.batchSize);

  static GBMetrics? _instance;
  static GBMetrics get instance {
    final i = _instance;
    if (i == null) throw StateError('Avval GBMetrics.init(...) ni chaqiring');
    return i;
  }

  static const _anonKey = 'gbm_anonymous_id';
  static const _userKey = 'gbm_external_id';

  final String baseUrl;
  final String apiKey;
  final SharedPreferences _prefs;
  final int batchSize;
  final List<Map<String, dynamic>> _queue = [];
  final Map<String, dynamic> _superProps = {};
  Timer? _timer;
  bool _flushing = false;
  late String _anonymousId;
  String? _externalId;

  static Future<GBMetrics> init({
    required String baseUrl,
    required String apiKey,
    Duration flushInterval = const Duration(seconds: 5),
    int batchSize = 50,
    Map<String, dynamic> superProperties = const {},
  }) async {
    final prefs = await SharedPreferences.getInstance();
    final gb = GBMetrics._(baseUrl.replaceAll(RegExp(r'/$'), ''), apiKey, prefs, batchSize);
    gb._anonymousId = prefs.getString(_anonKey) ?? _uuid();
    await prefs.setString(_anonKey, gb._anonymousId);
    gb._externalId = prefs.getString(_userKey);
    gb._superProps.addAll(superProperties);
    gb._timer = Timer.periodic(flushInterval, (_) => gb.flush());
    WidgetsBinding.instance.addObserver(gb);
    _instance = gb;
    gb.track('app_open');
    return gb;
  }

  static String _uuid() {
    final r = Random.secure();
    final b = List<int>.generate(16, (_) => r.nextInt(256));
    b[6] = (b[6] & 0x0f) | 0x40;
    b[8] = (b[8] & 0x3f) | 0x80;
    final h = b.map((x) => x.toRadixString(16).padLeft(2, '0')).join();
    return '${h.substring(0, 8)}-${h.substring(8, 12)}-${h.substring(12, 16)}-${h.substring(16, 20)}-${h.substring(20)}';
  }

  Map<String, dynamic> get _user => {
        'anonymous_id': _anonymousId,
        if (_externalId != null) 'external_id': _externalId,
      };

  /// Barcha eventlarga qo'shiladigan xususiyatlar (ilova versiyasi, platforma va h.k.).
  void register(Map<String, dynamic> props) => _superProps.addAll(props);

  void track(String event, [Map<String, dynamic> properties = const {}]) {
    _queue.add({
      'event': event,
      'event_id': _uuid(),
      'timestamp': DateTime.now().toUtc().toIso8601String(),
      'user': _user,
      'properties': {..._superProps, ...properties},
    });
    if (_queue.length >= batchSize) flush();
  }

  void screen(String name, [Map<String, dynamic> properties = const {}]) =>
      track('screen_view', {'screen': name, ...properties});

  /// Tugma bosilishi — dashboarddagi "Tugmalar" hisobotida ko'rinadi.
  void trackClick(String button, {String? screen, Map<String, dynamic> properties = const {}}) =>
      track('button_click', {'button': button, if (screen != null) 'screen': screen, ...properties});

  /// Login/ro'yxatdan o'tgandan keyin chaqiring — oldingi anonim harakatlar shu mijozga biriktiriladi.
  Future<void> identify(String externalId, {Map<String, dynamic> traits = const {}}) async {
    _externalId = externalId;
    await _prefs.setString(_userKey, externalId);
    await flush();
    await _post('/api/v1/identify', {'user': _user, 'traits': traits});
  }

  /// Logout.
  Future<void> reset() async {
    await flush();
    _externalId = null;
    _anonymousId = _uuid();
    await _prefs.remove(_userKey);
    await _prefs.setString(_anonKey, _anonymousId);
  }

  Future<void> flush() async {
    if (_flushing || _queue.isEmpty) return;
    _flushing = true;
    try {
      while (_queue.isNotEmpty) {
        final chunk = _queue.take(batchSize).toList();
        final ok = await _post('/api/v1/batch', {'events': chunk});
        if (!ok) return; // internet yo'q — keyingi safar
        _queue.removeRange(0, chunk.length);
      }
    } finally {
      _flushing = false;
    }
  }

  Future<bool> _post(String path, Map<String, dynamic> body) async {
    try {
      final r = await http
          .post(Uri.parse('$baseUrl$path'),
              headers: {'Content-Type': 'application/json', 'X-Api-Key': apiKey}, body: jsonEncode(body))
          .timeout(const Duration(seconds: 10));
      if (r.statusCode >= 400 && r.statusCode < 500) {
        debugPrint('[GBMetrics] rad etildi ${r.statusCode}: ${r.body}');
        return true; // noto'g'ri ma'lumotni qayta yubormaymiz
      }
      return r.statusCode < 300;
    } catch (_) {
      return false;
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused || state == AppLifecycleState.detached) flush();
  }

  void dispose() {
    _timer?.cancel();
    WidgetsBinding.instance.removeObserver(this);
  }
}

/// Navigator'dagi har bir ekran ochilishini avtomatik `screen_view` qilib yozadi.
/// Route'larga nom bering: MaterialPageRoute(settings: RouteSettings(name: 'Narxlar'), ...)
class GBMetricsObserver extends RouteObserver<PageRoute<dynamic>> {
  void _send(Route<dynamic>? route) {
    final name = route?.settings.name;
    if (route is PageRoute && name != null) GBMetrics.instance.screen(name);
  }

  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previousRoute) {
    super.didPush(route, previousRoute);
    _send(route);
  }

  @override
  void didReplace({Route<dynamic>? newRoute, Route<dynamic>? oldRoute}) {
    super.didReplace(newRoute: newRoute, oldRoute: oldRoute);
    _send(newRoute);
  }

  @override
  void didPop(Route<dynamic> route, Route<dynamic>? previousRoute) {
    super.didPop(route, previousRoute);
    _send(previousRoute);
  }
}
