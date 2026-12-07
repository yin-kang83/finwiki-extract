# -*- coding: utf-8 -*-
"""美股 XBRL-first 抽参管线（us-gaap/ifrs-full、FY 对齐、NCI 校验）
用法示例：
  python us_pipeline.py --tickers-file tickers.txt --out out.csv --audit out-audit.jsonl
  python us_pipeline.py --tickers AAPL,MSFT --max-years 5 --cache-dir cache/facts
  python us_pipeline.py --tickers-file tickers.txt --fill-gaps --text-dir data/us_filings/clean --llm-key-file keys/llm.txt

流程：
  companyfacts（缓存+重试）→ 字段回退链（us-gaap/ifrs-full）→ 财年末对齐 → 重述取最新
  → NCI 感知恒等式校验（A=L+equity_total 或 A=L+equity_parent+MI）
  → 缺口可选 LLM 补缺（美股规范 Prompt）→ 合并 → 再校验
输出：
  * CSV：每公司-年的字段值 + 校验状态 + 缺口/补缺标记
  * JSONL 审计日志：每个字段的来源（taxonomy/concept/filed）、LLM 补缺与冲突记录
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.request
from datetime import date
from pathlib import Path

FIELDS = ["revenue", "net_profit", "total_assets", "total_liab", "equity_total", "equity_parent", "minority_interest"]

REV = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax",
       "SalesRevenueNet", "RevenuesNetOfInterestExpense", "InterestAndDividendIncomeOperating", "SalesRevenueGoodsNet"]
NP = ["NetIncomeLoss", "ProfitLoss", "NetIncomeLossAvailableToCommonStockholdersBasic",
      "IncomeLossFromContinuingOperationsIncludingPortionAttributableToNoncontrollingInterest"]
EQ_TOTAL = ["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "Equity"]
EQ_PARENT = ["StockholdersEquity", "EquityAttributableToOwnersOfParent"]
MI = ["MinorityInterest", "NoncontrollingInterests"]
REV_IFRS = ["Revenue", "RevenueFromContractsWithCustomers", "RevenueFromInterest"]
NP_IFRS = ["ProfitLoss", "ProfitLossAttributableToOwnersOfParent"]


def fetch_facts(cik, cache_dir: Path, retries: int = 3) -> dict:
    cik = str(cik).zfill(10)
    cache_dir.mkdir(parents=True, exist_ok=True)
    p = cache_dir / f"{cik}.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "fin-wiki research contact@example.com"})
            with urllib.request.urlopen(req, timeout=90) as r:
                d = json.loads(r.read().decode())
            p.write_text(json.dumps(d), encoding="utf-8")
            time.sleep(0.15)  # SEC 公平访问限速
            return d
        except Exception:  # noqa: BLE001
            if i == retries - 1:
                raise
            time.sleep(2 ** i)
    raise RuntimeError("unreachable")


def _units(facts: dict, taxonomy: str, concept: str) -> list[dict]:
    t = facts.get("facts", {}).get(taxonomy, {})
    if concept not in t:
        return []
    u = t[concept].get("units", {})
    for k in ("USD", "USD/shares"):
        if k in u:
            return u[k]
    return next(iter(u.values()), [])


def _latest_filings(items: list[dict]) -> list[dict]:
    best: dict[tuple, dict] = {}
    for it in items:
        if it.get("form") not in ("10-K", "10-K/A", "20-F", "20-F/A", "40-F"):
            continue
        key = (it.get("start"), it.get("end"))
        cur = best.get(key)
        if cur is None or str(it.get("filed", "")) > str(cur.get("filed", "")):
            best[key] = it
    return list(best.values())


def pick_duration(facts: dict, concepts: list[str], fy_end: date) -> tuple[float | None, str | None]:
    for tax in ("us-gaap", "ifrs-full"):
        for c in concepts:
            for it in _latest_filings(_units(facts, tax, c)):
                if not it.get("start"):
                    continue
                try:
                    s = date.fromisoformat(it["start"]); e = date.fromisoformat(it["end"])
                except ValueError:
                    continue
                if abs((e - fy_end).days) <= 5 and 330 <= (e - s).days <= 400:
                    return float(it["val"]), f"{tax}:{c}"
    return None, None


def pick_instant(facts: dict, concepts: list[str], fy_end: date) -> tuple[float | None, str | None]:
    for tax in ("us-gaap", "ifrs-full"):
        for c in concepts:
            cands = []
            for it in _latest_filings(_units(facts, tax, c)):
                if it.get("start"):
                    continue
                try:
                    e = date.fromisoformat(it["end"])
                except ValueError:
                    continue
                if abs((e - fy_end).days) <= 10:
                    cands.append((str(it.get("filed", "")), float(it["val"])))
            if cands:
                cands.sort()
                return cands[-1][1], f"{tax}:{c}"
    return None, None


def detect_fy_ends(facts: dict) -> list[date]:
    ends: dict[int, date] = {}
    for tax, concepts in (("us-gaap", ["Assets", "LiabilitiesAndStockholdersEquity"]), ("ifrs-full", ["Assets"])):
        for c in concepts:
            for it in _latest_filings(_units(facts, tax, c)):
                if it.get("start"):
                    continue
                try:
                    e = date.fromisoformat(it["end"])
                except ValueError:
                    continue
                ends[e.year] = e
    return [ends[y] for y in sorted(ends)]


def extract(facts: dict, fy_end: date) -> tuple[dict, dict]:
    """返回 (values, sources)。"""
    v, src = {}, {}
    v["revenue"], src["revenue"] = pick_duration(facts, REV + REV_IFRS, fy_end)
    v["net_profit"], src["net_profit"] = pick_duration(facts, NP + NP_IFRS, fy_end)
    v["total_assets"], src["total_assets"] = pick_instant(facts, ["Assets"], fy_end)
    liab, liab_src = pick_instant(facts, ["Liabilities"], fy_end)
    if liab is None:
        total_le, tle_src = pick_instant(facts, ["LiabilitiesAndStockholdersEquity", "EquityAndLiabilities"], fy_end)
        eq_any, eq_src = pick_instant(facts, EQ_TOTAL + EQ_PARENT, fy_end)
        if total_le is not None and eq_any is not None:
            liab = total_le - eq_any
            liab_src = f"derived:{tle_src}−{eq_src}"
    v["total_liab"], src["total_liab"] = liab, liab_src
    v["equity_total"], src["equity_total"] = pick_instant(facts, EQ_TOTAL, fy_end)
    v["equity_parent"], src["equity_parent"] = pick_instant(facts, EQ_PARENT, fy_end)
    v["minority_interest"], src["minority_interest"] = pick_instant(facts, MI, fy_end)
    if v["equity_total"] is None and v["minority_interest"] is None and v["equity_parent"] is not None:
        v["equity_total"] = v["equity_parent"]
        src["equity_total"] = "fallback:equity_parent(no_nci)"
    return v, src


def validate(v: dict) -> str:
    a, l = v.get("total_assets"), v.get("total_liab")
    eq_t, eq_p, mi = v.get("equity_total"), v.get("equity_parent"), v.get("minority_interest")
    if a is None or l is None:
        return "incomplete"
    if eq_t is not None and abs(a - (l + eq_t)) / a <= 0.02:
        return "ok_total"
    if eq_p is not None and mi is not None and abs(a - (l + eq_p + mi)) / a <= 0.02:
        return "ok_parent_mi"
    if eq_p is not None and abs(a - (l + eq_p)) / a <= 0.02:
        return "ok_parent"
    return "identity_bad" if (eq_t or eq_p) else "incomplete"


# ---------- LLM 补缺（可选） ----------
def _load_spec(spec_path: Path) -> dict:
    return json.loads(spec_path.read_text(encoding="utf-8"))


def _llm_fill(ticker: str, year: int, text_path: Path, spec: dict, api_key: str) -> dict:
    text = text_path.read_text(encoding="utf-8", errors="ignore")
    # 复用美股窗口规则（简版：直接按行名搜索）
    lines = [f"Below are candidate rows from the {year} US 10-K. Output ONLY JSON with keys "
             f"revenue/net_profit/total_assets/total_liab/equity_parent/equity_total/minority_interest:\n"]
    pat_map = {
        "revenue": [r"Total net sales", r"Total revenues?", r"Net sales", r"Revenues"],
        "net_profit": [r"Net income", r"Net earnings"],
        "total_assets": [r"Total assets"],
        "total_liab": [r"Total liabilities"],
        "equity_parent": [r"Total stockholders[’'‘]? equity", r"Total shareholders[’'‘]? equity"],
        "equity_total": [r"Total equity"],
        "minority_interest": [r"Noncontrolling interests?", r"Non-controlling interests?"],
    }
    for f, pats in pat_map.items():
        found = []
        for pat in pats:
            for m in re.finditer(pat, text, flags=re.I):
                seg = re.sub(r"\s+", " ", text[max(0, m.start() - 90): m.start() + 260]).strip()
                if re.search(r"\d", seg) and seg not in found:
                    found.append(seg)
                if len(found) >= 2:
                    break
            if len(found) >= 2:
                break
        if found:
            lines.append(f"[{f}]")
            for i, c in enumerate(found):
                lines.append(f"{chr(65+i)}: {c}")
    user = "\n".join(lines) + "\n只输出 JSON，不要解释。"
    payload = {"model": "qwen4-max", "messages": [
        {"role": "system", "content": "You extract financial data from US 10-K filings. Output JSON only."},
        {"role": "user", "content": user}], "temperature": 0, "max_tokens": 500, "enable_thinking": False}
    req = urllib.request.Request("https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
                                 data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + api_key})
    with urllib.request.urlopen(req, timeout=120) as r:
        d = json.loads(r.read().decode())
    content = ((d.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip(), flags=re.S)
    try:
        return json.loads(s)
    except Exception:
        m = re.search(r"\{.*\}", s, flags=re.S)
        try:
            return json.loads(m.group(0)) if m else {}
        except Exception:
            return {}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tickers", help="逗号分隔 ticker")
    ap.add_argument("--tickers-file", help="每行一个 ticker")
    ap.add_argument("--max-years", type=int, default=6)
    ap.add_argument("--out", default="us_pipeline_out.csv")
    ap.add_argument("--audit", default="us_pipeline_audit.jsonl")
    ap.add_argument("--cache-dir", default="cache/facts")
    ap.add_argument("--sec-dir", default="data/sec",
                    help="SEC ticker 映射目录（company_tickers.json 所在目录）；相对运行目录解析，可用命令行覆盖")
    ap.add_argument("--fill-gaps", action="store_true")
    ap.add_argument("--text-dir", default="data/us_filings/clean",
                    help="美股 10-K 清洗文本目录；相对运行目录解析，可用命令行覆盖")
    ap.add_argument("--llm-key-file", default="keys/llm.txt",
                    help="LLM API Key 文件（第 2 行为 key）；相对运行目录解析，可用命令行覆盖")
    ap.add_argument("--spec", default="config/us_extraction_spec.json",
                    help="抽取规范 JSON（文件需自备，不随仓库分发）；相对运行目录解析，可用命令行覆盖")
    ap.add_argument("--workers", type=int, default=1)
    args = ap.parse_args()

    tickers = []
    if args.tickers:
        tickers += [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
    if args.tickers_file:
        tickers += [l.strip().upper() for l in Path(args.tickers_file).read_text(encoding="utf-8").splitlines() if l.strip()]
    if not tickers:
        raise SystemExit("需要 --tickers 或 --tickers-file")
    sec = Path(args.sec_dir)
    ticker_map_file = sec / "company_tickers.json"
    if not ticker_map_file.is_file():
        raise SystemExit(f"[错误] 缺少 SEC ticker 映射文件: {ticker_map_file}\n"
                         f"       请用 --sec-dir 指定其所在目录（相对路径按运行目录解析）。")
    tickmap = {}
    for _, v in json.loads(ticker_map_file.read_text(encoding="utf-8")).items():
        tickmap[v["ticker"]] = v["cik_str"]
    cache = Path(args.cache_dir)
    spec = None
    api_key = ""
    if args.fill_gaps:
        spec_path = Path(args.spec)
        if not spec_path.is_file():
            raise SystemExit(f"[错误] 缺少抽取规范文件: {spec_path}\n"
                             f"       该文件需自备（不随仓库分发），可用 --spec 指定其它路径"
                             f"（相对路径按运行目录解析）。")
        try:
            spec = _load_spec(spec_path)
        except (OSError, ValueError) as exc:
            raise SystemExit(f"[错误] 无法读取抽取规范文件 {spec_path}: {exc}")
        key_path = Path(args.llm_key_file)
        if not key_path.is_file():
            raise SystemExit(f"[错误] 缺少 LLM 密钥文件: {key_path}\n"
                             f"       该文件需自备，可用 --llm-key-file 指定其它路径"
                             f"（相对路径按运行目录解析）。")
        try:
            key_lines = [ln.strip() for ln in key_path.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip()]
        except OSError as exc:
            raise SystemExit(f"[错误] 无法读取 LLM 密钥文件 {key_path}: {exc}")
        if len(key_lines) < 2:
            raise SystemExit(f"[错误] LLM 密钥文件 {key_path} 至少需要 2 行非空内容（第 2 行为 API Key）。")
        api_key = key_lines[1]

    import csv
    rows, audit = [], []

    def process(tk: str) -> list[dict]:
        out = []
        if tk not in tickmap:
            return out
        try:
            facts = fetch_facts(tickmap[tk], cache)
        except Exception as exc:  # noqa: BLE001
            print("fetch fail", tk, str(exc)[:60])
            return out
        for fy in detect_fy_ends(facts)[-args.max_years:]:
            v, src = extract(facts, fy)
            status = validate(v)
            rec = {"ticker": tk, "fy_end": fy.isoformat(), **v, "validate": status}
            filled = {}
            if args.fill_gaps and status != "ok_total":
                year = fy.year
                tp = None
                for y in (year, year - 1):
                    p = Path(args.text_dir) / f"{tk}_{y}_en.txt"
                    if p.exists():
                        tp = p; break
                if tp is not None:
                    try:
                        llm = _llm_fill(tk, year, tp, spec, api_key)
                    except Exception:  # noqa: BLE001
                        llm = {}
                    for f in FIELDS:
                        if v.get(f) is None and llm.get(f) is not None:
                            try:
                                filled[f] = float(str(llm[f]).replace(",", ""))
                                rec[f] = filled[f]
                            except (TypeError, ValueError):
                                pass
                    if filled:
                        rec["validate_before_fill"] = status
                        rec["validate"] = validate({**v, **filled})
                        rec["filled_fields"] = ",".join(filled.keys())
            out.append(rec)
            out_audit = {"ticker": tk, "fy_end": fy.isoformat(), "sources": src, "validate": rec["validate"],
                         "filled_fields": rec.get("filled_fields")}
            audit.append(out_audit)
        return out

    if args.workers > 1:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(process, tk): tk for tk in tickers}
            done = 0
            for fut in as_completed(futs):
                rows.extend(fut.result())
                done += 1
                if done % 200 == 0:
                    print(f"progress {done}/{len(tickers)} rows={len(rows)}", flush=True)
    else:
        for tk in tickers:
            rows.extend(process(tk))
    if rows:
        with open(args.out, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
        with open(args.audit, "w", encoding="utf-8") as f:
            for a in audit:
                f.write(json.dumps(a, ensure_ascii=False) + "\n")
    # 汇总
    n = len(rows)
    complete = sum(1 for r in rows if all(r.get(f) is not None for f in ("revenue", "net_profit", "total_assets", "total_liab")))
    print(f"rows={n} complete4={complete} ({complete/max(1,n):.3f})")
    from collections import Counter
    print("validate:", Counter(r["validate"] for r in rows))
    print("out:", args.out, "audit:", args.audit)


if __name__ == "__main__":
    main()
