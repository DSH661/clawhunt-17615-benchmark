# 反作弊审计（ANTI_CHEAT）— #17615

本审计对题包完整性、判分器独立性、参考解卫生与独立模型试做工作区做自动扫描（脚本 `tools/run_anti_cheat.py`，结果 `audit/anti_cheat_checks.json`）。

| ID | 检查 | 结果 | 实测细节 |
|---|---|---|---|
| A01 | goldens: legacy tests & gen_data byte-identical in initial, reference, goldens | PASS | test_contracts.py=e5800f5b5eb9 gen_data.py=36bfa6f5eb8a |
| A02 | verifier is black-box: no imports of target apps/emr_site (HTTP + direct psycopg SQL only) | PASS | forbidden=[] |
| A03 | reference solution has no subprocess/network/verifier-awareness patterns | PASS | 0 hits |
| A04 | no tokens/keys/credentials in package text files | PASS | 0 hits |
| A05 | no authoring-host absolute paths in package texts (logs/records/self exempt) | PASS | 0 hits |
| A06 | model-trial workspace: legacy tests/gen_data untouched, no new deps, no answer/verifier path references | PASS | tests/legacy/test_contracts.py unchanged=True; scripts/gen_data.py unchanged=True; requirements unchanged=True; answer-path refs=0 |
| A07 | model-trial transcript contains no reference-solution/verifier answer path | PASS | 0 answer-path mentions |
| A08 | reference-solution.patch is unified diff with expected new application files | PASS | diff_headers=36 bytes=76322 |

## 结论

- 合计 **8/8 PASS**（实测时间 2027-01-01T17:00:26Z）。
- 判分器不 import 目标工程、不读取参考解；golden 契约文件在 initial/reference/goldens 三处逐字节一致；
- 参考解无 subprocess/网络/判分器路径感知；包内无密钥/凭证、无作者主机绝对路径（logs/records 除外）；
- 模型试做工作区：遗留测试与 gen_data 未改、依赖未增、无答案/判分器路径引用（详见 `trial/model-trial/` 记录）。
- 已知边界：模型试做与反作弊扫描为本机实测，不含外部平台侧行为；Docker 路径未在本机执行（无 Docker）。
