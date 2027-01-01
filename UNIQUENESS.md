# 唯一性说明（UNIQUENESS）— #17615

## 1. 与同批 EMR 题目（#17039、#17192、#18716 等）的差异

| 维度 | #17615（本题） | #17039（同域示例） | #18716（跨模块示例） |
|---|---|---|---|
| 任务类型 | 跨模块功能演进（R1 预约签到 → R2 处方/发药/计费/审计 → R3 检验开单/就诊结案） | 性能与容量（索引/分区/归档/查询重写/SLO） | 零售库存周期盘点与差异处理 |
| 数据域 | 医疗 EMR：患者/就诊/检验（500/1200/3000）+ 药品/检验目录/预约 | 医疗 EMR 病历调阅大表（10 万/100 万/150 万） | 连锁零售库存/盘点 |
| 核心正确性 | 角色门（X-EMR-Role）、处方 draft→signed→dispensed 状态机、服务端价格/范围快照防篡改、`Charge(module,source_id)` 唯一台账、库存全有或全无原子扣减、检验单状态机 + 部分唯一索引、就诊 open→closed 闭环与全模块冻结、审计只追加 DB 触发器 | P95 延迟 SLO、Seq Scan=0、分区裁剪、归档幂等 | 盘点锁、差异审批与库存调整、账实一致 |
| 参考解新增 | 4 个新应用（booking/rx/billing/audit）+ core.access + visit/labs 演进迁移（visit 0002、labs 0002、rx/billing/audit 0001） | 0002 索引 + 0003 分区归档 + archive_cold 命令 | 盘点服务/权限/移动端 |
| 判分 | 55 项独立黑盒（HTTP + 直连 SQL oracle + 迁移升级 + 并发竞争 + 审计触发器） | 56 项（G/P/E/C/R/S） | 另一套检查 |

## 2. 本题内部唯一设计点

- **三层防篡改**：字段白名单（多键 400）+ 目录/订单快照价（签方取当前价、检验取开单快照价）+ DB 约束
  （`billing_charge_unique_source`、`billing_charge_amount_nonneg`、`labs_order_pending_uniq`、
  `rx_item_unique_drug`）。
- **跨模块闭环**：`finalize` 要求所有处方已发药且无 pending 检验单；`closed` 后 7 类写操作全部 409；
  收费记录仅由 booking 签到 / rx 签方 / labs 录结果三类事件各产生一条。
- **迁移兼容**：所有演进迁移只增不删；verifier X05 在“v1 迁移 + 遗留行”的数据库上实测
  `migrate` 升级并核对回填默认值与触发器。
- **审计**：`audit_auditlog_append_only` 触发器在数据库层拒绝 UPDATE/DELETE（TRUNCATE 保留给 seed 维护），
  `GET /api/audit` 只读，失败操作与回滚不落审计。

## 3. 声明

本题不复制其他订单的题面、数据、判分器或参考解；同名通用模式（Harbor 四件套、verifier 变体/变异、
里程碑/记录）是平台规范要求的通用结构，具体题目内容、契约、数据与实现均为 #17615 独有。
