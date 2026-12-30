"""Shared visual style. Change colors/fonts here, not in the data layer."""

from PyQt5.QtGui import QFontDatabase, QFont
from pathlib import Path


def setup_theme(app):
    fonts = Path(__file__).resolve().parents[1] / "assets/fonts"
    for file in ("NotoSans-Regular.ttf", "NotoSans-Bold.ttf"):
        QFontDatabase.addApplicationFont(str(fonts / file))
    app.setFont(QFont("Noto Sans", 10))
    app.setStyle("Fusion")
    app.setStyleSheet("""
        QMainWindow, QWidget#root { background:#F3F6F7; color:#18303F; }
        QFrame#toolbar { background:white; border-bottom:1px solid #DCE3E7; }
        QPushButton { background:white; border:1px solid #CED9DF; border-radius:6px;
            color:#18303F; padding:7px 14px; font-weight:600; }
        QPushButton:hover { background:#EFF5F5; }
        QPushButton:pressed { background:#DCEDEC; }
        QPushButton#primary { background:#176C74; color:white; border:1px solid #176C74; }
        QPushButton#primary:hover { background:#125960; }
        QPushButton:disabled, QPushButton#primary:disabled { color:#A8B3BA; background:#EFF2F3; border-color:#E0E6E9; }
        QFrame#paper { background:#FFFBF8; border:1px solid #D9E0E4; border-radius:8px; }
        QLabel#file { font-weight:600; font-size:13px; color:#18303F; }
        QLabel#muted { color:#607483; font-size:11px; }
        QLabel#section { font-weight:700; font-size:15px; color:#18303F; }
        QLabel#event { color:#176C74; font-weight:600; }
        QStatusBar { background:#FAFBFC; color:#607483; border-top:1px solid #DCE3E7; }
        QScrollBar:vertical { background:#F4F1EE; width:10px; border:0; margin:0; }
        QScrollBar::handle:vertical { background:#BAC7CC; min-height:28px; border-radius:4px; margin:1px; }
        QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
        QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:transparent;}
    """)
