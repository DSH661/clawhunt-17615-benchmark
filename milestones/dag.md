# 依赖图（DAG）— #17615

## Mermaid

```mermaid
graph TD
  M1["M1 基线复现与规格锁定<br/>initial 15/15 · starter 9/55 · goldens"]
  M2["M2 R1 预约/签到联动<br/>booking + visit 0002 · A01-A08"]
  M3["M3 R2 处方/发药/计费/审计<br/>rx + billing + audit · P01-P10 · B01-B08"]
  M4["M4 R3 检验扩展/就诊闭环<br/>labs 0002 + finalize · T01-T10 · X01-X04"]
  M5["M5 判分/判别/变异/交付<br/>55/55 · ALL OK · 12/12 · 4/4 + manifest"]

  M1 --> M2
  M2 --> M3
  M3 --> M4
  M4 --> M5
  M1 -.->|"goldens + starter-report"| M5
  M2 -.->|"verifier A 组回归"| M4
  M3 -.->|"Charge/Audit 被 R3 复用"| M4
```

## ASCII

```
M1 ──> M2 ──> M3 ──> M4 ──> M5
 │      │      │      │
 │      │      │      └── T01-T10, X01-X04 (labs R3 + finalize/closed)
 │      │      └───────── P01-P10, B01-B08 (rx/billing/audit)
 │      └──────────────── A01-A08 (booking/check-in) + L01-L09 零回归
 └─────────────────────── goldens + starter-report 9/55
```

## 关键路径

`M1 → M2 → M3 → M4 → M5`（串行 5 段；每段结束对应的 checkpoint 必须通过才进入下一段）。
- 并行可做项：M1 的 docs 与 goldens 可与 M2 编码并行；M5 的文档/记录可与判别/变异运行并行。
- 回退规则：任一轮导致 L01–L09 回归即退回上一里程碑修复；verifier 参考解非 55/55 不得进入 M5 交付。
