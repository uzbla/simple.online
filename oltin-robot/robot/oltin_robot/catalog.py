"""Hamma strategiyalar ro'yxati (raqami qo'llanmadagidek)."""
from . import strategies  # noqa: F401  (ro'yxatdan o'tkazish uchun)
from .setups import GROUPS, STRATEGIES, Spec

STRATEGIES = dict(sorted(STRATEGIES.items()))
DEFAULT_ON = ("1:H1", "12:H4", "23:H1", "28:M15", "31:H1")
ALL_KEYS = tuple(f"{sid}:{tf}" for sid, s in STRATEGIES.items() for tf in s.tfs)

__all__ = ["ALL_KEYS", "DEFAULT_ON", "GROUPS", "STRATEGIES", "Spec"]
