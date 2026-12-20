"""Quick visual demo/test for the new PySide6 ReadingHUD."""
import sys
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from hud_ui import ReadingHUD
from tts_reader import KOKORO_VOICES

DEMO_SENTENCES = [
    ("First short sentence being read aloud.", 2.2),
    ("Second sentence is deliberately longer so you can see the smooth edge-faded marquee scroll across the glass pill while it speaks.", 4.5),
    ("Third and final sentence — try right-clicking the pill for Voice, Transparency, and Show/Hide toggles!", 3.5),
]

def main():
    app = QApplication(sys.argv)
    hud = ReadingHUD(initial_speed=0.9, voice_catalog=KOKORO_VOICES, current_voice="af_heart")
    state = {"idx": 0, "paused": False, "speed": 0.9}

    def show_idx(i):
        state["idx"] = max(0, min(len(DEMO_SENTENCES) - 1, i))
        txt, dur = DEMO_SENTENCES[state["idx"]]
        hud.set_sentence(txt, dur, state["idx"], len(DEMO_SENTENCES))

    def on_pause():
        state["paused"] = not state["paused"]
        hud.set_paused(state["paused"])

    def on_speed(delta):
        state["speed"] = round(max(0.5, min(3.0, state["speed"] + delta)), 2)
        hud.set_speed(state["speed"])

    hud.pause_clicked.connect(on_pause)
    hud.prev_clicked.connect(lambda: show_idx(state["idx"] - 1))
    hud.next_clicked.connect(lambda: show_idx(state["idx"] + 1))
    hud.speed_delta_requested.connect(on_speed)
    hud.stop_clicked.connect(app.quit)

    hud.show_near_cursor("Starting...", speed=state["speed"])
    QTimer.singleShot(400, lambda: show_idx(0))
    QTimer.singleShot(2800, lambda: show_idx(1))
    QTimer.singleShot(7600, lambda: show_idx(2))
    QTimer.singleShot(11000, hud.fade_and_hide)
    QTimer.singleShot(11400, app.quit)

    sys.exit(app.exec())

if __name__ == "__main__":
    main()
