"""Dark theme with a teal accent."""

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

QSS = """
QWidget {
    color: #e8eef3;
    font-size: 13px;
}
QMainWindow, #appRoot {
    background: #14181d;
}
#header {
    background: #14181d;
    border-bottom: 1px solid #2c343c;
}
#titleLabel {
    font-size: 16px;
    font-weight: 600;
    color: #f2f6f8;
}
#sidePanel {
    background: #1b2128;
    border-right: 1px solid #2c343c;
}
#dressPanel {
    background: #1b2128;
    border-left: 1px solid #2c343c;
}
#sectionLabel {
    color: #93a0ac;
    font-size: 11px;
    font-weight: 700;
}
#footerLabel {
    color: #93a0ac;
    font-size: 12px;
}
QLineEdit#searchBox {
    background: #12161b;
    border: 1px solid #3a4450;
    border-radius: 8px;
    padding: 6px 10px;
    selection-background-color: #1aa89a;
}
QLineEdit#searchBox:focus {
    border-color: #1aa89a;
}
QComboBox {
    background: #12161b;
    border: 1px solid #3a4450;
    border-radius: 6px;
    padding: 4px 8px;
    min-height: 22px;
}
QComboBox:hover, QComboBox:focus {
    border-color: #1aa89a;
}
QComboBox QAbstractItemView {
    background: #1b2128;
    color: #e8eef3;
    selection-background-color: #1a3f3c;
    border: 1px solid #3a4450;
}
QPushButton#iconButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
}
QPushButton#iconButton:hover {
    background: #263037;
}
QPushButton#viewButton {
    background: #12161b;
    color: #c5d0d8;
    border: 1px solid #3a4450;
    border-radius: 8px;
    padding: 6px 12px;
}
QPushButton#viewButton:checked {
    background: #1aa89a;
    color: #ffffff;
    border-color: #1aa89a;
}
QPushButton#viewButton:hover {
    border-color: #1aa89a;
}
QPushButton#crumb {
    color: #c5d0d8;
    background: transparent;
    border: none;
    padding: 2px 2px;
    text-align: left;
}
QPushButton#crumb:hover {
    color: #7ee0d2;
}
QLabel#crumbCurrent {
    color: #ffffff;
    font-weight: 600;
}
QLabel#crumbs {
    color: #d5dde4;
    background: transparent;
}
QLabel#crumbs a {
    color: #d5dde4;
    text-decoration: none;
}
QLabel#crumbSep {
    color: #66727c;
}
QTreeWidget {
    background: #1b2128;
    border: none;
    outline: none;
    color: #e8eef3;
}
QTreeWidget::item {
    height: 26px;
    padding: 0 4px;
    border-radius: 4px;
}
QTreeWidget::item:selected {
    background: #1a3f3c;
    color: #f4fffd;
}
QTreeWidget::item:hover:!selected {
    background: #263037;
}
#stage {
    background: #171c21;
    border: 1px solid #2c343c;
    border-radius: 10px;
}
#itemName {
    font-size: 26px;
    font-weight: 700;
    color: #f7fbfd;
}
#tooltipLabel {
    color: #b7c2cc;
    font-size: 13px;
}
#pillInGame, #pillPlanned, #pillSource {
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 12px;
}
#pillInGame {
    background: #143f3b;
    color: #7ee0d2;
}
#pillPlanned {
    background: #3a2e1c;
    color: #e0b56a;
}
#pillSource {
    background: #2a313a;
    color: #c5d0d8;
}
#infoCard {
    background: #1c232b;
    border: 1px solid #313a44;
    border-radius: 8px;
}
#cardTitle {
    color: #93a0ac;
    font-size: 11px;
}
#cardValue {
    color: #e8eef3;
    font-size: 13px;
    font-weight: 600;
}
#cardSub {
    color: #93a0ac;
    font-size: 11px;
}
QPushButton#nav {
    background: transparent;
    color: #e8eef3;
    border: 1px solid #3a4450;
    border-radius: 8px;
    padding: 8px 16px;
    min-width: 96px;
}
QPushButton#nav:hover {
    border-color: #1aa89a;
}
QPushButton#nav:disabled {
    color: #5c6770;
    border-color: #2a3138;
}
#positionLabel {
    color: #93a0ac;
}
#bottomBar {
    background: #14181d;
    border-top: 1px solid #2c343c;
}
QListView#tileView {
    background: #14181d;
    border: none;
    outline: none;
}
QTableView {
    background: #14181d;
    alternate-background-color: #1a2026;
    border: none;
    outline: none;
    selection-background-color: #1a3f3c;
    selection-color: #f4fffd;
}
QHeaderView::section {
    background: #1c2229;
    color: #93a0ac;
    border: none;
    border-bottom: 1px solid #313a44;
    padding: 6px 8px;
    font-size: 12px;
}
QPushButton#scrollButton {
    background: #1c2229;
    border: 1px solid #313a44;
    border-radius: 8px;
    color: #e8eef3;
}
QPushButton#scrollButton:hover {
    border-color: #1aa89a;
}
QPushButton#primary:disabled, QPushButton#saveLook:disabled {
    background: #1e4e4a;
    color: #8aa8a4;
    border: none;
    border-radius: 8px;
    padding: 8px 12px;
}
QToolButton#slotButton {
    background: #12161b;
    border: 1px solid #313a44;
    border-radius: 8px;
    color: #8b97a3;
    padding: 4px;
}
QLabel#comingSoon {
    color: #7ee0d2;
    background: rgba(20, 32, 34, 210);
    border: 1px solid #1aa89a;
    border-radius: 8px;
    padding: 4px 10px;
    font-weight: 600;
}
QLabel#welcomeTitle {
    font-size: 22px;
    font-weight: 700;
}
#welcomeBox {
    background: #1c232b;
    border: 1px solid #313a44;
    border-radius: 12px;
}
QScrollBar:vertical {
    background: #14181d;
    width: 12px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #3a4450;
    min-height: 24px;
    border-radius: 4px;
}
QScrollBar:horizontal {
    background: #14181d;
    height: 12px;
}
QScrollBar::handle:horizontal {
    background: #3a4450;
    min-width: 24px;
    border-radius: 4px;
}
QScrollBar::add-line, QScrollBar::sub-line {
    width: 0;
    height: 0;
}
QMenu {
    background: #1b2128;
    color: #e8eef3;
    border: 1px solid #3a4450;
    padding: 4px;
}
QMenu::item {
    padding: 6px 22px;
    border-radius: 4px;
}
QMenu::item:selected {
    background: #1a3f3c;
}
QMenu::item:disabled {
    color: #66727c;
}
QSplitter::handle {
    background: #2c343c;
}
"""


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor("#14181d"))
    palette.setColor(QPalette.WindowText, QColor("#e8eef3"))
    palette.setColor(QPalette.Base, QColor("#12161b"))
    palette.setColor(QPalette.AlternateBase, QColor("#1a2026"))
    palette.setColor(QPalette.Text, QColor("#e8eef3"))
    palette.setColor(QPalette.Button, QColor("#1c232b"))
    palette.setColor(QPalette.ButtonText, QColor("#e8eef3"))
    palette.setColor(QPalette.Highlight, QColor("#1aa89a"))
    palette.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    palette.setColor(QPalette.ToolTipBase, QColor("#1c232b"))
    palette.setColor(QPalette.ToolTipText, QColor("#e8eef3"))
    palette.setColor(QPalette.PlaceholderText, QColor("#8b97a3"))
    palette.setColor(QPalette.Link, QColor("#d5dde4"))
    palette.setColor(QPalette.LinkVisited, QColor("#d5dde4"))
    palette.setColor(QPalette.Mid, QColor("#3a4450"))
    app.setPalette(palette)
    app.setStyleSheet(QSS)
