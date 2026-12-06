# -*- coding: utf-8 -*-
"""核心：候选行窗口构造、提示词、严格 JSON 解析、勾稽校验。"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from . import ALIASES, FIELDS, SYSTEM_PROMPT

NUM = re.compile(r"-?\d[\d,，]*(?:\.\d+)?")


def build_window(text: str, context: int = 2) -> str:
    """从报表文本中截取字段别名所在行及其上下文，构造候选行窗口。"""
    lines = [ln.strip() for ln in text.replace("\u3000", " ").splitlines() if ln.strip()]
    keep: List[int] = []
    for i, ln in enumerate(lines):
        if any(a in ln for names in ALIASES.values() for a in names):
            keep.extend(range(max(0, i - context), min(len(lines), i + context + 1)))
    if not keep:  # 全文回退
        return "\n".join(lines[:200])
    return "\n".join(lines[i] for i in sorted(set(keep)))


def build_messages(text: str) -> List[Dict[str, str]]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_window(text)},
    ]


def parse_json(content: str) -> Optional[Dict[str, Any]]:
    """容忍 markdown 代码块与前后噪声的 JSON 解析。"""
    s = (content or "").strip()
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    m = re.search(r"\{.*\}", s, flags=re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except Exception:
        return None
    return {f: obj.get(f) for f in FIELDS} if isinstance(obj, dict) else None


def to_yuan(value: Any, unit_hint: Optional[str] = None) -> Optional[float]:
    """数值转元：支持万元/亿元后缀提示。"""
    if value is None:
        return None
    if isinstance(value, str):
        v = NUM.search(value.replace(",", "").replace("，", ""))
        if not v:
            return None
        num = float(v.group(0))
    else:
        num = float(value)
    hint = (unit_hint or "").replace(" ", "")
    if "亿" in hint:
        num *= 1e8
    elif "万" in hint:
        num *= 1e4
    return num


def validate(record: Dict[str, Any], tol: float = 0.02) -> Dict[str, Any]:
    """勾稽校验：A = L + E；返回问题列表（不硬改值）。"""
    ta, tl, eq = record.get("total_assets"), record.get("total_liab"), record.get("equity")
    issues: List[str] = []
    if None not in (ta, tl, eq) and ta:
        try:
            diff = abs(float(tl) + float(eq) - float(ta)) / max(abs(float(ta)), 1.0)
            if diff > tol:
                issues.append(f"articulation_mismatch:{diff:.4f}")
        except Exception:
            issues.append("articulation_non_numeric")
    for f in FIELDS:
        v = record.get(f)
        if v is not None:
            try:
                if float(v) < 0 and f not in ("net_profit",):
                    issues.append(f"negative:{f}")
            except Exception:
                issues.append(f"non_numeric:{f}")
    return {"record": record, "valid": not issues, "issues": issues}


def match(pred: Any, gold: Any, tol: float = 0.01) -> bool:
    """单位容错匹配（±1%）：1e3/1e4/1e6/1e8 等换算后任一命中即视为正确。"""
    try:
        p, g = float(pred), float(gold)
    except Exception:
        return False
    if abs(p - g) / max(abs(g), 1.0) <= tol:
        return True
    for k in (1e3, 1e4, 1e6, 1e8, 1e-3, 1e-4, 1e-6, 1e-8):
        if abs(p * k - g) / max(abs(g), 1.0) <= tol:
            return True
    return False
