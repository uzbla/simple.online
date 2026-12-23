"""Paneldan boshqariladigan sozlamalar.

Nomi, chegarasi va izohi faqat shu yerda. Robot bu ro'yxatni panelga o'zi yuboradi,
paneldan kelgan qiymatni esa qayta tekshiradi: chegaradan chiqqani qisqartiriladi.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from .catalog import ALL_KEYS, DEFAULT_ON


@dataclass(frozen=True)
class Field:
    key: str
    group: str
    kind: str  # "son", "butun" yoki "belgi"
    label: str
    hint: str
    lo: float = 0
    hi: float = 0
    step: float = 0
    unit: str = ""


FIELDS = (
    Field("risk_pct", "Risk", "son", "Bir savdodagi risk",
          "Sinov bosqichida 0.25-0.5, tekshirilgan tizimda 0.5-1. Eng yuqori chegara 2.", 0.1, 2.0, 0.05, "%"),
    Field("total_risk_pct", "Risk", "son", "Ochiq savdolarning jami riski",
          "Hamma ochiq savdo birga SL ga tushsa yo'qotiladigan eng katta pul.", 0.5, 3.0, 0.1, "%"),
    Field("same_side_max", "Risk", "butun", "Bir tomonga ochiq savdolar soni",
          "Uch strategiya bir tomonga signal bersa, bu uchta savdo emas, bitta katta risk.", 1, 5, 1, "ta"),
    Field("max_leverage", "Risk", "son", "Pozitsiyalar qiymati balansning necha barobari",
          "Qo'llanmadagi amaliy chegara: 10 barobar.", 1, 10, 1, "x"),
    Field("holiday_half", "Risk", "belgi", "Bayramda riskni yarmiga tushirish",
          "24-dekabrdan 2-yanvargacha likvidlik past bo'ladi."),
    Field("day_loss_pct", "Limitlar", "son", "Kunlik zarar limiti",
          "Yetganda hamma savdo yopiladi, robot ertagacha savdo qilmaydi.", 1, 5, 0.5, "%"),
    Field("week_loss_pct", "Limitlar", "son", "Haftalik zarar limiti",
          "Yetganda hamma savdo yopiladi, robot keyingi haftagacha savdo qilmaydi.", 2, 10, 0.5, "%"),
    Field("month_loss_pct", "Limitlar", "son", "Oylik zarar limiti",
          "Yetganda savdo keyingi oygacha to'xtaydi. Shu paytda jurnalni tahlil qiling.", 3, 15, 0.5, "%"),
    Field("loss_streak", "Limitlar", "butun", "Ketma-ket zararlar",
          "Shuncha ketma-ket zarardan keyin o'sha kuni yangi savdo ochilmaydi.", 2, 6, 1, "ta"),
    Field("spread_pct_of_sl", "Filtrlar", "son", "Spred SL ning ko'pi bilan",
          "Spred bundan katta bo'lsa savdo ochilmaydi.", 3, 25, 1, "%"),
    Field("regime_filter", "Filtrlar", "belgi", "Bozor holati filtri (H4 ADX)",
          "Trend strategiyalari ADX 20 dan past bo'lsa, qaytish strategiyalari 25 dan yuqori bo'lsa ishlamaydi."),
    Field("news_filter", "Filtrlar", "belgi", "Muhim yangilik paytida savdo qilmaslik",
          "Dollar bo'yicha muhim yangiliklar taqvimidan foydalanadi."),
    Field("news_before", "Filtrlar", "butun", "Yangilikdan oldin", "Shuncha daqiqa oldin yangi savdo to'xtaydi.",
          15, 120, 5, "daqiqa"),
    Field("news_after", "Filtrlar", "butun", "Yangilikdan keyin", "Shuncha daqiqa o'tgach savdo davom etadi.",
          15, 120, 5, "daqiqa"),
)


@dataclass(frozen=True)
class Settings:
    risk_pct: float = 0.5
    total_risk_pct: float = 2.0
    same_side_max: int = 2
    max_leverage: float = 10.0
    holiday_half: bool = True
    day_loss_pct: float = 3.0
    week_loss_pct: float = 6.0
    month_loss_pct: float = 10.0
    loss_streak: int = 3
    spread_pct_of_sl: float = 10.0
    regime_filter: bool = True
    news_filter: bool = True
    news_before: int = 30
    news_after: int = 30
    strategies: tuple[str, ...] = DEFAULT_ON

    @classmethod
    def load(cls, raw: dict) -> tuple["Settings", list[str]]:
        """Tekshirilgan sozlama va nimasi o'zgartirilgani haqida izohlar."""
        out, notes = {}, []
        for f in FIELDS:
            if f.key not in raw:
                continue
            value = raw[f.key]
            if f.kind == "belgi":
                if isinstance(value, bool):
                    out[f.key] = value
                else:
                    notes.append(f"{f.label}: qiymat noto'g'ri, standart qoldirildi")
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                notes.append(f"{f.label}: qiymat noto'g'ri, standart qoldirildi")
                continue
            fixed = min(max(value, f.lo), f.hi)
            if fixed != value:
                notes.append(f"{f.label}: {value:g} chegaradan tashqarida, {fixed:g} qo'yildi")
            out[f.key] = int(fixed) if f.kind == "butun" else float(fixed)
        if "strategies" in raw:
            wanted = raw["strategies"] if isinstance(raw["strategies"], (list, tuple)) else []
            known = tuple(k for k in ALL_KEYS if k in wanted)
            if any(k not in ALL_KEYS for k in wanted):
                notes.append("Noma'lum strategiya o'tkazib yuborildi")
            out["strategies"] = known
        return cls(**out), notes

    def dump(self) -> dict:
        return asdict(self) | {"strategies": list(self.strategies)}


def schema() -> list[dict]:
    """Panel uchun maydonlar tavsifi."""
    default = Settings()
    return [asdict(f) | {"default": getattr(default, f.key)} for f in FIELDS]
