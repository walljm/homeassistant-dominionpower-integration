"""Compatibility shim for blinker >= 1.6, which removed blinker._saferef.

selenium-wire's vendored mitmproxy (seleniumwire/thirdparty/mitmproxy/
optmanager.py) does ``import blinker._saferef`` and calls
``blinker._saferef.safe_ref(func)`` to hold weak references to option-change
subscribers. Home Assistant ships blinker >= 1.6, so importing seleniumwire
fails with "No module named 'blinker._saferef'" before login ever starts.

Importing this module registers a synthetic ``blinker._saferef`` in
``sys.modules`` that provides ``safe_ref``/``BoundMethodWeakref`` with the
original semantics (blinker vendored them from the Louie/PyDispatcher
lineage). It is a no-op when the real module exists (blinker < 1.6).

Import this before anything imports seleniumwire.
"""
from __future__ import annotations

import sys
import types
import weakref


def _install() -> None:
    try:
        import blinker._saferef  # noqa: F401

        return  # Real module exists (blinker < 1.6); nothing to do.
    except ModuleNotFoundError as err:
        # Only shim the module blinker >= 1.6 removed. Anything else —
        # blinker itself missing, or an import failure inside a real
        # _saferef — should surface loudly, not be papered over.
        if err.name != "blinker._saferef":
            raise

    import blinker

    class BoundMethodWeakref:
        """Callable weak reference to a bound method.

        Mirrors the class blinker < 1.6 provided: calling it returns the
        re-bound method while both the instance and the function are alive,
        and None afterwards.
        """

        def __init__(self, target, on_delete=None):
            def _remove(_ref, selfref=weakref.ref(self)):
                me = selfref()
                if me is not None and callable(on_delete):
                    on_delete(me)

            self.weak_self = weakref.ref(target.__self__, _remove)
            self.weak_func = weakref.ref(target.__func__, _remove)
            self.key = (id(target.__self__), id(target.__func__))
            self.__name__ = getattr(target, "__name__", "?")

        def __call__(self):
            obj = self.weak_self()
            func = self.weak_func()
            if obj is not None and func is not None:
                return func.__get__(obj)
            return None

        def __bool__(self):
            return self() is not None

        def __eq__(self, other):
            if isinstance(other, BoundMethodWeakref):
                return self.key == other.key
            return NotImplemented

        def __hash__(self):
            return hash(self.key)

        def __repr__(self):
            return f"<BoundMethodWeakref for {self.__name__}>"

    def safe_ref(target, on_delete=None):
        """Return a callable weak reference to *target*.

        Uses BoundMethodWeakref for bound methods, plain weakref.ref
        otherwise — same contract as the original blinker._saferef.safe_ref.
        """
        if getattr(target, "__self__", None) is not None:
            if not hasattr(target, "__func__"):
                raise TypeError(
                    f"safe_ref target {target!r} has __self__ but no __func__"
                )
            return BoundMethodWeakref(target, on_delete)
        if callable(on_delete):
            return weakref.ref(target, on_delete)
        return weakref.ref(target)

    mod = types.ModuleType("blinker._saferef")
    mod.__doc__ = "Synthetic blinker._saferef (removed in blinker 1.6)."
    mod.safe_ref = safe_ref
    mod.BoundMethodWeakref = BoundMethodWeakref
    sys.modules["blinker._saferef"] = mod
    blinker._saferef = mod


def _install_pkg_resources() -> None:
    """Provide pkg_resources.parse_version if setuptools is absent.

    seleniumwire's vendored kaitaistruct modules import
    ``pkg_resources.parse_version`` directly, and Python >= 3.12
    environments no longer ship setuptools by default. Only installed when
    the real pkg_resources is missing entirely.
    """
    import warnings

    try:
        with warnings.catch_warnings():
            # pkg_resources emits a DeprecationWarning/UserWarning on first
            # import; this probe only checks for its existence.
            warnings.simplefilter("ignore")
            import pkg_resources  # noqa: F401

        return
    except ImportError:
        pass

    try:
        from packaging.version import parse as parse_version
    except ImportError:
        # Last-resort comparator so this shim adds no hard dependency:
        # numeric-tuple ordering is enough for the simple X.Y.Z version
        # checks seleniumwire's vendored kaitaistruct performs.
        def parse_version(version):
            parts = []
            for part in str(version).split("."):
                digits = "".join(ch for ch in part if ch.isdigit())
                parts.append(int(digits) if digits else 0)
            return tuple(parts)

    mod = types.ModuleType("pkg_resources")
    mod.__doc__ = "Minimal pkg_resources stand-in (parse_version only)."
    mod.parse_version = parse_version
    sys.modules["pkg_resources"] = mod


_install()
_install_pkg_resources()
