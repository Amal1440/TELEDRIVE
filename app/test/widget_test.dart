import 'package:flutter_test/flutter_test.dart';
import 'package:teledrive_app/models/drive_models.dart';

void main() {
  test('formatBytes formats sizes cleanly', () {
    expect(formatBytes(512), '512 B');
    expect(formatBytes(2048), '2.0 KB');
    expect(formatBytes(5 * 1024 * 1024), '5.0 MB');
  });
}
