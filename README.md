# TeleDrive Studio — Unlimited Telegram Cloud & Pixieset-Style Client Galleries

A Flutter Windows desktop app + Python Telethon backend inspired by `caamer20/Telegram-Drive`, tailored for photographers and videographers.

## Features
- **Unlimited Telegram Vault**: Uses Telegram MTProto (`telethon`) to store photos (including RAW) and 4K videos as uncompressed original documents (up to 2 GB / 4 GB per file) in your own private **"TeleDrive Vault"** channel.
- **Drag & Drop**: Drag individual photos/videos or entire shoot folders directly into any collection.
- **Pixieset-Style Client Galleries**: Full-bleed hero cover, editorial typography, Set tabs (`Highlights`, `Photos`, `Videos`, custom sets), masonry grid, fullscreen lightbox, client favorites, and optional PIN protection.
- **HTTP Range Video Streaming**: Smooth streaming directly from Telegram / local cache.

## Quick Start
1. **Run the Desktop App** (auto-starts the local Python backend on port `8765`):
   - `d:\tele drive\app\build\windows\x64\runner\Release\teledrive_app.exe`
   - Or via Flutter: `cd "d:\tele drive\app" && C:\src\flutter\bin\flutter.bat run -d windows`
2. **Connect Telegram**:
   - Click **Connect Telegram** in the left sidebar.
   - Enter your `api_id` and `api_hash` from https://my.telegram.org/apps and your phone number.
   - Enter the verification code sent to your Telegram app.
3. **Share with Clients**:
   - Click **Preview Pixieset View** or **Share with Client** to get the gallery link (`http://<your-ip>:8765/gallery/<slug>`).
   - For clients outside your Wi-Fi, run `cloudflared tunnel --url http://127.0.0.1:8765` to get a public HTTPS link.
