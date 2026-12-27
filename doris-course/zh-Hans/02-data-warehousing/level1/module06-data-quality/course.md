<a id="module-6-data-quality-and-schema-validation"></a>

# 模块 6　数据质量与表结构校验

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 数据仓库 · 第 1 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 模块 1 的课程沙箱。需要实验 5 的 `wwi_customers`，缺失时由实验 6 导入 |
| 预计用时 | 约 70 分钟，阅读 30 分钟，实验 30 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 6](lab06_validate_orders.ipynb) · [测验 6](quiz06_data_quality_and_rejection.ipynb)

<a id="module-goal"></a>

## 模块目标

让每条新订单输入都有去向，合格的进入明细表，拒收的保留原文和原因。

<a id="learning-objectives"></a>

## 学习目标

1. 区分类型检查与业务质量规则。
2. 用文本暂存原始输入，确保每条拒收记录都能追溯。
3. 用明确的规则和独立的客户维度分流合格与拒收记录。
4. 同时检查输入覆盖率、唯一性、金额和逐行结果。
5. 故意引入已知错误，验证检查能发现问题。
6. 在表结构变更前后检查影响范围。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 6.1 类型检查与业务规则 | 5 分钟 | 识别能转型却不合格的输入 |
| 6.2 暂存原始输入 | 5 分钟 | 按到达编号保留原始文本 |
| 6.3 按规则分流 | 7 分钟 | 分类后分别写入两表并追溯原文 |
| 6.4 总额之外还要检查什么？ | 5 分钟 | 核对覆盖率、唯一性、金额与明细 |
| 6.5 故意让检查失败 | 3 分钟 | 用已知错误检验检查逻辑 |
| 6.6 表结构变更的影响 | 5 分钟 | 识别新增列和类型变更的影响 |
| 实验 6 | 30 分钟 | 保留原始输入，分流拒收记录并自动校验 |
| 测验 6 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="61-type-checks-and-business-rules"></a>

## 6.1 类型检查与业务规则

即使导入成功，数据也可能有误。`not-a-number` 无法转换为 DECIMAL，缺失的订单号也无法标识订单。另一些值能通过类型检查，却违反业务约定，例如不存在的客户 999999，或本批不允许的负金额。

<a id="agree-on-a-contract-for-the-batch-first"></a>

### 先约定批次的数据契约

发送方与接收方要明确字段含义和接收条件。本批要求订单号有效、金额非负、客户存在、来源为 `COURSE_SIMULATION`。客户名单必须独立取自 WWI，若从本批输入提取，陌生客户也会被认作有效。

<a id="62-stage-the-raw-input"></a>

## 6.2 暂存原始输入

用 Stream Load 将 `raw_orders.json` 的 13 个对象导入 `orders_raw`。设 `format=json`、`strip_outer_array=true`，按对象键名与 `columns` 匹配。业务字段以文本保存，严格模式也能接收原始错误文本和空订单号。若直接转到强类型表，可能连带丢失排查所需的原文。

`input_id` 标识一次到达，`order_id` 标识订单。同一订单来两次就有两个输入编号，订单号缺失也能追溯。

| input_id | 订单号 | 金额 | 客户 | 去向 |
| --- | --- | --- | --- | --- |
| 1 至 10 | 900001 至 900010 | 合计 1400.00 | 1 至 10 | 接收 |
| 11 | 900012 | not-a-number | 1 | INVALID_AMOUNT |
| 12 | NULL | 100.00 | 1 | INVALID_ORDER_ID |
| 13 | 900013 | 100.00 | 999999 | INVALID_CUSTOMER |

<a id="63-route-with-rules"></a>

## 6.3 按规则分流

`TRY_CAST` 转换失败返回 NULL，原文仍在暂存表，参阅 [CAST 与 TRY_CAST](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/conversion/cast-expr/)。`CASE WHEN` 依次判断订单号、金额、客户、来源，命中首项后返回对应原因，均通过则为 NULL。多处错误需修正首项后再检查。

实验 6 准备好 `orders_raw` 和 `customers` 后创建该视图。

**SQL 示例，仅供阅读。** 实验 6 已包含此操作，请勿重复执行。

<!-- reading-only-example -->
```sql
CREATE VIEW orders_classified AS
SELECT *, CASE
    WHEN TRY_CAST(order_id AS BIGINT) IS NULL THEN 'INVALID_ORDER_ID'
    WHEN TRY_CAST(order_amount AS DECIMAL(12,2)) IS NULL
      OR TRY_CAST(order_amount AS DECIMAL(12,2)) < 0 THEN 'INVALID_AMOUNT'
    WHEN TRY_CAST(customer_id AS BIGINT) IS NULL THEN 'INVALID_CUSTOMER'
    WHEN TRY_CAST(customer_id AS BIGINT) NOT IN (SELECT customer_id FROM customers) THEN 'INVALID_CUSTOMER'
    WHEN data_source IS NULL OR data_source <> 'COURSE_SIMULATION' THEN 'INVALID_SOURCE'
    ELSE NULL END AS reject_reason
FROM orders_raw;
```

`customers.customer_id` 必须非空。若 `NOT IN` 的候选集合含 NULL，条件就不会对任何行返回真。输入 11 在金额处失败，13 在客户处失败。普通视图只存查询，每次访问都会重新分类。

以下两次写入由实验在建好空结果表后运行。重跑会让明细表重复追加。

**SQL 示例，仅供阅读。** 实验 6 已包含此操作，请勿重复执行。

<!-- reading-only-example -->
```sql
INSERT INTO orders_clean (
    order_id,customer_id,order_amount,status,event_version,event_id,
    event_time,paid_amount,refund_amount,region,data_source
)
SELECT order_id,customer_id,order_amount,status,event_version,event_id,
       event_time,paid_amount,refund_amount,region,data_source
FROM orders_classified WHERE reject_reason IS NULL;

INSERT INTO orders_rejected (input_id, reason)
SELECT input_id, reject_reason
FROM orders_classified WHERE reject_reason IS NOT NULL;
```

![一次分类，两个去向](images/01-quality-routing.png)

*图 1　13 条输入与独立客户维度共同决定分类。拒收原因为空的 10 条进入合格表，其余 3 条进入拒收表。*

**图中术语**　Raw inputs（原始输入） · Schematic rows（示意记录） · Independent reference（独立的参照数据） · View（分类视图） · reject_reason（拒收原因） · Two separate writes（两次独立写入）

两次写入分属不同事务。若中途失败，先重建结果表再重新分流，不能只看第一次写入成功。

<a id="trace-a-rejection-back-to-its-input"></a>

### 从拒收原因追查输入

```sql
SELECT r.input_id, r.order_id, r.order_amount, r.customer_id, x.reason
FROM orders_rejected x
JOIN orders_raw r ON x.input_id = r.input_id
ORDER BY r.input_id;
```

![从拒收记录追查原始输入](images/02-rejection-traceability.png)

*图 2　通过 input_id 关联拒收原因与原始文本，找回输入 11、12、13。保留两张表即可长期查询，无需依赖会过期的 ErrorURL。*

**图中术语**　Arrival ID（输入编号） · Business ID（业务编号） · Reason（原因） · INVALID_AMOUNT（金额无效） · INVALID_ORDER_ID（订单号无效） · INVALID_CUSTOMER（客户无效） · Original input（原始输入）

<a id="64-check-more-than-totals"></a>

## 6.4 总额之外还要检查什么？

```sql
SELECT reject_reason, COUNT(*) AS input_rows
FROM orders_classified
GROUP BY reject_reason
ORDER BY reject_reason;
```

无拒收原因的 10 条，三种原因各 1 条。还要核实每条输入恰有一个去向，既没有漏掉，也没有进入两张表。

```sql
SELECT COUNT(*) AS orders,
       COUNT(DISTINCT order_id) AS unique_orders,
       SUM(order_amount) AS amount
FROM orders_clean;
```

行数、不同订单数、总额应分别为 10、10、1400.00。核对客户与来源，所有状态应为 CREATED，支付与退款均为零。每个事件时间均须填写且早于 `2026-01-02 12:00:00`。这只是离线样本的固定截止时间，持续流程还需记录业务、导入和检查时间，区分迟到、传输延误和积压。最后逐字段与预期值比较，以免多算与少算恰好抵消。

<a id="65-make-the-checks-fail-on-purpose"></a>

## 6.5 故意让检查失败

先追加一笔重复订单。恢复后只把第二笔订单号改成第一笔的编号，其余字段不动。这次仍为十行、1400.00，却一笔重复、一笔缺失。直接调用唯一性检查，避免先被其他校验拦截。

![验证检查能发现错误](images/03-prove-validation-checks.png)

*图 3　两次制造重复都应触发唯一性错误。每次从原始输入重新分类恢复后，校验应通过。*

**图中术语**　Correct input（正确输入） · Checks pass（检查通过） · Synthetic test pair（人为构造的测试记录对） · Totals can match（总额可能一致） · Uniqueness check（唯一性检查） · Expected test failure（检查按预期失败） · Restore（恢复） · Checks pass again（检查再次通过） · Classified input（分类后的输入）

检验依据来自固定输入与规则，即使结果表写错也能独立核实。

<a id="66-when-the-schema-changes"></a>

## 6.6 表结构变更的影响

新增可空列 `order_channel` 后，旧行取 NULL，按位置写入和省略列清单的 INSERT 可能失效，`SELECT *` 会多一列。金额从税前改成含税即使类型不变，也要重新约定含义。

轻量变更（Lightweight Schema Change）如部分新增值列只改元数据，重型变更（Heavyweight Schema Change）如部分类型转换需后台重写文件。取决于操作、表模型与版本。**只在单独副本中尝试，勿改 `orders_clean`。**

```text
ALTER TABLE <separate_copy_table> ADD COLUMN order_channel VARCHAR(20) NULL;
DESC <separate_copy_table>;
SHOW ALTER TABLE COLUMN;
```

提前找出依赖列序的读写方。变更后检查定义、历史值、新批导入和下游结果。后台作业以 `SHOW ALTER TABLE COLUMN` 的 FINISHED 为准。参阅[表结构与删除拓展实验](../extensions/extension67_schema_and_delete.ipynb) 和[表结构变更](https://doris.apache.org/docs/4.x/table-design/schema-change/)。

<a id="lab-6-preserve-input-route-rejections-and-automate-validation"></a>

## 实验 6　保留原始输入，分流拒收记录并自动校验

打开[实验 6　保留原始输入，分流拒收记录并自动校验](lab06_validate_orders.ipynb)。暂存、分流并追溯 13 条输入，两次验证唯一性检查，再用 CASE 试算金额审核规则。缺少 `wwi_customers` 时实验会从[数据集](../../README.md#dataset) 单独导入。请为模块 7 保留合格订单。

<a id="summary"></a>

## 小结

- 类型检查能拦住非法金额，却不能判断客户是否存在。
- 将原始业务字段按文本保留，用 input_id 追踪每一次到达，包括缺订单号的输入。
- 按固定次序检查规则并参考独立客户维度，13 条输入中 10 条合格，3 条拒收。
- 确保每个输入恰有一个去向，再核对键、金额、时间和完整记录。
- 将第二单编号改成第一单的编号，行数和总额仍正确，唯一性检查却必须失败。
- 变更表结构前梳理列序依赖，变更后检查作业状态、历史值、新写入及下游结果。

<a id="quiz-6"></a>

## 测验 6

[测验 6　数据质量与表结构校验](quiz06_data_quality_and_rejection.ipynb) 含 6 道单选题，无需启动实验环境。

接下来学习[模块 7　数据更新、删除与事件重放](../module07-state-changes/course.md)。

<a id="references"></a>

## 参考资料

- [Stream Load 的严格模式和过滤机制](https://doris.apache.org/docs/4.x/data-operate/import/import-way/stream-load-manual/)
- [CAST 和 TRY_CAST](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/conversion/cast-expr/)
- [表结构变更](https://doris.apache.org/docs/4.x/table-design/schema-change/)
