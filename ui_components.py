import json
import os
from PyQt6.QtWidgets import QPushButton, QFrame, QLabel, QLineEdit
from PyQt6.QtCore import Qt, pyqtSignal
import app_paths

PREFERENCES_FILE = app_paths.get_preferences_path()

LIGHT_STYLE_SHEET = """
QMainWindow {
    background-color: #F8FAFC;
}

QWidget {
    background-color: #F8FAFC;
    color: #0F172A;
    font-family: 'Segoe UI', sans-serif;
    font-size: 10pt;
}

QDialog {
    background-color: #F8FAFC;
    color: #0F172A;
}

QFrame#Card {
    background-color: #FFFFFF;
    border-radius: 8px;
    border: 1px solid #CBD5E1;
}

QFrame#Card:hover {
    background-color: #F1F5F9;
    border: 1px solid #0EA5E9;
}

QLabel {
    background-color: transparent;
    color: #0F172A;
}

QLabel#Secondary {
    color: #475569;
}

QLabel#Title {
    font-size: 18pt;
    font-weight: bold;
    color: #0F172A;
}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 4px;
    padding: 6px 8px;
    color: #0F172A;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus {
    border: 1px solid #0EA5E9;
}

QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QDateEdit:disabled {
    background-color: #E2E8F0;
    color: #94A3B8;
    border: 1px solid #CBD5E1;
}

QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #CBD5E1;
    selection-background-color: #E0F2FE;
    selection-color: #0369A1;
}

QCheckBox, QRadioButton {
    background-color: transparent;
    color: #0F172A;
}

QCheckBox:disabled, QRadioButton:disabled {
    color: #94A3B8;
}

QPushButton {
    background-color: #0EA5E9;
    color: #FFFFFF;
    border-radius: 4px;
    padding: 10px 20px;
    font-weight: bold;
    border: none;
}

QPushButton:hover {
    background-color: #0284C7;
}

QPushButton:pressed {
    background-color: #0369A1;
}

QPushButton:disabled {
    background-color: #CBD5E1;
    color: #64748B;
}

QPushButton#Secondary {
    background-color: #64748B;
    color: #FFFFFF;
}

QPushButton#Secondary:hover {
    background-color: #475569;
}

QPushButton#Alert {
    background-color: #F59E0B;
    color: #FFFFFF;
}

QPushButton#Alert:hover {
    background-color: #D97706;
}

QPushButton#TableAction {
    background-color: #64748B;
    color: #FFFFFF;
    padding: 4px 8px;
    font-weight: normal;
    font-size: 9pt;
}

QPushButton#TableAction:hover {
    background-color: #475569;
}

QTableWidget {
    background-color: #FFFFFF;
    alternate-background-color: #F8FAFC;
    color: #0F172A;
    gridline-color: #E2E8F0;
    border: 1px solid #CBD5E1;
    selection-background-color: #E0F2FE;
    selection-color: #0369A1;
    outline: none;
}

QTableWidget::item:selected {
    background-color: #E0F2FE;
    color: #0369A1;
    font-weight: bold;
}

QHeaderView::section {
    background-color: #E2E8F0;
    color: #334155;
    padding: 6px;
    border: 1px solid #CBD5E1;
    font-weight: bold;
}

QTabWidget::pane {
    border: 1px solid #CBD5E1;
    background-color: #FFFFFF;
    border-radius: 4px;
}

QTabBar::tab {
    background-color: #E2E8F0;
    color: #475569;
    padding: 10px 20px;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
    margin-right: 2px;
    border: 1px solid #CBD5E1;
}

QTabBar::tab:selected {
    background-color: #FFFFFF;
    color: #0284C7;
    border-bottom: 2px solid #0EA5E9;
    font-weight: bold;
}

QTabBar::tab:hover {
    color: #0F172A;
}
"""

DARK_STYLE_SHEET = """
QMainWindow {
    background-color: #1E293B;
}

QWidget {
    background-color: #1E293B;
    color: #F8FAFC;
    font-family: 'Segoe UI', sans-serif;
    font-size: 10pt;
}

QDialog {
    background-color: #1E293B;
    color: #F8FAFC;
}

QFrame#Card {
    background-color: #334155;
    border-radius: 8px;
    border: 1px solid #475569;
}

QFrame#Card:hover {
    background-color: #3D4D63;
    border: 1px solid #0EA5E9;
}

QLabel {
    background-color: transparent;
    color: #F8FAFC;
}

QLabel#Secondary {
    color: #94A3B8;
}

QLabel#Title {
    font-size: 18pt;
    font-weight: bold;
    color: #F8FAFC;
}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit {
    background-color: #0F172A;
    border: 1px solid #334155;
    border-radius: 4px;
    padding: 6px 8px;
    color: #F8FAFC;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus {
    border: 1px solid #0EA5E9;
}

QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QDateEdit:disabled {
    background-color: #1E293B;
    color: #64748B;
    border: 1px solid #334155;
}

QComboBox QAbstractItemView {
    background-color: #0F172A;
    color: #F8FAFC;
    border: 1px solid #334155;
    selection-background-color: #334155;
    selection-color: #0EA5E9;
}

QCheckBox, QRadioButton {
    background-color: transparent;
    color: #F8FAFC;
}

QCheckBox:disabled, QRadioButton:disabled {
    color: #64748B;
}

QPushButton {
    background-color: #0EA5E9;
    color: white;
    border-radius: 4px;
    padding: 10px 20px;
    font-weight: bold;
    border: none;
}

QPushButton:hover {
    background-color: #0284C7;
}

QPushButton:pressed {
    background-color: #0369A1;
}

QPushButton:disabled {
    background-color: #334155;
    color: #64748B;
}

QPushButton#Secondary {
    background-color: #475569;
}

QPushButton#Secondary:hover {
    background-color: #64748B;
}

QPushButton#Alert {
    background-color: #F59E0B;
}

QPushButton#Alert:hover {
    background-color: #D97706;
}

QPushButton#TableAction {
    background-color: #475569;
    padding: 4px 8px;
    font-weight: normal;
    font-size: 9pt;
}

QPushButton#TableAction:hover {
    background-color: #64748B;
}

QTableWidget {
    background-color: #1E293B;
    alternate-background-color: #0F172A;
    color: #F8FAFC;
    gridline-color: #334155;
    border: none;
    selection-background-color: #334155;
    selection-color: #0EA5E9;
    outline: none;
}

QTableWidget::item:selected {
    background-color: #334155;
    color: #0EA5E9;
    font-weight: bold;
}

QHeaderView::section {
    background-color: #334155;
    color: #94A3B8;
    padding: 5px;
    border: 1px solid #1E293B;
}

QTabWidget::pane {
    border: 1px solid #334155;
    background-color: #1E293B;
    border-radius: 4px;
}

QTabBar::tab {
    background-color: #0F172A;
    color: #94A3B8;
    padding: 10px 20px;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
    margin-right: 2px;
}

QTabBar::tab:selected {
    background-color: #1E293B;
    color: #0EA5E9;
    border-bottom: 2px solid #0EA5E9;
    font-weight: bold;
}

QTabBar::tab:hover {
    color: #F8FAFC;
}
"""


def get_preferences_path():
    return PREFERENCES_FILE


def load_preferences():
    path = get_preferences_path()
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
    return {"theme": "light"}


def get_current_theme():
    """Devuelve 'light' (predeterminado si no existe preferencia guardada) o 'dark'."""
    prefs = load_preferences()
    theme = str(prefs.get("theme", "light")).lower().strip()
    return "dark" if theme == "dark" else "light"


def get_style_sheet(theme_mode=None):
    mode = theme_mode if theme_mode in ("light", "dark") else get_current_theme()
    return DARK_STYLE_SHEET if mode == "dark" else LIGHT_STYLE_SHEET


def set_theme_preference(theme_mode):
    """Guarda la preferencia de tema ('light' o 'dark') y actualiza STYLE_SHEET globalmente."""
    global CURRENT_THEME, STYLE_SHEET
    mode = "dark" if str(theme_mode).lower().strip() == "dark" else "light"
    prefs = load_preferences()
    prefs["theme"] = mode
    path = get_preferences_path()
    try:
        parent_dir = os.path.dirname(os.path.abspath(path))
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(prefs, f, indent=4)
    except Exception as e:
        print(f"Error al guardar preferencias de apariencia: {e}")
    CURRENT_THEME = mode
    STYLE_SHEET = get_style_sheet(mode)
    return STYLE_SHEET


CURRENT_THEME = get_current_theme()
STYLE_SHEET = get_style_sheet(CURRENT_THEME)


class Card(QFrame):
    """Contenedor estilizado tipo tarjeta con soporte de clic."""
    clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class PrimaryButton(QPushButton):
    """Botón con el acento primario (Azul cielo)."""
    def __init__(self, text, parent=None):
        super().__init__(text, parent)


class AlertButton(QPushButton):
    """Botón para acciones de alerta o stock bajo (Ámbar)."""
    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setObjectName("Alert")


class SearchField(QLineEdit):
    """Campo de búsqueda estilizado."""
    def __init__(self, placeholder="Buscar...", parent=None):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)


class TableActionButton(QPushButton):
    """Botón pequeño para acciones dentro de celdas de tabla."""
    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setObjectName("TableAction")
