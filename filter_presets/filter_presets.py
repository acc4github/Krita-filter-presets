# Filter Presets — Krita plugin.
# Native dialog for editing filter parameters; on close the step is kept.
# Remove unwanted steps via "Remove Selected Filter".

from krita import *
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTreeWidget, QTreeWidgetItem,
    QListWidget, QListWidgetItem, QPushButton, QCheckBox, QLabel,
    QMessageBox, QInputDialog, QFrame, QWidget, QApplication
)
from PyQt5.QtCore import Qt, QTimer, QObject, QEvent, QMimeData, QPoint
from PyQt5.QtGui import QColor, QDrag, QPainter, QPen
import json
import os
import uuid

from .filter_catalog import (
    FILTER_CATEGORIES, polish_filter_name, category_for
)

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
PRESETS_PATH = os.path.join(PLUGIN_DIR, "presets.json")


def _to_jsonable(value):
    """Convert Qt values to JSON-safe values."""
    if isinstance(value, QColor):
        return {"__qcolor__": value.name(QColor.HexArgb)}
    if isinstance(value, dict):
        return {str(k): _to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_jsonable(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _from_jsonable(value):
    """Convert stored color markers back to QColor."""
    if isinstance(value, dict):
        if "__qcolor__" in value and len(value) == 1:
            return QColor(value["__qcolor__"])
        return {k: _from_jsonable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_from_jsonable(v) for v in value]
    return value


def _node_in_tree(node):
    """True if node is in the active document's tree."""
    if not node:
        return False
    try:
        doc = Krita.instance().activeDocument()
        if not doc:
            return False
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


def _node_in_any_document(node):
    """True if node is in any open document's tree, active or not."""
    if not node:
        return False
    try:
        for doc in Krita.instance().documents():
            if doc is None:
                continue
            try:
                def find(n):
                    if n == node:
                        return True
                    for c in n.childNodes():
                        if find(c):
                            return True
                    return False
                if find(doc.rootNode()):
                    return True
            except Exception:
                continue
        return False
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

class FilterStep:
    """One filter in a preset: internal name, display name, properties, uid."""
    def __init__(self, internal, display=None, properties=None, uid=None):
        self.internal = internal
        self.display = display or polish_filter_name(internal)
        self.properties = properties or {}
        self.uid = uid or uuid.uuid4().hex

    def to_dict(self):
        return {
            "uid": self.uid,
            "internal": self.internal,
            "display": self.display,
            "properties": _to_jsonable(self.properties),
        }

    @staticmethod
    def from_dict(d):
        return FilterStep(
            d["internal"],
            d.get("display"),
            d.get("properties", {}),
            d.get("uid"),
        )


class Preset:
    """Named ordered list of FilterSteps."""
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
    """Load/save presets.json."""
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
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, self.path)


# ---------------------------------------------------------------------------
# Drag helpers
# ---------------------------------------------------------------------------

class PresetTree(QTreeWidget):
    """Preset list; reorders top-level items via InternalMove."""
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
    """Cue list; custom drag carrying only step uid, plus drop indicator."""
    MIME = "application/x-krita-filter-presets-cue"

    def __init__(self, on_reordered, parent=None):
        super().__init__(parent)
        self._on_reordered = on_reordered
        self._drag_uid = None
        self._drop_row = None
        self.setDragDropMode(QListWidget.DragDrop)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setSelectionMode(QListWidget.SingleSelection)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)

    def startDrag(self, actions):
        item = self.currentItem()
        if not item:
            return
        step = item.data(Qt.UserRole)
        if step is None:
            return
        self._drag_uid = step.uid
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(self.MIME, step.uid.encode("utf-8"))
        drag.setMimeData(mime)
        try:
            drag.exec_(Qt.MoveAction)
        finally:
            self._drag_uid = None
            self._drop_row = None
            self.viewport().update()

    def _uid_from_event(self, event):
        mime = event.mimeData()
        if not mime or not mime.hasFormat(self.MIME):
            return None
        try:
            return bytes(mime.data(self.MIME)).decode("utf-8")
        except Exception:
            return None

    def _gap_index(self, pos):
        """Gap index under cursor: 0 above first item, count() below last."""
        row = self.indexAt(pos).row()
        if row < 0:
            return self.count()
        rect = self.visualItemRect(self.item(row))
        if pos.y() > rect.center().y():
            return row + 1
        return row

    def _dragged_row_for(self, uid):
        for i in range(self.count()):
            it = self.item(i)
            s = it.data(Qt.UserRole) if it else None
            if s is not None and s.uid == uid:
                return i
        return None

    def dragEnterEvent(self, event):
        if event.mimeData() and event.mimeData().hasFormat(self.MIME):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        uid = self._uid_from_event(event)
        if not uid or self._dragged_row_for(uid) is None:
            event.ignore()
            self._drop_row = None
            self.viewport().update()
            return
        self._drop_row = self._gap_index(event.pos())
        self.viewport().update()
        event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._drop_row = None
        self.viewport().update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        uid = self._uid_from_event(event)
        self._drop_row = None
        self.viewport().update()
        if not uid:
            event.ignore()
            return
        dragged = self._dragged_row_for(uid)
        if dragged is None:
            event.ignore()
            return
        gap = self._gap_index(event.pos())
        # Gap is in pre-removal list; adjust for removing dragged item first.
        target = gap - 1 if gap > dragged else gap
        current = []
        for i in range(self.count()):
            it = self.item(i)
            s = it.data(Qt.UserRole) if it else None
            if s is None or s.uid == uid:
                continue
            current.append(s.uid)
        target = max(0, min(target, len(current)))
        current.insert(target, uid)
        event.acceptProposedAction()
        self._on_reordered(current)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._drop_row is None:
            return
        painter = QPainter(self.viewport())
        pen = QPen(QColor(0, 120, 215))
        pen.setWidth(2)
        painter.setPen(pen)
        if self.count() == 0:
            y = 0
        elif self._drop_row >= self.count():
            y = self.visualItemRect(self.item(self.count() - 1)).bottom()
        else:
            y = self.visualItemRect(self.item(self._drop_row)).top()
        painter.drawLine(QPoint(2, y), QPoint(self.viewport().width() - 2, y))
        painter.end()


# ---------------------------------------------------------------------------
# Cue storage
# ---------------------------------------------------------------------------

class CueEntry:
    """One cue step plus its mask node and visibility."""
    def __init__(self, step, mask=None, visible=True):
        self.step = step
        self.mask = mask
        self.visible = visible

    def apply_visibility(self):
        if self.mask is not None:
            try:
                self.mask.setVisible(self.visible)
            except RuntimeError:
                pass


class TemporaryMaskManager:
    """Owns the temporary filter masks created for a session."""
    def __init__(self):
        self.entries = []
        self.target_node = None
        self._refresh_suspended = 0
        self._refresh_pending = False

    def clear(self):
        node = self.target_node
        with self.suspend_refresh():
            if node is not None and self._only_our_children(node):
                node.setChildNodes([])
            else:
                self._destroy_all_masks()
            self.entries.clear()
            self.target_node = None
        self._refresh()

    def _only_our_children(self, node):
        """True if node's children are exactly our masks (count + type)."""
        try:
            children = node.childNodes()
        except Exception:
            return False
        if len(children) != len(self.entries):
            return False
        for c in children:
            try:
                if c.type() != "filtermask":
                    return False
            except Exception:
                return False
        return True

    def set_target(self, node):
        self.target_node = node

    def load_from_steps(self, steps, node):
        with self.suspend_refresh():
            self.clear()
            self.target_node = node
            for step in steps:
                self._create_mask_for_step(step)

    def add_step(self, step):
        if not self.target_node:
            return None
        return self._create_mask_for_step(step)

    def remove_at(self, index):
        if 0 <= index < len(self.entries):
            with self.suspend_refresh():
                self._destroy_mask_at(index)
                del self.entries[index]

    def entry_for_step(self, step):
        for e in self.entries:
            if e.step is step:
                return e
        return None

    def set_visible(self, entry, visible):
        if entry.visible == visible:
            return
        entry.visible = visible
        entry.apply_visibility()
        self._refresh()

    def refresh_order_from(self, new_entries):
        """Reorder masks in the layer stack."""
        node = self.target_node
        if not node:
            return
        self.entries = list(new_entries)
        with self.suspend_refresh():
            if self._only_our_children(node):
                masks = [e.mask for e in self.entries if e.mask is not None]
                node.setChildNodes(masks)
            else:
                steps = [e.step for e in self.entries]
                vis = [e.visible for e in self.entries]
                self._destroy_all_masks()
                self.entries.clear()
                self.target_node = node
                for step, v in zip(steps, vis):
                    self._create_mask_for_step(step, visible=v)
            for e in self.entries:
                e.apply_visibility()
        self._refresh()

    class _Suspend:
        def __init__(self, mgr):
            self.mgr = mgr
        def __enter__(self):
            self.mgr._refresh_suspended += 1
            return self
        def __exit__(self, *exc):
            self.mgr._refresh_suspended -= 1
            if self.mgr._refresh_suspended == 0 and self.mgr._refresh_pending:
                self.mgr._refresh_pending = False
                self.mgr._refresh()
            return False

    def suspend_refresh(self):
        return TemporaryMaskManager._Suspend(self)

    def _refresh(self):
        if self._refresh_suspended > 0:
            self._refresh_pending = True
            return
        doc = Krita.instance().activeDocument()
        if doc:
            doc.refreshProjection()

    def _create_mask_for_step(self, step, visible=True):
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
        entry = CueEntry(step, mask, visible)
        entry.apply_visibility()
        self.entries.append(entry)
        self._refresh()
        return mask

    def _destroy_mask_at(self, index):
        node = self.entries[index].mask
        if node is not None:
            try:
                parent = node.parentNode()
            except RuntimeError:
                parent = None
            if parent is not None:
                try:
                    parent.removeChildNode(node)
                except RuntimeError:
                    pass
        self._refresh()

    def _destroy_all_masks(self):
        for i in range(len(self.entries) - 1, -1, -1):
            self._destroy_mask_at(i)


# ---------------------------------------------------------------------------
# Recording session
# ---------------------------------------------------------------------------

class RecordingSession:
    """State owned while Record/Edit/Preview is on: target layer, preset, masks."""
    def __init__(self, target_node, preset):
        self.target_node = target_node
        self.preset = preset
        self.mask_mgr = TemporaryMaskManager()
        self.mask_mgr.set_target(target_node)
        if preset:
            self.mask_mgr.load_from_steps(preset.steps, target_node)

    def rebind(self, preset):
        if preset is self.preset:
            return
        self.preset = preset
        self.mask_mgr.clear()
        self.mask_mgr.set_target(self.target_node)
        if preset:
            self.mask_mgr.load_from_steps(preset.steps, self.target_node)

    def is_valid(self):
        """True if the target is still a paint layer in the active document."""
        node = self.target_node
        if not node:
            return False
        try:
            if node.type() != "paintlayer":
                return False
        except Exception:
            return False
        return _node_in_tree(node)

    def abort(self):
        """Drop masks. Remove from any tree the target lives in; skip removal
        if the target is gone from all documents."""
        if _node_in_any_document(self.target_node):
            self.mask_mgr.clear()
        else:
            self.mask_mgr.entries.clear()
            self.mask_mgr.target_node = None
        self.target_node = None
        self.preset = None


# ---------------------------------------------------------------------------
# Dialog-close detection
# ---------------------------------------------------------------------------

class DialogCloseWatcher(QObject):
    """Fires callback when Krita's filter/layer-properties dialog disappears."""
    def __init__(self, callback, parent=None):
        super().__init__(parent)
        self.callback = callback
        self._done = False

    def _matching_dialog_visible(self):
        for w in QApplication.topLevelWidgets():
            if not w or not w.isVisible():
                continue
            try:
                obj = w.objectName() or ""
                cls = w.metaObject().className()
                if (obj == "FilterDialog" or
                    cls in ("KisDlgFilter", "KisDlgAdjustmentLayer",
                            "KisDlgLayerProperties")):
                    return True
            except Exception:
                pass
        return False

    def _fire(self):
        if self._done:
            return
        self._done = True
        app = QApplication.instance()
        if app:
            try:
                app.removeEventFilter(self)
            except Exception:
                pass
        QTimer.singleShot(0, self.callback)

    def eventFilter(self, obj, event):
        if self._done:
            return False
        if event.type() in (QEvent.Close, QEvent.Hide, QEvent.Destroy, QEvent.WindowDeactivate):
            if not self._matching_dialog_visible():
                self._fire()
        return False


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
        self.session = None
        self._suppress_rebind = False
        self._pending_watcher = None
        self._refreshing_cue = False

        self._build_ui()
        self._refresh_preset_list()
        if self.store.presets:
            self._select_preset(self.store.presets[0])

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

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
        self.chk_record = QCheckBox("Record/Edit/Preview")
        btn_row.addWidget(self.btn_apply)
        btn_row.addWidget(self.btn_create)
        btn_row.addWidget(self.btn_rename)
        btn_row.addWidget(self.btn_remove)
        btn_row.addStretch()
        btn_row.addWidget(self.chk_record)
        main_layout.addLayout(btn_row)
        preset_hint = QLabel(
            "While Record/Edit/Preview is on, the plugin targets the paint layer that was active when you enabled it. "
            "Apply This otherwise uses the current paint layer.\n"
            "Apply This flattens the layer. Filters that sample neighbors (blur, edge, sharpen) can look slightly different on transparent edges after flatten. This is Krita’s behavior."
        )
        preset_hint.setWordWrap(True)
        preset_hint.setStyleSheet("color: gray; font-size: 12px;")
        main_layout.addWidget(preset_hint)

        root.addWidget(main_frame, 1)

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
        self.btn_confirm = QPushButton("Save the Preset")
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
        self.cue_list.itemChanged.connect(self.on_cue_item_changed)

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
            parent.setFlags(Qt.ItemIsEnabled)
            parent.setData(0, Qt.UserRole, {"kind": "category"})
            for n in sorted(names):
                child = QTreeWidgetItem([polish_filter_name(n)])
                child.setData(0, Qt.UserRole, {"kind": "filter", "internal": n})
                child.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                parent.addChild(child)
            self.filter_tree.addTopLevelItem(parent)
            parent.setExpanded(False)

    def _refresh_preset_list(self):
        self.preset_tree.clear()
        for preset in self.store.presets:
            top = QTreeWidgetItem([preset.name])
            top.setData(0, Qt.UserRole, preset)
            top.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled)
            for step in reversed(preset.steps):
                child = QTreeWidgetItem([step.display])
                child.setFlags(Qt.ItemIsEnabled)
                top.addChild(child)
            self.preset_tree.addTopLevelItem(top)
            top.setExpanded(True)

    def _refresh_cue_list(self):
        self._refreshing_cue = True
        try:
            self.cue_list.clear()
            if not self.session:
                return
            # Top-of-stack first in UI; entries stay bottom-to-top.
            for entry in reversed(self.session.mask_mgr.entries):
                item = QListWidgetItem(entry.step.display)
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setData(Qt.UserRole, entry.step)
                item.setCheckState(Qt.Checked if entry.visible else Qt.Unchecked)
                self.cue_list.addItem(item)
        finally:
            self._refreshing_cue = False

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
        """Return (doc, node) if the active node is an unlocked paint layer;
        otherwise (doc, None). Locked layers are rejected here along with
        non-paint layers (groups, vectors, etc.)."""
        app = Krita.instance()
        doc = app.activeDocument()
        if not doc:
            return None, None
        node = doc.activeNode()
        if not node or node.type() != "paintlayer":
            return doc, None
        try:
            if node.locked():
                return doc, None
        except Exception:
            pass
        return doc, node

    def _restore_active(self, node):
        """Re-select the paint layer as active node."""
        if node is None:
            return
        doc = Krita.instance().activeDocument()
        if not doc:
            return
        try:
            doc.setActiveNode(node)
        except Exception:
            pass

    def _abort_if_target_gone(self):
        if not self.session:
            return False
        if self.session.is_valid():
            return False
        self.session.abort()
        self.session = None
        self.chk_record.setChecked(False)
        self.cue_list.clear()
        QMessageBox.warning(
            self, "Layer gone",
            "The paint layer for this session is no longer available. Recording was stopped."
        )
        return True

    # ---- Apply This ----

    def _flatten_keeping_foreign_masks(self, doc, node, steps):
        """Apply steps via flatten_layer, keeping the layer's pre-existing
        children (transparency/selection/user filter masks) intact."""
        foreign = list(node.childNodes())
        layer_name = node.name()
        parent = node.parentNode()

        for c in foreign:
            try:
                node.removeChildNode(c)
            except Exception:
                pass
        doc.refreshProjection()

        temp_mgr = TemporaryMaskManager()
        temp_mgr.set_target(node)
        for step in steps:
            temp_mgr.add_step(step)

        doc.setActiveNode(node)
        Krita.instance().action("flatten_layer").trigger()
        doc.refreshProjection()

        # flatten_layer replaces the paint layer node. Re-find by name+parent.
        target = node
        try:
            still_there = target.parentNode() is not None
        except Exception:
            still_there = False
        if not still_there:
            target = None
            if parent is not None:
                try:
                    for c in parent.childNodes():
                        if c.type() == "paintlayer" and c.name() == layer_name:
                            target = c
                            break
                except Exception:
                    pass
            if target is None:
                active = doc.activeNode()
                if active and active.type() == "paintlayer":
                    target = active

        if target is not None:
            for c in foreign:
                try:
                    target.addChildNode(c, None)
                except Exception:
                    pass
            self._restore_active(target)

    def on_apply(self):
        preset = self._selected_preset()
        if not preset:
            QMessageBox.information(self, "No selection", "Select a preset first.")
            return
        steps = list(preset.steps)
        if not steps:
            QMessageBox.information(self, "Empty", "Nothing to apply.")
            return

        doc, node = self._get_active_paint_layer()
        if not node or node.type() != "paintlayer":
            QMessageBox.warning(
                self, "No layer",
                "Select a paint layer.\n"
                "(Filter Presets doesn't work for locked layers, group layers, "
                "vector layers, filter layers/masks, etc.)"
            )
            return

        reply = QMessageBox.question(
            self, "Apply",
            f"Apply preset '{preset.name}' to the active layer?\n(This will be undoable.)",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return

        self._flatten_keeping_foreign_masks(doc, node, steps)

    # ---- Create / Rename / Remove ----

    def on_create(self):
        name, ok = QInputDialog.getText(self, "New Preset", "Preset name:")
        if ok and name.strip():
            new_preset = Preset(name.strip())
            self.store.presets.append(new_preset)
            self.store.save()
            self._refresh_preset_list()
            self._select_preset(new_preset)
            if self.session:
                self.session.rebind(new_preset)
                self._restore_active(self.session.target_node)
                self._refresh_cue_list()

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
        target = dragged_preset or (self.session.preset if self.session else None)
        if target:
            self._select_preset(target)

    def on_preset_selection_changed(self, current, previous):
        if self._suppress_rebind:
            return
        if not current or current.parent():
            return
        preset = current.data(0, Qt.UserRole)
        if not self.session:
            return
        if preset is self.session.preset:
            return
        self._rebind_session(preset)

    def on_remove_preset(self):
        item = self._selected_preset_item()
        if not item:
            return
        preset = item.data(0, Qt.UserRole)
        if QMessageBox.question(self, "Remove", f"Remove '{preset.name}'?") != QMessageBox.Yes:
            return
        was_recording = self.session is not None
        target = self.session.target_node if self.session else None
        idx = self.store.presets.index(preset)
        self.store.presets.remove(preset)
        self.store.save()
        self._refresh_preset_list()
        if self.store.presets:
            top = self.preset_tree.topLevelItem(max(0, idx - 1))
            if top:
                self._select_preset(top.data(0, Qt.UserRole))
        if was_recording:
            self.session.abort()
            self.session = None
            self.chk_record.setChecked(False)
            self.cue_list.clear()
            self._restore_active(target)

    # ---- Recording session ----

    def _select_preset(self, preset):
        self._suppress_rebind = True
        try:
            for i in range(self.preset_tree.topLevelItemCount()):
                item = self.preset_tree.topLevelItem(i)
                if item.data(0, Qt.UserRole) is preset:
                    self.preset_tree.setCurrentItem(item)
                    item.setExpanded(True)
                    break
        finally:
            self._suppress_rebind = False

    def _rebind_session(self, preset):
        if not self.session:
            return
        self.session.rebind(preset)
        self._restore_active(self.session.target_node)
        self._refresh_cue_list()

    def _on_cue_reordered(self, uids):
        # uids arrive top-of-stack first; reverse to application order.
        if not self.session:
            return
        if len(uids) != len(self.session.mask_mgr.entries):
            return
        by_uid = {e.step.uid: e for e in self.session.mask_mgr.entries}
        new_entries = []
        for uid in reversed(uids):
            src = by_uid.get(uid)
            if src is None:
                return
            new_entries.append(src)
        if len(new_entries) != len(self.session.mask_mgr.entries):
            return
        self.session.mask_mgr.refresh_order_from(new_entries)
        self._restore_active(self.session.target_node)
        self._refresh_cue_list()

    def on_preset_item_clicked(self, item, column):
        if not item.parent():
            return
        parent = item.parent()
        preset = parent.data(0, Qt.UserRole)
        self._select_preset(preset)
        if self.session and preset is not self.session.preset:
            self._rebind_session(preset)

    def on_recording_toggled(self, checked):
        if checked:
            doc, node = self._get_active_paint_layer()
            if not node:
                QMessageBox.warning(
                    self, "No layer",
                    "Select a paint layer.\n"
                    "(Filter Presets doesn't work for locked layers, group layers, "
                    "vector layers, filter layers/masks, etc.)"
                )
                self.chk_record.setChecked(False)
                return
            preset = self._selected_preset()
            self.session = RecordingSession(node, preset)
            self._restore_active(node)
            self.record_frame.setEnabled(True)
            self.btn_apply.setEnabled(False)
            self._refresh_cue_list()
        else:
            target = self.session.target_node if self.session else None
            if self.session:
                self.session.abort()
            self.session = None
            self._restore_active(target)
            self.record_frame.setEnabled(False)
            self.btn_apply.setEnabled(True)
            self.cue_list.clear()

    def on_run_filter(self):
        """Add a temp filter mask, open native dialog; capture config on close."""
        if not self.session:
            return
        if self._abort_if_target_gone():
            return
        if self._pending_watcher is not None:
            return
        data = self.filter_tree.currentItem().data(0, Qt.UserRole) if self.filter_tree.currentItem() else None
        if not data or data.get("kind") != "filter":
            return
        internal = data.get("internal")
        if not internal:
            return
        step = FilterStep(internal)

        mask = self.session.mask_mgr.add_step(step)
        if not mask:
            return
        self._refresh_cue_list()

        app = Krita.instance()
        doc = app.activeDocument()
        if not doc:
            return
        doc.setActiveNode(mask)
        app.action("layer_properties").trigger()

        def capture_later():
            try:
                filt = mask.filter()
                if filt:
                    props = filt.configuration().properties()
                    step.properties = dict(props) if props else {}
            except RuntimeError:
                pass
            if self.session and self.session.target_node:
                self._restore_active(self.session.target_node)
            self._refresh_cue_list()
            self.raise_()
            self.activateWindow()
            self._pending_watcher = None

        watcher = DialogCloseWatcher(capture_later, parent=self)
        self._pending_watcher = watcher
        QApplication.instance().installEventFilter(watcher)

        def safety():
            if self._pending_watcher is watcher and not watcher._done:
                if not watcher._matching_dialog_visible():
                    watcher._fire()
        QTimer.singleShot(2000, safety)

    def on_cue_item_changed(self, item):
        if self._refreshing_cue or not item or not self.session:
            return
        step = item.data(Qt.UserRole)
        if step is None:
            return
        entry = self.session.mask_mgr.entry_for_step(step)
        if entry is None:
            return
        self.session.mask_mgr.set_visible(entry, item.checkState() == Qt.Checked)

    def on_remove_filter(self):
        row = self.cue_list.currentRow()
        if row < 0 or not self.session:
            return
        n = len(self.session.mask_mgr.entries)
        self.session.mask_mgr.remove_at(n - 1 - row)
        self._refresh_cue_list()

    def on_confirm(self):
        if not self.session:
            return
        if self._abort_if_target_gone():
            return
        preset = self._selected_preset()
        if not preset:
            QMessageBox.information(self, "No preset", "Select or create a preset first.")
            return
        preset.steps = [
            FilterStep(e.step.internal, e.step.display, dict(e.step.properties), e.step.uid)
            for e in self.session.mask_mgr.entries
            if e.visible
        ]
        self.store.save()
        self._refresh_preset_list()
        self._select_preset(preset)
        QMessageBox.information(self, "Saved", f"Preset '{preset.name}' updated.")

    def _cleanup_watcher(self):
        if self._pending_watcher:
            try:
                QApplication.instance().removeEventFilter(self._pending_watcher)
            except Exception:
                pass
            self._pending_watcher = None

    def _teardown_session(self):
        if self.session:
            self.session.abort()
            self.session = None
        self._cleanup_watcher()

    def closeEvent(self, event):
        self._teardown_session()
        super().closeEvent(event)

    def reject(self):
        self._teardown_session()
        super().reject()


class FilterPresetsExtension(Extension):
    """Krita extension entry point."""
    def __init__(self, parent):
        super().__init__(parent)
        self.dialog = None

    def setup(self):
        pass

    def createActions(self, window):
        action = window.createAction("filter_presets", "Filter Presets", "tools/scripts")
        action.triggered.connect(self.show_dialog)

    def show_dialog(self):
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
            dlg.close()
        except RuntimeError:
            pass


Krita.instance().addExtension(FilterPresetsExtension(Krita.instance()))