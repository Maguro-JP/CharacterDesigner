"""Qt selector for eye parts and presets."""
from __future__ import annotations

from html import escape

from PySide6.QtCore import QIODevice, QSaveFile, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QTextBrowser, QVBoxLayout, QWidget)

from . import eye_catalog, eye_design
from .eye_references import REFERENCES


class EyeDialog(QDialog):
    def __init__(self, parent=None, initial=None):
        super().__init__(parent)
        self.setWindowTitle("目のデザイン")
        self.resize(850, 570)
        self.setMinimumSize(640, 475)
        columns = QHBoxLayout()
        pane = QWidget(self)
        form = QFormLayout(pane)
        self.preset = QComboBox(pane)
        self.preset.setObjectName("eyePreset")
        self.preset.addItem("組み合わせを選ぶ…")
        for row in eye_catalog.PRESETS:
            self.preset.addItem(row["label"], row)
        form.addRow("プリセット", self.preset)
        self.side = QComboBox(pane)
        self.side.setObjectName("eyeSide")
        self.side.addItem("画面左", "left")
        self.side.addItem("画面右", "right")
        form.addRow("編集する目", self.side)
        self.link = QCheckBox("左右をそろえる", pane)
        self.link.setObjectName("eyeLinked")
        form.addRow(self.link)
        self.fields = {}
        for key, (label, rows) in eye_design.AXES.items():
            box = QComboBox(pane)
            box.setObjectName("eye-" + key)
            for row in rows:
                if "color" in row:
                    swatch = QPixmap(18, 14)
                    swatch.fill(QColor(row["color"]))
                    box.addItem(QIcon(swatch), row["label"], row["id"])
                else:
                    box.addItem(row["label"], row["id"])
            self.fields[key] = box
            form.addRow(label, box)
        refs = QPushButton("目の資料を見る…", pane)
        refs.clicked.connect(self._references)
        form.addRow(refs)
        png = QPushButton("見本をPNGで書き出す…", pane)
        png.clicked.connect(self._export)
        form.addRow(png)
        columns.addWidget(pane)
        view = QVBoxLayout()
        self.preview_label = QLabel()
        self.preview_label.setObjectName("eyePreview")
        self.preview_label.setMinimumSize(340, 240)
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        view.addWidget(self.preview_label, 1)
        self.caption = QLabel()
        self.caption.setWordWrap(True)
        view.addWidget(self.caption)
        columns.addLayout(view, 1)
        layout = QVBoxLayout(self)
        layout.addLayout(columns, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("この目を使う")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._pair = eye_design.design(initial) or {"version": 1, "left": dict(eye_design.DEFAULT), "right": dict(eye_design.DEFAULT)}
        self.link.setChecked(self._pair["left"] == self._pair["right"])
        for box in self.fields.values():
            box.activated.connect(self._update_side)
        self.side.currentIndexChanged.connect(self._load_side)
        self.link.toggled.connect(self._relink)
        self.preset.activated.connect(self._apply_preset)
        self._load_side()

    def selection(self):
        return eye_design.design(self._pair)

    def _load_side(self):
        self.side.setEnabled(not self.link.isChecked())
        eye = self._pair[self.side.currentData()]
        for k, box in self.fields.items():
            box.setCurrentIndex(box.findData(eye[k]))
        self._refresh()

    def _update_side(self):
        side = self.side.currentData()
        self._pair[side] = {k: box.currentData() for k, box in self.fields.items()}
        if self.link.isChecked():
            self._pair["left"] = dict(self._pair[side])
            self._pair["right"] = dict(self._pair[side])
        self.preset.setCurrentIndex(0)
        self._refresh()

    def _apply_preset(self, index):
        row = self.preset.itemData(index)
        if row:
            for k, box in self.fields.items():
                box.setCurrentIndex(box.findData(row[k]))
            self._update_side()
            self.preset.setCurrentIndex(index)

    def _relink(self, enabled):
        if enabled:
            side = self.side.currentData()
            self._pair["left"] = dict(self._pair[side])
            self._pair["right"] = dict(self._pair[side])
        self._load_side()

    def _refresh(self):
        if not hasattr(self, "_pair"):
            return
        image = eye_design.preview(self._pair)
        self.preview_label.setPixmap(QPixmap.fromImage(image).scaled(
            self.preview_label.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self.caption.setText(eye_design.describe(self._pair))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._refresh()

    def _export(self):
        dlg = QFileDialog(self, "目の設計見本を書き出す")
        dlg.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dlg.setNameFilter("PNG (*.png)")
        dlg.setDefaultSuffix("png")
        dlg.selectFile("目の設計.png")
        if dlg.exec() == QDialog.DialogCode.Accepted:
            out = QSaveFile(dlg.selectedFiles()[0])
            if not (out.open(QIODevice.OpenModeFlag.WriteOnly)
                    and eye_design.preview(self._pair).save(out, "PNG")
                    and out.commit()):
                out.cancelWriting()
                QMessageBox.warning(self, "書き出せませんでした", "PNGの保存先を確認してください。")

    def _references(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("目の資料")
        dlg.resize(640, 500)
        layout = QVBoxLayout(dlg)
        panel = QTextBrowser(dlg)
        panel.setOpenExternalLinks(True)
        body = ["<p>外部の作例は資料へのリンクです。選べるテンプレートは独自の作図です。</p>"]
        group = None
        for section, title, url, description in REFERENCES:
            if section != group:
                body.append(f"<h3>{escape(section)}</h3>")
                group = section
            body.append(f'<p><a href="{escape(url)}">{escape(title)}</a><br>{escape(description)}</p>')
        panel.setHtml("".join(body))
        layout.addWidget(panel)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(dlg.reject)
        layout.addWidget(close)
        dlg.exec()
