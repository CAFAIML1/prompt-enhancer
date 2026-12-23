"""Modern dark and light QSS themes for Prompt Enhancer."""

DARK_QSS = """
QWidget {
    background-color: #0f1117;
    color: #e6eaf2;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}

QMainWindow, QDialog {
    background-color: #0f1117;
}

QLabel {
    background: transparent;
}

QLabel#appTitle {
    font-size: 16px;
    font-weight: 700;
    color: #f3f6fc;
    letter-spacing: 0.2px;
}

QLabel#sectionLabel {
    font-size: 12px;
    font-weight: 600;
    color: #9aa4ba;
}

QLabel#mutedLabel {
    font-size: 12px;
    color: #8b95ab;
}

QLabel#statusLabel {
    font-size: 12px;
    color: #8b95ab;
}

QLabel#statusLabel[state="error"] {
    color: #ff6b7a;
}

QLabel#statusLabel[state="success"] {
    color: #4cd495;
}

QLabel#statusLabel[state="busy"] {
    color: #7ea3ff;
}

QFrame#warningBanner {
    background-color: #2c1c20;
    border: 1px solid #6a303a;
    border-radius: 8px;
}

QLabel#warningText {
    color: #ffb0b8;
    font-size: 12px;
}

QPlainTextEdit, QLineEdit, QSpinBox, QDoubleSpinBox {
    background-color: #171b24;
    color: #e6eaf2;
    border: 1px solid #262c3a;
    border-radius: 8px;
    padding: 8px 10px;
    selection-background-color: #3659b8;
    selection-color: #ffffff;
}

QPlainTextEdit {
    font-size: 13px;
    line-height: 1.45;
}

QPlainTextEdit:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border: 1px solid #4c7dff;
    background-color: #191e28;
}

QComboBox {
    background-color: #171b24;
    color: #e6eaf2;
    border: 1px solid #262c3a;
    border-radius: 8px;
    padding: 5px 10px;
    min-height: 20px;
}

QComboBox:hover {
    border-color: #3b465c;
}

QComboBox::drop-down {
    border: none;
    width: 22px;
}

QComboBox QAbstractItemView {
    background-color: #171b24;
    color: #e6eaf2;
    border: 1px solid #2e3648;
    border-radius: 6px;
    selection-background-color: #2a3b68;
    selection-color: #ffffff;
    outline: none;
}

QPushButton {
    background-color: #1c222e;
    color: #e6eaf2;
    border: 1px solid #2b3344;
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #252c3c;
    border-color: #3b465c;
}

QPushButton:pressed {
    background-color: #181d27;
}

QPushButton:disabled {
    color: #5c6578;
    background-color: #141820;
    border-color: #202633;
}

QPushButton#primaryButton {
    background-color: #4c7dff;
    color: #ffffff;
    border: 1px solid #4c7dff;
    font-weight: 600;
    padding: 7px 16px;
}

QPushButton#primaryButton:hover {
    background-color: #3b6cf5;
    border-color: #3b6cf5;
}

QPushButton#primaryButton:pressed {
    background-color: #2d5be0;
}

QPushButton#primaryButton:disabled {
    background-color: #2c3f73;
    border-color: #2c3f73;
    color: #b4c2e3;
}

QPushButton#pillButton {
    background-color: #182033;
    color: #9bb7ff;
    border: 1px solid #2a3a61;
    border-radius: 13px;
    padding: 4px 12px;
    font-size: 12px;
    font-weight: 600;
}

QPushButton#pillButton:hover {
    background-color: #1f2b47;
    border-color: #4c7dff;
    color: #c2d4ff;
}

QPushButton#ghostButton {
    background-color: transparent;
    border: 1px solid transparent;
    color: #8b95ab;
    padding: 3px 8px;
    font-size: 12px;
}

QPushButton#ghostButton:hover {
    background-color: #1c222e;
    color: #e6eaf2;
}

QSplitter::handle {
    background-color: transparent;
    height: 8px;
}

QSplitter::handle:hover {
    background-color: #262c3a;
    border-radius: 3px;
}

QTabWidget::pane {
    border: 1px solid #262c3a;
    border-radius: 8px;
    background-color: #131720;
    top: -1px;
    padding: 12px;
}

QTabBar::tab {
    background-color: transparent;
    color: #8b95ab;
    padding: 8px 16px;
    margin-right: 4px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #131720;
    color: #e6eaf2;
    border: 1px solid #262c3a;
    border-bottom: 1px solid #131720;
}

QTabBar::tab:hover:!selected {
    color: #c5cde0;
}

QCheckBox {
    spacing: 8px;
    background: transparent;
}

QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 4px 2px;
}

QScrollBar::handle:vertical {
    background: #2c3445;
    border-radius: 4px;
    min-height: 24px;
}

QScrollBar::handle:vertical:hover {
    background: #3d485f;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QMenu {
    background-color: #171b24;
    color: #e6eaf2;
    border: 1px solid #2b3344;
    border-radius: 8px;
    padding: 6px;
}

QMenu::item {
    padding: 6px 20px;
    border-radius: 5px;
}

QMenu::item:selected {
    background-color: #2a3b68;
}

QMenu::separator {
    height: 1px;
    background-color: #262c3a;
    margin: 4px 8px;
}

QProgressBar#progressBar {
    background-color: #171b24;
    border: none;
    border-radius: 2px;
    max-height: 3px;
}

QProgressBar#progressBar::chunk {
    background-color: #4c7dff;
    border-radius: 2px;
}
"""

LIGHT_QSS = """
QWidget {
    background-color: #f4f6fa;
    color: #1a2030;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}

QMainWindow, QDialog {
    background-color: #f4f6fa;
}

QLabel {
    background: transparent;
}

QLabel#appTitle {
    font-size: 16px;
    font-weight: 700;
    color: #111827;
}

QLabel#sectionLabel {
    font-size: 12px;
    font-weight: 600;
    color: #4b5568;
}

QLabel#mutedLabel, QLabel#statusLabel {
    font-size: 12px;
    color: #5d677a;
}

QLabel#statusLabel[state="error"] {
    color: #c81e3a;
}

QLabel#statusLabel[state="success"] {
    color: #0e8a56;
}

QLabel#statusLabel[state="busy"] {
    color: #2557d6;
}

QFrame#warningBanner {
    background-color: #fdecef;
    border: 1px solid #f2b4bf;
    border-radius: 8px;
}

QLabel#warningText {
    color: #8f1d2e;
    font-size: 12px;
}

QPlainTextEdit, QLineEdit, QSpinBox, QDoubleSpinBox {
    background-color: #ffffff;
    color: #1a2030;
    border: 1px solid #d5dbe6;
    border-radius: 8px;
    padding: 8px 10px;
    selection-background-color: #cfe0ff;
    selection-color: #111827;
}

QPlainTextEdit {
    font-size: 13px;
}

QPlainTextEdit:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border: 1px solid #3b6cff;
}

QComboBox {
    background-color: #ffffff;
    color: #1a2030;
    border: 1px solid #d5dbe6;
    border-radius: 8px;
    padding: 5px 10px;
    min-height: 20px;
}

QComboBox:hover {
    border-color: #aeb8cc;
}

QComboBox::drop-down {
    border: none;
    width: 22px;
}

QComboBox QAbstractItemView {
    background-color: #ffffff;
    color: #1a2030;
    border: 1px solid #d5dbe6;
    selection-background-color: #e6eeff;
    selection-color: #1a2030;
    outline: none;
}

QPushButton {
    background-color: #ffffff;
    color: #1a2030;
    border: 1px solid #d5dbe6;
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #eef2f9;
    border-color: #bcc6d8;
}

QPushButton:pressed {
    background-color: #e3e8f2;
}

QPushButton:disabled {
    color: #9aa4b6;
    background-color: #eef1f6;
}

QPushButton#primaryButton {
    background-color: #3b6cff;
    color: #ffffff;
    border: 1px solid #3b6cff;
    font-weight: 600;
    padding: 7px 16px;
}

QPushButton#primaryButton:hover {
    background-color: #2f5be0;
    border-color: #2f5be0;
}

QPushButton#primaryButton:disabled {
    background-color: #9cb4f8;
    border-color: #9cb4f8;
}

QPushButton#pillButton {
    background-color: #e8efff;
    color: #2450cc;
    border: 1px solid #c6d6ff;
    border-radius: 13px;
    padding: 4px 12px;
    font-size: 12px;
    font-weight: 600;
}

QPushButton#pillButton:hover {
    background-color: #dae6ff;
    border-color: #88aaff;
}

QPushButton#ghostButton {
    background-color: transparent;
    border: 1px solid transparent;
    color: #5d677a;
    padding: 3px 8px;
    font-size: 12px;
}

QPushButton#ghostButton:hover {
    background-color: #e7ecf5;
    color: #1a2030;
}

QSplitter::handle {
    background-color: transparent;
    height: 8px;
}

QSplitter::handle:hover {
    background-color: #dce2ee;
    border-radius: 3px;
}

QTabWidget::pane {
    border: 1px solid #d5dbe6;
    border-radius: 8px;
    background-color: #ffffff;
    top: -1px;
    padding: 12px;
}

QTabBar::tab {
    background-color: transparent;
    color: #5d677a;
    padding: 8px 16px;
    margin-right: 4px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #ffffff;
    color: #1a2030;
    border: 1px solid #d5dbe6;
    border-bottom: 1px solid #ffffff;
}

QCheckBox {
    spacing: 8px;
    background: transparent;
}

QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 4px 2px;
}

QScrollBar::handle:vertical {
    background: #c8d0df;
    border-radius: 4px;
    min-height: 24px;
}

QScrollBar::handle:vertical:hover {
    background: #aeb8cc;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QMenu {
    background-color: #ffffff;
    color: #1a2030;
    border: 1px solid #d5dbe6;
    border-radius: 8px;
    padding: 6px;
}

QMenu::item {
    padding: 6px 20px;
    border-radius: 5px;
}

QMenu::item:selected {
    background-color: #e8efff;
}

QMenu::separator {
    height: 1px;
    background-color: #e5e9f2;
    margin: 4px 8px;
}

QProgressBar#progressBar {
    background-color: #e3e8f2;
    border: none;
    border-radius: 2px;
    max-height: 3px;
}

QProgressBar#progressBar::chunk {
    background-color: #3b6cff;
    border-radius: 2px;
}
"""


def get_stylesheet(theme: str) -> str:
    return LIGHT_QSS if theme == "light" else DARK_QSS
