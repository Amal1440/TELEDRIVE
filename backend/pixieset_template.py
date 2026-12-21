import html
import json
from typing import Any, Dict, List


def render_pixieset_gallery(
    album: Dict[str, Any],
    items: List[Dict[str, Any]],
    unlocked: bool = True,
    pin_error: bool = False,
) -> str:
    title = html.escape(album.get("title") or "Untitled Gallery")
    subtitle = html.escape(album.get("subtitle") or "")
    event_date = html.escape(album.get("event_date") or "")
    photographer = html.escape(album.get("photographer_name") or "Studio Gallery")
    slug = html.escape(album.get("share_slug") or "")
    cover_id = album.get("cover_item_id")
    allow_download = bool(album.get("allow_download", 1))
    disable_right_click = bool(album.get("disable_right_click", 0))
    sets = album.get("sets") or []

    cover_url = f"/api/media/{cover_id}/thumb" if cover_id else ""

    if not unlocked:
        err_html = '<p class="pin-error">Incorrect PIN. Please try again.</p>' if pin_error else ""
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
  <title>{title} — {photographer}</title>
  <link href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@400;500;600&family=PT+Sans:wght@400;700&display=swap" rel="stylesheet">
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: 'PT Sans', -apple-system, BlinkMacSystemFont, sans-serif;
      background: #fafafa; color: #191816;
      min-height: 100vh; display: flex; align-items: center; justify-content: center;
    }}
    .gate {{
      background: #fff; border: 1px solid #e8e6e1; padding: 52px 40px;
      max-width: 400px; width: 92%; text-align: center;
      box-shadow: 0 20px 60px rgba(0,0,0,0.05);
    }}
    .studio {{ font-size: 11px; letter-spacing: 3px; text-transform: uppercase; color: #8c857b; margin-bottom: 16px; }}
    h1 {{ font-family: 'Cormorant Garamond', Georgia, serif; font-size: 36px; font-weight: 500; margin-bottom: 10px; }}
    .sub {{ font-size: 13px; color: #757068; margin-bottom: 26px; line-height: 1.5; }}
    input {{
      width: 100%; padding: 13px 16px; border: 1px solid #d9d4cc; font-size: 14px;
      letter-spacing: 4px; text-align: center; outline: none; margin-bottom: 14px;
    }}
    input:focus {{ border-color: #191816; }}
    button {{
      width: 100%; padding: 13px; background: #191816; color: #fff; border: none;
      font-size: 12px; letter-spacing: 2px; text-transform: uppercase; cursor: pointer;
    }}
    button:hover {{ background: #33312e; }}
    .pin-error {{ color: #b9382c; font-size: 12px; margin-bottom: 12px; }}
  </style>
</head>
<body>
  <form class="gate" method="POST" action="/gallery/{slug}/unlock">
    <div class="studio">{photographer}</div>
    <h1>{title}</h1>
    <p class="sub">This gallery is private. Enter your PIN to view.</p>
    {err_html}
    <input type="password" name="pin" placeholder="ENTER PIN" autofocus required />
    <button type="submit">Open Gallery</button>
  </form>
</body>
</html>"""

    items_json = json.dumps(
        [
            {
                "id": it["id"],
                "set_id": it.get("set_id"),
                "filename": it["filename"],
                "media_type": it["media_type"],
                "width": it.get("width") or 1200,
                "height": it.get("height") or 800,
                "duration_sec": it.get("duration_sec") or 0,
                "client_favorite": bool(it.get("client_favorite")),
                "thumb_url": f"/api/media/{it['id']}/thumb",
                "stream_url": f"/api/media/{it['id']}/stream",
                "download_url": f"/api/media/{it['id']}/download",
            }
            for it in items
        ]
    )
    sets_json = json.dumps([{"id": s["id"], "name": s["name"]} for s in sets])

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
  <title>{title} — {photographer}</title>
  {f'<link rel="preload" as="image" href="{cover_url}" />' if cover_url else ''}
  <link href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:ital,wght@0,400;0,500;0,600;1,400&family=PT+Sans:wght@400;700&display=swap" rel="stylesheet">
  <style>
    :root {{
      --bg: #ffffff;
      --surface: #f7f7f7;
      --ink: #191816;
      --muted: #7e7a74;
      --border: #e6e4e0;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html {{ scroll-behavior: smooth; }}
    body {{
      font-family: 'PT Sans', -apple-system, BlinkMacSystemFont, sans-serif;
      background: var(--bg); color: var(--ink);
      -webkit-font-smoothing: antialiased;
    }}

    /* Wofolio Full-Fill Cover */
    .cover {{
      position: relative; height: 100vh; min-height: 540px; width: 100%;
      background: #141312; overflow: hidden; display: flex; align-items: center; justify-content: center;
    }}
    .cover__image {{
      position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover;
      object-position: 50% 25%; opacity: 0.82;
    }}
    .cover__overlay {{
      position: absolute; inset: 0;
      background: linear-gradient(to bottom, rgba(14,13,12,0.18) 0%, rgba(14,13,12,0.52) 100%);
    }}
    .cover__hero {{
      position: relative; z-index: 2; text-align: center; color: #fff; padding: 0 24px; max-width: 860px;
    }}
    .cover__date {{
      font-size: 13px; letter-spacing: 3px; text-transform: uppercase; opacity: 0.9; margin-bottom: 14px;
    }}
    .cover__header {{
      font-family: 'Cormorant Garamond', Georgia, serif;
      font-size: clamp(44px, 6.8vw, 82px); font-weight: 400; letter-spacing: 0.5px; line-height: 1.05;
      margin-bottom: 14px;
    }}
    .cover__subheader {{
      font-size: 14px; letter-spacing: 1.6px; opacity: 0.9; font-weight: 400;
    }}
    .cover__arrow {{
      position: absolute; bottom: 28px; left: 50%; transform: translateX(-50%); z-index: 3;
      width: 40px; height: 40px; border-radius: 50%; border: 1px solid rgba(255,255,255,0.55);
      display: flex; align-items: center; justify-content: center; color: #fff; text-decoration: none;
      font-size: 18px; transition: all 0.25s ease; background: rgba(0,0,0,0.18);
    }}
    .cover__arrow:hover {{ background: #fff; color: #191816; border-color: #fff; }}

    /* Wofolio Sticky Nav (.nav__left + .nav__right) */
    .project-wrapper {{ background: #fff; min-height: 100vh; }}
    .nav {{
      position: sticky; top: 0; z-index: 40; background: rgba(255,255,255,0.97);
      backdrop-filter: blur(10px); border-bottom: 1px solid var(--border);
      padding: 0 36px; min-height: 66px; display: flex; flex-wrap: wrap;
      align-items: center; justify-content: space-between; gap: 12px;
    }}
    .nav__left {{
      display: flex; align-items: center; gap: 24px; overflow-x: auto; scrollbar-width: none;
    }}
    .tab {{
      background: none; border: none; font-family: inherit; font-size: 13px; letter-spacing: 0.6px;
      color: var(--muted); cursor: pointer; padding: 20px 0; border-bottom: 2px solid transparent;
      white-space: nowrap; transition: all 0.2s;
    }}
    .tab.active, .tab:hover {{ color: var(--ink); }}
    .tab.active {{ border-bottom-color: var(--ink); font-weight: 700; }}

    .nav__right {{
      display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
    }}
    .nav-btn {{
      background: transparent; border: none; padding: 8px 12px; font-family: inherit;
      font-size: 13px; color: var(--ink); cursor: pointer; display: inline-flex;
      align-items: center; gap: 6px; border-radius: 4px; transition: background 0.15s;
    }}
    .nav-btn:hover {{ background: #f2f1ef; }}
    .nav-btn.active {{ background: #191816; color: #fff; }}

    /* Wofolio Download Dropdown Button */
    .dropdown {{ position: relative; display: inline-block; }}
    .btn-download-menu {{
      background: transparent; border: 1px solid #d4d1cc; color: var(--ink);
      padding: 8px 14px; font-family: inherit; font-size: 13px; font-weight: 400;
      border-radius: 4px; cursor: pointer; display: inline-flex; align-items: center; gap: 8px;
      transition: all 0.18s ease;
    }}
    .btn-download-menu:hover {{ border-color: var(--ink); background: #faf9f7; }}
    .dropdown-menu {{
      position: absolute; right: 0; top: calc(100% + 6px); min-width: 240px;
      background: #fff; border: 1px solid var(--border); border-radius: 6px;
      box-shadow: 0 14px 38px rgba(0,0,0,0.12); padding: 6px; display: none; z-index: 60;
    }}
    .dropdown.open .dropdown-menu {{ display: block; }}
    .dropdown-item {{
      display: flex; align-items: center; gap: 12px; width: 100%; padding: 10px 12px;
      border: none; background: none; text-align: left; cursor: pointer; border-radius: 4px;
      text-decoration: none; color: var(--ink); font-family: inherit;
    }}
    .dropdown-item:hover {{ background: #f5f4f2; }}
    .dropdown-item__icon {{
      width: 30px; height: 30px; border-radius: 50%; background: #f3f2ef;
      display: flex; align-items: center; justify-content: center; font-size: 14px; flex-shrink: 0;
    }}
    .dropdown-item__title {{ font-size: 13px; font-weight: 700; line-height: 1.2; }}
    .dropdown-item__meta {{ font-size: 11px; color: var(--muted); margin-top: 2px; }}

    /* Storyboard Justified Grid */
    .gallery-wrap {{ max-width: 1640px; margin: 0 auto; padding: 26px 36px 88px; }}
    .justified-row {{ display: flex; gap: 8px; margin-bottom: 8px; width: 100%; }}
    .card {{
      position: relative; overflow: hidden; background: var(--surface); cursor: pointer; flex-shrink: 0;
    }}
    .card img {{
      width: 100%; height: 100%; object-fit: cover; display: block;
      transition: transform 0.55s cubic-bezier(0.22, 1, 0.36, 1);
    }}
    .card:hover img {{ transform: scale(1.025); }}
    .card-overlay {{
      position: absolute; inset: 0;
      background: linear-gradient(to top, rgba(0,0,0,0.38) 0%, transparent 40%);
      opacity: 0; transition: opacity 0.2s ease; display: flex; align-items: flex-end;
      justify-content: flex-end; gap: 8px; padding: 12px;
    }}
    .card:hover .card-overlay {{ opacity: 1; }}
    @media (hover: none) {{
      .card-overlay {{ opacity: 1; background: linear-gradient(to top, rgba(0,0,0,0.26) 0%, transparent 32%); }}
    }}
    .icon-btn {{
      width: 34px; height: 34px; border-radius: 50%; border: none;
      background: rgba(255,255,255,0.94); color: #191816; cursor: pointer;
      display: inline-flex; align-items: center; justify-content: center; font-size: 14px;
      text-decoration: none; transition: transform 0.15s; box-shadow: 0 2px 8px rgba(0,0,0,0.16);
    }}
    .icon-btn:hover {{ transform: scale(1.08); }}
    .icon-btn.fav {{ color: #d14343; }}
    .card.selected {{ outline: 3px solid #191816; outline-offset: -3px; }}
    .select-check {{
      position: absolute; top: 10px; left: 10px; width: 24px; height: 24px; border-radius: 50%;
      background: rgba(255,255,255,0.92); border: 1.5px solid #191816; color: #191816;
      display: flex; align-items: center; justify-content: center; font-size: 12px; font-weight: 700;
    }}
    .card.selected .select-check {{ background: #191816; color: #fff; }}
    .video-badge {{
      position: absolute; top: 10px; right: 10px; background: rgba(20,20,20,0.74);
      color: #fff; font-size: 10px; letter-spacing: 1px; padding: 4px 8px;
      border-radius: 3px; pointer-events: none;
    }}

    .empty {{ text-align: center; padding: 90px 20px; color: var(--muted); font-size: 14px; }}

    /* Floating Back-to-Top */
    .floating-button {{
      position: fixed; right: 24px; bottom: 24px; z-index: 35; width: 42px; height: 42px;
      border-radius: 50%; background: #fff; border: 1px solid var(--border);
      box-shadow: 0 6px 20px rgba(0,0,0,0.12); display: none; align-items: center;
      justify-content: center; cursor: pointer; color: var(--ink); font-size: 16px;
    }}
    .floating-button.show {{ display: flex; }}

    /* Lightbox (Wofolio White Minimalist Style) */
    .lightbox {{
      position: fixed; inset: 0; z-index: 100; background: #ffffff;
      display: none; flex-direction: column; color: #191816;
    }}
    .lightbox.open {{ display: flex; }}
    .lb-top {{
      display: grid; grid-template-columns: 1fr auto 1fr; align-items: center;
      padding: 14px 20px; font-size: 13px; color: #191816;
    }}
    .lb-counter {{ justify-self: start; font-size: 13px; color: #4a4845; }}
    .lb-filename {{
      justify-self: center; font-size: 13px; color: #191816; letter-spacing: 0.3px;
      max-width: 55vw; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
    }}
    .lb-close {{
      justify-self: end; background: none; border: none; color: #191816;
      cursor: pointer; padding: 4px; display: inline-flex; align-items: center; justify-content: center;
    }}
    .lb-stage {{
      flex: 1; display: flex; align-items: center; justify-content: center; position: relative;
      padding: 4px 0; overflow: hidden;
    }}
    .lb-stage img, .lb-stage video {{
      max-width: 100%; max-height: calc(100vh - 124px); object-fit: contain;
    }}
    .lb-nav {{
      position: absolute; top: 50%; transform: translateY(-50%); background: rgba(255,255,255,0.85);
      color: #191816; border: 1px solid #e6e4e0; width: 42px; height: 42px; border-radius: 50%;
      cursor: pointer; font-size: 20px; display: flex; align-items: center; justify-content: center;
      box-shadow: 0 4px 12px rgba(0,0,0,0.08);
    }}
    .lb-nav:hover {{ background: #ffffff; }}
    .lb-prev {{ left: 16px; }}
    .lb-next {{ right: 16px; }}
    .lb-bottom {{
      display: flex; align-items: center; justify-content: center; gap: 36px;
      padding: 16px 20px 22px; background: #ffffff;
    }}
    .lb-icon-btn {{
      background: none; border: none; color: #191816; cursor: pointer;
      display: inline-flex; align-items: center; justify-content: center; padding: 6px;
      text-decoration: none; transition: transform 0.15s, color 0.15s;
    }}
    .lb-icon-btn:hover {{ transform: scale(1.1); }}
    .lb-icon-btn.fav {{ color: #d14343; }}

    .footer {{
      text-align: center; padding: 36px 20px 52px; border-top: 1px solid var(--border);
      font-size: 12px; color: var(--muted);
    }}

    @media (max-width: 760px) {{
      .nav {{ padding: 8px 14px; }}
      .tab {{ padding: 10px 0; font-size: 12px; }}
      .gallery-wrap {{ padding: 14px 10px 64px; }}
      .lb-nav {{ display: none; }}
    }}
  </style>
</head>
<body>
  <section class="cover">
    {f'<img class="cover__image" src="{cover_url}" alt="{title}" fetchpriority="high" decoding="async" />' if cover_url else ''}
    <div class="cover__overlay"></div>
    <div class="cover__hero">
      {f'<div class="cover__date">{event_date}</div>' if event_date else ''}
      <h1 class="cover__header">{title}</h1>
      <div class="cover__subheader">{photographer}{f' &nbsp;•&nbsp; {subtitle}' if subtitle else ''}</div>
    </div>
    <a class="cover__arrow" href="#project" title="View Gallery">↓</a>
  </section>

  <div class="project-wrapper" id="project">
    <nav class="nav">
      <div class="nav__left" id="setTabs"></div>
      <div class="nav__right">
        <button class="nav-btn" id="favFilterBtn" onclick="toggleFavFilter()">
          ♡ <span>Favorites (<span id="favCount">0</span>)</span>
        </button>
        <button class="nav-btn" onclick="shareWhatsApp()">
          ↗ <span>Share</span>
        </button>
        {'<button class="nav-btn" id="selectModeBtn" onclick="toggleSelectMode()">✓ <span>Select</span></button>' if allow_download else ''}
        {'''<div class="dropdown" id="downloadDropdown">
          <button class="btn-download-menu" type="button" onclick="toggleDownloadMenu(event)">
            Download files <span>▾</span>
          </button>
          <div class="dropdown-menu">
            <a class="dropdown-item" id="dlEntireLink" href="#">
              <div class="dropdown-item__icon">↓</div>
              <div>
                <div class="dropdown-item__title">Entire gallery</div>
                <div class="dropdown-item__meta">All photos and videos (ZIP)</div>
              </div>
            </a>
            <a class="dropdown-item" id="dlCurrentLink" href="#">
              <div class="dropdown-item__icon">📁</div>
              <div>
                <div class="dropdown-item__title">Current folder</div>
                <div class="dropdown-item__meta">Only items in this tab</div>
              </div>
            </a>
            <a class="dropdown-item" id="dlFavsLink" href="#">
              <div class="dropdown-item__icon">♥</div>
              <div>
                <div class="dropdown-item__title">Favorites only</div>
                <div class="dropdown-item__meta">Your shortlisted items</div>
              </div>
            </a>
            <a class="dropdown-item" id="dlSelectedLink" href="#" style="display:none;">
              <div class="dropdown-item__icon">✓</div>
              <div>
                <div class="dropdown-item__title" id="dlSelectedTitle">Selected (0)</div>
                <div class="dropdown-item__meta">Download checked items</div>
              </div>
            </a>
          </div>
        </div>''' if allow_download else ''}
      </div>
    </nav>

    <main class="gallery-wrap">
      <div id="justifiedGrid"></div>
      <div class="empty" id="emptyState" style="display:none;">No photos or videos in this folder yet.</div>
    </main>

    <footer class="footer">
      {photographer} &nbsp;•&nbsp; {title}
    </footer>
  </div>

  <button class="floating-button" id="backToTop" onclick="window.scrollTo({{top: document.getElementById('project').offsetTop, behavior: 'smooth'}})" title="Back to top">↑</button>

  <div class="lightbox" id="lightbox">
    <div class="lb-top">
      <div class="lb-counter" id="lbCounter"></div>
      <div class="lb-filename" id="lbFilename"></div>
      <button class="lb-close" onclick="closeLightbox()" aria-label="Close">
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
      </button>
    </div>
    <div class="lb-stage" id="lbStage">
      <button class="lb-nav lb-prev" onclick="stepLightbox(-1)">‹</button>
      <div id="lbMedia"></div>
      <button class="lb-nav lb-next" onclick="stepLightbox(1)">›</button>
    </div>
    <div class="lb-bottom">
      <button class="lb-icon-btn" onclick="shareWhatsApp()" title="Share">
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M15 14l5-5-5-5"/><path d="M20 9H9a5 5 0 0 0-5 5v5"/></svg>
      </button>
      <button class="lb-icon-btn" id="lbFavBtn" onclick="toggleCurrentFav()" title="Favorite">
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/></svg>
      </button>
      {'<a class="lb-icon-btn" id="lbDownloadBtn" href="#" download title="Download"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg></a>' if allow_download else ''}
    </div>
  </div>

  <script>
    const SLUG = {json.dumps(slug)};
    const ALLOW_DOWNLOAD = {json.dumps(allow_download)};
    const DISABLE_RIGHT_CLICK = {json.dumps(disable_right_click)};
    const SETS = {sets_json};
    let ITEMS = {items_json};
    let activeSetId = null;
    let onlyFavs = false;
    let selectMode = false;
    let selectedIds = new Set();
    let slideshowTimer = null;
    let filteredItems = [];
    let lbIndex = 0;

    if (DISABLE_RIGHT_CLICK) {{
      document.addEventListener('contextmenu', e => e.preventDefault());
      document.addEventListener('dragstart', e => e.preventDefault());
    }}

    function toggleDownloadMenu(e) {{
      e.stopPropagation();
      document.getElementById('downloadDropdown').classList.toggle('open');
    }}
    document.addEventListener('click', () => {{
      const dd = document.getElementById('downloadDropdown');
      if (dd) dd.classList.remove('open');
    }});

    function shareWhatsApp() {{
      const url = encodeURIComponent(window.location.href);
      const text = encodeURIComponent({json.dumps(title + " — View gallery: ")});
      window.open(`https://wa.me/?text=${{text}}${{url}}`, '_blank');
    }}

    function toggleSelectMode() {{
      selectMode = !selectMode;
      if (!selectMode) selectedIds.clear();
      document.getElementById('selectModeBtn').classList.toggle('active', selectMode);
      renderGrid();
    }}

    function toggleSelectItem(itemId) {{
      if (selectedIds.has(itemId)) selectedIds.delete(itemId);
      else selectedIds.add(itemId);
      renderGrid();
    }}

    function formatDuration(sec) {{
      if (!sec) return '';
      const m = Math.floor(sec / 60);
      const s = Math.floor(sec % 60);
      return m + ':' + String(s).padStart(2, '0');
    }}

    function updateDownloadLinks() {{
      if (!ALLOW_DOWNLOAD) return;
      const entire = document.getElementById('dlEntireLink');
      const current = document.getElementById('dlCurrentLink');
      const favs = document.getElementById('dlFavsLink');
      const sel = document.getElementById('dlSelectedLink');
      const selTitle = document.getElementById('dlSelectedTitle');
      if (entire) entire.href = `/api/gallery/${{SLUG}}/download-zip`;
      if (current) {{
        const p = new URLSearchParams();
        if (activeSetId !== null) p.set('set_id', activeSetId);
        if (onlyFavs) p.set('favorites', 'true');
        current.href = `/api/gallery/${{SLUG}}/download-zip${{p.toString() ? '?' + p.toString() : ''}}`;
      }}
      if (favs) favs.href = `/api/gallery/${{SLUG}}/download-zip?favorites=true`;
      if (sel) {{
        if (selectedIds.size > 0) {{
          sel.style.display = 'flex';
          sel.href = `/api/gallery/${{SLUG}}/download-zip?ids=${{Array.from(selectedIds).join(',')}}`;
          if (selTitle) selTitle.textContent = `Selected (${{selectedIds.size}})`;
        }} else {{
          sel.style.display = 'none';
        }}
      }}
    }}

    function renderTabs() {{
      const el = document.getElementById('setTabs');
      let html = `<button class="tab ${{activeSetId === null ? 'active' : ''}}" onclick="selectSet(null)">All</button>`;
      for (const s of SETS) {{
        html += `<button class="tab ${{activeSetId === s.id ? 'active' : ''}}" onclick="selectSet(${{s.id}})">${{s.name}}</button>`;
      }}
      el.innerHTML = html;
    }}

    function selectSet(id) {{
      activeSetId = id;
      renderTabs();
      renderGrid();
    }}

    function toggleFavFilter() {{
      onlyFavs = !onlyFavs;
      document.getElementById('favFilterBtn').classList.toggle('active', onlyFavs);
      renderGrid();
    }}

    function updateFavCount() {{
      document.getElementById('favCount').textContent = ITEMS.filter(i => i.client_favorite).length;
    }}

    function renderGrid() {{
      updateFavCount();
      updateDownloadLinks();
      filteredItems = ITEMS.filter(i => {{
        if (activeSetId !== null && i.set_id !== activeSetId) return false;
        if (onlyFavs && !i.client_favorite) return false;
        return true;
      }});
      const grid = document.getElementById('justifiedGrid');
      const empty = document.getElementById('emptyState');
      if (!filteredItems.length) {{
        grid.innerHTML = '';
        empty.style.display = 'block';
        return;
      }}
      empty.style.display = 'none';

      const containerWidth = grid.clientWidth || (window.innerWidth - 72);
      const isMobile = window.innerWidth < 760;
      const gap = isMobile ? 6 : 8;
      const targetRowHeight = isMobile ? 250 : 310;
      const maxPerRow = isMobile ? 2 : 6;
      let rows = [];
      let currentRow = [];
      let ratioSum = 0;

      filteredItems.forEach((it, idx) => {{
        const w = it.width > 0 ? it.width : 1200;
        const h = it.height > 0 ? it.height : 800;
        const ratio = Math.max(0.55, Math.min(2.1, w / h));
        currentRow.push({{ it, idx, ratio }});
        ratioSum += ratio;
        const estWidth = ratioSum * targetRowHeight + (currentRow.length - 1) * gap;
        if (estWidth >= containerWidth || currentRow.length >= maxPerRow) {{
          const rowH = Math.floor((containerWidth - (currentRow.length - 1) * gap) / ratioSum);
          rows.push({{ items: currentRow, height: Math.max(160, Math.min(isMobile ? 340 : 430, rowH)) }});
          currentRow = [];
          ratioSum = 0;
        }}
      }});

      if (currentRow.length > 0) {{
        const rowH = currentRow.length >= 2
          ? Math.min(targetRowHeight, Math.floor((containerWidth - (currentRow.length - 1) * gap) / ratioSum))
          : targetRowHeight;
        rows.push({{ items: currentRow, height: rowH }});
      }}

      grid.innerHTML = rows.map(row => `
        <div class="justified-row" style="height:${{row.height}}px;">
          ${{row.items.map(cell => {{
            const cellW = Math.floor(cell.ratio * row.height);
            const it = cell.it;
            const isSel = selectedIds.has(it.id);
            return `
              <div class="card ${{isSel ? 'selected' : ''}}" style="width:${{cellW}}px; height:${{row.height}}px; flex-grow:${{row.items.length > 1 ? 1 : 0}};" onclick="${{selectMode ? `toggleSelectItem(${{it.id}})` : `openLightbox(${{cell.idx}})`}}">
                ${{selectMode ? `<span class="select-check">${{isSel ? '✓' : ''}}</span>` : ''}}
                ${{it.media_type === 'video' ? `<span class="video-badge">▶ ${{formatDuration(it.duration_sec) || 'VIDEO'}}</span>` : ''}}
                <img src="${{it.thumb_url}}" loading="lazy" decoding="async" alt="${{it.filename}}" onerror="this.src='${{it.stream_url}}'" />
                <div class="card-overlay">
                  <button class="icon-btn ${{it.client_favorite ? 'fav' : ''}}" title="Favorite" onclick="event.stopPropagation(); toggleFav(${{it.id}})">
                    ${{it.client_favorite ? '♥' : '♡'}}
                  </button>
                  ${{ALLOW_DOWNLOAD ? `<a class="icon-btn" title="Download" href="${{it.download_url}}" download onclick="event.stopPropagation()">↓</a>` : ''}}
                </div>
              </div>
            `;
          }}).join('')}}
        </div>
      `).join('');
    }}

    async function toggleFav(itemId) {{
      const res = await fetch(`/api/gallery/${{SLUG}}/favorite/${{itemId}}`, {{ method: 'POST' }});
      if (!res.ok) return;
      const updated = await res.json();
      const target = ITEMS.find(i => i.id === itemId);
      if (target) target.client_favorite = Boolean(updated.client_favorite);
      renderGrid();
      if (document.getElementById('lightbox').classList.contains('open')) {{
        renderLightboxContent();
      }}
    }}

    function openLightbox(idx) {{
      lbIndex = idx;
      document.getElementById('lightbox').classList.add('open');
      renderLightboxContent();
    }}

    function closeLightbox() {{
      stopSlideshow();
      document.getElementById('lightbox').classList.remove('open');
      document.getElementById('lbMedia').innerHTML = '';
    }}

    function toggleSlideshow() {{
      if (slideshowTimer) {{
        stopSlideshow();
      }} else {{
        document.getElementById('lbSlideBtn').textContent = '❚❚ Pause';
        slideshowTimer = setInterval(() => stepLightbox(1), 3500);
      }}
    }}

    function stopSlideshow() {{
      if (slideshowTimer) {{
        clearInterval(slideshowTimer);
        slideshowTimer = null;
      }}
      const b = document.getElementById('lbSlideBtn');
      if (b) b.textContent = '▶ Slideshow';
    }}

    function stepLightbox(delta) {{
      if (!filteredItems.length) return;
      lbIndex = (lbIndex + delta + filteredItems.length) % filteredItems.length;
      renderLightboxContent();
    }}

    function renderLightboxContent() {{
      const it = filteredItems[lbIndex];
      if (!it) return;
      document.getElementById('lbCounter').textContent = `${{lbIndex + 1}} / ${{filteredItems.length}}`;
      document.getElementById('lbFilename').textContent = it.filename;
      const favBtn = document.getElementById('lbFavBtn');
      favBtn.classList.toggle('fav', it.client_favorite);
      favBtn.innerHTML = it.client_favorite
        ? '<svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="1.6"><path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/></svg>'
        : '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/></svg>';
      const dl = document.getElementById('lbDownloadBtn');
      if (dl) dl.href = it.download_url;
      const stage = document.getElementById('lbMedia');
      if (it.media_type === 'video') {{
        stage.innerHTML = `<video src="${{it.stream_url}}" controls autoplay playsinline></video>`;
      }} else {{
        stage.innerHTML = `<img id="lb-img" src="${{it.thumb_url}}" alt="${{it.filename}}" decoding="async" />`;
        const hiRes = new Image();
        hiRes.onload = () => {{
          const el = document.getElementById('lb-img');
          if (el && filtered[lbIdx] && filtered[lbIdx].id === it.id) el.src = it.stream_url;
        }};
        hiRes.src = it.stream_url;
      }}
    }}

    // Touch swipe support on mobile lightbox
    let touchStartX = 0;
    const lbStageEl = document.getElementById('lbStage');
    lbStageEl.addEventListener('touchstart', e => {{ touchStartX = e.changedTouches[0].screenX; }}, {{ passive: true }});
    lbStageEl.addEventListener('touchend', e => {{
      const dx = e.changedTouches[0].screenX - touchStartX;
      if (Math.abs(dx) > 45) stepLightbox(dx < 0 ? 1 : -1);
    }}, {{ passive: true }});

    function toggleCurrentFav() {{
      const it = filteredItems[lbIndex];
      if (it) toggleFav(it.id);
    }}

    window.addEventListener('scroll', () => {{
      const btn = document.getElementById('backToTop');
      if (window.scrollY > 500) btn.classList.add('show');
      else btn.classList.remove('show');
    }});
    let resizeTimer = null;
    window.addEventListener('resize', () => {{
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => renderGrid(), 120);
    }});
    document.addEventListener('keydown', (e) => {{
      if (!document.getElementById('lightbox').classList.contains('open')) return;
      if (e.key === 'Escape') closeLightbox();
      if (e.key === 'ArrowLeft') stepLightbox(-1);
      if (e.key === 'ArrowRight') stepLightbox(1);
    }});

    renderTabs();
    renderGrid();
  </script>
</body>
</html>"""
