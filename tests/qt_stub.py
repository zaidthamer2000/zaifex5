"""A tiny stand-in for PySide6 so the window's Python logic can be tested without Qt installed.

It models the few widget behaviours the window relies on (values, combo boxes, tables, signals,
synchronous threads). It cannot judge how the window LOOKS - the Windows CI job runs the real thing.
"""
import inspect
import sys
import types


def _fit_args(fn, args):
    """Like Qt: a slot may take fewer arguments than the signal provides."""
    try:
        params = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return args
    if any(p.kind == p.VAR_POSITIONAL for p in params):
        return args
    n = sum(1 for p in params if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD))
    return args[:n]


class _SigObj:
    def __init__(self):
        self.slots = []

    def connect(self, fn):
        self.slots.append(fn)

    def emit(self, *a):
        for fn in list(self.slots):
            fn(*_fit_args(fn, a))


class _SigDesc:
    def __set_name__(self, owner, name):
        self.name = "_sig_" + name

    def __get__(self, obj, owner=None):
        return self if obj is None else obj.__dict__.setdefault(self.name, _SigObj())


def Signal(*types):
    return _SigDesc()


class _ConstMeta(type):
    def __getattr__(cls, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return name


class _Consts(metaclass=_ConstMeta):
    pass


class _Noop:
    """Stands in for anything the tests do not care about: callable, chainable, has connect/emit."""

    def __call__(self, *a, **k):
        return _Noop()

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return _Noop()

    def connect(self, fn):
        pass

    def emit(self, *a):
        pass

    def __bool__(self):
        return True


class QObject:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        if name.startswith("_"):                 # private state must be set explicitly, never faked
            raise AttributeError(name)
        return _Noop()


class QRunnable:
    def __init__(self):
        pass


class QThread(QObject):
    def start(self):
        self.run()

    def wait(self, *a):
        return True


class QThreadPool:
    @staticmethod
    def globalInstance():
        return QThreadPool()

    def start(self, runnable):
        runnable.run()


class QTimer(QObject):
    timeout = Signal()

    def start(self, ms=0):
        self.started_with = ms

    @staticmethod
    def singleShot(ms, fn):
        QTimer.scheduled.append((ms, fn))

    scheduled = []


class QUrl:
    @staticmethod
    def fromLocalFile(p):
        return p


class QSettings:
    store = {}

    def __init__(self, *a):
        pass

    def value(self, key, default=None):
        return QSettings.store.get(key, default)

    def setValue(self, key, value):
        QSettings.store[key] = value


class _W(QObject):
    def __init__(self, *a, **k):
        super().__init__()
        self._enabled = True
        self._visible = True
        self._blocked = False
        self._text = a[0] if a and isinstance(a[0], str) else ""

    def setEnabled(self, v):
        self._enabled = bool(v)

    def isEnabled(self):
        return self._enabled

    def setText(self, t):
        self._text = t

    def text(self):
        return self._text

    def blockSignals(self, flag):
        self._blocked = flag

    def _emit(self, sig, *a):
        if not self._blocked:
            sig.emit(*a)

    def show(self):
        self._visible = True

    def setVisible(self, v):
        self._visible = bool(v)

    def isVisible(self):
        return self._visible

    def hide(self):
        self._visible = False

    def setWindowTitle(self, t):
        self._title = t

    def windowTitle(self):
        return getattr(self, "_title", "")

    def width(self):
        return 1240

    def height(self):
        return 800

    def layoutDirection(self):
        return "LeftToRight"


class _LayoutItem:
    def __init__(self, w):
        self.w = w

    def widget(self):
        return self.w if isinstance(self.w, _W) else None


class _Layout(QObject):
    def __init__(self, *a):
        super().__init__()
        self._items = []

    def addWidget(self, w, *a):
        self._items.append(_LayoutItem(w))

    addLayout = addWidget

    def addStretch(self, *a):
        self._items.append(_LayoutItem(None))

    addSpacing = addStretch

    def insertWidget(self, i, w, *a):
        self._items.insert(i, _LayoutItem(w))

    def addRow(self, *ws):
        for w in ws:
            self._items.append(_LayoutItem(w))

    def count(self):
        return len(self._items)

    def takeAt(self, i):
        return self._items.pop(i)


class QStackedWidget(_W):
    def __init__(self, *a):
        super().__init__()
        self._pages, self._cur = [], 0

    def addWidget(self, w):
        self._pages.append(w)

    def setCurrentIndex(self, i):
        self._cur = i

    def currentIndex(self):
        return self._cur

    def currentWidget(self):
        return self._pages[self._cur]


class QLabel(_W):
    pass


class QPushButton(_W):
    clicked = Signal()


class QCheckBox(_W):
    toggled = Signal()

    def __init__(self, *a):
        super().__init__(*a)
        self._checked = False

    def setChecked(self, v):
        v = bool(v)
        if self._checked != v:
            self._checked = v
            self._emit(self.toggled, v)

    def isChecked(self):
        return self._checked


class _Num(_W):
    valueChanged = Signal()

    def __init__(self, *a, **k):
        super().__init__()
        self._v, self._min, self._max = 0, 0, 100

    def setRange(self, a, b):
        self._min, self._max = a, b

    def setValue(self, v):
        v = max(self._min, min(self._max, v))
        if v != self._v:
            self._v = v
            self._emit(self.valueChanged, v)

    def value(self):
        return self._v


class QSlider(_Num):
    pass


class QSpinBox(_Num):
    pass


class QDoubleSpinBox(_Num):
    pass


class QLineEdit(_W, metaclass=_ConstMeta):
    pass


class _Item:
    def __init__(self):
        self.enabled = True

    def setEnabled(self, v):
        self.enabled = v


class _Model:
    def __init__(self, combo):
        self.combo = combo

    def item(self, i):
        return self.combo._items[i][2]


class QComboBox(_W):
    currentIndexChanged = Signal()

    def __init__(self, *a):
        super().__init__()
        self._items, self._i, self._edit = [], -1, ""

    def addItem(self, text, data=None):
        self._items.append((text, data, _Item()))
        if self._i < 0:
            self._i = 0
            self._emit(self.currentIndexChanged, 0)

    def addItems(self, texts):
        for t in texts:
            self.addItem(t)

    def clear(self):
        self._items, self._i = [], -1

    def count(self):
        return len(self._items)

    def currentIndex(self):
        return self._i

    def setCurrentIndex(self, i):
        if i != self._i and 0 <= i < len(self._items):
            self._i = i
            self._emit(self.currentIndexChanged, i)

    def currentData(self):
        return self._items[self._i][1] if 0 <= self._i < len(self._items) else None

    def currentText(self):
        return self._edit or (self._items[self._i][0] if 0 <= self._i < len(self._items) else "")

    def setCurrentText(self, t):
        self._edit = t

    def model(self):
        return _Model(self)

    def itemText(self, i):
        return self._items[i][0]

    def itemData(self, i):
        return self._items[i][1]


class QListWidgetItem:
    def __init__(self, text=""):
        self._t, self._data, self._icon = text, {}, None

    def text(self):
        return self._t

    def setText(self, t):
        self._t = t

    def setIcon(self, icon):
        self._icon = icon

    def setData(self, role, value):
        self._data[role] = value

    def data(self, role):
        return self._data.get(role)


class QListWidget(_W, metaclass=_ConstMeta):
    currentRowChanged = Signal()

    def __init__(self, *a):
        super().__init__()
        self._items, self._cur, self._selected = [], -1, []

    def addItem(self, item):
        self._items.append(item if isinstance(item, QListWidgetItem) else QListWidgetItem(item))

    def item(self, r):
        return self._items[r]

    def takeItem(self, r):
        return self._items.pop(r)

    def row(self, item):
        return self._items.index(item)

    def selectedItems(self):
        return [self._items[r] for r in self._selected]

    def clear(self):
        self._items, self._cur, self._selected = [], -1, []

    def count(self):
        return len(self._items)

    def currentRow(self):
        return self._cur

    def setCurrentRow(self, r):
        changed = r != self._cur
        self._cur = r
        if changed:
            self._emit(self.currentRowChanged, r)


class QPlainTextEdit(_W):
    textChanged = Signal()

    def __init__(self, *a):
        super().__init__()
        self._doc = ""

    def setPlainText(self, t):
        self._doc = t
        self._emit(self.textChanged)

    def toPlainText(self):
        return self._doc


class QImage:
    Format_RGB888 = 13

    def __init__(self, *a):
        pass

    def copy(self):
        return self


class QPixmap:
    def __init__(self, *a):
        self.loaded = False

    def loadFromData(self, data):
        self.loaded = True

    @staticmethod
    def fromImage(image):
        return QPixmap()

    def __getattr__(self, name):
        return lambda *a, **k: None


class QTableWidgetItem:
    def __init__(self, text=""):
        self._t = text

    def text(self):
        return self._t

    def setText(self, t):
        self._t = t

    def setToolTip(self, t):
        self.tip = t


class _Row:
    def __init__(self, r):
        self._r = r

    def row(self):
        return self._r


class _SelModel:
    def __init__(self, t):
        self.t = t

    def selectedRows(self):
        return [_Row(r) for r in self.t.selected]


class QTableWidget(_W):
    def __init__(self, rows=0, cols=0):
        super().__init__()
        self._rows, self.cells, self.selected = rows, {}, []

    def setRowCount(self, n):
        self._rows = n
        self.cells = {k: v for k, v in self.cells.items() if k[0] < n}

    def rowCount(self):
        return self._rows

    def insertRow(self, r):
        self._rows += 1

    def setCellWidget(self, r, c, w):
        pass

    def setItem(self, r, c, item):
        self.cells[(r, c)] = item

    def item(self, r, c):
        return self.cells.get((r, c))

    def selectionModel(self):
        return _SelModel(self)

    def horizontalHeader(self):
        return QObject()


class QProgressBar(_W):
    _val = 0

    def setValue(self, v):
        self._val = v

    def value(self):
        return self._val


class QTabWidget(_W):
    currentChanged = Signal()

    def addTab(self, w, t):
        pass

    def setTabText(self, i, t):
        pass


class QMessageBox(metaclass=_ConstMeta):
    asked = []
    answer = "No"

    @staticmethod
    def question(*a, **k):
        QMessageBox.asked.append(a)
        return QMessageBox.answer

    @staticmethod
    def information(*a, **k):
        return None

    @staticmethod
    def warning(*a, **k):
        return None


class QFileDialog:
    @staticmethod
    def getOpenFileNames(*a, **k):
        return [], ""

    @staticmethod
    def getExistingDirectory(*a, **k):
        return ""

    @staticmethod
    def getOpenFileName(*a, **k):
        return "", ""

    @staticmethod
    def getSaveFileName(*a, **k):
        return "", ""


class QInputDialog:
    answer = ("", False)

    @staticmethod
    def getText(*a, **k):
        return QInputDialog.answer


class QApplication(_W):
    _inst = None

    def __init__(self, *a):
        super().__init__()
        QApplication._inst = self

    @staticmethod
    def instance():
        return QApplication._inst or QApplication([])


class QLocalSocket(_W):
    def waitForConnected(self, ms):
        return False


class QLocalServer(_W):
    @staticmethod
    def removeServer(n):
        return True


class QDesktopServices:
    @staticmethod
    def openUrl(u):
        return True


_cache = {}


def _generic(name, base=_W):
    if name not in _cache:
        _cache[name] = _ConstMeta(name, (base,), {})
    return _cache[name]


def install():
    """Put the stub modules into sys.modules; returns a function that undoes it."""
    QSettings.store.clear()
    QMessageBox.asked.clear()
    QMessageBox.answer = "No"
    names = ("PySide6", "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtNetwork", "PySide6.QtWidgets",
             "zaidex.gui.app", "zaidex.gui.fields", "zaidex.gui.batch_page", "zaidex.gui.studio",
             "zaidex.gui.ocr_page", "zaidex.gui.speech_page", "zaidex.gui.pdf_page")
    saved = {k: sys.modules.get(k) for k in names}

    def module(name, explicit, base=_W):
        m = types.ModuleType(name)
        for k, v in explicit.items():
            setattr(m, k, v)
        m.__getattr__ = lambda attr, b=base: _generic(attr, b) if not attr.startswith("__") else (_ for _ in ()).throw(AttributeError(attr))
        return m

    core = module("PySide6.QtCore", dict(QObject=QObject, QRunnable=QRunnable, QSettings=QSettings, QThread=QThread,
                                         QThreadPool=QThreadPool, QTimer=QTimer, QUrl=QUrl, Signal=Signal, Qt=_Consts),
                  base=QObject)
    gui = module("PySide6.QtGui", dict(QDesktopServices=QDesktopServices, QImage=QImage, QPixmap=QPixmap), base=QObject)
    net = module("PySide6.QtNetwork", dict(QLocalServer=QLocalServer, QLocalSocket=QLocalSocket))
    layouts = {n: type(n, (_Layout,), {}) for n in ("QVBoxLayout", "QHBoxLayout", "QGridLayout", "QFormLayout")}
    layouts["QBoxLayout"] = type("QBoxLayout", (_Layout,), {"Direction": _Consts})
    explicit = dict(QApplication=QApplication, QCheckBox=QCheckBox, QComboBox=QComboBox, QDoubleSpinBox=QDoubleSpinBox,
                    QFileDialog=QFileDialog, QInputDialog=QInputDialog, QLabel=QLabel, QLineEdit=QLineEdit, QMessageBox=QMessageBox,
                    QListWidget=QListWidget, QListWidgetItem=QListWidgetItem, QPlainTextEdit=QPlainTextEdit,
                    QProgressBar=QProgressBar, QPushButton=QPushButton, QSlider=QSlider, QSpinBox=QSpinBox,
                    QTableWidget=QTableWidget, QTableWidgetItem=QTableWidgetItem, QStackedWidget=QStackedWidget,
                    QAbstractItemView=type("QAbstractItemView", (_Consts,), {}),
                    QHeaderView=type("QHeaderView", (_Consts,), {}), **layouts)
    wid = module("PySide6.QtWidgets", explicit)
    pkg = types.ModuleType("PySide6")
    sys.modules.update({"PySide6": pkg, "PySide6.QtCore": core, "PySide6.QtGui": gui, "PySide6.QtNetwork": net,
                        "PySide6.QtWidgets": wid})
    for name in names[5:]:                      # re-import against this stand-in
        sys.modules.pop(name, None)

    def undo():
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    return undo
