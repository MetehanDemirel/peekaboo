"""Neutral dark stylesheet and the few colors the overlay shares with it."""

ACCENT = "#4c8dff"
LOCK = "#ef4444"
WARN = "#f59e0b"
TEXT = "#e5e5e5"
MUTED = "#8b8b8b"

STYLE = f"""
* {{ font-family: 'Segoe UI', sans-serif; font-size: 10pt; }}
QMainWindow, QWidget {{ background: #141414; color: {TEXT}; }}
QLabel, QCheckBox {{ background: transparent; }}
QLabel#Title {{ font-size: 11pt; font-weight: 600; padding: 0 12px; }}
QFrame#HeaderBar {{ background: #1a1a1a; border-bottom: 1px solid #262626; }}
QLabel#Dim {{ color: {MUTED}; }}
QLabel#Value {{ font-family: Consolas, monospace; }}

QTabWidget::pane {{ border: none; border-top: 1px solid #262626; }}
QTabBar::tab {{ background: transparent; color: {MUTED}; padding: 8px 12px; border: none;
               border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QTabBar::tab:hover:!selected {{ color: {TEXT}; }}

QGroupBox {{ border: 1px solid #262626; border-radius: 6px; margin-top: 18px; padding: 10px 8px 8px 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 4px; padding: 0 4px; color: {MUTED}; }}

QPushButton {{ background: #222; color: {TEXT}; border: 1px solid #2e2e2e; border-radius: 6px;
              padding: 6px 10px; }}
QPushButton:hover {{ background: #2a2a2a; }}
QPushButton:pressed {{ background: #333; }}
QPushButton:checked {{ background: {ACCENT}; border-color: {ACCENT}; color: white; }}
QPushButton:disabled {{ color: #555; }}
QPushButton#Pad {{ min-width: 42px; min-height: 36px; padding: 0; }}
QPushButton#Big {{ min-height: 34px; font-weight: 600; }}
QPushButton#Danger:checked {{ background: {LOCK}; border-color: {LOCK}; }}
QPushButton#Connect[online="true"] {{ background: {ACCENT}; border-color: {ACCENT}; color: white; }}

QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit, QKeySequenceEdit {{
    background: #1c1c1c; color: {TEXT}; border: 1px solid #2e2e2e; border-radius: 5px; padding: 4px;
    selection-background-color: {ACCENT}; }}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{ background: #1c1c1c; color: {TEXT}; border: 1px solid #2e2e2e;
    selection-background-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 18px; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid #444; border-radius: 3px; background: #1c1c1c; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}

QSlider::groove:horizontal {{ height: 4px; background: #2e2e2e; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 12px; margin: -5px 0; border-radius: 6px; }}

QPlainTextEdit#Log {{ background: #111; color: {MUTED}; border: none; border-top: 1px solid #262626;
    font-family: Consolas, monospace; font-size: 9pt; }}
QScrollBar:vertical {{ background: transparent; width: 8px; }}
QScrollBar::handle:vertical {{ background: #333; min-height: 20px; border-radius: 4px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
QSplitter::handle {{ background: #262626; }}
QScrollArea {{ border: none; }}
"""
