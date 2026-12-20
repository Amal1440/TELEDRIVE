import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import 'screens/gallery_screen.dart';
import 'services/api_service.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const TeleDriveApp());
}

class TeleDriveApp extends StatelessWidget {
  const TeleDriveApp({super.key});

  @override
  Widget build(BuildContext context) {
    final api = ApiService();
    return MaterialApp(
      title: 'TeleDrive Studio',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        scaffoldBackgroundColor: Colors.white,
        colorScheme: ColorScheme.fromSeed(
          seedColor: const Color(0xFF1B1A18),
          surface: Colors.white,
        ),
        textTheme: GoogleFonts.montserratTextTheme(),
      ),
      home: GalleryScreen(api: api),
    );
  }
}
