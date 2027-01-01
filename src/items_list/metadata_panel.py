"""Editor for one voxel-gamedata/1 record."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from items_list.metadata import ENUMS, SCHEMA, parse_typed, remove_field, set_field

BLOCK_TITLES = {
    "identity": "Identity",
    "capacity": "Capacity",
    "consumption": "Consumption",
    "hazards": "Hazards",
    "connections": "Connections",
    "physics": "Physics",
    "environment": "Environment",
    "economy": "Economy",
    "spoilage": "Spoilage",
    "interactions": "Interactions",
    "stats": "Stats",
    "custom": "Custom",
}


class MetadataPanel(QWidget):
    save_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._data: dict = {}
        self._fields: dict[tuple[str, str], QWidget] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.toggle = QPushButton("Game Data (voxel-gamedata/1)")
        self.toggle.setCheckable(True)
        self.toggle.toggled.connect(self._toggle)
        layout.addWidget(self.toggle)
        self.body = QWidget()
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        type_row = QHBoxLayout()
        type_row.addWidget(QLabel("Type"))
        self.type_combo = QComboBox()
        for value in ENUMS["type"]:
            self.type_combo.addItem(value, value)
        type_row.addWidget(self.type_combo, 1)
        body_layout.addLayout(type_row)
        self.tabs = QTabWidget()
        body_layout.addWidget(self.tabs, 1)
        buttons = QHBoxLayout()
        add = QPushButton("Add field")
        remove = QPushButton("Remove field")
        save = QPushButton("Save metadata")
        add.clicked.connect(self._add_field)
        remove.clicked.connect(self._remove_field)
        save.clicked.connect(self.save_requested.emit)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch(1)
        buttons.addWidget(save)
        body_layout.addLayout(buttons)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        body_layout.addWidget(self.status)
        self.body.setVisible(False)
        layout.addWidget(self.body)

    def _toggle(self, opened: bool) -> None:
        self.body.setVisible(opened)
        if opened and self._data:
            self._rebuild()

    def set_metadata(self, data: dict) -> None:
        self._data = data
        self.status.setText("")
        if self.toggle.isChecked():
            self._rebuild()

    def metadata(self) -> dict:
        self._collect()
        return self._data

    def set_status(self, text: str) -> None:
        self.status.setText(text)

    def _rebuild(self) -> None:
        self._fields.clear()
        while self.tabs.count():
            widget = self.tabs.widget(0)
            self.tabs.removeTab(0)
            if widget is not None:
                widget.deleteLater()
        current = str(self._data.get("type") or "none")
        index = self.type_combo.findData(current)
        self.type_combo.setCurrentIndex(index if index >= 0 else self.type_combo.findData("none"))
        for block, fields in SCHEMA.items():
            self.tabs.addTab(self._block_page(block, fields, self._data.get(block) or {}), BLOCK_TITLES[block])
        custom = self._data.get("custom") if isinstance(self._data.get("custom"), dict) else {}
        custom_fields = {key: _kind_of(value) for key, value in custom.items()}
        self.tabs.addTab(self._block_page("custom", custom_fields, custom), BLOCK_TITLES["custom"])

    def _block_page(self, block: str, fields: dict, values: dict) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        for field, kind in fields.items():
            widget = self._editor(kind, values.get(field))
            self._fields[(block, field)] = widget
            form.addRow(field, widget)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        scroll.setMaximumHeight(180)
        return scroll

    def _editor(self, kind: str, value) -> QWidget:
        if kind == "bool":
            box = QCheckBox()
            box.setChecked(bool(value))
            return box
        if kind.startswith("enum:"):
            combo = QComboBox()
            for option in ENUMS[kind.split(":", 1)[1]]:
                combo.addItem(option, option)
            text = str(value or combo.itemData(0) or "")
            found = combo.findData(text)
            combo.setCurrentIndex(found if found >= 0 else 0)
            return combo
        line = QLineEdit()
        if isinstance(value, list):
            line.setText(", ".join(str(part) for part in value))
        elif value is None:
            line.setText("")
        else:
            line.setText(str(value))
        return line

    def _collect(self) -> None:
        if not self._fields:
            return
        self._data["type"] = self.type_combo.currentData() or "none"
        for (block, field), widget in self._fields.items():
            kind = SCHEMA.get(block, {}).get(field) or _kind_of((self._data.get(block) or {}).get(field))
            set_field(self._data, block, field, _read_widget(widget, kind))

    def _add_field(self) -> None:
        blocks = list(SCHEMA) + ["custom"]
        block, ok = QInputDialog.getItem(self, "Add field", "Block", blocks, 0, False)
        if not ok or not block:
            return
        name, ok = QInputDialog.getText(self, "Add field", "Field name")
        if not ok or not name.strip():
            return
        kind, ok = QInputDialog.getItem(self, "Add field", "Type", ["str", "number", "bool", "list"], 0, False)
        if not ok:
            return
        value, ok = QInputDialog.getText(self, "Add field", "Value")
        if not ok:
            return
        mapped = {"str": "str", "number": "float", "bool": "bool", "list": "list"}[kind]
        try:
            parsed = parse_typed(mapped, value)
        except ValueError:
            self.status.setText("That value does not match the chosen type.")
            return
        self._collect()
        set_field(self._data, block, name.strip(), parsed)
        self._rebuild()

    def _remove_field(self) -> None:
        self._collect()
        choices = []
        for block, values in self._data.items():
            if not isinstance(values, dict):
                continue
            for field in values:
                choices.append(f"{block}.{field}")
        if not choices:
            return
        picked, ok = QInputDialog.getItem(self, "Remove field", "Field", choices, 0, False)
        if not ok or "." not in picked:
            return
        block, field = picked.split(".", 1)
        # Identity key stays. Everything else can be removed.
        if block == "identity" and field == "key":
            self.status.setText("The item key stays.")
            return
        remove_field(self._data, block, field)
        self._rebuild()


def _kind_of(value) -> str:
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, list):
        return "list"
    return "str"


def _read_widget(widget: QWidget, kind: str):
    if isinstance(widget, QCheckBox):
        return widget.isChecked()
    if isinstance(widget, QComboBox):
        return widget.currentData()
    text = widget.text() if isinstance(widget, QLineEdit) else ""
    try:
        return parse_typed(kind if kind in {"bool", "int", "float", "list"} else "str", text)
    except ValueError:
        return text
