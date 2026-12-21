import 'dart:async';
import 'dart:io';

import 'package:desktop_drop/desktop_drop.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_staggered_grid_view/flutter_staggered_grid_view.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:url_launcher/url_launcher.dart';

import '../models/drive_models.dart';
import '../services/api_service.dart';
import 'telegram_setup_dialog.dart';

class GalleryScreen extends StatefulWidget {
  final ApiService api;

  const GalleryScreen({super.key, required this.api});

  @override
  State<GalleryScreen> createState() => _GalleryScreenState();
}

class _GalleryScreenState extends State<GalleryScreen> {
  TelegramStatus? _tgStatus;
  List<Album> _albums = [];
  Album? _selectedAlbum;
  int? _selectedSetId;
  bool _favoritesOnly = false;
  List<MediaItem> _media = [];
  List<UploadTask> _uploads = [];

  bool _loading = true;
  bool _isDragging = false;
  bool _isPolling = false;
  bool _gdConnected = false;
  String? _error;
  Timer? _uploadPoller;

  @override
  void initState() {
    super.initState();
    _bootstrap();
  }

  @override
  void dispose() {
    _uploadPoller?.cancel();
    super.dispose();
  }

  Future<void> _bootstrap() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    final ok = await widget.api.ensureBackendRunning();
    if (!ok) {
      setState(() {
        _loading = false;
        _error =
            'Could not connect to TeleDrive backend on port 8765. Please run backend/main.py.';
      });
      return;
    }
    await _refreshAll();
    setState(() => _loading = false);
  }

  Future<void> _refreshAll() async {
    try {
      // Load Telegram status asynchronously so the gallery appears immediately
      widget.api.getTelegramStatus().then((status) {
        if (mounted) setState(() => _tgStatus = status);
      }).catchError((_) {});
      widget.api.getGDriveStatus().then((gd) {
        if (mounted) setState(() => _gdConnected = gd['connected'] == true);
      }).catchError((_) {});

      var albums = await widget.api.listAlbums();
      if (albums.isEmpty) {
        final starter = await widget.api.createAlbum(
          title: 'My First Collection',
          subtitle: 'Drag & drop photos or videos anywhere to upload',
          eventDate: '2026',
          photographerName: 'Studio Gallery',
        );
        albums = [starter];
      }
      Album? current;
      if (_selectedAlbum != null) {
        current = albums.firstWhere(
          (a) => a.id == _selectedAlbum!.id,
          orElse: () => albums.first,
        );
      } else {
        current = albums.first;
      }
      final results = await Future.wait([
        widget.api.getAlbum(current.id),
        widget.api.listMedia(
          current.id,
          setId: _selectedSetId,
          favoritesOnly: _favoritesOnly,
        ),
      ]);
      final fullAlbum = results[0] as Album;
      final media = results[1] as List<MediaItem>;
      if (mounted) {
        setState(() {
          _albums = albums;
          _selectedAlbum = fullAlbum;
          _media = media;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() => _error = e.toString().replaceFirst('Exception: ', ''));
      }
    }
  }

  Future<void> _selectAlbum(Album album) async {
    setState(() {
      _selectedSetId = null;
      _favoritesOnly = false;
    });
    final full = await widget.api.getAlbum(album.id);
    final media = await widget.api.listMedia(full.id);
    if (mounted) {
      setState(() {
        _selectedAlbum = full;
        _media = media;
      });
    }
  }

  Future<void> _reloadMedia() async {
    if (_selectedAlbum == null) return;
    final full = await widget.api.getAlbum(_selectedAlbum!.id);
    final media = await widget.api.listMedia(
      full.id,
      setId: _selectedSetId,
      favoritesOnly: _favoritesOnly,
    );
    if (mounted) {
      setState(() {
        _selectedAlbum = full;
        _media = media;
      });
    }
  }

  Future<void> _handleDroppedFiles(List<String> rawPaths) async {
    if (_selectedAlbum == null) return;
    try {
      final collected = <String>[];
      for (final p in rawPaths) {
        final type = FileSystemEntity.typeSync(p);
        if (type == FileSystemEntityType.file) {
          collected.add(p);
        } else if (type == FileSystemEntityType.directory) {
          await for (final entity in Directory(p).list(recursive: true)) {
            if (entity is File) {
              collected.add(entity.path);
            }
          }
        }
      }
      if (collected.isEmpty) {
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('No files found in the dropped selection.')),
          );
        }
        return;
      }

      await widget.api.uploadLocalPaths(
        _selectedAlbum!.id,
        collected,
        setId: _selectedSetId,
      );
      _startUploadPolling();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Upload error: ${e.toString().replaceFirst('Exception: ', '')}')),
        );
      }
    }
  }

  Future<void> _pickFiles() async {
    if (_selectedAlbum == null) return;
    try {
      final result = await FilePicker.platform.pickFiles(
        allowMultiple: true,
        type: FileType.custom,
        allowedExtensions: [
          'jpg', 'jpeg', 'png', 'webp', 'heic', 'dng', 'cr2', 'cr3', 'nef', 'arw',
          'mp4', 'mov', 'mkv', 'avi', 'webm', 'm4v'
        ],
      );
      if (result == null) return;
      final paths = result.paths.whereType<String>().toList();
      if (paths.isEmpty) return;
      await widget.api.uploadLocalPaths(
        _selectedAlbum!.id,
        paths,
        setId: _selectedSetId,
      );
      _startUploadPolling();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Upload error: ${e.toString().replaceFirst('Exception: ', '')}')),
        );
      }
    }
  }

  void _startUploadPolling() {
    _uploadPoller?.cancel();
    _uploadPoller = Timer.periodic(const Duration(milliseconds: 700), (timer) async {
      if (_isPolling) return;
      _isPolling = true;
      try {
        final tasks = await widget.api.getUploads();
        if (!mounted) return;
        setState(() => _uploads = tasks);
        final active = tasks.any(
          (t) => t.status == 'queued' || t.status == 'processing' || t.status == 'uploading',
        );
        await _reloadMedia();
        if (!active) {
          timer.cancel();
        }
      } catch (_) {
      } finally {
        _isPolling = false;
      }
    });
  }

  Future<void> _createAlbumDialog() async {
    final titleCtrl = TextEditingController();
    final subCtrl = TextEditingController();
    final dateCtrl = TextEditingController(text: '2026');
    final studioCtrl = TextEditingController(text: 'Studio Gallery');
    bool saving = false;
    String? err;

    await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setModalState) => AlertDialog(
          backgroundColor: Colors.white,
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(4)),
          title: Text(
            'New Client Collection',
            style: GoogleFonts.cormorantGaramond(fontSize: 28, fontWeight: FontWeight.w500),
          ),
          content: SizedBox(
            width: 400,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (err != null) ...[
                  Container(
                    width: double.infinity,
                    padding: const EdgeInsets.all(10),
                    margin: const EdgeInsets.only(bottom: 12),
                    color: const Color(0xFFFDF2F2),
                    child: Text(err!, style: const TextStyle(color: Color(0xFFB9382C), fontSize: 12)),
                  ),
                ],
                TextField(
                  controller: titleCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Collection Title (e.g. Aarav & Meera)',
                    border: OutlineInputBorder(),
                  ),
                  autofocus: true,
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: subCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Subtitle / Location (optional)',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: dateCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Event Date',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: studioCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Photographer / Studio Name',
                    border: OutlineInputBorder(),
                  ),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: saving ? null : () => Navigator.pop(ctx, false),
              child: const Text('CANCEL'),
            ),
            ElevatedButton(
              style: ElevatedButton.styleFrom(
                backgroundColor: const Color(0xFF1B1A18),
                foregroundColor: Colors.white,
                shape: const RoundedRectangleBorder(),
              ),
              onPressed: saving
                  ? null
                  : () async {
                      if (titleCtrl.text.trim().isEmpty) {
                        setModalState(() => err = 'Please enter a collection title.');
                        return;
                      }
                      setModalState(() {
                        saving = true;
                        err = null;
                      });
                      try {
                        final album = await widget.api.createAlbum(
                          title: titleCtrl.text.trim(),
                          subtitle: subCtrl.text.trim(),
                          eventDate: dateCtrl.text.trim(),
                          photographerName: studioCtrl.text.trim(),
                        );
                        if (ctx.mounted) Navigator.pop(ctx, true);
                        await _refreshAll();
                        await _selectAlbum(album);
                      } catch (e) {
                        setModalState(() {
                          saving = false;
                          err = e.toString().replaceFirst('Exception: ', '');
                        });
                      }
                    },
              child: saving
                  ? const SizedBox(
                      width: 14,
                      height: 14,
                      child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                    )
                  : const Text('CREATE'),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _createSetDialog() async {
    if (_selectedAlbum == null) return;
    final ctrl = TextEditingController();
    await showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: Colors.white,
        title: Text(
          'Add Gallery Set',
          style: GoogleFonts.cormorantGaramond(fontSize: 24, fontWeight: FontWeight.w500),
        ),
        content: TextField(
          controller: ctrl,
          autofocus: true,
          decoration: const InputDecoration(
            labelText: 'Set Name (e.g. Reception, Portraits)',
            border: OutlineInputBorder(),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('CANCEL')),
          ElevatedButton(
            style: ElevatedButton.styleFrom(
              backgroundColor: const Color(0xFF1B1A18),
              foregroundColor: Colors.white,
            ),
            onPressed: () async {
              if (ctrl.text.trim().isEmpty) return;
              await widget.api.createSet(_selectedAlbum!.id, ctrl.text.trim());
              if (ctx.mounted) Navigator.pop(ctx);
              await _reloadMedia();
            },
            child: const Text('ADD'),
          ),
        ],
      ),
    );
  }

  Future<void> _openGDriveDialog() async {
    final jsonCtrl = TextEditingController();
    bool busy = false;
    String? msg;

    await showDialog(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setModalState) => AlertDialog(
          backgroundColor: Colors.white,
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(4)),
          title: Text(
            'Google Drive Thumbnails',
            style: GoogleFonts.cormorantGaramond(fontSize: 28, fontWeight: FontWeight.w500),
          ),
          content: SizedBox(
            width: 480,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Store lightweight ~40 KB thumbnails in your free 15 GB Google Drive for fast gallery loading, while full-resolution originals stay in your unlimited Telegram Vault.',
                  style: GoogleFonts.montserrat(fontSize: 12, color: const Color(0xFF6E6962), height: 1.5),
                ),
                const SizedBox(height: 14),
                if (_gdConnected) ...[
                  Container(
                    padding: const EdgeInsets.all(12),
                    color: const Color(0xFFFAF9F7),
                    child: Text(
                      'Connected! New uploads automatically save thumbnails to "TeleDrive Thumbnails" on your Google Drive.',
                      style: GoogleFonts.montserrat(fontSize: 12, color: const Color(0xFF2E7D32)),
                    ),
                  ),
                ] else ...[
                  Text(
                    'Paste your Google Cloud OAuth Desktop Client JSON (from console.cloud.google.com → APIs & Services → Credentials):',
                    style: GoogleFonts.montserrat(fontSize: 11, color: const Color(0xFF7C776F)),
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: jsonCtrl,
                    maxLines: 4,
                    decoration: const InputDecoration(
                      hintText: '{"installed":{"client_id":"...","client_secret":"..."}}',
                      border: OutlineInputBorder(),
                    ),
                  ),
                ],
                if (msg != null) ...[
                  const SizedBox(height: 10),
                  Text(msg!, style: GoogleFonts.montserrat(fontSize: 11, color: Colors.redAccent)),
                ],
              ],
            ),
          ),
          actions: [
            if (_gdConnected)
              TextButton(
                onPressed: busy
                    ? null
                    : () async {
                        await widget.api.disconnectGDrive();
                        if (ctx.mounted) Navigator.pop(ctx);
                        _refreshAll();
                      },
                child: const Text('DISCONNECT', style: TextStyle(color: Colors.redAccent)),
              ),
            TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('CLOSE')),
            if (!_gdConnected)
              ElevatedButton(
                style: ElevatedButton.styleFrom(
                  backgroundColor: const Color(0xFF1B1A18),
                  foregroundColor: Colors.white,
                  shape: const RoundedRectangleBorder(),
                ),
                onPressed: busy
                    ? null
                    : () async {
                        setModalState(() {
                          busy = true;
                          msg = null;
                        });
                        try {
                          await widget.api.connectGDrive(
                            clientSecretsJson: jsonCtrl.text.trim().isEmpty
                                ? null
                                : jsonCtrl.text.trim(),
                          );
                          if (ctx.mounted) Navigator.pop(ctx);
                          _refreshAll();
                        } catch (e) {
                          setModalState(() {
                            busy = false;
                            msg = e.toString().replaceFirst('Exception: ', '');
                          });
                        }
                      },
                child: busy
                    ? const SizedBox(
                        width: 14,
                        height: 14,
                        child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                      )
                    : const Text('SIGN IN WITH GOOGLE'),
              ),
          ],
        ),
      ),
    );
  }

  Future<void> _openCloudServerDialog() async {
    final urlCtrl = TextEditingController(
      text: widget.api.isRemote ? widget.api.baseUrl : '',
    );
    bool busy = false;
    String? msg;

    await showDialog(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setModalState) => AlertDialog(
          backgroundColor: Colors.white,
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(4)),
          title: Text(
            '24/7 Cloud Server',
            style: GoogleFonts.cormorantGaramond(fontSize: 28, fontWeight: FontWeight.w500),
          ),
          content: SizedBox(
            width: 480,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'To keep client links working 24/7 when your PC is turned off, deploy the backend/ folder (Dockerfile included) to Render, Koyeb, Railway, or a VPS and enter its URL here:',
                  style: GoogleFonts.montserrat(fontSize: 12, color: const Color(0xFF6E6962), height: 1.5),
                ),
                const SizedBox(height: 14),
                TextField(
                  controller: urlCtrl,
                  decoration: const InputDecoration(
                    labelText: '24/7 Server URL (leave empty for Local PC)',
                    hintText: 'https://teledrive-studio.onrender.com',
                    border: OutlineInputBorder(),
                  ),
                ),
                if (msg != null) ...[
                  const SizedBox(height: 10),
                  Text(msg!, style: GoogleFonts.montserrat(fontSize: 11, color: const Color(0xFF2E7D32))),
                ],
                const SizedBox(height: 14),
                if (urlCtrl.text.trim().isNotEmpty || widget.api.isRemote)
                  SizedBox(
                    width: double.infinity,
                    child: OutlinedButton.icon(
                      onPressed: busy
                          ? null
                          : () async {
                              final target = urlCtrl.text.trim();
                              if (target.isEmpty) return;
                              setModalState(() {
                                busy = true;
                                msg = 'Syncing local albums & Telegram login to 24/7 server...';
                              });
                              try {
                                await widget.api.syncLocalToRemote(target);
                                setModalState(() {
                                  busy = false;
                                  msg = 'Synced! Your albums are now live 24/7 on $target';
                                });
                              } catch (e) {
                                setModalState(() {
                                  busy = false;
                                  msg = 'Error: ${e.toString().replaceFirst('Exception: ', '')}';
                                });
                              }
                            },
                      icon: const Icon(Icons.sync, size: 16),
                      label: const Text('SYNC LOCAL ALBUMS TO 24/7 SERVER'),
                    ),
                  ),
              ],
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('CANCEL')),
            ElevatedButton(
              style: ElevatedButton.styleFrom(
                backgroundColor: const Color(0xFF1B1A18),
                foregroundColor: Colors.white,
                shape: const RoundedRectangleBorder(),
              ),
              onPressed: busy
                  ? null
                  : () async {
                      widget.api.setServerUrl(urlCtrl.text.trim());
                      if (ctx.mounted) Navigator.pop(ctx);
                      await _bootstrap();
                    },
              child: const Text('CONNECT'),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _openShareDialog() async {
    if (_selectedAlbum == null) return;
    final album = _selectedAlbum!;
    String? publicBase = widget.api.isRemote ? widget.api.baseUrl : null;
    String? altBase;
    String lanLink = '';
    bool startingTunnel = !widget.api.isRemote;
    bool startingAlt = false;
    String? tunnelErr;

    if (!widget.api.isRemote) {
      final net = await widget.api.getNetworkInfo();
      lanLink = '${net['lan_url']}/gallery/${album.shareSlug}';
      final tunnelInfo = net['tunnel'] as Map<String, dynamic>?;
      publicBase = tunnelInfo?['public_url'];
      altBase = tunnelInfo?['alt_url'];
      startingTunnel = publicBase == null;
      tunnelErr = tunnelInfo?['error'];
    }

    final pinCtrl = TextEditingController(text: album.sharePin);
    bool allowDownload = album.allowDownload;
    bool tunnelTriggered = false;

    if (!mounted) return;
    await showDialog(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setModalState) {
          if (publicBase == null && !tunnelTriggered) {
            tunnelTriggered = true;
            widget.api.startTunnel().then((res) {
              if (ctx.mounted) {
                setModalState(() {
                  publicBase = res['public_url'];
                  tunnelErr = res['error'];
                  startingTunnel = false;
                });
              }
            }).catchError((e) {
              if (ctx.mounted) {
                setModalState(() {
                  tunnelErr = e.toString().replaceFirst('Exception: ', '');
                  startingTunnel = false;
                });
              }
            });
          }

          final publicLink = publicBase != null ? '$publicBase/gallery/${album.shareSlug}' : null;
          final altLink = altBase != null ? '$altBase/gallery/${album.shareSlug}' : null;
          return AlertDialog(
            backgroundColor: Colors.white,
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(4)),
            title: Text(
              'Share Client Gallery',
              style: GoogleFonts.cormorantGaramond(fontSize: 28, fontWeight: FontWeight.w500),
            ),
            content: SizedBox(
              width: 500,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Send this public HTTPS link to your client (works on mobile & any network):',
                    style: GoogleFonts.montserrat(fontSize: 12, color: const Color(0xFF6E6962)),
                  ),
                  const SizedBox(height: 12),
                  if (publicLink != null) ...[
                    _linkBox('Public Client Link (Send This to Client)', publicLink, ctx),
                    const SizedBox(height: 8),
                  ] else ...[
                    Container(
                      width: double.infinity,
                      padding: const EdgeInsets.all(14),
                      decoration: BoxDecoration(
                        color: const Color(0xFFFAF9F7),
                        border: Border.all(color: const Color(0xFFEAE6DF)),
                      ),
                      child: Row(
                        children: [
                          if (startingTunnel) ...[
                            const SizedBox(
                              width: 16,
                              height: 16,
                              child: CircularProgressIndicator(strokeWidth: 2, color: Color(0xFF1B1A18)),
                            ),
                            const SizedBox(width: 12),
                          ],
                          Expanded(
                            child: Text(
                              startingTunnel
                                  ? 'Generating public mobile-ready HTTPS link...'
                                  : 'Could not create public link: ${tunnelErr ?? 'Unknown error'}',
                              style: GoogleFonts.montserrat(
                                fontSize: 12,
                                color: startingTunnel ? const Color(0xFF1B1A18) : Colors.redAccent,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 8),
                  ],
                  if (altLink != null) ...[
                    _linkBox('Alternate Mobile Link (If Cloudflare Blocked)', altLink, ctx),
                    const SizedBox(height: 8),
                  ] else ...[
                    Align(
                      alignment: Alignment.centerLeft,
                      child: TextButton.icon(
                        onPressed: startingAlt
                            ? null
                            : () async {
                                setModalState(() => startingAlt = true);
                                try {
                                  final r = await widget.api.startAltTunnel();
                                  if (ctx.mounted) {
                                    setModalState(() {
                                      altBase = r['alt_url'];
                                      startingAlt = false;
                                    });
                                  }
                                } catch (_) {
                                  if (ctx.mounted) setModalState(() => startingAlt = false);
                                }
                              },
                        icon: startingAlt
                            ? const SizedBox(
                                width: 12,
                                height: 12,
                                child: CircularProgressIndicator(strokeWidth: 2),
                              )
                            : const Icon(Icons.phone_android, size: 15),
                        label: Text(
                          'Not opening on mobile data? Generate Alternate Mobile Link (.lhr.life)',
                          style: GoogleFonts.montserrat(fontSize: 11),
                        ),
                      ),
                    ),
                    const SizedBox(height: 4),
                  ],
                  if (lanLink.isNotEmpty) _linkBox('Same Wi-Fi Only URL', lanLink, ctx),
                  const SizedBox(height: 16),
                  TextField(
                    controller: pinCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Client Gallery PIN (leave blank for no PIN)',
                      border: OutlineInputBorder(),
                    ),
                  ),
                  const SizedBox(height: 10),
                  SwitchListTile(
                    contentPadding: EdgeInsets.zero,
                    title: Text('Allow Client Downloads', style: GoogleFonts.montserrat(fontSize: 13)),
                    value: allowDownload,
                    onChanged: (v) => setModalState(() => allowDownload = v),
                  ),
                ],
              ),
            ),
            actions: [
              TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('CLOSE')),
              ElevatedButton(
                style: ElevatedButton.styleFrom(
                  backgroundColor: const Color(0xFF1B1A18),
                  foregroundColor: Colors.white,
                  shape: const RoundedRectangleBorder(),
                ),
                onPressed: () async {
                  await widget.api.updateAlbum(album.id, {
                    'share_pin': pinCtrl.text.trim(),
                    'allow_download': allowDownload,
                  });
                  if (ctx.mounted) Navigator.pop(ctx);
                  await _reloadMedia();
                },
                child: const Text('SAVE SETTINGS'),
              ),
            ],
          );
        },
      ),
    );
  }

  Widget _linkBox(String label, String url, BuildContext ctx) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: const Color(0xFFFAF9F7),
        border: Border.all(color: const Color(0xFFEAE6DF)),
      ),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(label, style: GoogleFonts.montserrat(fontSize: 10, color: const Color(0xFF8C857B))),
                const SizedBox(height: 2),
                SelectableText(url, style: GoogleFonts.montserrat(fontSize: 12)),
              ],
            ),
          ),
          IconButton(
            tooltip: 'Copy Link',
            icon: const Icon(Icons.copy, size: 18),
            onPressed: () {
              Clipboard.setData(ClipboardData(text: url));
              ScaffoldMessenger.of(ctx).showSnackBar(
                const SnackBar(content: Text('Gallery link copied to clipboard')),
              );
            },
          ),
          IconButton(
            tooltip: 'Open in Browser',
            icon: const Icon(Icons.open_in_new, size: 18),
            onPressed: () => launchUrl(Uri.parse(url)),
          ),
        ],
      ),
    );
  }

  void _openLightbox(int initialIndex) {
    showDialog(
      context: context,
      barrierColor: Colors.black.withValues(alpha: 0.94),
      builder: (ctx) => _LightboxDialog(
        items: _media,
        initialIndex: initialIndex,
        api: widget.api,
        onToggleFavorite: (item) async {
          await widget.api.toggleFavorite(item.id);
          await _reloadMedia();
        },
        onSetCover: (item) async {
          if (_selectedAlbum == null) return;
          await widget.api.updateAlbum(_selectedAlbum!.id, {'cover_item_id': item.id});
          await _reloadMedia();
        },
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) {
      return const Scaffold(
        backgroundColor: Colors.white,
        body: Center(child: CircularProgressIndicator(color: Color(0xFF1B1A18))),
      );
    }

    if (_error != null) {
      return Scaffold(
        backgroundColor: Colors.white,
        body: Center(
          child: Padding(
            padding: const EdgeInsets.all(32),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text('TeleDrive Studio', style: GoogleFonts.cormorantGaramond(fontSize: 32)),
                const SizedBox(height: 12),
                Text(_error!, textAlign: TextAlign.center),
                const SizedBox(height: 20),
                ElevatedButton(
                  onPressed: _bootstrap,
                  child: const Text('Retry Connection'),
                ),
              ],
            ),
          ),
        ),
      );
    }

    return Scaffold(
      backgroundColor: Colors.white,
      body: Row(
        children: [
          _buildSidebar(),
          Expanded(
            child: DropTarget(
              onDragEntered: (_) => setState(() => _isDragging = true),
              onDragExited: (_) => setState(() => _isDragging = false),
              onDragDone: (details) {
                setState(() => _isDragging = false);
                final paths = details.files.map((f) => f.path).toList();
                _handleDroppedFiles(paths);
              },
              child: Stack(
                children: [
                  _buildMainGallery(),
                  if (_isDragging) _buildDropOverlay(),
                  if (_uploads.isNotEmpty) _buildUploadQueueCard(),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildSidebar() {
    final authorized = _tgStatus?.authorized == true;
    final totalStored = _albums.fold<int>(0, (sum, a) => sum + a.totalBytes);

    return Container(
      width: 265,
      decoration: const BoxDecoration(
        color: Color(0xFFFAF9F7),
        border: Border(right: BorderSide(color: Color(0xFFEAE6DF))),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(24, 28, 24, 20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'TELEDRIVE',
                  style: GoogleFonts.montserrat(
                    fontSize: 11,
                    letterSpacing: 3.5,
                    fontWeight: FontWeight.w600,
                    color: const Color(0xFF1B1A18),
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  'Photographer Cloud',
                  style: GoogleFonts.cormorantGaramond(
                    fontSize: 22,
                    fontStyle: FontStyle.italic,
                    color: const Color(0xFF7C776F),
                  ),
                ),
              ],
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: InkWell(
              onTap: () async {
                final changed = await showDialog<bool>(
                  context: context,
                  builder: (_) => TelegramSetupDialog(
                    api: widget.api,
                    currentStatus: _tgStatus,
                  ),
                );
                if (changed == true) _refreshAll();
              },
              child: Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: Colors.white,
                  border: Border.all(
                    color: authorized ? const Color(0xFFB8986B) : const Color(0xFFD9D4CC),
                  ),
                ),
                child: Row(
                  children: [
                    Icon(
                      authorized ? Icons.cloud_done_outlined : Icons.cloud_off_outlined,
                      size: 18,
                      color: authorized ? const Color(0xFF2E7D32) : const Color(0xFFB9382C),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            authorized ? 'Telegram Connected' : 'Connect Telegram',
                            style: GoogleFonts.montserrat(
                              fontSize: 12,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          Text(
                            authorized
                                ? (_tgStatus?.user?.displayName ?? 'Unlimited Vault')
                                : 'Tap to sign in',
                            style: GoogleFonts.montserrat(
                              fontSize: 10,
                              color: const Color(0xFF7C776F),
                            ),
                            overflow: TextOverflow.ellipsis,
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
          const SizedBox(height: 10),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: InkWell(
              onTap: _openCloudServerDialog,
              child: Container(
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: Colors.white,
                  border: Border.all(
                    color: widget.api.isRemote ? const Color(0xFF2E7D32) : const Color(0xFFD9D4CC),
                  ),
                ),
                child: Row(
                  children: [
                    Icon(
                      widget.api.isRemote ? Icons.public : Icons.computer_outlined,
                      size: 16,
                      color: widget.api.isRemote ? const Color(0xFF2E7D32) : const Color(0xFF7C776F),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            widget.api.isRemote ? '24/7 Cloud Active' : 'PC Mode (Local)',
                            style: GoogleFonts.montserrat(fontSize: 11, fontWeight: FontWeight.w600),
                          ),
                          Text(
                            widget.api.isRemote
                                ? widget.api.baseUrl
                                : 'Tap to connect 24/7 server',
                            style: GoogleFonts.montserrat(fontSize: 9, color: const Color(0xFF7C776F)),
                            overflow: TextOverflow.ellipsis,
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
          const SizedBox(height: 10),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: InkWell(
              onTap: _openGDriveDialog,
              child: Container(
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: Colors.white,
                  border: Border.all(
                    color: _gdConnected ? const Color(0xFF2E7D32) : const Color(0xFFD9D4CC),
                  ),
                ),
                child: Row(
                  children: [
                    Icon(
                      _gdConnected ? Icons.add_to_drive : Icons.drive_folder_upload_outlined,
                      size: 16,
                      color: _gdConnected ? const Color(0xFF2E7D32) : const Color(0xFF7C776F),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            _gdConnected ? 'Google Drive Thumbs' : 'GDrive Thumbnails',
                            style: GoogleFonts.montserrat(fontSize: 11, fontWeight: FontWeight.w600),
                          ),
                          Text(
                            _gdConnected
                                ? '15 GB free thumb cache'
                                : 'Tap to connect Google Drive',
                            style: GoogleFonts.montserrat(fontSize: 9, color: const Color(0xFF7C776F)),
                            overflow: TextOverflow.ellipsis,
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
          const SizedBox(height: 22),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 20),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Text(
                  'COLLECTIONS',
                  style: GoogleFonts.montserrat(
                    fontSize: 10,
                    letterSpacing: 2,
                    color: const Color(0xFF8C857B),
                    fontWeight: FontWeight.w600,
                  ),
                ),
                IconButton(
                  tooltip: 'New Collection',
                  icon: const Icon(Icons.add, size: 18),
                  onPressed: _createAlbumDialog,
                ),
              ],
            ),
          ),
          Expanded(
            child: ListView.builder(
              padding: const EdgeInsets.symmetric(horizontal: 12),
              itemCount: _albums.length,
              itemBuilder: (ctx, i) {
                final a = _albums[i];
                final active = _selectedAlbum?.id == a.id;
                return ListTile(
                  selected: active,
                  selectedTileColor: Colors.white,
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(3)),
                  title: Text(
                    a.title,
                    style: GoogleFonts.montserrat(
                      fontSize: 13,
                      fontWeight: active ? FontWeight.w600 : FontWeight.w400,
                      color: const Color(0xFF1B1A18),
                    ),
                    overflow: TextOverflow.ellipsis,
                  ),
                  subtitle: Text(
                    '${a.itemCount} items • ${formatBytes(a.totalBytes)}',
                    style: GoogleFonts.montserrat(fontSize: 10, color: const Color(0xFF8C857B)),
                  ),
                  onTap: () => _selectAlbum(a),
                );
              },
            ),
          ),
          Container(
            padding: const EdgeInsets.all(18),
            decoration: const BoxDecoration(
              border: Border(top: BorderSide(color: Color(0xFFEAE6DF))),
            ),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Text(
                  'VAULT USED',
                  style: GoogleFonts.montserrat(fontSize: 10, letterSpacing: 1.5, color: const Color(0xFF8C857B)),
                ),
                Text(
                  '${formatBytes(totalStored)} / ∞',
                  style: GoogleFonts.montserrat(fontSize: 11, fontWeight: FontWeight.w600),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildMainGallery() {
    final album = _selectedAlbum;
    if (album == null) {
      return const Center(child: Text('Create a collection to get started.'));
    }

    return CustomScrollView(
      slivers: [
        SliverToBoxAdapter(child: _buildHeroCover(album)),
        SliverToBoxAdapter(child: _buildSetToolbar(album)),
        if (_media.isEmpty)
          SliverFillRemaining(
            hasScrollBody: false,
            child: _buildEmptyDropzone(),
          )
        else
          SliverPadding(
            padding: const EdgeInsets.fromLTRB(28, 24, 28, 72),
            sliver: SliverMasonryGrid.count(
              crossAxisCount: MediaQuery.of(context).size.width > 1300
                  ? 4
                  : (MediaQuery.of(context).size.width > 950 ? 3 : 2),
              mainAxisSpacing: 14,
              crossAxisSpacing: 14,
              childCount: _media.length,
              itemBuilder: (ctx, i) => _buildMediaTile(_media[i], i),
            ),
          ),
      ],
    );
  }

  Widget _buildHeroCover(Album album) {
    final coverId = album.coverItemId;
    return Container(
      height: 310,
      width: double.infinity,
      color: const Color(0xFF181715),
      child: Stack(
        fit: StackFit.expand,
        children: [
          if (coverId != null)
            Image.network(
              widget.api.thumbUrl(coverId),
              fit: BoxFit.cover,
              errorBuilder: (_, __, ___) => const SizedBox.shrink(),
            ),
          Container(
            decoration: BoxDecoration(
              gradient: LinearGradient(
                begin: Alignment.topCenter,
                end: Alignment.bottomCenter,
                colors: [
                  Colors.black.withValues(alpha: 0.35),
                  Colors.black.withValues(alpha: 0.65),
                ],
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 36, vertical: 28),
            child: Column(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Text(
                  album.photographerName.toUpperCase(),
                  style: GoogleFonts.montserrat(
                    color: Colors.white.withValues(alpha: 0.85),
                    fontSize: 11,
                    letterSpacing: 3.5,
                  ),
                ),
                const SizedBox(height: 10),
                Text(
                  album.title,
                  textAlign: TextAlign.center,
                  style: GoogleFonts.cormorantGaramond(
                    color: Colors.white,
                    fontSize: 48,
                    fontWeight: FontWeight.w400,
                    height: 1.05,
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  [
                    if (album.eventDate.isNotEmpty) album.eventDate,
                    if (album.subtitle.isNotEmpty) album.subtitle,
                    '${album.itemCount} items',
                  ].join('  •  '),
                  style: GoogleFonts.montserrat(
                    color: Colors.white.withValues(alpha: 0.82),
                    fontSize: 11,
                    letterSpacing: 1.8,
                  ),
                ),
                const SizedBox(height: 10),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: InkWell(
              onTap: _openCloudServerDialog,
              child: Container(
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: Colors.white,
                  border: Border.all(
                    color: widget.api.isRemote ? const Color(0xFF2E7D32) : const Color(0xFFD9D4CC),
                  ),
                ),
                child: Row(
                  children: [
                    Icon(
                      widget.api.isRemote ? Icons.public : Icons.computer_outlined,
                      size: 16,
                      color: widget.api.isRemote ? const Color(0xFF2E7D32) : const Color(0xFF7C776F),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            widget.api.isRemote ? '24/7 Cloud Active' : 'PC Mode (Local)',
                            style: GoogleFonts.montserrat(fontSize: 11, fontWeight: FontWeight.w600),
                          ),
                          Text(
                            widget.api.isRemote
                                ? widget.api.baseUrl
                                : 'Tap to connect 24/7 server',
                            style: GoogleFonts.montserrat(fontSize: 9, color: const Color(0xFF7C776F)),
                            overflow: TextOverflow.ellipsis,
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
          const SizedBox(height: 10),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: InkWell(
              onTap: _openGDriveDialog,
              child: Container(
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: Colors.white,
                  border: Border.all(
                    color: _gdConnected ? const Color(0xFF2E7D32) : const Color(0xFFD9D4CC),
                  ),
                ),
                child: Row(
                  children: [
                    Icon(
                      _gdConnected ? Icons.add_to_drive : Icons.drive_folder_upload_outlined,
                      size: 16,
                      color: _gdConnected ? const Color(0xFF2E7D32) : const Color(0xFF7C776F),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            _gdConnected ? 'Google Drive Thumbs' : 'GDrive Thumbnails',
                            style: GoogleFonts.montserrat(fontSize: 11, fontWeight: FontWeight.w600),
                          ),
                          Text(
                            _gdConnected
                                ? '15 GB free thumb cache'
                                : 'Tap to connect Google Drive',
                            style: GoogleFonts.montserrat(fontSize: 9, color: const Color(0xFF7C776F)),
                            overflow: TextOverflow.ellipsis,
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
          const SizedBox(height: 22),
                Wrap(
                  spacing: 12,
                  runSpacing: 8,
                  alignment: WrapAlignment.center,
                  children: [
                    ElevatedButton.icon(
                      style: ElevatedButton.styleFrom(
                        backgroundColor: Colors.white,
                        foregroundColor: const Color(0xFF1B1A18),
                        padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 13),
                        shape: const RoundedRectangleBorder(),
                      ),
                      onPressed: _pickFiles,
                      icon: const Icon(Icons.add_photo_alternate_outlined, size: 17),
                      label: Text(
                        'ADD PHOTOS / VIDEOS',
                        style: GoogleFonts.montserrat(fontSize: 11, letterSpacing: 1.5, fontWeight: FontWeight.w600),
                      ),
                    ),
                    OutlinedButton.icon(
                      style: OutlinedButton.styleFrom(
                        foregroundColor: Colors.white,
                        side: const BorderSide(color: Colors.white70),
                        padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 13),
                        shape: const RoundedRectangleBorder(),
                      ),
                      onPressed: () => launchUrl(Uri.parse(widget.api.galleryUrl(album.shareSlug))),
                      icon: const Icon(Icons.visibility_outlined, size: 17),
                      label: Text(
                        'PREVIEW PIXIESET VIEW',
                        style: GoogleFonts.montserrat(fontSize: 11, letterSpacing: 1.5),
                      ),
                    ),
                    OutlinedButton.icon(
                      style: OutlinedButton.styleFrom(
                        foregroundColor: Colors.white,
                        side: const BorderSide(color: Colors.white70),
                        padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 13),
                        shape: const RoundedRectangleBorder(),
                      ),
                      onPressed: _openShareDialog,
                      icon: const Icon(Icons.share_outlined, size: 17),
                      label: Text(
                        'SHARE WITH CLIENT',
                        style: GoogleFonts.montserrat(fontSize: 11, letterSpacing: 1.5),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildSetToolbar(Album album) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 28, vertical: 14),
      decoration: const BoxDecoration(
        color: Colors.white,
        border: Border(bottom: BorderSide(color: Color(0xFFEAE6DF))),
      ),
      child: Row(
        children: [
          Expanded(
            child: SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: Row(
                children: [
                  _setTab('ALL', _selectedSetId == null && !_favoritesOnly, () {
                    setState(() {
                      _selectedSetId = null;
                      _favoritesOnly = false;
                    });
                    _reloadMedia();
                  }),
                  ...album.sets.map(
                    (s) => _setTab(s.name.toUpperCase(), _selectedSetId == s.id, () {
                      setState(() {
                        _selectedSetId = s.id;
                        _favoritesOnly = false;
                      });
                      _reloadMedia();
                    }),
                  ),
                  TextButton.icon(
                    onPressed: _createSetDialog,
                    icon: const Icon(Icons.add, size: 15, color: Color(0xFF7C776F)),
                    label: Text(
                      'SET',
                      style: GoogleFonts.montserrat(fontSize: 10, letterSpacing: 1.5, color: const Color(0xFF7C776F)),
                    ),
                  ),
                ],
              ),
            ),
          ),
          OutlinedButton.icon(
            style: OutlinedButton.styleFrom(
              backgroundColor: _favoritesOnly ? const Color(0xFF1B1A18) : Colors.white,
              foregroundColor: _favoritesOnly ? Colors.white : const Color(0xFF1B1A18),
              side: const BorderSide(color: Color(0xFFEAE6DF)),
              shape: const RoundedRectangleBorder(),
            ),
            onPressed: () {
              setState(() => _favoritesOnly = !_favoritesOnly);
              _reloadMedia();
            },
            icon: Icon(_favoritesOnly ? Icons.favorite : Icons.favorite_border, size: 15),
            label: Text(
              'FAVORITES',
              style: GoogleFonts.montserrat(fontSize: 10, letterSpacing: 1.5),
            ),
          ),
          const SizedBox(width: 8),
          OutlinedButton.icon(
            style: OutlinedButton.styleFrom(
              backgroundColor: const Color(0xFF1B1A18),
              foregroundColor: Colors.white,
              side: const BorderSide(color: Color(0xFF1B1A18)),
              shape: const RoundedRectangleBorder(),
            ),
            onPressed: _media.isEmpty
                ? null
                : () => launchUrl(
                      Uri.parse(
                        widget.api.downloadZipUrl(
                          album.id,
                          setId: _selectedSetId,
                          favoritesOnly: _favoritesOnly,
                        ),
                      ),
                    ),
            icon: const Icon(Icons.download_outlined, size: 15),
            label: Text(
              'DOWNLOAD ZIP',
              style: GoogleFonts.montserrat(fontSize: 10, letterSpacing: 1.5),
            ),
          ),
        ],
      ),
    );
  }

  Widget _setTab(String label, bool active, VoidCallback onTap) {
    return Padding(
      padding: const EdgeInsets.only(right: 22),
      child: InkWell(
        onTap: onTap,
        child: Container(
          padding: const EdgeInsets.symmetric(vertical: 8),
          decoration: BoxDecoration(
            border: Border(
              bottom: BorderSide(
                color: active ? const Color(0xFF1B1A18) : Colors.transparent,
                width: 2,
              ),
            ),
          ),
          child: Text(
            label,
            style: GoogleFonts.montserrat(
              fontSize: 11,
              letterSpacing: 2,
              fontWeight: active ? FontWeight.w600 : FontWeight.w400,
              color: active ? const Color(0xFF1B1A18) : const Color(0xFF7C776F),
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildEmptyDropzone() {
    return Center(
      child: InkWell(
        onTap: _pickFiles,
        child: Container(
          width: 460,
          padding: const EdgeInsets.symmetric(vertical: 56, horizontal: 32),
          decoration: BoxDecoration(
            color: const Color(0xFFFAF9F7),
            border: Border.all(color: const Color(0xFFD9D4CC)),
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.cloud_upload_outlined, size: 42, color: Color(0xFF8C857B)),
              const SizedBox(height: 16),
              Text(
                'Drag & Drop Photos or Videos Here',
                style: GoogleFonts.cormorantGaramond(fontSize: 28, fontWeight: FontWeight.w500),
              ),
              const SizedBox(height: 8),
              Text(
                'Drop individual files or entire shoot folders. Originals are backed up to your private Telegram Vault.',
                textAlign: TextAlign.center,
                style: GoogleFonts.montserrat(fontSize: 12, color: const Color(0xFF7C776F), height: 1.5),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildMediaTile(MediaItem item, int index) {
    final aspect = (item.width > 0 && item.height > 0)
        ? (item.width / item.height).clamp(0.55, 1.8)
        : 1.33;

    return _HoverableTile(
      onTap: () => _openLightbox(index),
      child: AspectRatio(
        aspectRatio: aspect,
        child: Stack(
          fit: StackFit.expand,
          children: [
            Container(
              color: const Color(0xFFF3F1ED),
              child: Image.network(
                widget.api.thumbUrl(item.id),
                fit: BoxFit.cover,
                errorBuilder: (_, __, ___) => Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(
                        item.mediaType == 'video' ? Icons.videocam_outlined : Icons.photo_outlined,
                        color: const Color(0xFF8C857B),
                        size: 30,
                      ),
                      const SizedBox(height: 6),
                      Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 8),
                        child: Text(
                          item.filename,
                          style: GoogleFonts.montserrat(fontSize: 10, color: const Color(0xFF7C776F)),
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
            if (item.mediaType == 'video')
              Positioned(
                top: 10,
                right: 10,
                child: Container(
                  padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                  color: Colors.black.withValues(alpha: 0.72),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const Icon(Icons.play_arrow, color: Colors.white, size: 13),
                      const SizedBox(width: 3),
                      Text(
                        item.durationSec > 0 ? formatDuration(item.durationSec) : 'VIDEO',
                        style: GoogleFonts.montserrat(color: Colors.white, fontSize: 10, letterSpacing: 1),
                      ),
                    ],
                  ),
                ),
              ),
            Positioned(
              top: 10,
              left: 10,
              child: Tooltip(
                message: item.isSyncedToTelegram ? 'Synced to Telegram Vault' : 'Stored locally',
                child: Icon(
                  item.isSyncedToTelegram ? Icons.cloud_done : Icons.cloud_queue,
                  size: 16,
                  color: Colors.white.withValues(alpha: 0.9),
                ),
              ),
            ),
          ],
        ),
      ),
      overlayBuilder: (hovering) => AnimatedOpacity(
        opacity: hovering ? 1 : 0,
        duration: const Duration(milliseconds: 180),
        child: Container(
          decoration: BoxDecoration(
            gradient: LinearGradient(
              begin: Alignment.bottomCenter,
              end: Alignment.topCenter,
              colors: [Colors.black.withValues(alpha: 0.55), Colors.transparent],
            ),
          ),
          padding: const EdgeInsets.all(10),
          alignment: Alignment.bottomCenter,
          child: Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Row(
                children: [
                  _circleAction(
                    item.isFavorite || item.clientFavorite ? Icons.favorite : Icons.favorite_border,
                    item.isFavorite || item.clientFavorite ? Colors.redAccent : const Color(0xFF1B1A18),
                    () async {
                      await widget.api.toggleFavorite(item.id);
                      await _reloadMedia();
                    },
                  ),
                  const SizedBox(width: 6),
                  _circleAction(
                    Icons.wallpaper,
                    const Color(0xFF1B1A18),
                    () async {
                      if (_selectedAlbum == null) return;
                      await widget.api.updateAlbum(_selectedAlbum!.id, {'cover_item_id': item.id});
                      await _reloadMedia();
                    },
                  ),
                ],
              ),
              _circleAction(
                Icons.delete_outline,
                Colors.redAccent,
                () async {
                  await widget.api.deleteMedia(item.id);
                  await _reloadMedia();
                },
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _circleAction(IconData icon, Color color, VoidCallback onTap) {
    return InkWell(
      onTap: onTap,
      child: Container(
        width: 32,
        height: 32,
        decoration: BoxDecoration(
          color: Colors.white.withValues(alpha: 0.92),
          shape: BoxShape.circle,
        ),
        child: Icon(icon, size: 16, color: color),
      ),
    );
  }

  Widget _buildDropOverlay() {
    return Container(
      color: const Color(0xFF1B1A18).withValues(alpha: 0.82),
      child: Center(
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 48, vertical: 36),
          decoration: BoxDecoration(
            border: Border.all(color: Colors.white54, width: 1.5),
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.cloud_upload_outlined, color: Colors.white, size: 54),
              const SizedBox(height: 16),
              Text(
                'Release to Upload to Telegram Vault',
                style: GoogleFonts.cormorantGaramond(color: Colors.white, fontSize: 32),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildUploadQueueCard() {
    final active = _uploads.where((u) => u.status != 'done').toList();
    if (active.isEmpty) return const SizedBox.shrink();

    return Positioned(
      right: 24,
      bottom: 24,
      child: Material(
        elevation: 10,
        color: Colors.white,
        child: Container(
          width: 320,
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(border: Border.all(color: const Color(0xFFEAE6DF))),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'UPLOADING TO TELEGRAM (${active.length})',
                style: GoogleFonts.montserrat(fontSize: 10, letterSpacing: 1.8, fontWeight: FontWeight.w600),
              ),
              const SizedBox(height: 10),
              ...active.take(4).map(
                (t) => Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        mainAxisAlignment: MainAxisAlignment.spaceBetween,
                        children: [
                          Expanded(
                            child: Text(
                              t.filename,
                              style: GoogleFonts.montserrat(fontSize: 11),
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                          Text(
                            t.status == 'error' ? 'ERR' : '${t.progress.toStringAsFixed(0)}%',
                            style: GoogleFonts.montserrat(fontSize: 10, fontWeight: FontWeight.w600),
                          ),
                        ],
                      ),
                      const SizedBox(height: 4),
                      LinearProgressIndicator(
                        value: (t.progress / 100).clamp(0.0, 1.0),
                        minHeight: 3,
                        backgroundColor: const Color(0xFFEAE6DF),
                        color: const Color(0xFF1B1A18),
                      ),
                    ],
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _HoverableTile extends StatefulWidget {
  final Widget child;
  final Widget Function(bool hovering) overlayBuilder;
  final VoidCallback onTap;

  const _HoverableTile({
    required this.child,
    required this.overlayBuilder,
    required this.onTap,
  });

  @override
  State<_HoverableTile> createState() => _HoverableTileState();
}

class _HoverableTileState extends State<_HoverableTile> {
  bool _hovering = false;

  @override
  Widget build(BuildContext context) {
    return MouseRegion(
      onEnter: (_) => setState(() => _hovering = true),
      onExit: (_) => setState(() => _hovering = false),
      child: GestureDetector(
        onTap: widget.onTap,
        child: Stack(
          children: [
            widget.child,
            Positioned.fill(child: widget.overlayBuilder(_hovering)),
          ],
        ),
      ),
    );
  }
}

class _LightboxDialog extends StatefulWidget {
  final List<MediaItem> items;
  final int initialIndex;
  final ApiService api;
  final Future<void> Function(MediaItem) onToggleFavorite;
  final Future<void> Function(MediaItem) onSetCover;

  const _LightboxDialog({
    required this.items,
    required this.initialIndex,
    required this.api,
    required this.onToggleFavorite,
    required this.onSetCover,
  });

  @override
  State<_LightboxDialog> createState() => _LightboxDialogState();
}

class _LightboxDialogState extends State<_LightboxDialog> {
  late int _index;

  @override
  void initState() {
    super.initState();
    _index = widget.initialIndex;
  }

  void _step(int delta) {
    setState(() {
      _index = (_index + delta + widget.items.length) % widget.items.length;
    });
  }

  @override
  Widget build(BuildContext context) {
    final item = widget.items[_index];

    return CallbackShortcuts(
      bindings: {
        const SingleActivator(LogicalKeyboardKey.escape): () => Navigator.pop(context),
        const SingleActivator(LogicalKeyboardKey.arrowLeft): () => _step(-1),
        const SingleActivator(LogicalKeyboardKey.arrowRight): () => _step(1),
      },
      child: Focus(
        autofocus: true,
        child: Scaffold(
          backgroundColor: Colors.transparent,
          body: Column(
            children: [
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 16),
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Text(
                      '${item.filename}  (${formatBytes(item.sizeBytes)})',
                      style: GoogleFonts.montserrat(color: Colors.white70, fontSize: 12),
                    ),
                    Row(
                      children: [
                        TextButton.icon(
                          onPressed: () => widget.onSetCover(item),
                          icon: const Icon(Icons.wallpaper, color: Colors.white, size: 16),
                          label: const Text('SET COVER', style: TextStyle(color: Colors.white)),
                        ),
                        const SizedBox(width: 8),
                        TextButton.icon(
                          onPressed: () => widget.onToggleFavorite(item),
                          icon: Icon(
                            item.isFavorite ? Icons.favorite : Icons.favorite_border,
                            color: item.isFavorite ? Colors.redAccent : Colors.white,
                            size: 16,
                          ),
                          label: const Text('FAVORITE', style: TextStyle(color: Colors.white)),
                        ),
                        const SizedBox(width: 8),
                        TextButton.icon(
                          onPressed: () => launchUrl(Uri.parse(widget.api.downloadUrl(item.id))),
                          icon: const Icon(Icons.download, color: Colors.white, size: 16),
                          label: const Text('DOWNLOAD', style: TextStyle(color: Colors.white)),
                        ),
                        const SizedBox(width: 12),
                        IconButton(
                          icon: const Icon(Icons.close, color: Colors.white),
                          onPressed: () => Navigator.pop(context),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
              Expanded(
                child: Stack(
                  alignment: Alignment.center,
                  children: [
                    Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 72, vertical: 16),
                      child: item.mediaType == 'video'
                          ? Column(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Stack(
                                  alignment: Alignment.center,
                                  children: [
                                    ConstrainedBox(
                                      constraints: const BoxConstraints(maxHeight: 520),
                                      child: Image.network(
                                        widget.api.thumbUrl(item.id),
                                        fit: BoxFit.contain,
                                        errorBuilder: (_, __, ___) => const Icon(
                                          Icons.movie_outlined,
                                          size: 90,
                                          color: Colors.white38,
                                        ),
                                      ),
                                    ),
                                    ElevatedButton.icon(
                                      style: ElevatedButton.styleFrom(
                                        backgroundColor: Colors.white,
                                        foregroundColor: const Color(0xFF1B1A18),
                                        padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 16),
                                      ),
                                      onPressed: () => launchUrl(Uri.parse(widget.api.streamUrl(item.id))),
                                      icon: const Icon(Icons.play_arrow),
                                      label: const Text('STREAM VIDEO'),
                                    ),
                                  ],
                                ),
                              ],
                            )
                          : Image.network(
                              widget.api.streamUrl(item.id),
                              fit: BoxFit.contain,
                            ),
                    ),
                    Positioned(
                      left: 16,
                      child: IconButton(
                        icon: const Icon(Icons.chevron_left, color: Colors.white, size: 42),
                        onPressed: () => _step(-1),
                      ),
                    ),
                    Positioned(
                      right: 16,
                      child: IconButton(
                        icon: const Icon(Icons.chevron_right, color: Colors.white, size: 42),
                        onPressed: () => _step(1),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
