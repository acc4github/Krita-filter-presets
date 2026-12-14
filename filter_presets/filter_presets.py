# Filter Presets
# Clean implementation. Native dialog is used only for parameter editing.
# On dialog close the step is always kept; remove via "Remove Selected Filter".
# Checked against official plugin howto and filters lesson.

from krita import *
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTreeWidget, QTreeWidgetItem,
    QListWidget, QListWidgetItem, QPushButton, QCheckBox, QLabel,
    QMessageBox, QInputDialog, QFrame, QWidget, QApplication
)
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor
import json
import os

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
PRESETS_PATH = os.path.join(PLUGIN_DIR, "presets.json")


def polish_filter_name(raw_name: str) -> str:
    specials = {
        "gradientmap": "Gradient Map",
        "hsvadjustment": "HSV Adjustment",
        "brightnesscontrast": "Brightness/Contrast",
        "colorbalance": "Color Balance",
        "colortoalpha": "Color to Alpha",
        "colortransfer": "Color Transfer",
        "gaussian blur": "Gaussian Blur",
        "gaussiannoisereducer": "Gaussian Noise Reducer",
        "waveletnoisereducer": "Wavelet Noise Reducer",
        "phongbumpmap": "Phong Bumpmap",
        "indexcolors": "Index Colors",
        "oilpaint": "Oil Paint",
        "perchannel": "Color Adjustment Curves",
        "smalltiles": "Small Tiles",
        "roundcorners": "Round Corners",
        "raindrops": "Raindrops",
        "randompick": "Random Pick",
    }
    if raw_name in specials:
        return specials[raw_name]
    name = raw_name.replace("_", " ").replace("-", " ")
    return " ".join(w.capitalize() for w in name.split())


# Static category map, aligned with the official Filters manual.
# Python API does not expose a filter's category, so unknown names fall under Other.
# https://docs.krita.org/en/reference_manual/filters.html
FILTER_CATEGORIES = {
    "Adjust": [
        "autocontrast", "brightnesscontrast", "burn", "colorbalance",
        "crosschannel", "desaturate", "dodge", "hsvadjustment", "invert",
        "levels", "perchannel", "threshold", "asc-cdl",
    ],
    "Artistic": [
        "halftone", "indexcolors", "oilpaint", "pixelize", "posterize",
        "raindrops", "roundcorners", "smalltiles",
    ],
    "Blur": [
        "blur", "gaussian blur", "lens blur", "motion blur",
    ],
    "Colors": [
        "colortoalpha", "colortransfer", "maximize", "minimize",
    ],
    "Edge Detection": [
        "edge detection", "gaussianhighpass", "height to normal",
        "bottom edge detections", "left edge detections",
        "right edge detections", "top edge detections", "sobel",
    ],
    "Emboss": [
        "emboss", "emboss all directions", "emboss horizontal and vertical",
        "emboss horizontal only", "emboss laplascian", "emboss vertical only",
    ],
    "Enhance": [
        "gaussiannoisereducer", "mean removal", "sharpen", "unsharp",
        "waveletnoisereducer",
    ],
    "Map": [
        "gradientmap", "normalize", "palettize", "phongbumpmap",
    ],
}

def category_for(internal: str) -> str:
    for cat, names in FILTER_CATEGORIES.items():
        if internal in names:
            return cat
    return "Other"


def _to_jsonable(value):
    """Turn Qt objects into plain JSON values."""
    if isinstance(value, QColor):
        return {"__qcolor__": value.name(QColor.HexArgb)}
    if isinstance(value, dict):
        return {str(k): _to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_jsonable(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    # Last resort: string form so save never fails
    return str(value)


def _from_jsonable(value):
    """Turn stored color markers back into QColor."""
    if isinstance(value, dict):
        if "__qcolor__" in value and len(value) == 1:
            return QColor(value["__qcolor__"])
        return {k: _from_jsonable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_from_jsonable(v) for v in value]
    return value


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

class FilterStep:
    def __init__(self, internal, display=None, properties=None):
        self.internal = internal
        self.display = display or polish_filter_name(internal)
        self.properties = properties or {}

    def to_dict(self):
        return {
            "internal": self.internal,
            "display": self.display,
            "properties": _to_jsonable(self.properties),
        }

    @staticmethod
    def from_dict(d):
        return FilterStep(d["internal"], d.get("display"), d.get("properties", {}))


class Preset:
    def __init__(self, name, steps=None):
        self.name = name
        self.steps = steps or []

    def to_dict(self):
        return {"name": self.name, "filters": [s.to_dict() for s in self.steps]}

    @staticmethod
    def from_dict(d):
        return Preset(d["name"], [FilterStep.from_dict(s) for s in d.get("filters", [])])


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

class PresetStore:
    def __init__(self, path=PRESETS_PATH):
        self.path = path
        self.presets = []

    def load(self):
        if not os.path.exists(self.path):
            self.presets = []
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.presets = [Preset.from_dict(p) for p in data]
        except Exception:
            self.presets = []

    def save(self):
        data = [p.to_dict() for p in self.presets]
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)


# ---------------------------------------------------------------------------
# Drag helpers
# ---------------------------------------------------------------------------

class PresetTree(QTreeWidget):
    """Top-level reorder only. Syncs store after the drop has settled."""
    def __init__(self, on_reordered, on_drag_state, parent=None):
        super().__init__(parent)
        self._on_reordered = on_reordered
        self._on_drag_state = on_drag_state
        self._dragged_preset = None
        self.setHeaderHidden(True)
        self.setRootIsDecorated(True)
        self.setDragDropMode(QTreeWidget.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setSelectionMode(QTreeWidget.SingleSelection)

    def startDrag(self, actions):
        item = self.currentItem()
        if item and not item.parent():
            self._dragged_preset = item.data(0, Qt.UserRole)
        else:
            self._dragged_preset = None
        if self._on_drag_state:
            self._on_drag_state(True)
        super().startDrag(actions)

    def dropEvent(self, event):
        super().dropEvent(event)
        QTimer.singleShot(0, self._sync)

    def _sync(self):
        order = []
        for i in range(self.topLevelItemCount()):
            item = self.topLevelItem(i)
            p = item.data(0, Qt.UserRole)
            if p:
                order.append(p)
        self._on_reordered(order, self._dragged_preset)
        if self._on_drag_state:
            self._on_drag_state(False)


class CueList(QListWidget):
    """Reorder cue; sync manager after the drop has settled."""
    def __init__(self, on_reordered, parent=None):
        super().__init__(parent)
        self._on_reordered = on_reordered
        self.setDragDropMode(QListWidget.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setSelectionMode(QListWidget.SingleSelection)

    def dropEvent(self, event):
        super().dropEvent(event)
        QTimer.singleShot(0, self._sync)

    def _sync(self):
        labels = [self.item(i).text() for i in range(self.count())]
        self._on_reordered(labels)


class TemporaryMaskManager:
    def __init__(self):
        self.cue_steps = []
        self.mask_nodes = []
        self.target_node = None

    def clear(self):
        self._destroy_all_masks()
        self.cue_steps.clear()
        self.mask_nodes.clear()
        self.target_node = None

    def set_target(self, node):
        self.target_node = node

    def load_from_steps(self, steps, node):
        self.clear()
        self.target_node = node
        for step in steps:
            self._create_mask_for_step(step)

    def add_step(self, step):
        if not self.target_node:
            return None
        return self._create_mask_for_step(step)

    def remove_at(self, index):
        if 0 <= index < len(self.cue_steps):
            self._destroy_mask_at(index)
            del self.cue_steps[index]
            del self.mask_nodes[index]

    def _create_mask_for_step(self, step):
        app = Krita.instance()
        doc = app.activeDocument()
        if not doc or not self.target_node:
            return None
        filt = app.filter(step.internal)
        if step.properties:
            cfg = filt.configuration()
            props = _from_jsonable(step.properties)
            for k, v in props.items():
                try:
                    cfg.setProperty(k, v)
                except Exception:
                    pass
            filt.setConfiguration(cfg)
        sel = Selection()
        sel.select(0, 0, doc.width(), doc.height(), 255)
        mask = doc.createFilterMask(step.display, filt, sel)
        self.target_node.addChildNode(mask, None)
        self.cue_steps.append(step)
        self.mask_nodes.append(mask)
        doc.refreshProjection()
        return mask

    def _destroy_mask_at(self, index):
        node = self.mask_nodes[index]
        if node and node.parentNode():
            node.parentNode().removeChildNode(node)
        app = Krita.instance()
        doc = app.activeDocument()
        if doc:
            doc.refreshProjection()

    def _destroy_all_masks(self):
        for i in range(len(self.mask_nodes) - 1, -1, -1):
            self._destroy_mask_at(i)


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------

class FilterPresetsDialog(QDialog):
    RECORD_HEIGHT = 260

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Filter Presets")
        self.resize(720, 640)
        self.setMinimumSize(560, 480)
        self.setModal(False)
        self.setWindowModality(Qt.NonModal)

        self.store = PresetStore()
        self.store.load()
        self.mask_mgr = TemporaryMaskManager()
        self.recording = False
        self.recording_target_node = None
        self._suppress_rebind = False
        self.recording_preset = None

        self._build_ui()
        self._refresh_preset_list()
        if self.store.presets:
            self._select_preset(self.store.presets[0])

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        # Main area
        main_frame = QFrame()
        main_frame.setFrameShape(QFrame.StyledPanel)
        main_layout = QVBoxLayout(main_frame)

        self.preset_tree = PresetTree(self._on_presets_reordered, self._set_drag_suppress)
        main_layout.addWidget(QLabel("Presets"))
        main_layout.addWidget(self.preset_tree)

        btn_row = QHBoxLayout()
        self.btn_apply = QPushButton("Apply This")
        self.btn_create = QPushButton("Create a New Preset")
        self.btn_rename = QPushButton("Rename")
        self.btn_remove = QPushButton("Remove")
        self.chk_record = QCheckBox("Recording/Edit")
        btn_row.addWidget(self.btn_apply)
        btn_row.addWidget(self.btn_create)
        btn_row.addWidget(self.btn_rename)
        btn_row.addWidget(self.btn_remove)
        btn_row.addStretch()
        btn_row.addWidget(self.chk_record)
        main_layout.addLayout(btn_row)
        preset_hint = QLabel(
            "While Recording/Edit is on, the plugin targets the paint layer that was active when you enabled it. "
            "Apply This otherwise uses the current paint layer.\n"
            "Apply This flattens the layer. Filters that sample neighbors (blur, edge, sharpen) can look slightly different on transparent edges after flatten. This is Krita’s behavior."
        )
        preset_hint.setWordWrap(True)
        preset_hint.setStyleSheet("color: gray; font-size: 12px;")
        main_layout.addWidget(preset_hint)

        root.addWidget(main_frame, 1)

        # Recording area — fixed height; only the preset area stretches
        self.record_frame = QFrame()
        self.record_frame.setFrameShape(QFrame.StyledPanel)
        self.record_frame.setFixedHeight(self.RECORD_HEIGHT)
        self.record_frame.setEnabled(False)
        rec_layout = QHBoxLayout(self.record_frame)

        cue_widget = QWidget()
        cue_layout = QVBoxLayout(cue_widget)
        cue_layout.addWidget(QLabel("Cue (working set)"))
        self.cue_list = CueList(self._on_cue_reordered)
        cue_layout.addWidget(self.cue_list)
        cue_btn_row = QHBoxLayout()
        self.btn_confirm = QPushButton("Confirm the Preset")
        self.btn_remove_filter = QPushButton("Remove Selected Filter")
        cue_btn_row.addWidget(self.btn_confirm)
        cue_btn_row.addWidget(self.btn_remove_filter)
        cue_layout.addLayout(cue_btn_row)
        cue_hint = QLabel("Filters apply from bottom to top (same as Krita’s layer stack).")
        cue_hint.setWordWrap(True)
        cue_hint.setStyleSheet("color: gray; font-size: 12px;")
        cue_layout.addWidget(cue_hint)
        rec_layout.addWidget(cue_widget, 1)

        filter_widget = QWidget()
        filter_layout = QVBoxLayout(filter_widget)
        filter_layout.addWidget(QLabel("Filters"))
        self.filter_tree = QTreeWidget()
        self.filter_tree.setHeaderHidden(True)
        self.filter_tree.setRootIsDecorated(True)
        filter_layout.addWidget(self.filter_tree)
        self.btn_run = QPushButton("Run This Filter")
        filter_layout.addWidget(self.btn_run)
        hint = QLabel("Opens the filter dialog. Closing it (OK or Cancel) adds the filter to the cue. Use “Remove Selected Filter” to drop one.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray; font-size: 12px;")
        filter_layout.addWidget(hint)
        rec_layout.addWidget(filter_widget, 1)

        root.addWidget(self.record_frame, 0)

        self.btn_apply.clicked.connect(self.on_apply)
        self.btn_create.clicked.connect(self.on_create)
        self.btn_rename.clicked.connect(self.on_rename)
        self.btn_remove.clicked.connect(self.on_remove_preset)
        self.chk_record.toggled.connect(self.on_recording_toggled)
        self.btn_confirm.clicked.connect(self.on_confirm)
        self.btn_remove_filter.clicked.connect(self.on_remove_filter)
        self.btn_run.clicked.connect(self.on_run_filter)
        self.preset_tree.currentItemChanged.connect(self.on_preset_selection_changed)
        self.preset_tree.itemClicked.connect(self.on_preset_item_clicked)

        self._populate_filter_catalog()

    def _populate_filter_catalog(self):
        app = Krita.instance()
        by_cat = {}
        for name in app.filters():
            cat = category_for(name)
            by_cat.setdefault(cat, []).append(name)
        order = list(FILTER_CATEGORIES.keys()) + ["Other"]
        for cat in order:
            names = by_cat.get(cat)
            if not names:
                continue
            parent = QTreeWidgetItem([cat])
            parent.setFlags(Qt.ItemIsEnabled)  # not selectable
            for n in sorted(names):
                child = QTreeWidgetItem([polish_filter_name(n)])
                child.setData(0, Qt.UserRole, n)
                child.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                parent.addChild(child)
            self.filter_tree.addTopLevelItem(parent)
            parent.setExpanded(False)

    def _refresh_preset_list(self):
        self.preset_tree.clear()
        for preset in self.store.presets:
            top = QTreeWidgetItem([preset.name])
            top.setData(0, Qt.UserRole, preset)
            # Selectable and draggable, but not a drop target for children
            top.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled)
            for step in reversed(preset.steps):
                child = QTreeWidgetItem([step.display])
                # Display only — top of stack first, matching the cue
                child.setFlags(Qt.ItemIsEnabled)
                top.addChild(child)
            self.preset_tree.addTopLevelItem(top)
            top.setExpanded(True)

    def _refresh_cue_list(self):
        self.cue_list.clear()
        # Display top-of-stack first, matching Krita's layer docker.
        # Stored order remains bottom-to-top (application order).
        for step in reversed(self.mask_mgr.cue_steps):
            self.cue_list.addItem(step.display)

    def _selected_preset_item(self):
        item = self.preset_tree.currentItem()
        if not item:
            return None
        while item.parent():
            item = item.parent()
        return item

    def _selected_preset(self):
        item = self._selected_preset_item()
        return item.data(0, Qt.UserRole) if item else None

    def _get_active_paint_layer(self):
        app = Krita.instance()
        doc = app.activeDocument()
        if not doc:
            return None, None
        node = doc.activeNode()
        if not node or node.type() != "paintlayer":
            return doc, None
        return doc, node

    def _target_still_valid(self):
        """True if the recording target is still a paint layer in the document."""
        node = self.recording_target_node
        if not node:
            return False
        try:
            if node.type() != "paintlayer":
                return False
            doc = Krita.instance().activeDocument()
            if not doc:
                return False
            # Walk the tree; a deleted node will not be found
            def find(n):
                if n == node:
                    return True
                for c in n.childNodes():
                    if find(c):
                        return True
                return False
            return find(doc.rootNode())
        except Exception:
            return False

    def _abort_if_target_gone(self):
        if not self.recording:
            return False
        if self._target_still_valid():
            return False
        self.mask_mgr.clear()
        self.recording = False
        self.recording_target_node = None
        self.recording_preset = None
        self.chk_record.setChecked(False)
        self.cue_list.clear()
        QMessageBox.warning(
            self, "Layer gone",
            "The paint layer for this session is no longer available. Recording was stopped."
        )
        return True
        app = Krita.instance()
        doc = app.activeDocument()
        if not doc:
            return None, None
        node = doc.activeNode()
        if not node or node.type() != "paintlayer":
            return doc, None
        return doc, node

    # ---- Apply This ----

    def on_apply(self):
        preset = self._selected_preset()
        if not preset:
            QMessageBox.information(self, "No selection", "Select a preset first.")
            return
        if self.recording and self._abort_if_target_gone():
            return
        steps = list(preset.steps)
        if not steps:
            QMessageBox.information(self, "Empty", "Nothing to apply.")
            return

        if self.recording and self.recording_target_node:
            node = self.recording_target_node
            doc = Krita.instance().activeDocument()
        else:
            doc, node = self._get_active_paint_layer()

        if not node or node.type() != "paintlayer":
            QMessageBox.warning(self, "No layer", "Select a paint layer.")
            return

        reply = QMessageBox.question(
            self, "Apply",
            f"Apply preset '{preset.name}' to the active layer?\n(This will be undoable.)",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return

        app = Krita.instance()

        if self.recording and self.mask_mgr.mask_nodes:
            doc.setActiveNode(node)
            app.action("flatten_layer").trigger()
            doc.refreshProjection()
            self.mask_mgr.cue_steps.clear()
            self.mask_mgr.mask_nodes.clear()
            self.mask_mgr.set_target(node)
            self.mask_mgr.load_from_steps(preset.steps, node)
            self._refresh_cue_list()
        else:
            temp_mgr = TemporaryMaskManager()
            temp_mgr.set_target(node)
            for step in steps:
                temp_mgr.add_step(step)
            doc.setActiveNode(node)
            app.action("flatten_layer").trigger()
            doc.refreshProjection()
            temp_mgr.cue_steps.clear()
            temp_mgr.mask_nodes.clear()

        QMessageBox.information(self, "Done", f"Applied '{preset.name}'. Use Ctrl+Z to undo.")

    # ---- Create / Remove ----

    def on_create(self):
        name, ok = QInputDialog.getText(self, "New Preset", "Preset name:")
        if ok and name.strip():
            new_preset = Preset(name.strip())
            self.store.presets.append(new_preset)
            self.store.save()
            self._refresh_preset_list()
            self._select_preset(new_preset)
            # Switch the recording session to the new empty preset
            if self.recording:
                self.recording_preset = None
                self._rebind_recording_to_current()

    def on_rename(self):
        preset = self._selected_preset()
        if not preset:
            QMessageBox.information(self, "No selection", "Select a preset first.")
            return
        name, ok = QInputDialog.getText(self, "Rename Preset", "New name:", text=preset.name)
        if ok and name.strip():
            preset.name = name.strip()
            self.store.save()
            self._refresh_preset_list()
            self._select_preset(preset)

    def _set_drag_suppress(self, active):
        self._suppress_rebind = active

    def _on_presets_reordered(self, order, dragged_preset):
        if order:
            self.store.presets = order
            self.store.save()
        # Restore selection to the preset we dragged, without rebinding
        target = dragged_preset or self.recording_preset
        if target:
            self._select_preset(target)

    def on_preset_selection_changed(self, current, previous):
        if self._suppress_rebind:
            return
        if not current or current.parent():
            return
        preset = current.data(0, Qt.UserRole)
        if preset is self.recording_preset:
            return
        self._rebind_recording_to_current()

    def _rebind_recording_to_current(self):
        if not self.recording:
            return
        node = self.recording_target_node
        if not node:
            return
        current = self.preset_tree.currentItem()
        if not current:
            return
        top = current
        while top.parent():
            top = top.parent()
        preset = top.data(0, Qt.UserRole)
        if preset is self.recording_preset:
            return
        self.recording_preset = preset
        self.mask_mgr.clear()
        self.mask_mgr.set_target(node)
        if preset:
            self.mask_mgr.load_from_steps(preset.steps, node)
        self._refresh_cue_list()

    def on_remove_preset(self):
        item = self._selected_preset_item()
        if not item:
            return
        preset = item.data(0, Qt.UserRole)
        if QMessageBox.question(self, "Remove", f"Remove '{preset.name}'?") != QMessageBox.Yes:
            return
        was_recording = self.recording
        if was_recording and self.mask_mgr.target_node:
            self.mask_mgr.clear()
            self.cue_list.clear()
        idx = self.store.presets.index(preset)
        self.store.presets.remove(preset)
        self.store.save()
        self._refresh_preset_list()
        if self.store.presets:
            new_idx = max(0, idx - 1)
            top = self.preset_tree.topLevelItem(new_idx)
            if top:
                self.preset_tree.setCurrentItem(top)
        if was_recording:
            self.chk_record.setChecked(False)
            self.chk_record.setChecked(True)

    # ---- Recording session ----

    def _select_preset(self, preset):
        """Select a preset without triggering a recording rebind."""
        self._suppress_rebind = True
        for i in range(self.preset_tree.topLevelItemCount()):
            item = self.preset_tree.topLevelItem(i)
            if item.data(0, Qt.UserRole) is preset:
                self.preset_tree.setCurrentItem(item)
                item.setExpanded(True)
                break
        self._suppress_rebind = False

    def _on_cue_reordered(self, labels):
        if len(labels) != len(self.mask_mgr.cue_steps):
            return
        # Visual list is top-of-stack first; reverse to application order
        labels = list(reversed(labels))
        remaining = list(self.mask_mgr.cue_steps)
        new_steps = []
        for label in labels:
            for i, step in enumerate(remaining):
                if step.display == label:
                    new_steps.append(step)
                    remaining.pop(i)
                    break
        if len(new_steps) != len(self.mask_mgr.cue_steps):
            return
        node = self.mask_mgr.target_node
        if not node:
            return
        self.mask_mgr.clear()
        self.mask_mgr.set_target(node)
        for step in new_steps:
            self.mask_mgr.add_step(step)
        self._refresh_cue_list()

    def on_preset_item_clicked(self, item, column):
        if not item.parent():
            return
        parent = item.parent()
        preset = parent.data(0, Qt.UserRole)
        self._suppress_rebind = True
        self.preset_tree.setCurrentItem(parent)
        self._suppress_rebind = False
        # If this is a different preset, switch the session to it
        if self.recording and preset is not self.recording_preset:
            self.recording_preset = None  # force rebind
            self._rebind_recording_to_current()

    def on_recording_toggled(self, checked):
        if checked:
            doc, node = self._get_active_paint_layer()
            if not node:
                QMessageBox.warning(self, "No layer", "Select a paint layer first.")
                self.chk_record.setChecked(False)
                return
            self.recording_target_node = node
            preset = self._selected_preset()
            self.recording_preset = preset
            self.mask_mgr.set_target(node)
            if preset:
                self.mask_mgr.load_from_steps(preset.steps, node)
            else:
                self.mask_mgr.clear()
                self.mask_mgr.set_target(node)
            self.recording = True
            self.record_frame.setEnabled(True)
            self._refresh_cue_list()
        else:
            self.mask_mgr.clear()
            self.recording = False
            self.recording_target_node = None
            self.recording_preset = None
            self.record_frame.setEnabled(False)
            self.cue_list.clear()

    def on_run_filter(self):
        """Create a temporary mask, open its properties, and always keep it
        once the dialog closes. User removes unwanted steps via the cue."""
        if not self.recording:
            return
        if self._abort_if_target_gone():
            return
        item = self.filter_tree.currentItem()
        if not item or not item.parent():
            return  # must be a filter, not a category
        internal = item.data(0, Qt.UserRole)
        if not internal:
            return
        step = FilterStep(internal)

        mask = self.mask_mgr.add_step(step)
        if not mask:
            return
        self._refresh_cue_list()

        app = Krita.instance()
        doc = app.activeDocument()
        if not doc:
            return
        doc.setActiveNode(mask)
        app.action("layer_properties").trigger()

        # After the dialog closes, capture whatever configuration is on the mask
        def capture_later():
            try:
                filt = mask.filter()
                if filt:
                    props = filt.configuration().properties()
                    step.properties = dict(props) if props else {}
            except Exception:
                pass
            # Restore the paint layer as the active node
            if self.recording_target_node and doc:
                try:
                    doc.setActiveNode(self.recording_target_node)
                except Exception:
                    pass
            self._refresh_cue_list()
            self.raise_()
            self.activateWindow()

        # Poll until the properties dialog is gone, then capture
        polls = {"n": 0}

        def poll():
            polls["n"] += 1
            dialog_open = False
            for w in QApplication.topLevelWidgets():
                if not w or not w.isVisible():
                    continue
                obj = w.objectName() or ""
                cls = w.metaObject().className()
                if obj == "FilterDialog" or cls in (
                    "KisDlgFilter", "KisDlgAdjustmentLayer", "KisDlgLayerProperties"
                ):
                    dialog_open = True
                    break
            if dialog_open and polls["n"] < 150:
                QTimer.singleShot(200, poll)
            else:
                capture_later()

        QTimer.singleShot(400, poll)

    def on_remove_filter(self):
        row = self.cue_list.currentRow()
        if row < 0:
            return
        # Visual list is reversed relative to stored order
        n = len(self.mask_mgr.cue_steps)
        stored_index = n - 1 - row
        self.mask_mgr.remove_at(stored_index)
        self._refresh_cue_list()

    def on_confirm(self):
        if not self.recording:
            return
        if self._abort_if_target_gone():
            return
        preset = self._selected_preset()
        if not preset:
            QMessageBox.information(self, "No preset", "Select or create a preset first.")
            return
        preset.steps = [
            FilterStep(s.internal, s.display, dict(s.properties))
            for s in self.mask_mgr.cue_steps
        ]
        self.store.save()
        self._refresh_preset_list()
        self._select_preset(preset)
        QMessageBox.information(self, "Saved", f"Preset '{preset.name}' updated.")

    def closeEvent(self, event):
        if self.recording or self.mask_mgr.mask_nodes:
            self.mask_mgr.clear()
            self.recording = False
            self.recording_target_node = None
        super().closeEvent(event)

    def reject(self):
        if self.recording or self.mask_mgr.mask_nodes:
            self.mask_mgr.clear()
            self.recording = False
            self.recording_target_node = None
        super().reject()


class FilterPresetsExtension(Extension):
    def __init__(self, parent):
        super().__init__(parent)
        self.dialog = None

    def setup(self):
        pass

    def createActions(self, window):
        action = window.createAction("filter_presets", "Filter Presets", "tools/scripts")
        action.triggered.connect(self.show_dialog)

    def show_dialog(self):
        # Parent to Krita's main window so the plugin closes with it
        qwin = None
        try:
            win = Krita.instance().activeWindow()
            if win:
                qwin = win.qwindow()
        except Exception:
            qwin = None

        if self.dialog is None or not self.dialog.isVisible():
            self.dialog = FilterPresetsDialog(qwin)
            self.dialog.setWindowFlag(Qt.Window, True)
            self.dialog.setAttribute(Qt.WA_QuitOnClose, False)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

        # Also close explicitly when Krita is shutting down
        if not getattr(self, "_quit_connected", False):
            try:
                notifier = Krita.instance().notifier()
                notifier.setActive(True)
                notifier.applicationClosing.connect(self._on_krita_quit)
                self._quit_connected = True
            except Exception:
                pass

    def _on_krita_quit(self):
        dlg = self.dialog
        self.dialog = None
        if not dlg:
            return
        try:
            # May already be deleted because it is parented to the main window
            dlg.close()
        except RuntimeError:
            pass


Krita.instance().addExtension(FilterPresetsExtension(Krita.instance()))
