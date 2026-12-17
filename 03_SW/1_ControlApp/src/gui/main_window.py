"""MainWindow: lays out canvas + sidebar + status bar and wires the views together."""

import math
from pathlib import Path

from PySide6.QtCore import QByteArray, QSettings
from PySide6.QtGui import QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QFileDialog, QHBoxLayout, QLabel, QMainWindow, QWidget

from ..config import Config
from ..mechanics.robot import Point
from .canvas.robot_canvas import RobotCanvas
from .recording import SPEEDS, MotionRecorder
from .sidebar import Sidebar
from .smoothing import PenSmoother
from .theme import THEMES, Theme, build_stylesheet
from .view_model import Pose, RobotViewModel

HINT = "Drag: move pen  ·  Right-drag / Space+drag: pan  ·  Wheel: zoom  ·  F: fit  ·  R: record  ·  P: play"
DEFAULT_RECORDING_DIR: Path = Path(__file__).resolve().parents[2] / "recordings"
FILE_FILTER = "Robot motion (*.motion.json);;JSON (*.json)"


class MainWindow(QMainWindow):
    def __init__(
        self,
        config: Config,
        view_model: RobotViewModel,
        smoother: PenSmoother,
        recorder: MotionRecorder,
        settings: QSettings,
    ) -> None:
        super().__init__()
        self.config = config
        self.vm = view_model
        self.smoother = smoother
        self.recorder = recorder
        self.settings = settings
        self._restore_motion_settings()
        theme_name = str(settings.value("theme", config.app.theme))
        self.theme: Theme = THEMES.get(theme_name, THEMES[config.app.theme])

        self.setWindowTitle(config.app.title)
        self.resize(config.app.width, config.app.height)
        self.setMinimumSize(640, 440)  # fits a 800x480 Raspberry Pi display

        root = QWidget()
        root.setObjectName("Root")
        layout = QHBoxLayout(root)
        layout.setContentsMargins(14, 14, 14, 10)
        layout.setSpacing(14)
        self.canvas = RobotCanvas(view_model, self.theme, smoother)
        self.sidebar = Sidebar(view_model, recorder, smoother, self.theme)
        layout.addWidget(self.canvas, 1)
        layout.addWidget(self.sidebar)
        self.setCentralWidget(root)

        self._build_status_bar()
        self._wire()
        self._build_shortcuts()
        self.apply_theme(self.theme)

        geometry = settings.value("geometry")
        if isinstance(geometry, QByteArray):
            self.restoreGeometry(geometry)
        self.canvas.setFocus()

    # ------------------------------------------------------------- building
    def _build_status_bar(self) -> None:
        bar = self.statusBar()
        bar.setSizeGripEnabled(False)
        self.pen_status = QLabel()
        self.motor_status = QLabel()
        self.cursor_status = QLabel()
        self.zoom_status = QLabel()
        for label in (self.pen_status, self.motor_status, self.cursor_status):
            bar.addWidget(label)
        bar.addPermanentWidget(QLabel(HINT))
        bar.addPermanentWidget(self.zoom_status)

    def _wire(self) -> None:
        self.vm.poseChanged.connect(self._on_pose_changed)
        self.canvas.hoverChanged.connect(self._on_hover)
        self.canvas.viewChanged.connect(self._on_view_changed)
        self.sidebar.fitRequested.connect(self.canvas.fit_view)
        self.sidebar.layerToggled.connect(self.canvas.set_layer_visible)
        self.sidebar.themeToggleRequested.connect(self.toggle_theme)
        self.sidebar.recordToggleRequested.connect(self.toggle_recording)
        self.sidebar.playToggleRequested.connect(self.toggle_playback)
        self.sidebar.openRequested.connect(self.open_recording)
        self.sidebar.saveRequested.connect(self.save_recording)
        self.recorder.takeChanged.connect(lambda: self.canvas.set_ghost(self.recorder.samples))
        self.recorder.stateChanged.connect(
            lambda state: self.canvas.set_motion_status(state, 0.0, self.recorder.duration)
        )
        self.recorder.progressChanged.connect(
            lambda position, duration: self.canvas.set_motion_status(self.recorder.state, position, duration)
        )
        self._on_pose_changed(self.vm.pose)
        self._on_hover(None)

    def _build_shortcuts(self) -> None:
        shortcuts = {
            "F": self.canvas.fit_view,
            "I": lambda: self.vm.set_ink(not self.vm.ink),
            "Ctrl+E": self.vm.clear_trail,
            "Ctrl+T": self.toggle_theme,
            "R": self.toggle_recording,
            "P": self.toggle_playback,
            "Ctrl+O": self.open_recording,
            "Ctrl+S": self.save_recording,
            "Ctrl+Q": self.close,
        }
        for keys, action in shortcuts.items():
            QShortcut(QKeySequence(keys), self, activated=action)

    # ---------------------------------------------------------------- motion
    def toggle_recording(self) -> None:
        if self.recorder.state.value == "playing":
            return
        self.recorder.toggle_recording()

    def toggle_playback(self) -> None:
        if self.recorder.state.value == "recording":
            return
        self.smoother.cancel()  # a gliding pen would count as "user takes over"
        self.recorder.toggle_play()

    def save_recording(self) -> None:
        if not self.recorder.has_take or self.recorder.state.value != "idle":
            return
        folder = Path(str(self.settings.value("recording_dir", DEFAULT_RECORDING_DIR)))
        folder.mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(
            self, "Save recording", str(folder / "take.motion.json"), FILE_FILTER
        )
        if not path:
            return
        try:
            self.recorder.save(path)
        except OSError as ex:
            self.statusBar().showMessage(f"Saving failed: {ex}", 6000)
            return
        self.settings.setValue("recording_dir", str(Path(path).parent))
        self.statusBar().showMessage(f"Recording saved to {path}", 4000)

    def open_recording(self) -> None:
        if self.recorder.state.value != "idle":
            return
        folder = str(self.settings.value("recording_dir", DEFAULT_RECORDING_DIR))
        path, _ = QFileDialog.getOpenFileName(self, "Open recording", folder, FILE_FILTER)
        if not path:
            return
        try:
            warnings = self.recorder.load(path)
        except ValueError as ex:
            self.statusBar().showMessage(f"Could not open recording: {ex}", 6000)
            return
        self.settings.setValue("recording_dir", str(Path(path).parent))
        message = f"Loaded {Path(path).name} ({self.recorder.duration:.1f} s)"
        self.statusBar().showMessage("  ·  ".join([message, *warnings]), 6000)

    def _restore_motion_settings(self) -> None:
        def number(key: str, default: float) -> float:
            try:
                return float(self.settings.value(key, default))  # type: ignore[arg-type]
            except (TypeError, ValueError):
                return default

        self.smoother.set_smoothing(number("smoothing", 0.3))
        speed = number("replay_speed", 1.0)
        self.recorder.set_speed(speed if speed in SPEEDS else 1.0)
        self.recorder.set_loop(str(self.settings.value("replay_loop", "false")).lower() == "true")

    # --------------------------------------------------------------- theming
    def toggle_theme(self) -> None:
        self.apply_theme(THEMES["light" if self.theme.name == "dark" else "dark"])

    def apply_theme(self, theme: Theme) -> None:
        self.theme = theme
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(build_stylesheet(theme))
        self.canvas.set_theme(theme)
        self.sidebar.set_theme(theme)
        self.settings.setValue("theme", theme.name)

    # ---------------------------------------------------------------- status
    def _on_pose_changed(self, pose: Pose) -> None:
        x, y = pose.end_point
        self.pen_status.setText(f"Pen  {x:.1f}, {y:.1f} mm")
        a1, a2 = (math.degrees(a) for a in pose.motor_angles)
        self.motor_status.setText(f"φ1 {a1:.2f}°   φ3 {a2:.2f}°")

    def _on_view_changed(self, scale: float) -> None:
        """Zoom in % of real size: 100 % = 1 mm of robot is 1 mm on the monitor."""
        px_per_mm = self.logicalDpiX() / 25.4
        self.zoom_status.setText(f"Zoom {scale / px_per_mm * 100:.0f} %")

    def _on_hover(self, point: Point | None) -> None:
        self.cursor_status.setText("" if point is None else f"Cursor  {point[0]:.1f}, {point[1]:.1f} mm")

    def closeEvent(self, event: QCloseEvent) -> None:
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("smoothing", self.smoother.smoothing)
        self.settings.setValue("replay_speed", self.recorder.speed)
        self.settings.setValue("replay_loop", self.recorder.loop)
        self.recorder.stop()
        if self.vm.link.is_connected:
            self.vm.disconnect_link()
        super().closeEvent(event)
