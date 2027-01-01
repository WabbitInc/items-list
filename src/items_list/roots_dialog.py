"""Folders / Roots dialog. Paths can be added, turned off, or removed."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from items_list.roots import ROOT_KINDS, reachable

LABELS = {
    "pack_roots": "Pack folders",
    "stage_roots": "Stage folders",
    "metadata_roots": "Metadata folders",
}


class RootsDialog(QDialog):
    def __init__(self, roots: dict, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Folders / Roots")
        self.resize(720, 520)
        self._roots = {
            kind: [dict(row) for row in (roots.get(kind) or []) if isinstance(row, dict)]
            for kind in ROOT_KINDS
        }
        self._lists: dict[str, QVBoxLayout] = {}
        layout = QVBoxLayout(self)
        note = QLabel(
            "Packs, stages, and metadata are read from these folders. "
            "Nothing is copied. A folder that is offline is skipped."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        for kind in ROOT_KINDS:
            layout.addWidget(QLabel(LABELS[kind]))
            box = QVBoxLayout()
            self._lists[kind] = box
            layout.addLayout(box)
            add_row = QHBoxLayout()
            field = QLineEdit()
            field.setPlaceholderText("Folder path, including a network share")
            browse = QPushButton("Browse")
            add = QPushButton("Add")
            browse.clicked.connect(lambda _checked=False, target=field: self._browse(target))
            add.clicked.connect(lambda _checked=False, name=kind, target=field: self._add(name, target))
            add_row.addWidget(field, 1)
            add_row.addWidget(browse)
            add_row.addWidget(add)
            layout.addLayout(add_row)
            self._redraw(kind)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def roots(self) -> dict:
        return self._roots

    def _browse(self, field: QLineEdit) -> None:
        picked = QFileDialog.getExistingDirectory(self, "Choose a folder", field.text() or "")
        if picked:
            field.setText(picked)

    def _add(self, kind: str, field: QLineEdit) -> None:
        text = field.text().strip()
        if not text:
            return
        existing = {str(row.get("path") or "").casefold() for row in self._roots[kind]}
        if text.casefold() not in existing:
            self._roots[kind].append({"path": text, "enabled": True})
        field.clear()
        self._redraw(kind)

    def _redraw(self, kind: str) -> None:
        box = self._lists[kind]
        while box.count():
            item = box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for index, row in enumerate(self._roots[kind]):
            line = QWidget()
            layout = QHBoxLayout(line)
            layout.setContentsMargins(0, 0, 0, 0)
            path = str(row.get("path") or "")
            enabled = QCheckBox(path)
            enabled.setChecked(bool(row.get("enabled", True)))
            enabled.toggled.connect(lambda checked, name=kind, at=index: self._toggle(name, at, checked))
            state = QLabel("ready" if reachable(path) else "offline")
            remove = QPushButton("Remove")
            remove.clicked.connect(lambda _checked=False, name=kind, at=index: self._remove(name, at))
            layout.addWidget(enabled, 1)
            layout.addWidget(state)
            layout.addWidget(remove)
            box.addWidget(line)

    def _toggle(self, kind: str, index: int, checked: bool) -> None:
        if 0 <= index < len(self._roots[kind]):
            self._roots[kind][index]["enabled"] = checked

    def _remove(self, kind: str, index: int) -> None:
        if 0 <= index < len(self._roots[kind]):
            del self._roots[kind][index]
            self._redraw(kind)
