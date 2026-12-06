# -*- coding: utf-8 -*-
from finwiki_extract import us_xbrl
from finwiki_extract.core import build_messages, build_window, match, parse_json, validate


def test_parse_tolerant():
    assert parse_json('```json\n{"revenue": 1}\n```')["revenue"] == 1
    assert parse_json("noise {\"net_profit\": null} tail")["net_profit"] is None
    assert parse_json("not json") is None


def test_match_tolerant():
    assert match(1.0, 1.0)
    # 单位容错：10000 万 x 1e4 = 1e8 元，属于文档约定的换算倍率，应判为匹配
    assert match(10000, 100000000, tol=0.01) is True
    # 相差 10 倍不在允许的换算倍率内，应判为不匹配
    assert match(10000000, 100000000, tol=0.01) is False


def test_validate_articulation():
    ok = validate({"total_assets": 100, "total_liab": 40, "equity": 60})
    assert ok["valid"] is True
    bad = validate({"total_assets": 100, "total_liab": 40, "equity": 50})
    assert bad["valid"] is False and "articulation_mismatch" in bad["issues"][0]


def test_window_keeps_alias_lines():
    text = "公司概况\n资产总计 100\n负债合计 40\n所有者权益合计 60\n其他"
    w = build_window(text)
    assert "资产总计" in w and "所有者权益合计" in w
    msgs = build_messages(text)
    assert msgs[0]["role"] == "system" and len(msgs) == 2


def test_us_xbrl_main_accepts_argv_list():
    """回归：CLI 以 argv 列表调用 us_xbrl.main，不得抛 TypeError。"""
    try:
        us_xbrl.main(["--help"])
    except SystemExit as exc:
        assert exc.code == 0
    else:
        raise AssertionError("expected SystemExit from --help")
