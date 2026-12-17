"""Design tokens and the Qt stylesheet built from them.

Every colour in the GUI comes from a Theme. Widgets never hard-code colours, so
switching dark ↔ light is a matter of swapping the Theme object.
"""

from dataclasses import dataclass

from PySide6.QtGui import QColor


@dataclass(frozen=True)
class Theme:
    name: str
    background: str  # window background
    surface: str  # cards, canvas
    surface_alt: str  # inputs, hover
    border: str
    text: str
    text_muted: str
    grid_minor: str
    grid_major: str
    axis: str
    accent: str  # pen tip, primary buttons, workspace
    arm_left: str  # motor 1 arm
    arm_right: str  # motor 2 arm
    ink: str  # drawn trail
    danger: str
    success: str

    def color(self, token: str, alpha: float = 1.0) -> QColor:
        """QColor for a token name, with optional alpha in 0..1."""
        color = QColor(getattr(self, token))
        color.setAlphaF(alpha)
        return color


DARK = Theme(
    name="dark",
    background="#0d0f14",
    surface="#151821",
    surface_alt="#1d212c",
    border="#272c39",
    text="#e7e9f0",
    text_muted="#8a92a6",
    grid_minor="#1a1e28",
    grid_major="#232836",
    axis="#3a4254",
    accent="#8b9dff",
    arm_left="#4fd1c5",
    arm_right="#f6ad55",
    ink="#e7e9f0",
    danger="#ff6b6b",
    success="#4ade80",
)

LIGHT = Theme(
    name="light",
    background="#eef0f5",
    surface="#ffffff",
    surface_alt="#f3f4f8",
    border="#dde1ea",
    text="#1b2030",
    text_muted="#6b7385",
    grid_minor="#f0f2f6",
    grid_major="#e2e6ee",
    axis="#b8bfcc",
    accent="#4c63e6",
    arm_left="#0f9f94",
    arm_right="#dd7a12",
    ink="#1b2030",
    danger="#e03e3e",
    success="#1f9d55",
)

THEMES: dict[str, Theme] = {theme.name: theme for theme in (DARK, LIGHT)}


def build_stylesheet(t: Theme) -> str:
    """Application-wide Qt stylesheet (QSS) for theme t."""
    return f"""
    * {{
        font-family: "Segoe UI", "Inter", "Noto Sans", "DejaVu Sans", sans-serif;
        font-size: 10pt;
        color: {t.text};
    }}
    QMainWindow, #Root {{ background: {t.background}; }}
    QToolTip {{
        background: {t.surface_alt}; color: {t.text};
        border: 1px solid {t.border}; border-radius: 6px; padding: 4px 8px;
    }}

    /* Sidebar cards */
    #Card {{
        background: {t.surface};
        border: 1px solid {t.border};
        border-radius: 14px;
    }}
    #CardTitle {{
        color: {t.text_muted};
        font-size: 8pt; font-weight: 600; letter-spacing: 1px;
    }}
    #AppTitle {{ font-size: 15pt; font-weight: 700; }}
    #AppSubtitle {{ color: {t.text_muted}; font-size: 9pt; }}
    #Muted {{ color: {t.text_muted}; }}
    #Mono {{ font-family: "Cascadia Mono", "Consolas", "DejaVu Sans Mono", monospace; color: {t.text_muted}; }}
    #ErrorText {{ color: {t.danger}; font-size: 9pt; }}

    /* Buttons */
    QPushButton {{
        background: {t.surface_alt};
        border: 1px solid {t.border};
        border-radius: 9px;
        padding: 7px 14px;
        font-weight: 600;
    }}
    QPushButton:hover {{ border-color: {t.accent}; }}
    QPushButton:pressed {{ background: {t.border}; }}
    QPushButton:disabled {{ color: {t.text_muted}; }}
    QPushButton#Primary {{
        background: {t.accent}; border-color: {t.accent}; color: {t.surface};
    }}
    QPushButton#Primary:hover {{ background: {t.text}; border-color: {t.text}; }}
    QPushButton#Danger {{ color: {t.danger}; }}
    QPushButton#Danger:hover {{ border-color: {t.danger}; }}
    QPushButton#Icon {{ padding: 5px 9px; border-radius: 8px; }}

    QPushButton#Segment {{
        padding: 5px 0px; border-radius: 7px; min-width: 38px;
        color: {t.text_muted}; font-weight: 600;
    }}
    QPushButton#Segment:checked {{
        background: {t.accent}; border-color: {t.accent}; color: {t.surface};
    }}

    /* Slider */
    QSlider::groove:horizontal {{ height: 4px; background: {t.border}; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ background: {t.accent}; border-radius: 2px; }}
    QSlider::handle:horizontal {{
        background: {t.surface}; border: 2px solid {t.accent};
        width: 12px; height: 12px; margin: -6px 0; border-radius: 8px;
    }}
    QSlider::handle:horizontal:hover {{ background: {t.accent}; }}

    /* Number inputs */
    QDoubleSpinBox {{
        background: {t.surface_alt};
        border: 1px solid {t.border};
        border-radius: 8px;
        padding: 5px 8px;
        selection-background-color: {t.accent};
    }}
    QDoubleSpinBox:focus {{ border-color: {t.accent}; }}
    QDoubleSpinBox[invalid="true"] {{ border-color: {t.danger}; }}
    QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0px; border: none; }}

    /* Drop-down (link picker) */
    QComboBox {{
        background: {t.surface_alt};
        border: 1px solid {t.border};
        border-radius: 8px;
        padding: 5px 8px;
    }}
    QComboBox:hover, QComboBox:focus {{ border-color: {t.accent}; }}
    QComboBox:disabled {{ color: {t.text_muted}; }}
    QComboBox::drop-down {{ border: none; width: 18px; }}
    QComboBox QAbstractItemView {{
        background: {t.surface};
        border: 1px solid {t.border};
        selection-background-color: {t.accent};
        outline: none;
    }}

    /* Status bar */
    QStatusBar {{
        background: {t.background};
        color: {t.text_muted};
        border-top: 1px solid {t.border};
    }}
    QStatusBar QLabel {{ color: {t.text_muted}; padding: 0 8px; }}
    QStatusBar::item {{ border: none; }}

    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
    QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {t.border}; border-radius: 3px; min-height: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    """
