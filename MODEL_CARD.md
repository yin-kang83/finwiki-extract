# Model Card: FinWiki-3B-v5b

## 基本信息
- 名称：finwiki-3b-v5b
- 底座：Qwen2.5-3B-Instruct（Apache-2.0）
- 方法：LoRA（r=16, α=32）合并 + GGUF q4_K_M 量化（约 1.8GB）
- 任务：中文年报 5 字段抽取（revenue / net_profit 归母 / total_assets / total_liab / equity，单位元，缺数输出 null）
- 语言：中文
- 许可：权重 Apache-2.0（保留底座版权与许可声明）；**训练数据不随权重分发**

## 评测（研究版）
| 指标 | 结果 |
|---|---|
| 500 份扩展评测字段准确率 | 91.4%（95% CI ±1.1pp）|
| 300 份配对 vs 云端旗舰 | 92.0%（清洗口径 96.4%）vs 93.7%（98.1%）|
| JSON 合规 | 100% |
| 弃答实验（null-aware）| 应弃集弃答 76%，错值率 24% |
| 本地 q4 CPU（8GB 笔记本）| 约 101 秒/份 |

## 已知局限
1. 仅中文年报 5 字段；英文 10-K 未训练（约 60%）；
2. 黄金值噪声约 4.5%，存在双口径评测差异；
3. 未覆盖 PDF 表格与附注；
4. 可能复现少量年报片段，使用者自评合规性。

## 使用限制
- 仅供研究/辅助抽取，不构成投资、审计、法律或税务意见；
- 禁止用于伪造/篡改财务数据或规避监管。

## 推理示例（llama.cpp）
```bash
llama-cli -m finwiki-3b-v5b-q4_K_M.gguf -ngl 0 -c 3072 -n 300 --temp 0 -f prompt.txt
```

## 引用
Yin Kang. FinWiki-3B: Lightweight Financial Field Extraction from Chinese Annual Reports (Research Release), 2026. DOI: 10.5281/zenodo.24883573.
