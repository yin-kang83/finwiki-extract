# -*- coding: utf-8 -*-
"""CLI：finwiki extract / finwiki model / finwiki validate。"""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .core import build_messages, parse_json, validate

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
MODEL_TAG = "finwiki-3b-v5b"


def _ollama_chat(messages, model=MODEL_TAG, timeout=600):
    import urllib.request

    payload = {"model": model, "messages": messages, "stream": False,
               "options": {"temperature": 0, "num_gpu": 0, "num_ctx": 4096}}
    req = urllib.request.Request(OLLAMA_URL, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())["message"]["content"]


def cmd_extract(args):
    text = open(args.text, encoding="utf-8").read() if args.text != "-" else sys.stdin.read()
    messages = build_messages(text)
    if args.backend == "ollama":
        content = _ollama_chat(messages, model=args.model)
    else:
        content = json.dumps({f: None for f in
                              ["revenue", "net_profit", "total_assets", "total_liab", "equity"]})
        print("[info] backend=stub 仅演示流程；请用 --backend ollama 或自行接入模型", file=sys.stderr)
    obj = parse_json(content)
    pretty = json.dumps(obj, ensure_ascii=False, indent=2) if obj else content
    print(pretty)
    if obj and args.validate:
        print(json.dumps(validate(obj), ensure_ascii=False, indent=2))


def cmd_us(args):
    from . import us_xbrl
    us_xbrl.main(["--tickers", args.tickers, "--max-years", str(args.max_years),
                  "--out", args.out, "--audit", args.audit, "--cache-dir", args.cache_dir])


def cmd_validate(args):
    obj = json.load(open(args.json, encoding="utf-8"))
    print(json.dumps(validate(obj), ensure_ascii=False, indent=2))


def main():
    p = argparse.ArgumentParser(prog="finwiki", description="FinWiki 中文年报财务字段抽取")
    p.add_argument("--version", action="version", version=f"finwiki {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("extract", help="从报表文本抽取 5 字段")
    e.add_argument("--text", required=True, help="文本文件路径，或 - 表示 stdin")
    e.add_argument("--backend", default="stub", choices=["stub", "ollama"])
    e.add_argument("--model", default=MODEL_TAG)
    e.add_argument("--validate", action="store_true", help="输出勾稽校验结果")
    e.set_defaults(func=cmd_extract)

    u = sub.add_parser("us-extract", help="美股 XBRL 抽取（SEC companyfacts）")
    u.add_argument("--tickers", required=True, help="逗号分隔 ticker，如 MSFT,AAPL")
    u.add_argument("--max-years", type=int, default=3)
    u.add_argument("--out", default="out-us.csv")
    u.add_argument("--audit", default="out-us-audit.jsonl")
    u.add_argument("--cache-dir", default="cache/facts")
    u.set_defaults(func=cmd_us)

    v = sub.add_parser("validate", help="校验已有 JSON 的勾稽关系")
    v.add_argument("--json", required=True)
    v.set_defaults(func=cmd_validate)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
