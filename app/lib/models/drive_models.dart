class TelegramUser {
  final int id;
  final String firstName;
  final String lastName;
  final String username;
  final String phone;

  TelegramUser({
    required this.id,
    required this.firstName,
    required this.lastName,
    required this.username,
    required this.phone,
  });

  factory TelegramUser.fromJson(Map<String, dynamic> json) {
    return TelegramUser(
      id: json['id'] ?? 0,
      firstName: json['first_name'] ?? '',
      lastName: json['last_name'] ?? '',
      username: json['username'] ?? '',
      phone: json['phone'] ?? '',
    );
  }

  String get displayName {
    final full = '$firstName $lastName'.trim();
    if (full.isNotEmpty) return full;
    if (username.isNotEmpty) return '@$username';
    return phone;
  }
}

class TelegramStatus {
  final bool configured;
  final bool authorized;
  final TelegramUser? user;
  final int? vaultChannelId;
  final String? error;

  TelegramStatus({
    required this.configured,
    required this.authorized,
    this.user,
    this.vaultChannelId,
    this.error,
  });

  factory TelegramStatus.fromJson(Map<String, dynamic> json) {
    return TelegramStatus(
      configured: json['configured'] == true,
      authorized: json['authorized'] == true,
      user: json['user'] != null ? TelegramUser.fromJson(json['user']) : null,
      vaultChannelId: json['vault_channel_id'],
      error: json['error'],
    );
  }
}

class AlbumSet {
  final int id;
  final int albumId;
  final String name;
  final int sortOrder;

  AlbumSet({
    required this.id,
    required this.albumId,
    required this.name,
    required this.sortOrder,
  });

  factory AlbumSet.fromJson(Map<String, dynamic> json) {
    return AlbumSet(
      id: json['id'],
      albumId: json['album_id'],
      name: json['name'] ?? '',
      sortOrder: json['sort_order'] ?? 0,
    );
  }
}

class Album {
  final int id;
  final String title;
  final String subtitle;
  final String eventDate;
  final String photographerName;
  final int? coverItemId;
  final String shareSlug;
  final String sharePin;
  final bool allowDownload;
  final bool isPublic;
  final int itemCount;
  final int totalBytes;
  final List<AlbumSet> sets;

  Album({
    required this.id,
    required this.title,
    required this.subtitle,
    required this.eventDate,
    required this.photographerName,
    this.coverItemId,
    required this.shareSlug,
    required this.sharePin,
    required this.allowDownload,
    required this.isPublic,
    required this.itemCount,
    required this.totalBytes,
    required this.sets,
  });

  factory Album.fromJson(Map<String, dynamic> json) {
    final rawSets = json['sets'] as List<dynamic>? ?? [];
    return Album(
      id: json['id'],
      title: json['title'] ?? 'Untitled',
      subtitle: json['subtitle'] ?? '',
      eventDate: json['event_date'] ?? '',
      photographerName: json['photographer_name'] ?? 'Studio Gallery',
      coverItemId: json['cover_item_id'],
      shareSlug: json['share_slug'] ?? '',
      sharePin: json['share_pin'] ?? '',
      allowDownload: (json['allow_download'] ?? 1) == 1 || json['allow_download'] == true,
      isPublic: (json['is_public'] ?? 1) == 1 || json['is_public'] == true,
      itemCount: json['item_count'] ?? 0,
      totalBytes: json['total_bytes'] ?? 0,
      sets: rawSets.map((s) => AlbumSet.fromJson(s)).toList(),
    );
  }
}

class MediaItem {
  final int id;
  final int albumId;
  final int? setId;
  final String filename;
  final String mimeType;
  final String mediaType;
  final int sizeBytes;
  final int width;
  final int height;
  final double durationSec;
  final int? telegramChatId;
  final int? telegramMessageId;
  final bool isFavorite;
  final bool clientFavorite;
  final String createdAt;

  MediaItem({
    required this.id,
    required this.albumId,
    this.setId,
    required this.filename,
    required this.mimeType,
    required this.mediaType,
    required this.sizeBytes,
    required this.width,
    required this.height,
    required this.durationSec,
    this.telegramChatId,
    this.telegramMessageId,
    required this.isFavorite,
    required this.clientFavorite,
    required this.createdAt,
  });

  bool get isSyncedToTelegram => telegramMessageId != null;

  factory MediaItem.fromJson(Map<String, dynamic> json) {
    return MediaItem(
      id: json['id'],
      albumId: json['album_id'],
      setId: json['set_id'],
      filename: json['filename'] ?? '',
      mimeType: json['mime_type'] ?? 'application/octet-stream',
      mediaType: json['media_type'] ?? 'photo',
      sizeBytes: json['size_bytes'] ?? 0,
      width: json['width'] ?? 0,
      height: json['height'] ?? 0,
      durationSec: (json['duration_sec'] ?? 0).toDouble(),
      telegramChatId: json['telegram_chat_id'],
      telegramMessageId: json['telegram_message_id'],
      isFavorite: (json['is_favorite'] ?? 0) == 1 || json['is_favorite'] == true,
      clientFavorite: (json['client_favorite'] ?? 0) == 1 || json['client_favorite'] == true,
      createdAt: json['created_at'] ?? '',
    );
  }
}

class UploadTask {
  final String taskId;
  final String filename;
  final String status;
  final int sentBytes;
  final int totalBytes;
  final double progress;
  final String? error;

  UploadTask({
    required this.taskId,
    required this.filename,
    required this.status,
    required this.sentBytes,
    required this.totalBytes,
    required this.progress,
    this.error,
  });

  factory UploadTask.fromJson(Map<String, dynamic> json) {
    return UploadTask(
      taskId: json['task_id'] ?? '',
      filename: json['filename'] ?? '',
      status: json['status'] ?? 'queued',
      sentBytes: json['sent_bytes'] ?? 0,
      totalBytes: json['total_bytes'] ?? 0,
      progress: (json['progress'] ?? 0).toDouble(),
      error: json['error'],
    );
  }
}

String formatBytes(int bytes) {
  if (bytes < 1024) return '$bytes B';
  if (bytes < 1024 * 1024) return '${(bytes / 1024).toStringAsFixed(1)} KB';
  if (bytes < 1024 * 1024 * 1024) {
    return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
  }
  return '${(bytes / (1024 * 1024 * 1024)).toStringAsFixed(2)} GB';
}

String formatDuration(double sec) {
  if (sec <= 0) return '';
  final m = (sec / 60).floor();
  final s = (sec % 60).floor().toString().padLeft(2, '0');
  return '$m:$s';
}
