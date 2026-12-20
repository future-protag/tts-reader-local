"""
Modern PySide6 Floating Reading HUD & OCR Region Selector Overlay.
"""

import math
import time
from PySide6.QtCore import (
    Qt,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QTimer,
    Signal,
    QPauseAnimation,
    QPropertyAnimation,
    QSequentialAnimationGroup,
    QEasingCurve,
)
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QBrush,
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLayout,
    QMenu,
    QWidget,
)


HUD_MENU_STYLESHEET = """
QMenu {
    background-color: #161923;
    color: #e2e8f0;
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 10px;
    padding: 5px 4px;
    font-family: "Segoe UI";
    font-size: 9pt;
}
QMenu::item {
    padding: 5px 22px 5px 24px;
    border-radius: 6px;
    margin: 1px 4px;
}
QMenu::item:selected {
    background-color: rgba(56, 189, 248, 0.24);
    color: #ffffff;
}
QMenu::item:disabled {
    color: #64748b;
}
QMenu::separator {
    height: 1px;
    background: rgba(255, 255, 255, 0.10);
    margin: 4px 10px;
}
QMenu::indicator {
    width: 14px;
    height: 14px;
    left: 6px;
}
"""

DEFAULT_HUD_PREFS = {
    "hud_transparent": True,
    "hud_opacity": 0.80,
    "hud_keep_open": False,
    "hud_anchor_mode": "default",  # "default" | "sticky" | "anchored"
    "hud_anchor_x": None,
    "hud_anchor_y": None,
    "hud_show_eq": True,
    "hud_show_prev": True,
    "hud_show_play": True,
    "hud_show_next": True,
    "hud_show_text": True,
    "hud_show_speed": True,
    "hud_show_close": True,
    "hud_show_progress": True,
}


# ---------------------------------------------------------------------------
# Vector Icon Button (zero font/emoji fallback glitches)
# ---------------------------------------------------------------------------
class PillIconButton(QWidget):
    """Crisp circular vector button with hover/press states."""

    clicked = Signal()

    def __init__(self, icon_name: str, diameter: int = 28, accent: bool = False,
                 danger: bool = False, parent=None):
        super().__init__(parent)
        self._icon = icon_name
        self._diameter = diameter
        self._accent = accent
        self._danger = danger
        self._paused_style = False
        self._hovered = False
        self._pressed = False
        self.setFixedSize(diameter, diameter)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)

    def set_icon(self, icon_name: str, paused_style: bool = False):
        self._icon = icon_name
        self._paused_style = paused_style
        self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()

    def leaveEvent(self, event):
        self._hovered = False
        self._pressed = False
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._pressed = True
            self.update()
            event.accept()
        else:
            event.ignore()  # let right-click bubble to HUD context menu

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._pressed:
            self._pressed = False
            self.update()
            if self.rect().contains(event.position().toPoint()):
                self.clicked.emit()
            event.accept()
        else:
            event.ignore()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)

        r = QRectF(1, 1, self.width() - 2, self.height() - 2)
        cx, cy = r.center().x(), r.center().y()

        if self._accent:
            if self._paused_style:
                bg = QColor("#fbbf24") if not self._hovered else QColor("#fcd34d")
                if self._pressed:
                    bg = QColor("#f59e0b")
            else:
                bg = QColor("#38bdf8") if not self._hovered else QColor("#7dd3fc")
                if self._pressed:
                    bg = QColor("#0ea5e9")
            fg = QColor("#0b1120")
        elif self._danger:
            if self._pressed:
                bg = QColor(244, 63, 94, 210)
                fg = QColor("#ffffff")
            elif self._hovered:
                bg = QColor(244, 63, 94, 150)
                fg = QColor("#ffffff")
            else:
                bg = QColor(255, 255, 255, 14)
                fg = QColor("#cbd5e1")
        else:
            if self._pressed:
                bg = QColor(255, 255, 255, 48)
            elif self._hovered:
                bg = QColor(255, 255, 255, 28)
            else:
                bg = QColor(255, 255, 255, 0)
            fg = QColor("#e2e8f0") if self._hovered else QColor("#94a3b8")

        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawEllipse(r)

        p.setBrush(fg)
        p.setPen(QPen(fg, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))

        if self._icon == "pause":
            p.setPen(Qt.NoPen)
            bar_w, bar_h, gap = 3.2, 11.0, 3.2
            p.drawRoundedRect(QRectF(cx - gap / 2 - bar_w, cy - bar_h / 2, bar_w, bar_h), 1.3, 1.3)
            p.drawRoundedRect(QRectF(cx + gap / 2, cy - bar_h / 2, bar_w, bar_h), 1.3, 1.3)

        elif self._icon == "play":
            p.setPen(Qt.NoPen)
            tri = QPolygonF([
                QPointF(cx - 3.6, cy - 5.8),
                QPointF(cx + 6.0, cy),
                QPointF(cx - 3.6, cy + 5.8),
            ])
            p.drawPolygon(tri)

        elif self._icon == "prev":
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(QRectF(cx - 5.2, cy - 4.4, 2.0, 8.8), 0.9, 0.9)
            tri = QPolygonF([
                QPointF(cx + 4.8, cy - 4.6),
                QPointF(cx - 2.2, cy),
                QPointF(cx + 4.8, cy + 4.6),
            ])
            p.drawPolygon(tri)

        elif self._icon == "next":
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(QRectF(cx + 3.2, cy - 4.4, 2.0, 8.8), 0.9, 0.9)
            tri = QPolygonF([
                QPointF(cx - 4.8, cy - 4.6),
                QPointF(cx + 2.2, cy),
                QPointF(cx - 4.8, cy + 4.6),
            ])
            p.drawPolygon(tri)

        elif self._icon == "stop":
            d = 4.2
            p.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
            p.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))


# ---------------------------------------------------------------------------
# Animated 3-Bar Audio Equalizer Indicator
# ---------------------------------------------------------------------------
class EqualizerWidget(QWidget):
    """Subtle animated 3-bar speaking / paused / loading indicator."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(18, 22)
        self._state = "loading"
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_state(self, state: str):
        self._state = state
        self.update()

    def _tick(self):
        if self._state == "speaking":
            self._phase += 0.24
            self.update()
        elif self._state == "loading":
            self._phase += 0.16
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)

        bar_w = 3.0
        gap = 2.6
        total_w = 3 * bar_w + 2 * gap
        x0 = (self.width() - total_w) / 2
        cy = self.height() / 2

        if self._state == "speaking":
            color = QColor("#38bdf8")
            heights = [
                5.0 + 9.0 * (0.5 + 0.5 * math.sin(self._phase)),
                5.0 + 11.0 * (0.5 + 0.5 * math.sin(self._phase * 1.35 + 1.4)),
                5.0 + 8.5 * (0.5 + 0.5 * math.sin(self._phase * 0.9 + 2.7)),
            ]
        elif self._state == "paused":
            color = QColor("#fbbf24")
            heights = [4.0, 4.0, 4.0]
        else:
            color = QColor("#a78bfa")
            heights = [
                4.0 + 5.0 * (0.5 + 0.5 * math.sin(self._phase + i * 0.9))
                for i in range(3)
            ]

        p.setBrush(color)
        for i, h in enumerate(heights):
            x = x0 + i * (bar_w + gap)
            p.drawRoundedRect(QRectF(x, cy - h / 2, bar_w, h), 1.5, 1.5)


# ---------------------------------------------------------------------------
# Inline Speed Chip (left-click +0.1, wheel ±0.05; right-click opens HUD menu)
# ---------------------------------------------------------------------------
class SpeedChip(QWidget):
    """Compact clickable/scrollable speed badge (e.g. '0.9x')."""

    speed_delta = Signal(float)

    def __init__(self, initial_speed: float = 1.0, parent=None):
        super().__init__(parent)
        self._speed = initial_speed
        self._hovered = False
        self.setFixedSize(46, 24)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Click: faster  •  Shift+Click: slower  •  Scroll: ±0.05×  •  Right-click: menu")
        self._font = QFont("Segoe UI", 8)
        self._font.setWeight(QFont.DemiBold)

    def set_speed(self, speed: float):
        self._speed = speed
        self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()

    def leaveEvent(self, event):
        self._hovered = False
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            delta = -0.10 if (event.modifiers() & Qt.ShiftModifier) else 0.10
            self.speed_delta.emit(delta)
            event.accept()
        else:
            event.ignore()  # let right-click open the HUD context menu

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta > 0:
            self.speed_delta.emit(0.05)
        elif delta < 0:
            self.speed_delta.emit(-0.05)
        event.accept()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)

        bg = QColor(255, 255, 255, 30 if self._hovered else 16)
        border = QColor(255, 255, 255, 45 if self._hovered else 24)
        p.setBrush(bg)
        p.setPen(QPen(border, 1.0))
        p.drawRoundedRect(r, 11.0, 11.0)

        p.setFont(self._font)
        p.setPen(QColor("#e2e8f0"))
        label = f"{self._speed:.2f}".rstrip("0").rstrip(".") + "×"
        p.drawText(r, Qt.AlignCenter, label)


# ---------------------------------------------------------------------------
# Smooth Scrolling Marquee Text with Soft Edge Fade
# ---------------------------------------------------------------------------
class MarqueeLabel(QWidget):
    """Single-line text viewport that smoothly scrolls long sentences
    synced to audio duration, with soft edge-fade gradients."""

    def __init__(self, width: int = 290, parent=None):
        super().__init__(parent)
        self.setFixedSize(width, 28)
        self._text = ""
        self._font = QFont("Segoe UI", 10)
        self._offset = 0.0
        self._scroll_range = 0.0
        self._duration = 0.0
        self._deadline = 0.0
        self._last_tick = 0.0
        self._paused = False

        self._timer = QTimer(self)
        self._timer.setInterval(20)
        self._timer.timeout.connect(self._tick)

    def set_paused(self, paused: bool):
        self._paused = paused
        if not paused:
            self._last_tick = time.monotonic()

    def set_sentence(self, text: str, duration: float | None = None):
        self._timer.stop()
        self._text = str(text).replace("\n", " ").strip()
        self._offset = 0.0
        fm = QFontMetrics(self._font)
        text_w = fm.horizontalAdvance(self._text)
        avail_w = self.width() - 12

        if text_w > avail_w and duration and duration > 0.2:
            self._scroll_range = float(text_w - avail_w + 16)
            self._duration = float(duration)
            now = time.monotonic()
            self._deadline = now + max(0.3, self._duration - 0.15)
            self._last_tick = now
            self._timer.start()
        else:
            self._scroll_range = 0.0
        self.update()

    def _tick(self):
        now = time.monotonic()
        if self._paused:
            self._deadline += now - self._last_tick
            self._last_tick = now
            return
        self._last_tick = now
        remaining = self._deadline - now
        if remaining <= 0:
            self._offset = self._scroll_range
            self._timer.stop()
        else:
            progress = 1.0 - (remaining / max(0.01, self._duration))
            progress = max(0.0, min(1.0, progress))
            self._offset = progress * self._scroll_range
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        p.setClipRect(self.rect())
        p.setFont(self._font)
        p.setPen(QColor("#f1f5f9"))

        fm = QFontMetrics(self._font)
        baseline_y = (self.height() + fm.ascent() - fm.descent()) / 2.0
        x = 6.0 - self._offset
        p.drawText(QPointF(x, baseline_y), self._text)

        pill_bg = QColor(18, 20, 28, 238)
        transparent = QColor(18, 20, 28, 0)

        if self._offset > 1.0:
            left_grad = QLinearGradient(0, 0, 18, 0)
            left_grad.setColorAt(0.0, pill_bg)
            left_grad.setColorAt(1.0, transparent)
            p.fillRect(QRectF(0, 0, 18, self.height()), left_grad)

        if self._scroll_range > 0 and self._offset < self._scroll_range - 1.0:
            right_grad = QLinearGradient(self.width() - 22, 0, self.width(), 0)
            right_grad.setColorAt(0.0, transparent)
            right_grad.setColorAt(1.0, pill_bg)
            p.fillRect(QRectF(self.width() - 22, 0, 22, self.height()), right_grad)


# ---------------------------------------------------------------------------
# Main Floating Glass Pill HUD
# ---------------------------------------------------------------------------
class ReadingHUD(QWidget):
    """Modern frameless translucent pill HUD with customizable elements,
    configurable opacity, and right-click context menu."""

    pause_clicked = Signal()
    stop_clicked = Signal()
    prev_clicked = Signal()
    next_clicked = Signal()
    speed_delta_requested = Signal(float)
    voice_selected = Signal(str)
    hud_prefs_changed = Signal(dict)

    SHADOW_MARGIN = 14
    PILL_HEIGHT = 48
    PILL_RADIUS = 24

    def __init__(self, initial_speed: float = 1.0, voice_catalog: dict | None = None,
                 current_voice: str = "af_heart", hud_prefs: dict | None = None):
        super().__init__(None)
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.StrongFocus)

        self._drag_offset: QPoint | None = None
        self._drag_moved = False
        self._last_drag_time = 0.0
        self._last_drag_pos: QPoint | None = None
        self._fade_anim: QPropertyAnimation | None = None
        self._closing = False
        self._menu_open = False
        self._hide_pending = False

        self._voice_catalog = voice_catalog or {}
        self._current_voice = current_voice
        self._prefs = dict(DEFAULT_HUD_PREFS)
        if hud_prefs:
            self._prefs.update(hud_prefs)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(
            self.SHADOW_MARGIN, self.SHADOW_MARGIN,
            self.SHADOW_MARGIN, self.SHADOW_MARGIN,
        )

        self._pill = _PillSurface(self.PILL_RADIUS, self)
        self._pill.setFixedHeight(self.PILL_HEIGHT)
        outer.addWidget(self._pill)

        shadow = QGraphicsDropShadowEffect(self._pill)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 150))
        self._pill.setGraphicsEffect(shadow)

        self._row = QHBoxLayout(self._pill)
        self._row.setContentsMargins(14, 8, 12, 8)
        self._row.setSpacing(6)
        row = self._row

        self._eq = EqualizerWidget(self._pill)
        row.addWidget(self._eq)

        self._btn_prev = PillIconButton("prev", diameter=26, parent=self._pill)
        self._btn_prev.setToolTip("Previous sentence")
        self._btn_prev.clicked.connect(self.prev_clicked.emit)
        row.addWidget(self._btn_prev)

        self._btn_pause = PillIconButton("pause", diameter=32, accent=True, parent=self._pill)
        self._btn_pause.setToolTip("Pause / Resume")
        self._btn_pause.clicked.connect(self.pause_clicked.emit)
        row.addWidget(self._btn_pause)

        self._btn_next = PillIconButton("next", diameter=26, parent=self._pill)
        self._btn_next.setToolTip("Next sentence")
        self._btn_next.clicked.connect(self.next_clicked.emit)
        row.addWidget(self._btn_next)

        self._marquee = MarqueeLabel(width=290, parent=self._pill)
        row.addWidget(self._marquee)

        self._speed_chip = SpeedChip(initial_speed, parent=self._pill)
        self._speed_chip.speed_delta.connect(self.speed_delta_requested.emit)
        row.addWidget(self._speed_chip)

        self._btn_stop = PillIconButton("stop", diameter=26, danger=True, parent=self._pill)
        self._btn_stop.setToolTip("Stop (Esc)")
        self._btn_stop.clicked.connect(self.stop_clicked.emit)
        row.addWidget(self._btn_stop)

        self._apply_visibility_prefs(resize=False)
        self.adjustSize()

    # -- Prefs & Opacity helpers --------------------------------------------

    def _target_opacity(self) -> float:
        if not self._prefs.get("hud_transparent", True):
            return 1.0
        val = float(self._prefs.get("hud_opacity", 0.80))
        return max(0.40, min(1.0, val))

    def _apply_visibility_prefs(self, resize: bool = True):
        self._eq.setVisible(bool(self._prefs.get("hud_show_eq", True)))
        self._btn_prev.setVisible(bool(self._prefs.get("hud_show_prev", True)))
        self._btn_pause.setVisible(bool(self._prefs.get("hud_show_play", True)))
        self._btn_next.setVisible(bool(self._prefs.get("hud_show_next", True)))
        show_text = bool(self._prefs.get("hud_show_text", True))
        self._marquee.setVisible(show_text)
        self._speed_chip.setVisible(bool(self._prefs.get("hud_show_speed", True)))
        self._btn_stop.setVisible(bool(self._prefs.get("hud_show_close", True)))
        self._pill.set_show_progress(bool(self._prefs.get("hud_show_progress", True)))

        # Tighten horizontal padding when text is hidden so mini-pill is compact,
        # while always preserving the full 48px pill height.
        if show_text:
            self._row.setContentsMargins(14, 8, 12, 8)
        else:
            self._row.setContentsMargins(12, 8, 12, 8)

        self._row.activate()
        pill_w = max(self.PILL_HEIGHT, self._row.sizeHint().width())
        self._pill.setFixedSize(pill_w, self.PILL_HEIGHT)
        total_w = pill_w + 2 * self.SHADOW_MARGIN
        total_h = self.PILL_HEIGHT + 2 * self.SHADOW_MARGIN

        if resize:
            old_center = self.frameGeometry().center()
            self.setFixedSize(total_w, total_h)
            if self.isVisible():
                new_geo = self.frameGeometry()
                new_geo.moveCenter(old_center)
                self._move_clamped(new_geo.topLeft())
        else:
            self.setFixedSize(total_w, total_h)

    def _move_clamped(self, pos: QPoint):
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry()
        w, h = self.width(), self.height()
        x = max(avail.left() + 6, min(pos.x(), avail.right() - w - 6))
        y = max(avail.top() + 6, min(pos.y(), avail.bottom() - h - 6))
        self.move(x, y)

    _TOGGLEABLE_WIDGET_KEYS = (
        "hud_show_eq",
        "hud_show_prev",
        "hud_show_play",
        "hud_show_next",
        "hud_show_text",
        "hud_show_speed",
        "hud_show_close",
    )

    def _visible_element_count(self) -> int:
        return sum(1 for k in self._TOGGLEABLE_WIDGET_KEYS if self._prefs.get(k, True))

    def _update_pref(self, key: str, value):
        # Prevent hiding the very last visible widget so pill stays clickable
        if key in self._TOGGLEABLE_WIDGET_KEYS and not value:
            if self._visible_element_count() <= 1 and self._prefs.get(key, True):
                return
        self._prefs[key] = value
        self._apply_visibility_prefs(resize=True)
        if self.isVisible() and not self._closing:
            self.setWindowOpacity(self._target_opacity())
        self.hud_prefs_changed.emit(dict(self._prefs))

    # -- Public UI slots (call on Qt main thread) ---------------------------

    def set_voice(self, voice_id: str):
        self._current_voice = voice_id

    def show_near_cursor(self, preview_text: str = "Starting...", speed: float = 1.0):
        self._closing = False
        self._hide_pending = False
        self._speed_chip.set_speed(speed)
        self._eq.set_state("loading")
        self._btn_pause.set_icon("pause", paused_style=False)
        self._marquee.set_paused(False)
        self._marquee.set_sentence(preview_text, duration=None)
        self._pill.set_progress(0.0)
        self._apply_visibility_prefs(resize=False)

        self.adjustSize()
        mode = self._prefs.get("hud_anchor_mode", "default")
        ax = self._prefs.get("hud_anchor_x")
        ay = self._prefs.get("hud_anchor_y")

        use_saved = False
        target_pos = None

        if mode == "anchored" and ax is not None and ay is not None:
            target_pos = QPoint(int(ax), int(ay))
            use_saved = True
        elif mode == "sticky" and self._last_drag_pos is not None:
            if (time.monotonic() - self._last_drag_time) <= 5.0:
                target_pos = QPoint(self._last_drag_pos)
                use_saved = True

        if use_saved and target_pos is not None:
            self._move_clamped(target_pos)
        else:
            cursor_pos = QCursor.pos()
            screen = QGuiApplication.screenAt(cursor_pos) or QGuiApplication.primaryScreen()
            avail = screen.availableGeometry()
            w, h = self.width(), self.height()
            x = cursor_pos.x() - w // 2
            y = cursor_pos.y() + 22
            if y + h > avail.bottom() - 8:
                y = cursor_pos.y() - h - 18
            self._move_clamped(QPoint(x, y))

        self.setWindowOpacity(1.0)
        self.show()
        target = self._target_opacity()
        if target < 0.99:
            self._animate_pop_then_settle(target)

    def _animate_pop_then_settle(self, target_opacity: float):
        """Appear fully opaque briefly, then smoothly settle to target transparency."""
        if self._fade_anim is not None:
            self._fade_anim.stop()
        group = QSequentialAnimationGroup(self)
        group.addAnimation(QPauseAnimation(260, group))
        settle = QPropertyAnimation(self, b"windowOpacity", group)
        settle.setDuration(2420)
        settle.setStartValue(1.0)
        settle.setEndValue(target_opacity)
        settle.setEasingCurve(QEasingCurve.InOutCubic)
        group.addAnimation(settle)
        self._fade_anim = group
        group.start()

    def set_sentence(self, text: str, duration: float | None = None,
                     index: int = 0, total: int = 1):
        self._eq.set_state("speaking")
        self._marquee.set_sentence(text, duration)
        if total > 0:
            self._pill.set_progress((index + 1) / total)

    def set_paused(self, paused: bool):
        self._btn_pause.set_icon("play" if paused else "pause", paused_style=paused)
        self._eq.set_state("paused" if paused else "speaking")
        self._marquee.set_paused(paused)

    def set_speed(self, speed: float):
        self._speed_chip.set_speed(speed)

    def set_finished(self):
        """Show idle/finished state when 'Keep Open' is enabled."""
        self._btn_pause.set_icon("play", paused_style=False)
        self._eq.set_state("paused")
        self._marquee.set_paused(True)
        self._pill.set_progress(1.0)

    def fade_and_hide(self):
        if self._menu_open:
            self._hide_pending = True
            return
        if self._closing or not self.isVisible():
            return
        self._closing = True
        self._animate_opacity(self.windowOpacity(), 0.0, 140, on_done=self.hide)

    def _animate_opacity(self, start: float, end: float, duration_ms: int, on_done=None):
        if self._fade_anim is not None:
            self._fade_anim.stop()
        anim = QPropertyAnimation(self, b"windowOpacity", self)
        anim.setDuration(duration_ms)
        anim.setStartValue(start)
        anim.setEndValue(end)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        if on_done:
            anim.finished.connect(on_done)
        self._fade_anim = anim
        anim.start()

    # -- Right-click Context Menu -------------------------------------------

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.setStyleSheet(HUD_MENU_STYLESHEET)

        # 1. Voice submenu (supports static dict or live callable)
        catalog = self._voice_catalog() if callable(self._voice_catalog) else self._voice_catalog
        if catalog:
            voice_menu = menu.addMenu("Voice")
            voice_menu.setStyleSheet(HUD_MENU_STYLESHEET)
            v_group = QActionGroup(voice_menu)
            v_group.setExclusive(True)
            for group_name, voices in catalog.items():
                sub = voice_menu.addMenu(group_name)
                sub.setStyleSheet(HUD_MENU_STYLESHEET)
                for display_name, vid in voices:
                    act = QAction(display_name, sub, checkable=True)
                    act.setChecked(vid == self._current_voice)
                    act.triggered.connect(lambda checked, v=vid: self._on_pick_voice(v))
                    v_group.addAction(act)
                    sub.addAction(act)

        # 2. Transparency submenu
        trans_menu = menu.addMenu("Transparency")
        trans_menu.setStyleSheet(HUD_MENU_STYLESHEET)

        toggle_trans = QAction("Transparent", trans_menu, checkable=True)
        toggle_trans.setChecked(bool(self._prefs.get("hud_transparent", True)))
        toggle_trans.triggered.connect(
            lambda checked: self._update_pref("hud_transparent", checked)
        )
        trans_menu.addAction(toggle_trans)
        trans_menu.addSeparator()

        op_group = QActionGroup(trans_menu)
        op_group.setExclusive(True)
        cur_op = round(float(self._prefs.get("hud_opacity", 0.90)), 2)
        for label, val in [
            ("100% (Solid)", 1.00),
            ("90%", 0.90),
            ("80%", 0.80),
            ("70%", 0.70),
            ("60%", 0.60),
        ]:
            act = QAction(label, trans_menu, checkable=True)
            act.setChecked(abs(cur_op - val) < 0.03)
            act.triggered.connect(lambda checked, v=val: self._on_pick_opacity(v))
            op_group.addAction(act)
            trans_menu.addAction(act)

        # 3. Show / Hide elements submenu
        vis_menu = menu.addMenu("Show / Hide")
        vis_menu.setStyleSheet(HUD_MENU_STYLESHEET)
        for label, key in [
            ("Equalizer", "hud_show_eq"),
            ("Prev Button", "hud_show_prev"),
            ("Play / Pause", "hud_show_play"),
            ("Next Button", "hud_show_next"),
            ("Live Text", "hud_show_text"),
            ("Speed Chip", "hud_show_speed"),
            ("Close Button", "hud_show_close"),
            ("Progress Bar", "hud_show_progress"),
        ]:
            act = QAction(label, vis_menu, checkable=True)
            act.setChecked(bool(self._prefs.get(key, True)))
            act.triggered.connect(lambda checked, k=key: self._update_pref(k, checked))
            vis_menu.addAction(act)

        menu.addSeparator()

        # 4. Pill Anchor submenu
        anchor_menu = menu.addMenu("Pill Anchor")
        anchor_menu.setStyleSheet(HUD_MENU_STYLESHEET)
        anchor_group = QActionGroup(anchor_menu)
        anchor_group.setExclusive(True)
        cur_anchor = self._prefs.get("hud_anchor_mode", "default")
        for label, mode_val in [
            ("Default (near cursor)", "default"),
            ("Sticky (5s after move)", "sticky"),
            ("Anchored (last position)", "anchored"),
        ]:
            act = QAction(label, anchor_menu, checkable=True)
            act.setChecked(cur_anchor == mode_val)
            act.triggered.connect(
                lambda checked, m=mode_val: self._on_pick_anchor_mode(m)
            )
            anchor_group.addAction(act)
            anchor_menu.addAction(act)

        keep_act = QAction("Keep Open", menu, checkable=True)
        keep_act.setChecked(bool(self._prefs.get("hud_keep_open", False)))
        keep_act.triggered.connect(
            lambda checked: self._update_pref("hud_keep_open", checked)
        )
        menu.addAction(keep_act)

        self._menu_open = True
        try:
            menu.exec(event.globalPos())
        finally:
            self._menu_open = False
            if self._hide_pending:
                self._hide_pending = False
                self.fade_and_hide()

    def _on_pick_voice(self, voice_id: str):
        self._current_voice = voice_id
        self.voice_selected.emit(voice_id)

    def _on_pick_opacity(self, value: float):
        self._prefs["hud_transparent"] = value < 0.99
        self._update_pref("hud_opacity", value)

    def _on_pick_anchor_mode(self, mode: str):
        if mode == "anchored" and self.isVisible():
            pos = self.pos()
            self._prefs["hud_anchor_x"] = pos.x()
            self._prefs["hud_anchor_y"] = pos.y()
        self._update_pref("hud_anchor_mode", mode)

    # -- Keyboard & Dragging ------------------------------------------------

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Space:
            self.pause_clicked.emit()
            event.accept()
        elif event.key() == Qt.Key_Escape:
            self.stop_clicked.emit()
            event.accept()
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.activateWindow()
            self.setFocus()
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._drag_moved = False
            event.accept()

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and (event.buttons() & Qt.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            self._drag_moved = True
            event.accept()

    def mouseReleaseEvent(self, event):
        if self._drag_offset is not None and self._drag_moved:
            pos = self.pos()
            self._last_drag_pos = QPoint(pos)
            self._last_drag_time = time.monotonic()
            self._prefs["hud_anchor_x"] = pos.x()
            self._prefs["hud_anchor_y"] = pos.y()
            self.hud_prefs_changed.emit(dict(self._prefs))
        self._drag_offset = None
        self._drag_moved = False


class _PillSurface(QWidget):
    """Custom-painted dark translucent glass pill with subtle border & progress bar."""

    def __init__(self, radius: int, parent=None):
        super().__init__(parent)
        self._radius = radius
        self._progress = 0.0
        self._show_progress = True

    def set_progress(self, fraction: float):
        self._progress = max(0.0, min(1.0, fraction))
        self.update()

    def set_show_progress(self, visible: bool):
        self._show_progress = visible
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        clip = QPainterPath()
        clip.addRoundedRect(rect, self._radius, self._radius)

        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0.0, QColor(28, 32, 44, 238))
        grad.setColorAt(1.0, QColor(16, 18, 26, 242))
        p.fillPath(clip, QBrush(grad))

        if self._show_progress and self._progress > 0.0:
            p.save()
            p.setClipPath(clip)
            bar_w = self.width() * self._progress
            bar_grad = QLinearGradient(0, 0, max(1.0, bar_w), 0)
            bar_grad.setColorAt(0.0, QColor(56, 189, 248, 170))
            bar_grad.setColorAt(1.0, QColor(129, 140, 248, 210))
            p.fillRect(QRectF(0, self.height() - 2.5, bar_w, 2.5), bar_grad)
            p.restore()

        p.setPen(QPen(QColor(255, 255, 255, 34), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(rect, self._radius, self._radius)


# ---------------------------------------------------------------------------
# Modern PySide6 OCR Region Selector Overlay
# ---------------------------------------------------------------------------
class RegionSelectorOverlay(QWidget):
    """Fullscreen multi-monitor dim overlay with bright cutout selection box."""

    region_selected = Signal(int, int, int, int)
    cancelled = Signal()

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setCursor(Qt.CrossCursor)
        self._start: QPoint | None = None
        self._current: QPoint | None = None
        self._virtual_rect = QRect()

    def begin_capture(self):
        self._start = None
        self._current = None

        geo = QRect()
        for scr in QGuiApplication.screens():
            geo = geo.united(scr.geometry())
        self._virtual_rect = geo
        self.setGeometry(geo)
        self.show()
        self.raise_()
        self.activateWindow()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.hide()
            self.cancelled.emit()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._start = event.position().toPoint()
            self._current = self._start
            self.update()
        elif event.button() == Qt.RightButton:
            self.hide()
            self.cancelled.emit()

    def mouseMoveEvent(self, event):
        if self._start is not None:
            self._current = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._start is not None:
            end = event.position().toPoint()
            sel = QRect(self._start, end).normalized()
            self.hide()
            QApplication.processEvents()

            if sel.width() < 10 or sel.height() < 10:
                self.cancelled.emit()
                return

            g_top_left = self.mapToGlobal(sel.topLeft())
            g_bot_right = self.mapToGlobal(sel.bottomRight())
            scr = QGuiApplication.screenAt(g_top_left) or QGuiApplication.primaryScreen()
            dpr = scr.devicePixelRatio()
            scr_geo = scr.geometry()

            phys_x = int(round(scr_geo.x() * dpr + (g_top_left.x() - scr_geo.x()) * dpr))
            phys_y = int(round(scr_geo.y() * dpr + (g_top_left.y() - scr_geo.y()) * dpr))
            phys_w = int(round((g_bot_right.x() - g_top_left.x()) * dpr))
            phys_h = int(round((g_bot_right.y() - g_top_left.y()) * dpr))
            self.region_selected.emit(phys_x, phys_y, phys_w, phys_h)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)

        dim = QColor(10, 12, 18, 115)
        if self._start is not None and self._current is not None:
            sel = QRect(self._start, self._current).normalized()
            outer = QPainterPath()
            outer.addRect(QRectF(self.rect()))
            inner = QPainterPath()
            inner.addRect(QRectF(sel))
            p.fillPath(outer.subtracted(inner), dim)

            p.setPen(QPen(QColor("#38bdf8"), 2.0))
            p.setBrush(Qt.NoBrush)
            p.drawRect(sel)

            badge_text = f"{sel.width()} × {sel.height()}"
            font = QFont("Segoe UI", 9)
            font.setWeight(QFont.DemiBold)
            p.setFont(font)
            fm = QFontMetrics(font)
            bw = fm.horizontalAdvance(badge_text) + 16
            bh = 24
            bx = sel.left()
            by = sel.top() - bh - 6 if sel.top() > bh + 10 else sel.bottom() + 6
            badge_rect = QRectF(bx, by, bw, bh)
            p.setPen(QPen(QColor(255, 255, 255, 35), 1.0))
            p.setBrush(QColor(18, 20, 28, 230))
            p.drawRoundedRect(badge_rect, 8, 8)
            p.setPen(QColor("#e2e8f0"))
            p.drawText(badge_rect, Qt.AlignCenter, badge_text)
        else:
            p.fillRect(self.rect(), dim)
            primary = QGuiApplication.primaryScreen().geometry()
            local_center = self.mapFromGlobal(QPoint(primary.center().x(), primary.top() + 36))
            hint = "Drag over text to OCR  •  Esc or Right-click to cancel"
            font = QFont("Segoe UI", 10)
            font.setWeight(QFont.Medium)
            p.setFont(font)
            fm = QFontMetrics(font)
            hw = fm.horizontalAdvance(hint) + 28
            hh = 34
            hr = QRectF(local_center.x() - hw / 2, local_center.y() - hh / 2, hw, hh)
            p.setPen(QPen(QColor(255, 255, 255, 40), 1.0))
            p.setBrush(QColor(18, 20, 28, 235))
            p.drawRoundedRect(hr, 17, 17)
            p.setPen(QColor("#f1f5f9"))
            p.drawText(hr, Qt.AlignCenter, hint)
