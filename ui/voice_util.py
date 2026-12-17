# -*- coding: utf-8 -*-
"""音色下拉框统一填充：内置 30 种 + 我的克隆音色"""
from __future__ import annotations

from PyQt5.QtWidgets import QComboBox

from core.clone import list_voices
from core.voices import VOICES, category_of


def populate(combo: QComboBox, select: str | None = None,
             category: str | None = None) -> list[str]:
    """填充音色，返回与索引对应的 key 列表。

    自己克隆的音色放最前面 —— 那是用户最常用的，别让人滚到列表底部去找。
    """
    keys: list[str] = []
    combo.blockSignals(True)
    combo.clear()

    clones = list_voices()
    if clones:
        for c in clones:
            combo.addItem(f"★ {c['name']}（我的克隆音色）", "clone:" + c["id"])
            keys.append("clone:" + c["id"])
        combo.insertSeparator(combo.count())


    for v in VOICES:
        if category and category_of(v) != category:
            continue
        combo.addItem(f"{v['name']}（{v['gender']}·{v['locale']}）", v["key"])
        keys.append(v["key"])

    idx = keys.index(select) if select in keys else 0
    combo.setCurrentIndex(idx)
    combo.blockSignals(False)
    return keys
