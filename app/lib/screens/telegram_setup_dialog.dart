import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:url_launcher/url_launcher.dart';

import '../models/drive_models.dart';
import '../services/api_service.dart';

class TelegramSetupDialog extends StatefulWidget {
  final ApiService api;
  final TelegramStatus? currentStatus;

  const TelegramSetupDialog({
    super.key,
    required this.api,
    this.currentStatus,
  });

  @override
  State<TelegramSetupDialog> createState() => _TelegramSetupDialogState();
}

class _TelegramSetupDialogState extends State<TelegramSetupDialog> {
  final _apiIdCtrl = TextEditingController();
  final _apiHashCtrl = TextEditingController();
  final _phoneCtrl = TextEditingController();
  final _codeCtrl = TextEditingController();
  final _passwordCtrl = TextEditingController();

  int _step = 0; // 0 = credentials, 1 = OTP, 2 = 2FA
  bool _loading = false;
  String? _error;

  @override
  void dispose() {
    _apiIdCtrl.dispose();
    _apiHashCtrl.dispose();
    _phoneCtrl.dispose();
    _codeCtrl.dispose();
    _passwordCtrl.dispose();
    super.dispose();
  }

  Future<void> _sendCode() async {
    final apiId = int.tryParse(_apiIdCtrl.text.trim());
    final apiHash = _apiHashCtrl.text.trim();
    final phone = _phoneCtrl.text.trim();

    if (apiId == null || apiHash.isEmpty || phone.isEmpty) {
      setState(() => _error = 'Please enter valid API ID, API Hash, and Phone Number.');
      return;
    }

    setState(() {
      _loading = true;
      _error = null;
    });

    try {
      final res = await widget.api.startLogin(
        apiId: apiId,
        apiHash: apiHash,
        phone: phone,
      );
      if (res['status'] == 'authorized') {
        if (mounted) Navigator.of(context).pop(true);
      } else {
        setState(() => _step = 1);
      }
    } catch (e) {
      setState(() => _error = e.toString().replaceFirst('Exception: ', ''));
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _verifyOtp() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final res = await widget.api.verifyCode(
        code: _codeCtrl.text.trim(),
        password: _step == 2 ? _passwordCtrl.text : null,
      );
      if (res['status'] == '2fa_required') {
        setState(() => _step = 2);
      } else if (res['status'] == 'authorized') {
        if (mounted) Navigator.of(context).pop(true);
      }
    } catch (e) {
      setState(() => _error = e.toString().replaceFirst('Exception: ', ''));
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _logout() async {
    setState(() => _loading = true);
    try {
      await widget.api.logout();
      if (mounted) Navigator.of(context).pop(true);
    } catch (e) {
      setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final authorized = widget.currentStatus?.authorized == true;

    return Dialog(
      backgroundColor: Colors.white,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(4)),
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 460),
        child: Padding(
          padding: const EdgeInsets.all(32),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'TELEGRAM VAULT',
                style: GoogleFonts.montserrat(
                  fontSize: 11,
                  letterSpacing: 3,
                  color: const Color(0xFF8C857B),
                  fontWeight: FontWeight.w500,
                ),
              ),
              const SizedBox(height: 8),
              Text(
                authorized ? 'Connected to Telegram' : 'Connect Unlimited Storage',
                style: GoogleFonts.cormorantGaramond(
                  fontSize: 30,
                  fontWeight: FontWeight.w500,
                  color: const Color(0xFF1B1A18),
                ),
              ),
              const SizedBox(height: 12),
              if (authorized) ...[
                Container(
                  padding: const EdgeInsets.all(16),
                  decoration: BoxDecoration(
                    color: const Color(0xFFFAF9F7),
                    border: Border.all(color: const Color(0xFFEAE6DF)),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Signed in as ${widget.currentStatus?.user?.displayName ?? ''}',
                        style: GoogleFonts.montserrat(fontSize: 13, fontWeight: FontWeight.w500),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        'Private Vault Channel ID: ${widget.currentStatus?.vaultChannelId ?? 'Auto'}',
                        style: GoogleFonts.montserrat(fontSize: 12, color: const Color(0xFF7C776F)),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        'Photos & videos are uploaded uncompressed as original documents (up to 2 GB / 4 GB each).',
                        style: GoogleFonts.montserrat(fontSize: 11, color: const Color(0xFF7C776F)),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 24),
                Row(
                  mainAxisAlignment: MainAxisAlignment.end,
                  children: [
                    TextButton(
                      onPressed: _loading ? null : _logout,
                      child: const Text('DISCONNECT', style: TextStyle(color: Colors.redAccent)),
                    ),
                    const SizedBox(width: 12),
                    ElevatedButton(
                      style: ElevatedButton.styleFrom(
                        backgroundColor: const Color(0xFF1B1A18),
                        foregroundColor: Colors.white,
                        shape: const RoundedRectangleBorder(),
                      ),
                      onPressed: () => Navigator.of(context).pop(false),
                      child: const Text('DONE'),
                    ),
                  ],
                ),
              ] else ...[
                Text(
                  'Uses Telegram MTProto (like Telegram-Drive) to store unlimited original-quality photos and 4K videos in your own private "TeleDrive Vault" channel.',
                  style: GoogleFonts.montserrat(fontSize: 12, color: const Color(0xFF6E6962), height: 1.5),
                ),
                const SizedBox(height: 12),
                InkWell(
                  onTap: () => launchUrl(Uri.parse('https://my.telegram.org/apps')),
                  child: Text(
                    'Get free API ID & Hash at my.telegram.org →',
                    style: GoogleFonts.montserrat(
                      fontSize: 12,
                      color: const Color(0xFF9A7B4F),
                      decoration: TextDecoration.underline,
                    ),
                  ),
                ),
                const SizedBox(height: 20),
                if (_error != null) ...[
                  Container(
                    width: double.infinity,
                    padding: const EdgeInsets.all(10),
                    margin: const EdgeInsets.only(bottom: 14),
                    color: const Color(0xFFFDF2F2),
                    child: Text(
                      _error!,
                      style: const TextStyle(color: Color(0xFFB9382C), fontSize: 12),
                    ),
                  ),
                ],
                if (_step == 0) ...[
                  TextField(
                    controller: _apiIdCtrl,
                    decoration: const InputDecoration(
                      labelText: 'API ID (e.g. 12345678)',
                      border: OutlineInputBorder(),
                    ),
                    keyboardType: TextInputType.number,
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: _apiHashCtrl,
                    decoration: const InputDecoration(
                      labelText: 'API Hash',
                      border: OutlineInputBorder(),
                    ),
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: _phoneCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Phone Number (with country code, e.g. +91...)',
                      border: OutlineInputBorder(),
                    ),
                  ),
                ] else if (_step == 1) ...[
                  TextField(
                    controller: _codeCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Telegram Verification Code',
                      border: OutlineInputBorder(),
                    ),
                    keyboardType: TextInputType.number,
                  ),
                ] else ...[
                  TextField(
                    controller: _passwordCtrl,
                    obscureText: true,
                    decoration: const InputDecoration(
                      labelText: 'Two-Step Verification Password',
                      border: OutlineInputBorder(),
                    ),
                  ),
                ],
                const SizedBox(height: 24),
                Row(
                  mainAxisAlignment: MainAxisAlignment.end,
                  children: [
                    TextButton(
                      onPressed: _loading ? null : () => Navigator.of(context).pop(false),
                      child: const Text('CANCEL'),
                    ),
                    const SizedBox(width: 12),
                    ElevatedButton(
                      style: ElevatedButton.styleFrom(
                        backgroundColor: const Color(0xFF1B1A18),
                        foregroundColor: Colors.white,
                        padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 14),
                        shape: const RoundedRectangleBorder(),
                      ),
                      onPressed: _loading
                          ? null
                          : (_step == 0 ? _sendCode : _verifyOtp),
                      child: _loading
                          ? const SizedBox(
                              width: 16,
                              height: 16,
                              child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                            )
                          : Text(_step == 0 ? 'SEND CODE' : 'VERIFY & CONNECT'),
                    ),
                  ],
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
