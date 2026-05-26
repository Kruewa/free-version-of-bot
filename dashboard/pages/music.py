from __future__ import annotations
import json, os, time, threading, asyncio, io, re, urllib.request, urllib.parse, math, traceback
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QScrollArea, QLineEdit, QSlider, QMessageBox, QSizePolicy,
    QInputDialog
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QObject, QThread, QByteArray
from PyQt6.QtGui import QPixmap, QPainter, QColor, QPen, QTransform, QFont, QImage
import yt_dlp as youtube_dl
from config import YOUTUBE_API_KEY
from ..database import get_servers, get_cached_channels, push_command, get_command, _get_core
from ..ui_helpers import (
    glass_card, page_title, section_title, muted_label, green_button, accent_button,
    danger_button, ghost_button, styled_combo, styled_entry, hsep, StatusBar,
    TEXT_PRIMARY, TEXT_SECONDARY, GREEN, RED, ACCENT, CARD_BG, SURFACE, ORANGE
)

try:
    from playlist_manager import get_playlists, get_playlist_tracks, create_playlist, add_track, remove_playlist, rename_playlist, import_spotify_playlist, is_spotify_url
    HAS_PLAYLISTS = True
except: HAS_PLAYLISTS = False

_COOKIES_FILE = os.path.join(os.path.dirname(__file__), "..", "..", "cookies.txt")
_YTDL = {
    "format": "bestaudio/best", "quiet": True, "no_warnings": True,
    "extract_flat": False, "skip_download": True, "default_search": "ytsearch10",
    "source_address": "0.0.0.0",
    "cookiefile": _COOKIES_FILE if os.path.exists(_COOKIES_FILE) else None,
}
if _YTDL["cookiefile"]:
    _YTDL["user_agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"

_GAMING_KEYWORDS = re.compile(
    r"gameplay|walkthrough|let's play|lets play|no commentary|playthrough|"
    r"gaming|gameplay walkthrough|full game|100%|all bosses|speedrun|"
    r"minecraft|fortnite|among us|roblox|gta|fifa|cod|valorant|pubg"
)


def _iso8601_to_sec(iso: str) -> int:
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso)
    if not m: return 0
    return int(m.group(1) or 0)*3600 + int(m.group(2) or 0)*60 + int(m.group(3) or 0)


def _load_pixmap_from_url(url: str, size: tuple[int,int] | None = None) -> QPixmap | None:
    try:
        data = urllib.request.urlopen(url, timeout=5).read()
        pixmap = QPixmap()
        pixmap.loadFromData(data)
        if size and not pixmap.isNull():
            pixmap = pixmap.scaled(size[0], size[1], Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
        return pixmap if not pixmap.isNull() else None
    except: return None


class MusicPage(QWidget):
    _search_done = pyqtSignal(object)
    _search_error = pyqtSignal(str)

    def __init__(self, app):
        super().__init__()
        self.app = app
        self._current_guild = None
        self._current_vc = 0
        self._is_paused = False
        self._autoplay_on = False
        self._shuffle_on = False
        self._repeat_on = False
        self._np_duration = 0
        self._last_position = 0.0
        self._last_update = 0.0
        self._is_dragging = False
        self._polling = False
        self._progress_timer = QTimer(self)
        self._progress_timer.timeout.connect(self._tick_progress)
        self._current_tab = "search"
        self._search_done.connect(self._show_results)
        self._search_error.connect(self._show_search_error)
        self._build_ui()

    def _build_ui(self):
        self.setStyleSheet(f"background-color: {SURFACE};")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Top bar
        top = QWidget()
        top.setStyleSheet(f"background-color: #181828; border-bottom: 1px solid rgba(255,255,255,0.05);")
        top.setFixedHeight(56)
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(16, 0, 16, 0)

        logo = QLabel("🎵  Music Player")
        logo.setStyleSheet(f"color: {GREEN}; font-size: 18px; font-weight: 700;")
        top_layout.addWidget(logo)
        top_layout.addStretch()

        vc_lbl = muted_label("Voice:", top)
        top_layout.addWidget(vc_lbl)
        self._vc_menu = styled_combo(top)
        self._vc_menu.currentTextChanged.connect(self._on_vc_change)
        top_layout.addWidget(self._vc_menu)

        join_btn = green_button("▶ Join")
        join_btn.clicked.connect(self._join_vc)
        top_layout.addWidget(join_btn)

        root.addWidget(top)

        # Main area
        main = QWidget()
        main.setStyleSheet("background: transparent;")
        main_layout = QHBoxLayout(main)
        main_layout.setContentsMargins(12, 10, 12, 10)
        main_layout.setSpacing(10)

        # ── Left column ──
        left = QWidget()
        left.setStyleSheet("background: transparent;")
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(8)

        # Now Playing
        np_card = glass_card()
        np_layout = QVBoxLayout(np_card)
        np_layout.setContentsMargins(16, 14, 16, 14)
        np_layout.setSpacing(6)

        np_top = QWidget()
        np_top.setStyleSheet("background: transparent;")
        np_top_layout = QHBoxLayout(np_top)
        np_top_layout.setContentsMargins(0, 0, 0, 0)
        np_top_layout.setSpacing(12)

        self._np_art = QLabel("🎵")
        self._np_art.setStyleSheet("font-size: 64px;")
        self._np_art.setFixedSize(110, 110)
        self._np_art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        np_top_layout.addWidget(self._np_art)

        np_info = QWidget()
        np_info.setStyleSheet("background: transparent;")
        np_info_layout = QVBoxLayout(np_info)
        np_info_layout.setContentsMargins(0, 0, 0, 0)
        np_info_layout.setSpacing(2)

        self._np_title = QLabel("No track playing")
        self._np_title.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 18px; font-weight: 600;")
        np_info_layout.addWidget(self._np_title)

        self._np_artist = QLabel("Select a server and queue music")
        self._np_artist.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        np_info_layout.addWidget(self._np_artist)

        np_top_layout.addWidget(np_info, 1)
        np_layout.addWidget(np_top)

        # Progress slider
        self._progress_slider = QSlider(Qt.Orientation.Horizontal)
        self._progress_slider.setRange(0, 1000)
        self._progress_slider.setValue(0)
        self._progress_slider.sliderPressed.connect(lambda: setattr(self, '_is_dragging', True))
        self._progress_slider.sliderReleased.connect(self._commit_seek)
        self._progress_slider.setStyleSheet(f"""
            QSlider::groove:horizontal {{
                height: 5px; background: rgba(255,255,255,0.1); border-radius: 2px;
            }}
            QSlider::sub-page:horizontal {{
                background: {GREEN}; border-radius: 2px;
            }}
            QSlider::handle:horizontal {{
                background: #ffffff; width: 14px; height: 14px;
                margin: -5px 0; border-radius: 7px;
            }}
        """)
        np_layout.addWidget(self._progress_slider)

        time_row = QWidget()
        time_row.setStyleSheet("background: transparent;")
        tr_layout = QHBoxLayout(time_row)
        tr_layout.setContentsMargins(0, 0, 0, 0)
        self._time_cur = muted_label("0:00", time_row)
        self._time_total = muted_label("0:00", time_row)
        self._time_total.setAlignment(Qt.AlignmentFlag.AlignRight)
        tr_layout.addWidget(self._time_cur)
        tr_layout.addStretch()
        tr_layout.addWidget(self._time_total)
        np_layout.addWidget(time_row)

        # Playback controls
        ctrl_row = QWidget()
        ctrl_row.setStyleSheet("background: transparent;")
        ctrl_layout = QHBoxLayout(ctrl_row)
        ctrl_layout.setContentsMargins(0, 0, 0, 0)
        ctrl_layout.setSpacing(6)
        ctrl_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        def ctrl_btn(text, color, hover, cmd, size=40):
            b = QPushButton(text)
            b.setFixedSize(size, size)
            b.setStyleSheet(f"""
                QPushButton {{
                    background: rgba(255,255,255,0.03); color: {TEXT_PRIMARY};
                    border: 1px solid rgba(255,255,255,0.08); border-radius: 22px; font-size: 16px;
                }}
                QPushButton:hover {{
                    background: rgba(255,255,255,0.10); color: #ffffff;
                    border: 1px solid rgba(255,255,255,0.18);
                }}
            """)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(cmd)
            return b

        ctrl_layout.addWidget(ctrl_btn("⏮", "", "", lambda: None, 36))

        self._pause_btn = QPushButton("⏸")
        self._pause_btn.setFixedSize(48, 48)
        self._pause_btn.setStyleSheet(f"""
            QPushButton {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 rgba(48,208,96,0.3), stop:1 rgba(32,176,80,0.3));
                color: {TEXT_PRIMARY}; border: 1px solid rgba(48,208,96,0.2);
                border-radius: 22px; font-size: 22px;
            }}
            QPushButton:hover {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 rgba(48,208,96,0.6), stop:1 rgba(40,200,80,0.6));
                color: #ffffff; border: 1px solid rgba(48,208,96,0.4);
            }}
        """)
        self._pause_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pause_btn.clicked.connect(self._toggle_pause)
        ctrl_layout.addWidget(self._pause_btn)

        ctrl_layout.addWidget(ctrl_btn("⏭", "", "", self._skip, 36))
        ctrl_layout.addWidget(ctrl_btn("⏹", "", "", self._stop, 36))

        self._autoplay_btn = QPushButton("🔁 Auto")
        self._autoplay_btn.setStyleSheet("""
            QPushButton { background: rgba(26,42,26,0.3); color: #aaa;
                border: 1px solid rgba(48,208,96,0.12); border-radius: 22px;
                padding: 4px 12px; font-size: 11px; }
            QPushButton:hover { background: rgba(42,74,42,0.5);
                border: 1px solid rgba(48,208,96,0.25); }
        """)
        self._autoplay_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._autoplay_btn.clicked.connect(self._toggle_autoplay)
        ctrl_layout.addWidget(self._autoplay_btn)

        self._shuffle_btn = QPushButton("🔀")
        self._shuffle_btn.setStyleSheet("background: transparent; color: #aaa; border: none; border-radius: 22px; font-size: 14px;")
        self._shuffle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._shuffle_btn.clicked.connect(self._toggle_shuffle)
        ctrl_layout.addWidget(self._shuffle_btn)

        self._repeat_btn = QPushButton("🔂")
        self._repeat_btn.setStyleSheet("background: transparent; color: #aaa; border: none; border-radius: 22px; font-size: 14px;")
        self._repeat_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._repeat_btn.clicked.connect(self._toggle_repeat)
        ctrl_layout.addWidget(self._repeat_btn)

        vol_lbl = muted_label("Vol:", ctrl_row)
        ctrl_layout.addWidget(vol_lbl)
        self._vol_slider = QSlider(Qt.Orientation.Horizontal)
        self._vol_slider.setRange(0, 200)
        self._vol_slider.setValue(100)
        self._vol_slider.setFixedWidth(80)
        self._vol_slider.valueChanged.connect(self._volume_change)
        self._vol_slider.setStyleSheet(f"""
            QSlider::groove:horizontal {{
                height: 3px; background: rgba(255,255,255,0.1); border-radius: 2px;
            }}
            QSlider::sub-page:horizontal {{ background: {GREEN}; border-radius: 2px; }}
            QSlider::handle:horizontal {{
                background: #ffffff; width: 10px; height: 10px;
                margin: -4px 0; border-radius: 5px;
            }}
        """)
        ctrl_layout.addWidget(self._vol_slider)
        self._vol_label = muted_label("100%", ctrl_row)
        ctrl_layout.addWidget(self._vol_label)

        np_layout.addWidget(ctrl_row)
        left_layout.addWidget(np_card)

        # Search / Playlist tabs
        search_card = glass_card()
        sc_layout = QVBoxLayout(search_card)
        sc_layout.setContentsMargins(0, 0, 0, 0)
        sc_layout.setSpacing(0)

        tab_row = QWidget()
        tab_row.setStyleSheet("background: transparent;")
        tab_row.setFixedHeight(40)
        tab_layout = QHBoxLayout(tab_row)
        tab_layout.setContentsMargins(12, 6, 12, 6)
        tab_layout.setSpacing(6)

        self._tab_search = green_button("🔍 Search")
        self._tab_search.clicked.connect(lambda: self._switch_tab("search"))
        tab_layout.addWidget(self._tab_search)
        self._tab_playlist = accent_button("📋 Playlists")
        self._tab_playlist.clicked.connect(lambda: self._switch_tab("playlist"))
        tab_layout.addWidget(self._tab_playlist)
        tab_layout.addStretch()
        sc_layout.addWidget(tab_row)

        self._search_container = QWidget()
        self._search_container.setStyleSheet("background: transparent;")
        sc_layout.addWidget(self._search_container, 1)

        self._playlist_container = QWidget()
        self._playlist_container.setStyleSheet("background: transparent;")
        self._playlist_container.hide()
        sc_layout.addWidget(self._playlist_container, 1)

        left_layout.addWidget(search_card, 1)
        main_layout.addWidget(left, 3)

        # ── Right: Queue ──
        right = QWidget()
        right.setStyleSheet("background: transparent;")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(6)

        right_header = QWidget()
        right_header.setStyleSheet("background: transparent;")
        rh_layout = QHBoxLayout(right_header)
        rh_layout.setContentsMargins(8, 0, 8, 0)
        rh_layout.addWidget(section_title("📋 Up Next", right_header))
        rh_layout.addStretch()
        clear_btn = danger_button("🗑 Clear")
        clear_btn.clicked.connect(self._clear_queue)
        rh_layout.addWidget(clear_btn)
        right_layout.addWidget(right_header)

        self._queue_container = QWidget()
        self._queue_container.setStyleSheet("background: transparent;")
        self._queue_layout = QVBoxLayout(self._queue_container)
        self._queue_layout.setContentsMargins(0, 0, 0, 0)
        self._queue_layout.setSpacing(2)
        self._queue_layout.addStretch()

        qsa = QScrollArea()
        qsa.setWidgetResizable(True)
        qsa.setWidget(self._queue_container)
        qsa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        right_layout.addWidget(qsa, 1)

        main_layout.addWidget(right, 2)
        root.addWidget(main, 1)

        # Status bar
        self._status_bar = StatusBar(self)
        root.addWidget(self._status_bar)

        # Build sub-widgets
        self._build_search_ui()
        self._build_playlist_ui()

        self._start_polling()
        self._vc_channels = {"Select...": 0}

    def _build_search_ui(self):
        layout = QVBoxLayout(self._search_container)
        layout.setContentsMargins(12, 6, 12, 12)
        layout.setSpacing(8)

        search_row = QWidget()
        search_row.setStyleSheet("background: transparent;")
        sr_layout = QHBoxLayout(search_row)
        sr_layout.setContentsMargins(0, 0, 0, 0)
        sr_layout.setSpacing(6)

        self._search_entry = styled_entry("What do you want to listen to?", search_row)
        self._search_entry.textChanged.connect(self._on_search_key)
        self._search_entry.returnPressed.connect(self._search)
        sr_layout.addWidget(self._search_entry, 1)

        self._search_btn = green_button("Search")
        self._search_btn.clicked.connect(self._search)
        sr_layout.addWidget(self._search_btn)
        layout.addWidget(search_row)

        self._results_scroll = QWidget()
        self._results_scroll.setStyleSheet("background: transparent;")
        self._results_layout = QVBoxLayout(self._results_scroll)
        self._results_layout.setContentsMargins(0, 0, 0, 0)
        self._results_layout.setSpacing(4)
        self._results_layout.addStretch()

        rsa = QScrollArea()
        rsa.setWidgetResizable(True)
        rsa.setWidget(self._results_scroll)
        rsa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        layout.addWidget(rsa, 1)

    def _build_playlist_ui(self):
        layout = QVBoxLayout(self._playlist_container)
        layout.setContentsMargins(12, 6, 12, 12)
        layout.setSpacing(6)

        pl_header = QWidget()
        pl_header.setStyleSheet("background: transparent;")
        plh_layout = QHBoxLayout(pl_header)
        plh_layout.setContentsMargins(0, 0, 0, 0)
        plh_layout.addWidget(section_title("📋 Saved Playlists", pl_header))
        plh_layout.addStretch()
        if HAS_PLAYLISTS:
            imp_btn = ghost_button("+ Import Spotify")
            imp_btn.clicked.connect(self._import_spotify_dialog)
            plh_layout.addWidget(imp_btn)
        layout.addWidget(pl_header)

        self._pl_list = QWidget()
        self._pl_list.setStyleSheet("background: transparent;")
        self._pl_list_layout = QVBoxLayout(self._pl_list)
        self._pl_list_layout.setContentsMargins(0, 0, 0, 0)
        self._pl_list_layout.setSpacing(4)
        self._pl_list_layout.addStretch()

        plsa = QScrollArea()
        plsa.setWidgetResizable(True)
        plsa.setWidget(self._pl_list)
        plsa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        layout.addWidget(plsa, 1)

    def _on_vc_change(self, val):
        self._current_vc = self._vc_channels.get(val, 0)

    def _join_vc(self):
        if not self._current_vc or not self._current_guild:
            self._status_bar.set("⚠ Select a voice channel first!", RED)
            return
        push_command(self._current_guild, self._current_vc,
                     "music_join", {"voice_channel_id": self._current_vc})
        self._status_bar.set("▶ Joining voice channel...", GREEN)

    def _on_search_key(self, text):
        if hasattr(self, '_auto_search_timer'):
            self._auto_search_timer.stop()
        self._auto_search_timer = QTimer()
        self._auto_search_timer.setSingleShot(True)
        self._auto_search_timer.timeout.connect(self._search)
        self._auto_search_timer.start(500)

    def _search(self):
        query = self._search_entry.text().strip()
        if not query:
            return

        for i in reversed(range(self._results_layout.count())):
            item = self._results_layout.itemAt(i)
            if item and item.widget():
                item.widget().deleteLater()

        loading = muted_label(f"🔍 Searching {query[:30]}...", self._results_scroll)
        self._results_layout.insertWidget(0, loading)
        self._search_btn.setEnabled(False)
        self._search_btn.setText("...")

        def do_search():
            try:
                results = self._yt_api_search(query)
                filtered = self._filter_music(results) if results else []
                self._search_done.emit(filtered[:8] if filtered else None)
            except Exception as e:
                traceback.print_exc()
                self._search_error.emit(str(e)[:60])

        threading.Thread(target=do_search, daemon=True).start()

    def _yt_api_search(self, query):
        try:
            encoded = urllib.parse.quote(query + " song")
            url = (f"https://www.googleapis.com/youtube/v3/search?part=snippet"
                   f"&q={encoded}&type=video&videoCategoryId=10"
                   f"&maxResults=10&key={YOUTUBE_API_KEY}")
            with urllib.request.urlopen(url, timeout=5) as r:
                data = json.loads(r.read().decode("utf-8"))
            if "error" in data:
                print(f"[MusicPage] API error: {data['error']}")
                return []
            items = data.get("items", [])
            if not items:
                return []
            video_ids = [it["id"]["videoId"] for it in items if "videoId" in it.get("id", {})]
            id_str = ",".join(video_ids)
            dur_url = (f"https://www.googleapis.com/youtube/v3/videos?part=contentDetails"
                       f"&id={id_str}&key={YOUTUBE_API_KEY}")
            with urllib.request.urlopen(dur_url, timeout=5) as r:
                dur_data = json.loads(r.read().decode("utf-8"))
            dur_map = {d["id"]: _iso8601_to_sec(d["contentDetails"]["duration"])
                       for d in dur_data.get("items", [])}
            results = []
            for it in items:
                vid = it["id"].get("videoId", "")
                snip = it.get("snippet", {})
                thumbs = snip.get("thumbnails", {})
                thumb = thumbs.get("medium", thumbs.get("default", {})).get("url", "")
                results.append({
                    "title": snip.get("title", "?"),
                    "url": f"https://www.youtube.com/watch?v={vid}",
                    "duration": dur_map.get(vid, 0),
                    "thumbnail": thumb,
                    "uploader": snip.get("channelTitle", ""),
                })
            return results
        except Exception as e:
            print(f"[MusicPage] API search error: {e}")
            return []

    def _ytdl_fallback(self, query):
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            with youtube_dl.YoutubeDL(_YTDL) as ydl:
                info = ydl.extract_info(query + " official audio music", download=False)
            results = []
            if "entries" in info:
                for e in info["entries"][:10]:
                    if e:
                        results.append({
                            "title": e.get("title", "?"),
                            "url": e.get("webpage_url", ""),
                            "duration": e.get("duration", 0),
                            "thumbnail": e.get("thumbnail", ""),
                            "uploader": e.get("uploader", ""),
                        })
            loop.close()
            return results
        except: return []

    def _filter_music(self, results):
        filtered = []
        for r in results:
            title = r.get("title", "").lower()
            if _GAMING_KEYWORDS.search(title):
                continue
            filtered.append(r)
            if len(filtered) >= 8:
                break
        return filtered

    def _show_search_error(self, msg):
        self._show_results(None, error=msg)

    def _show_results(self, results, error=None):
        self._search_btn.setEnabled(True)
        self._search_btn.setText("Search")
        for i in reversed(range(self._results_layout.count())):
            item = self._results_layout.itemAt(i)
            if item and item.widget():
                item.widget().deleteLater()

        if error:
            self._results_layout.insertWidget(0, muted_label(f"⚠ {error}", self._results_scroll))
            return
        if not results:
            self._results_layout.insertWidget(0, muted_label("No results found", self._results_scroll))
            return

        for r in results:
            card = QFrame()
            card.setStyleSheet(f"""
                QFrame {{ background-color: rgba(255,255,255,0.03);
                    border: 1px solid rgba(255,255,255,0.06); border-radius: 8px; }}
            """)
            card.setFixedHeight(56)
            cl = QHBoxLayout(card)
            cl.setContentsMargins(8, 6, 8, 6)
            cl.setSpacing(8)

            thumb = QLabel("🎵")
            thumb.setFixedSize(48, 44)
            thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cl.addWidget(thumb)

            info = QWidget()
            info.setStyleSheet("background: transparent;")
            il = QVBoxLayout(info)
            il.setContentsMargins(0, 0, 0, 0)
            il.setSpacing(1)
            title_lbl = QLabel(r["title"][:60])
            title_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 12px; font-weight: 600;")
            il.addWidget(title_lbl)
            dur = r.get("duration", 0)
            dur_str = f"{dur//60}:{dur%60:02d}" if dur else "Live"
            detail = QLabel(f"{r.get('uploader','?')}  •  {dur_str}")
            detail.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 10px;")
            il.addWidget(detail)
            cl.addWidget(info, 1)

            play_btn = QPushButton("▶")
            play_btn.setFixedSize(36, 30)
            play_btn.setStyleSheet(f"""
                QPushButton {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 rgba(48,208,96,0.3), stop:1 rgba(32,176,80,0.3));
                    color: {TEXT_PRIMARY}; border: 1px solid rgba(48,208,96,0.2);
                    border-radius: 22px; font-size: 14px; }}
                QPushButton:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 rgba(48,208,96,0.6), stop:1 rgba(40,200,80,0.6));
                    color: #ffffff; border: 1px solid rgba(48,208,96,0.4); }}
            """)
            play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            play_btn.clicked.connect(lambda checked, u=r["url"], t=r["title"]: self._play(u, t))
            cl.addWidget(play_btn)

            self._results_layout.insertWidget(self._results_layout.count() - 1, card)

            # Load thumbnail
            thumb_url = r.get("thumbnail", "")
            if thumb_url:
                threading.Thread(target=lambda: self._load_thumb_to(thumb_url, thumb, 48, 44),
                                 daemon=True).start()

    def _load_thumb_to(self, url, label, w, h):
        pixmap = _load_pixmap_from_url(url, (w, h))
        if pixmap:
            QTimer.singleShot(0, lambda: label.setPixmap(pixmap) if pixmap else None)

    def _play(self, url, title=""):
        if not self._current_guild:
            self._status_bar.set("⚠ Select a server first!", RED)
            return
        if not self._current_vc:
            self._status_bar.set("⚠ Select a voice channel first!", RED)
            return
        push_command(self._current_guild, self._current_vc,
                     "music_play", {"query": url, "voice_channel_id": self._current_vc})
        self._status_bar.set(f"▶ Queued: {title[:50]}", GREEN)
        self._refresh_queue()

    def _toggle_pause(self):
        if self._is_paused:
            self._resume()
            self._pause_btn.setText("⏸")
            self._pause_btn.setStyleSheet(f"""
                QPushButton {{
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                        stop:0 rgba(48,208,96,0.3), stop:1 rgba(32,176,80,0.3));
                    color: {TEXT_PRIMARY}; border: 1px solid rgba(48,208,96,0.2);
                    border-radius: 22px; font-size: 22px;
                }}
                QPushButton:hover {{
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                        stop:0 rgba(48,208,96,0.6), stop:1 rgba(40,200,80,0.6));
                    color: #ffffff; border: 1px solid rgba(48,208,96,0.4);
                }}
            """)
        else:
            self._pause()
            self._pause_btn.setText("▶")
            self._pause_btn.setStyleSheet(f"""
                QPushButton {{
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                        stop:0 rgba(45,45,138,0.3), stop:1 rgba(58,58,170,0.3));
                    color: {TEXT_PRIMARY}; border: 1px solid rgba(255,255,255,0.10);
                    border-radius: 22px; font-size: 22px;
                }}
                QPushButton:hover {{
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                        stop:0 rgba(45,45,138,0.6), stop:1 rgba(74,74,186,0.6));
                    color: #ffffff; border: 1px solid rgba(255,255,255,0.20);
                }}
            """)
        self._is_paused = not self._is_paused

    def _skip(self):
        if self._current_guild:
            push_command(self._current_guild, 0, "music_skip", {})
            self._status_bar.set("⏭ Skipped")

    def _stop(self):
        if self._current_guild:
            push_command(self._current_guild, 0, "music_stop", {})
            self._status_bar.set("⏹ Stopped")

    def _pause(self):
        if self._current_guild:
            push_command(self._current_guild, 0, "music_pause", {})

    def _resume(self):
        if self._current_guild:
            push_command(self._current_guild, 0, "music_resume", {})

    def _toggle_autoplay(self):
        self._autoplay_on = not self._autoplay_on
        if self._autoplay_on:
            self._autoplay_btn.setStyleSheet(f"""
                QPushButton {{ background: rgba(48,208,96,0.3); color: {TEXT_PRIMARY};
                    border: 1px solid rgba(48,208,96,0.2); border-radius: 22px;
                    padding: 4px 12px; font-size: 11px; }}
            """)
            self._autoplay_btn.setText("🔁 ON")
        else:
            self._autoplay_btn.setStyleSheet("""
                QPushButton { background: rgba(26,42,26,0.3); color: #aaa;
                    border: 1px solid rgba(48,208,96,0.12); border-radius: 22px;
                    padding: 4px 12px; font-size: 11px; }
            """)
            self._autoplay_btn.setText("🔁 Auto")
        if self._current_guild:
            push_command(self._current_guild, 0, "music_toggle_autoplay", {"guild_id": self._current_guild})

    def _toggle_shuffle(self):
        self._shuffle_on = not self._shuffle_on
        color = GREEN if self._shuffle_on else '#aaa'
        self._shuffle_btn.setStyleSheet(f"background: transparent; color: {color}; border: none; border-radius: 22px; font-size: 14px;")
        if self._current_guild:
            push_command(self._current_guild, 0, "music_shuffle", {"guild_id": self._current_guild})
        self._status_bar.set("🔀 Shuffled!" if self._shuffle_on else "")

    def _toggle_repeat(self):
        self._repeat_on = not self._repeat_on
        color = GREEN if self._repeat_on else '#aaa'
        self._repeat_btn.setStyleSheet(f"background: transparent; color: {color}; border: none; border-radius: 22px; font-size: 14px;")
        if self._current_guild:
            push_command(self._current_guild, 0, "music_repeat", {"guild_id": self._current_guild})

    def _commit_seek(self):
        self._is_dragging = False
        if self._current_guild and self._np_duration > 0:
            val = self._progress_slider.value() / 1000
            pos = int(val * self._np_duration)
            push_command(self._current_guild, 0, "music_seek",
                         {"position": pos, "guild_id": self._current_guild})
            self._status_bar.set(f"⏩ Seeking to {pos//60}:{pos%60:02d}")

    def _volume_change(self, val):
        vol = int(val)
        self._vol_label.setText(f"{vol}%")
        if self._current_guild:
            push_command(self._current_guild, 0, "music_volume", {"volume": vol})

    def _clear_queue(self):
        if self._current_guild:
            push_command(self._current_guild, 0, "music_stop", {})
            self._status_bar.set("🗑 Queue cleared")

    def _refresh_queue(self):
        if not self._current_guild:
            return
        cmd_id = push_command(self._current_guild, 0, "music_queue", {})

        def poll():
            for _ in range(8):
                time.sleep(2)
                cmd = get_command(cmd_id)
                if cmd is None: continue
                if cmd["status"] == "done":
                    try:
                        data = json.loads(cmd["result"])
                        QTimer.singleShot(0, lambda d=data: self._update_ui(d))
                    except: pass
                    return
                if cmd["status"] == "failed": return
        threading.Thread(target=poll, daemon=True).start()

    def _update_ui(self, data: dict):
        np = data.get("now_playing")
        queue = data.get("queue", [])
        position = data.get("position", 0)

        if np:
            self._np_title.setText(np.get("title", "?")[:60])
            self._np_artist.setText(np.get("uploader", "?")[:50])
            self._np_duration = np.get("duration", 0) or 1
            self._last_position = position
            self._last_update = time.time()
            dur_m, dur_s = int(self._np_duration)//60, int(self._np_duration)%60
            self._time_total.setText(f"{dur_m}:{dur_s:02d}")
            if not self._is_dragging:
                pct = min(position / self._np_duration, 1.0)
                self._progress_slider.setValue(int(pct * 1000))
                pos_m, pos_s = int(position)//60, int(position)%60
                self._time_cur.setText(f"{pos_m}:{pos_s:02d}")
            thumb = np.get("thumbnail", "")
            if thumb:
                threading.Thread(target=self._load_vinyl, args=(thumb,), daemon=True).start()
            if not self._progress_timer.isActive():
                self._progress_timer.start(1000)
        else:
            self._np_title.setText("No track playing")
            self._np_artist.setText("Queue music from the search panel")
            self._np_art.setText("🎵")
            self._np_art.setPixmap(QPixmap())
            self._progress_slider.setValue(0)
            self._np_duration = 0
            self._time_cur.setText("0:00")
            self._time_total.setText("0:00")
            self._progress_timer.stop()

        # Update queue
        for i in reversed(range(self._queue_layout.count())):
            item = self._queue_layout.itemAt(i)
            if item and item.widget():
                item.widget().deleteLater()

        for i, t in enumerate(queue):
            card = QFrame()
            card.setStyleSheet(f"""
                QFrame {{ background-color: rgba(255,255,255,0.03);
                    border: 1px solid rgba(255,255,255,0.06); border-radius: 6px; }}
            """)
            card.setFixedHeight(42)
            cl = QHBoxLayout(card)
            cl.setContentsMargins(8, 4, 8, 4)
            cl.setSpacing(6)

            q_thumb = QLabel("🎵")
            q_thumb.setFixedSize(32, 28)
            q_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cl.addWidget(q_thumb)

            title_lbl = QLabel(f"{i+1}.  {t['title'][:50]}")
            title_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 11px;")
            cl.addWidget(title_lbl, 1)

            dur = t.get("duration", 0)
            dur_str = f"{dur//60}:{dur%60:02d}" if dur else "Live"
            dur_lbl = QLabel(dur_str)
            dur_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 10px;")
            cl.addWidget(dur_lbl)

            t_thumb = t.get("thumbnail", "")
            if t_thumb:
                threading.Thread(target=lambda: self._load_thumb_to(t_thumb, q_thumb, 32, 28),
                                 daemon=True).start()

            self._queue_layout.insertWidget(self._queue_layout.count() - 1, card)

    def _load_vinyl(self, url):
        pixmap = _load_pixmap_from_url(url, (110, 110))
        if pixmap:
            self._np_art.setPixmap(pixmap)

    def _tick_progress(self):
        if self._is_dragging or not self._np_duration:
            return
        elapsed = time.time() - self._last_update
        pos = self._last_position + elapsed
        if pos >= self._np_duration:
            pos = self._np_duration
        pct = min(pos / self._np_duration, 1.0)
        self._progress_slider.setValue(int(pct * 1000))
        pos_m, pos_s = int(pos)//60, int(pos)%60
        self._time_cur.setText(f"{pos_m}:{pos_s:02d}")

    def _start_polling(self):
        if self._polling:
            return
        self._polling = True

        def poll():
            while self._polling:
                try:
                    with _get_core() as db:
                        row = db.execute(
                            "SELECT 1 FROM command_queue WHERE command LIKE 'music_%' AND status='pending' LIMIT 1"
                        ).fetchone()
                    has_pending = row is not None
                    QTimer.singleShot(0, lambda hp=has_pending: self._status_bar.set(
                        f"🎵 {'⏳ Pending...' if hp else '✅ All clear'}"))
                except: pass
                time.sleep(5)
        threading.Thread(target=poll, daemon=True).start()

    def _switch_tab(self, tab):
        self._current_tab = tab
        if tab == "search":
            self._search_container.show()
            self._playlist_container.hide()
            self._tab_search.setStyleSheet(f"""
                QPushButton {{ background: rgba(48,208,96,0.25); color: {TEXT_PRIMARY};
                    border: 1px solid rgba(48,208,96,0.15); border-radius: 22px;
                    padding: 4px 14px; font-size: 11px; }}
            """)
            self._tab_playlist.setStyleSheet(f"""
                QPushButton {{ background: rgba(45,45,138,0.3); color: {TEXT_PRIMARY};
                    border: 1px solid rgba(255,255,255,0.10); border-radius: 22px;
                    padding: 4px 14px; font-size: 11px; }}
            """)
        else:
            self._search_container.hide()
            self._playlist_container.show()
            self._tab_search.setStyleSheet(f"""
                QPushButton {{ background: rgba(45,45,138,0.3); color: {TEXT_PRIMARY};
                    border: 1px solid rgba(255,255,255,0.10); border-radius: 22px;
                    padding: 4px 14px; font-size: 11px; }}
            """)
            self._tab_playlist.setStyleSheet(f"""
                QPushButton {{ background: rgba(48,208,96,0.25); color: {TEXT_PRIMARY};
                    border: 1px solid rgba(48,208,96,0.15); border-radius: 22px;
                    padding: 4px 14px; font-size: 11px; }}
            """)
            self._refresh_playlists()

    def _refresh_playlists(self):
        if not HAS_PLAYLISTS:
            return
        for i in reversed(range(self._pl_list_layout.count())):
            item = self._pl_list_layout.itemAt(i)
            if item and item.widget():
                item.widget().deleteLater()

        gid = self._current_guild or 0
        pls = get_playlists(gid)
        if not pls:
            self._pl_list_layout.insertWidget(0, muted_label("No playlists yet.", self._pl_list))
            return

        for pl in pls:
            card = QFrame()
            card.setStyleSheet(f"""
                QFrame {{ background-color: rgba(255,255,255,0.03);
                    border: 1px solid rgba(255,255,255,0.06); border-radius: 8px; }}
            """)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 8, 12, 8)
            cl.setSpacing(4)

            row1 = QWidget()
            row1.setStyleSheet("background: transparent;")
            r1l = QHBoxLayout(row1)
            r1l.setContentsMargins(0, 0, 0, 0)
            name_lbl = QLabel(pl["name"][:40])
            name_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 12px; font-weight: 600;")
            r1l.addWidget(name_lbl, 1)
            count_lbl = QLabel(f"{pl.get('track_count', 0)} tracks")
            count_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 10px;")
            r1l.addWidget(count_lbl)
            cl.addWidget(row1)

            row2 = QWidget()
            row2.setStyleSheet("background: transparent;")
            r2l = QHBoxLayout(row2)
            r2l.setContentsMargins(0, 0, 0, 0)
            r2l.setSpacing(4)

            def make_small_btn(text, color):
                is_green = "48,208,96" if "208" in color else "45,45,138"
                b = QPushButton(text)
                b.setStyleSheet(f"""
                    QPushButton {{ background: rgba({is_green},0.25); color: {TEXT_PRIMARY};
                        border: 1px solid rgba({is_green},0.15); border-radius: 22px;
                        padding: 2px 10px; font-size: 10px; }}
                    QPushButton:hover {{ background: rgba({is_green},0.5);
                        border: 1px solid rgba({is_green},0.3); }}
                """)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                return b
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                return b

            play_btn = make_small_btn("▶ Play", GREEN)
            play_btn.clicked.connect(lambda checked, pid=pl["id"]: self._play_playlist(pid))
            r2l.addWidget(play_btn)

            view_btn = make_small_btn("📂", ACCENT)
            view_btn.clicked.connect(lambda checked, pid=pl["id"]: self._view_playlist(pid))
            r2l.addWidget(view_btn)

            self._pl_list_layout.insertWidget(self._pl_list_layout.count() - 1, card)

    def _import_spotify_dialog(self):
        if not HAS_PLAYLISTS:
            return
        url, ok = QInputDialog.getText(self, "Import Spotify Playlist", "Paste Spotify playlist URL:")
        if not ok or not url:
            return
        self._status_bar.set("⏳ Importing...", ORANGE)

        def do_import():
            result = import_spotify_playlist(url, self._current_guild or 0)
            if result.get("ok"):
                QTimer.singleShot(0, lambda: self._status_bar.set(
                    f"✅ Imported: {result['name']} ({result['count']} tracks)", GREEN))
                QTimer.singleShot(0, self._refresh_playlists)
            else:
                QTimer.singleShot(0, lambda: self._status_bar.set(
                    f"⚠ {result.get('error', '?')}", RED))
        threading.Thread(target=do_import, daemon=True).start()

    def _view_playlist(self, pid):
        if not HAS_PLAYLISTS:
            return
        tracks = get_playlist_tracks(pid)
        if not tracks:
            self._status_bar.set("⚠ Playlist is empty", RED)
            return
        self._switch_tab("search")
        self._show_results(tracks)
        self._status_bar.set(f"📋 Showing {len(tracks)} tracks from playlist")

    def _play_playlist(self, pid):
        if not HAS_PLAYLISTS:
            return
        tracks = get_playlist_tracks(pid)
        if not tracks:
            self._status_bar.set("⚠ Playlist is empty", RED)
            return
        if not self._current_guild or not self._current_vc:
            self._status_bar.set("⚠ Select a server and voice channel first!", RED)
            return
        for t in tracks:
            push_command(self._current_guild, self._current_vc,
                         "music_play", {"query": t["url"], "voice_channel_id": self._current_vc})
        self._status_bar.set(f"▶ Playing playlist: {len(tracks)} tracks", GREEN)
        self._refresh_queue()

    def on_show(self):
        gid = getattr(self.app, '_selected_guild_id', None)
        if gid:
            self._current_guild = gid
            channels = get_cached_channels(gid)
            vc_names = ["Select..."]
            self._vc_channels = {"Select...": 0}
            for ch in channels:
                if ch.get("channel_type") in ("voice", "stage_voice"):
                    label = f"🔊 {ch['name']} ({ch['channel_id']})"
                    vc_names.append(label)
                    self._vc_channels[label] = ch["channel_id"]
            self._vc_menu.clear()
            self._vc_menu.addItems(vc_names)
            self._vc_menu.setCurrentText("Select...")
            self._current_vc = 0
        else:
            self._current_guild = None
            self._current_vc = 0
            self._vc_menu.clear()
            self._vc_menu.addItems(["Select..."])
        self._refresh_queue()

    def _on_global_server_changed(self, guild_id):
        self._guild_id = guild_id
        self.on_show()

    def __del__(self):
        self._polling = False
