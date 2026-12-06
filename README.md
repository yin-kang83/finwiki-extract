# FinWiki Extract

中文年报财务字段抽取工具包：**候选行窗口构造 + 严格 JSON 解析 + 勾稽校验**。
Companion toolkit for the FinWiki-3B extraction model (research release).

## 安装

```bash
pip install finwiki-extract
```

## 用法

```bash
# 从报表文本抽取 5 字段（默认 stub 演示流程；Ollama 后端需本地模型）
finwiki extract --text report.txt --backend ollama

# 校验已有结果（A = L + E）
finwiki validate --json result.json
```

Python API：

```python
from finwiki_extract.core import build_messages, parse_json, validate, match
messages = build_messages(open("report.txt", encoding="utf-8").read())
obj = parse_json('{"revenue": 1, ...}')   # 容忍 markdown 包裹
report = validate(obj)                    # 勾稽校验，不硬改值
```

## 模型权重

- FinWiki-3B-v5b（Qwen2.5-3B + LoRA，GGUF q4_K_M，1.8GB）：见 `MODEL_CARD.md`；
- 权重 DOI：[10.5281/zenodo.24882685](https://doi.org/10.5281/zenodo.24882685)（Zenodo 记录含 model card/包源码；GGUF 权重 1.8GB 见仓库 Release 附件）
- **仅研究用途**，不构成投资/审计意见。

## 输出字段

`revenue` / `net_profit`（归母口径）/ `total_assets` / `total_liab` / `equity`，单位元，缺数输出 `null`。

## 许可

- 代码：MIT（见 `LICENSE`）；
- 模型权重：Apache-2.0（底座 Qwen2.5-3B-Instruct，见 `NOTICE`）；
- 训练数据不随包分发。
