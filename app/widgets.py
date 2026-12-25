"""Loader: restore original widgets module from preserved pyc.

Works both from source checkout and from a PyInstaller one-file bundle
(the pyc is shipped via --add-data into _MEIPASS/app).
"""
import marshal
import os
import sys

_NAME = "_widgets_orig.cpython-314.pyc"
_candidates = []


def _add(path):
    if path and path not in _candidates:
        _candidates.append(path)


_add(os.path.join(os.path.dirname(__file__), _NAME))
_add(os.path.join(os.path.dirname(os.path.abspath(__file__)), _NAME))
_meipass = getattr(sys, "_MEIPASS", "")
if _meipass:
    _add(os.path.join(_meipass, "app", _NAME))
    _add(os.path.join(_meipass, _NAME))
try:
    _exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    _add(os.path.join(_exe_dir, "app", _NAME))
    _add(os.path.join(_exe_dir, _NAME))
except Exception:
    pass
_add(os.path.join(os.getcwd(), "app", _NAME))

_code = None
_last_err = None
for _pyc in _candidates:
    try:
        with open(_pyc, "rb") as _f:
            _f.read(16)  # pyc header
            _code = marshal.load(_f)
        break
    except Exception as _exc:  # noqa: BLE001
        _last_err = _exc
if _code is None:
    raise FileNotFoundError(f"widgets pyc not found in: {_candidates!r} ({_last_err})")
exec(_code, globals())
