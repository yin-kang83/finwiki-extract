# -*- coding: utf-8 -*-
"""回归测试：版本号单一来源（pyproject.toml -> 包元数据 -> fallback 常量）。"""
import importlib.metadata
import re
import sys
from pathlib import Path

import pytest

import finwiki_extract
from finwiki_extract import cli

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def _pyproject_version() -> str:
    text = PYPROJECT.read_text(encoding="utf-8")
    m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
    assert m is not None, "pyproject.toml 中未找到 project.version"
    return m.group(1)


def test_package_version_matches_pyproject():
    expected = _pyproject_version()
    assert finwiki_extract._FALLBACK_VERSION == expected, "fallback 版本常量与 pyproject.toml 不一致"
    assert finwiki_extract.__version__ == expected, "包内 __version__ 与 pyproject.toml 不一致"


def test_version_follows_installed_metadata():
    try:
        installed = importlib.metadata.version("finwiki-extract")
    except importlib.metadata.PackageNotFoundError:
        pytest.skip("未安装 finwiki-extract（源码树直接运行），跳过元数据一致性检查")
    assert finwiki_extract.__version__ == installed


def test_cli_version_matches_pyproject(monkeypatch, capsys):
    expected = _pyproject_version()
    monkeypatch.setattr(sys, "argv", ["finwiki", "--version"])
    with pytest.raises(SystemExit) as excinfo:
        cli.main()
    assert excinfo.value.code == 0
    assert capsys.readouterr().out.strip() == "finwiki %s" % expected
