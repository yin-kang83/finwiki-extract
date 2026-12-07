# -*- coding: utf-8 -*-
"""FinWiki: 中文年报财务字段抽取工具包（候选行窗口 + 严格 JSON 解析 + 勾稽校验）。"""
# 版本唯一来源为包元数据（与 pyproject.toml 的 project.version 同源）；
# 源码树未安装时回退到常量 _FALLBACK_VERSION，二者必须一致（由 tests/test_version.py 校验）。
_FALLBACK_VERSION = "0.2.0"
try:
    from importlib.metadata import version as _metadata_version
    __version__ = _metadata_version("finwiki-extract")
except Exception:  # noqa: BLE001 - 未安装（源码树直接运行）时回退到常量
    __version__ = _FALLBACK_VERSION
FIELDS = ["revenue", "net_profit", "total_assets", "total_liab", "equity"]
ALIASES = {
    "revenue": ["营业收入", "营业总收入", "主营业务收入", "营收"],
    "net_profit": ["归属于母公司所有者的净利润", "归母净利润", "净利润"],
    "total_assets": ["资产总计", "资产总额", "总资产"],
    "total_liab": ["负债合计", "负债总额", "总负债"],
    "equity": ["所有者权益合计", "股东权益合计", "净资产"],
}
SYSTEM_PROMPT = (
    "你是财务数据抽取器。只输出一个 JSON 对象，键为 revenue, net_profit, total_assets, "
    "total_liab, equity；单位统一为元；无法确定的值输出 null。不要输出解释。"
)
