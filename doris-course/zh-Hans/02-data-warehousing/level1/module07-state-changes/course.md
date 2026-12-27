<a id="module-7-data-updates-deletion-and-event-replay"></a>

# 模块 7　数据更新、删除与事件重放

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 数据仓库 · 第 1 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 模块 1 的课程沙箱。需要实验 6 的 `orders_clean` 和 `customers` |
| 预计用时 | 约 90 分钟，阅读 35 分钟，实验 45 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 7](lab07_current_state_and_replay.ipynb) · [测验 7](quiz07_state_changes_and_replay.ipynb)

<a id="module-goal"></a>

## 模块目标

处理重复、迟到和中断，既能查到每笔订单的最新状态，又能还原变更过程。

<a id="learning-objectives"></a>

## 学习目标

1. 区分当前状态、事件历史和原始投递各自的键与用途。
2. 用业务版本号处理重复和乱序事件。
3. 区分部分列更新和省略字段的整行写入。
4. 区分软删除、SQL DELETE、导入删除标记与物理回收。
5. 通过整批重放恢复中断的多表写入。
6. 用独立的支付、退款和发货记录核对当前状态。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 7.1 当前状态、事件历史与投递记录 | 5 分钟 | 按用途选择三个不同的键 |
| 7.2 业务版本与到达顺序 | 8 分钟 | 保证迟到事件不会覆盖新状态 |
| 7.3 部分列更新 | 6 分钟 | 修改指定字段并保留其他列 |
| 7.4 区分四种删除 | 6 分钟 | 区分软删除、SQL 删除、导入标记和空间回收 |
| 7.5 中断后整批重放 | 5 分钟 | 补上未完成的当前表写入 |
| 7.6 与独立业务流水对账 | 5 分钟 | 核对商品、支付、退款和发货事实 |
| 实验 7 | 45 分钟 | 处理乱序事件、保留历史并在中断后重放 |
| 测验 7 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="71-current-state-history-and-deliveries"></a>

## 7.1 当前状态、事件历史与投递记录

仪表板要回答订单现在怎样，调查退款则要知道发生过什么。实验从模块 6 的十笔合格订单初始化当前表和历史表，处理 `COURSE_SIMULATION` 模拟事件，保持 WWI 历史表不变。

| 表 | 每行代表 | 标识 |
| --- | --- | --- |
| orders_current | 一笔订单的最新状态 | `order_id` 唯一，`event_version` 定新旧 |
| order_events | 一个独立业务事件 | `event_id` 唯一 |
| event_deliveries | 一次尝试中的一次消息投递 | `attempt_id`、`delivery_id` 和原始内容 |

![订单、事件与消息投递的关系](images/01-three-record-grains.png)

*图 1　一个订单有多个事件，一个事件可能重复投递。投递编号标识消息送达，与包裹配送无关。*

**图中术语**　One-to-many（一对多） · Current state（当前状态） · Distinct events（不同的事件） · Every arrival（每次到达） · Redelivery（重复投递）

<a id="72-versions-against-arrival-order"></a>

## 7.2 业务版本与到达顺序

订单 900001 初始为版本 1。第一轮故意打乱顺序，模拟消息迟到和重复投递。

| 投递顺序 | 事件号 | 版本 | 事件状态 | 写入后的当前状态 |
| --- | --- | ---: | --- | --- |
| 1 | E08 | 4 | DELIVERED | DELIVERED，版本 4 |
| 2 | E02 | 3 | SHIPPED | DELIVERED，版本 4 |
| 3 | E01 | 2 | PAID | DELIVERED，版本 4 |
| 9 | E02 | 3 | SHIPPED（重复） | DELIVERED，版本 4 |

![业务版本优先于到达顺序](images/02-business-version-order.png)

*图 2　版本 4 先到，迟到的版本 3、2 及重复的版本 3 都不会让已送达的订单退回旧状态。*

**图中术语**　Business sequence（业务顺序） · Arrival order（到达顺序） · SHIPPED version 3 again（再次投递版本 3 的发货事件） · Current state（当前状态）

每个事件都带完整的变更后镜像（after-image），包括当时的金额、客户和支付信息，因此能跳过中间版本直接构建当前行。只含变更字段的消息则需部分列更新。

```text
UNIQUE KEY(order_id)
"enable_unique_key_merge_on_write"="true"
"function_column.sequence_col"="event_version"
```

三项依次指定订单唯一键、写时合并和 Sequence 列。只把普通列命名为 `event_version` 不会启用版本比较。版本只需在同一订单内可比，同版本不同事件须另定冲突规则。参阅 [Sequence 列与并发更新控制](https://doris.apache.org/docs/4.x/data-operate/update/unique-update-concurrent-control/)。实验后查询如下。

```sql
SELECT order_id, status, event_version, paid_amount, refund_amount
FROM orders_current
WHERE order_id IN (900001, 900003)
ORDER BY order_id;
```

| 订单 | 状态 | 版本 | 已付 | 已退 |
| --- | --- | ---: | ---: | ---: |
| 900001 | DELIVERED | 4 | 100.00 | 0.00 |
| 900003 | REFUNDED | 4 | 150.00 | 150.00 |

<a id="what-counts-as-a-safe-duplicate"></a>

### 哪些重复事件可以安全重放？

重复处理仍保持正确结果，称为幂等。相同 `event_id` 的内容必须相同。若有差异就应判冲突，不能直接覆盖。Kafka 偏移量或 binlog 位点只反映读取进度，不能代替业务版本。

<a id="73-partial-column-updates"></a>

## 7.3 部分列更新

假设取消订单 900001，只收到订单号、状态和版本。普通整行写入省略的列可能被默认值或 NULL 替换。要保留其他值，需用写时合并的唯一键表，在同一会话开启部分列更新。

实验在副本 `orders_partial_update` 预先写入 CREATED、版本 1、金额 100.00、区域 EAST。

**SQL 示例，仅供阅读。** 实验 7 已包含此操作，请勿重复执行。

<!-- reading-only-example -->
```sql
SET enable_unique_key_partial_update = true;
INSERT INTO orders_partial_update (order_id, status, event_version)
VALUES (900001, 'CANCELLED', 2);
```

实验先保存原会话设置，再用 Python 的 try/finally 保证写入成功或失败都恢复。后续写整行时不要遗留该设置。

```sql
SELECT order_id, status, event_version, order_amount, region
FROM orders_partial_update
ORDER BY order_id;
```

应变为 CANCELLED、版本 2，还要确认金额仍为 100.00，区域仍为 EAST。参阅[部分列更新](https://doris.apache.org/docs/4.x/data-operate/update/partial-column-update/)。

<a id="74-four-kinds-of-deletion"></a>

## 7.4 区分四种删除

| 方式 | 效果 |
| --- | --- |
| 软删除 `is_deleted` | 行仍在，每个查询都要主动过滤 |
| SQL DELETE | 后续普通查询不再返回目标行 |
| 导入删除标记 `__DORIS_DELETE_SIGN__` | 用 Stream Load 的 MERGE 与删除条件，或由 CDC 连接器通知唯一键表删除对应键 |
| 物理回收 | 后台 Compaction 稍后释放磁盘空间 |

写时合并的 Delete Bitmap 会标记不可见行，被覆盖的旧行也包括在内。查询不可见不能证明空间已释放。退款也不应通过删除支付表示，900003 要同时保留两笔事实。参阅[更新与删除](https://doris.apache.org/docs/4.x/data-operate/update/update-overview/)。

以下操作只在实验副本 `orders_delete_demo` 上执行。初始有 900001 和 900002。

**SQL 示例，仅供阅读。** 实验 7 已包含此操作，请勿重复执行。

<!-- reading-only-example -->
```sql
UPDATE orders_delete_demo SET is_deleted=true WHERE order_id=900001;
SELECT order_id FROM orders_delete_demo WHERE is_deleted=false ORDER BY order_id;
DELETE FROM orders_delete_demo WHERE order_id=900002;
```

软删后两行仍在，过滤后仅显示 900002。`UPDATE` 仅适用于唯一键表，对明细表或聚合表会报 `Only unique table could be updated`。条件 DELETE 也可用于明细表。

```sql
SELECT order_id, is_deleted, status
FROM orders_delete_demo
ORDER BY order_id;
```

删除 900002 后只返回 900001、true、CREATED。导入删除标记见[拓展实验](../extensions/extension67_schema_and_delete.ipynb) 第 2 节。版本 2 删除后，重放版本 1 无效，显式写入版本 3 才能恢复。

<a id="75-replay-after-an-interruption"></a>

## 7.5 中断后整批重放

![中断后重放整批数据](images/03-interrupted-write-replay.png)

*图 3　投递和历史已写入，当前表尚未写入时模拟中断。重放整批才能补上漏写的当前状态。*

**图中术语**　Record delivery（记录每次投递） · Write history（写入历史） · Interruption（中断） · Current not written（当前状态尚未写入） · Separate writes（分步写入） · Every arrival（每次到达） · History / Once（历史事件只保留一次） · Highest event_version（最高业务版本）

三张表分步写入，不在同一事务中。若跳过历史表已有的事件，也会跳过尚未完成的当前表写入。按各自粒度处理重放后，当前表十笔原单加一笔新单，历史表十个初始事件加八个不同事件，原始投递包含中断前一次和两轮各九次。

```sql
SELECT 'current' AS record_type, COUNT(*) AS rows_count FROM orders_current
UNION ALL
SELECT 'history' AS record_type, COUNT(*) AS rows_count FROM order_events
UNION ALL
SELECT 'deliveries' AS record_type, COUNT(*) AS rows_count FROM event_deliveries
ORDER BY record_type;
```

重复投递增加投递记录，当前表和历史表不变。本例从文件重放模拟事件，只中断处理步骤，不中断数据库，无需搭建真实 CDC 环境。真实 CDC 还依赖日志位点、快照切换与连接器恢复。参阅[持续导入](../module05-ingestion/optional05_continuous_ingestion.md) 和[实验 5B](../module05-ingestion/optional05_flink_mysql_cdc.ipynb) 的 MySQL binlog 演练，了解如何受控停机并从保存点恢复，两者均未覆盖源库故障或日志已被清理的情况。

<a id="76-reconcile-with-an-independent-ledger"></a>

## 7.6 与独立业务流水对账

`business_events.json` 分开记录商品、支付、退款和发货。逐单核对明细金额、已付和已退。退款应关联同单支付，发货应关联订单，客户和商品均须存在于 WWI 维度中。

```sql
SELECT SUM(order_amount) AS orders_amount,
       SUM(paid_amount) AS paid,
       SUM(refund_amount) AS refunded,
       SUM(paid_amount - refund_amount) AS net_receipts
FROM orders_current;
```

订单金额 1510.00，已付 250.00，已退 150.00，净收款 100.00。900003 支付和退款各 150.00，只有净额为零。这些模拟交易与 WWI 账户收款分开核算。

<a id="lab-7-resolve-out-of-order-events-preserve-history-and-replay-recoverably"></a>

## 实验 7　处理乱序事件、保留历史并在中断后重放

打开[实验 7　处理乱序事件、保留历史并在中断后重放](lab07_current_state_and_replay.ipynb)。先观察正常、重复与迟到事件，再中断并重放两次，核对 11 笔订单、18 个事件和 19 次投递。用独立流水对账后，在副本上练习更新和删除。若缺少 `wwi_products` 会自动补入。第二阶段从[视图与物化视图](../../level2/module08-views-materialized-views/course.md) 开始。

<a id="summary"></a>

## 小结

- 当前状态按订单号保存，历史按事件号去重，原始投递逐次记录。
- Sequence 列按业务版本选取新状态。重复事件须内容相同，迟到的旧版本不能让状态倒退。
- 在写时合并的唯一键表上开启部分列更新，才能在修改状态时保留未提供的金额和区域。
- 软删除需要查询过滤，DELETE 和导入删除标记让数据不可见，物理回收另有时机。
- 中断后重放整批，最终有 11 笔当前订单、18 个独立事件和 19 次投递。
- 用独立流水核对下单 1510.00、已付 250.00、已退 150.00。净收款为 100.00，退款不抹去支付。

<a id="quiz-7"></a>

## 测验 7

[测验 7　数据更新、删除与事件重放](quiz07_state_changes_and_replay.ipynb) 含 6 道单选题，无需启动实验环境。

接下来学习[模块 8　视图与物化视图](../../level2/module08-views-materialized-views/course.md)。

<a id="references"></a>

## 参考资料

- [唯一键模型](https://doris.apache.org/docs/4.x/table-design/data-model/unique/)
- [Sequence 列与并发更新控制](https://doris.apache.org/docs/4.x/data-operate/update/unique-update-concurrent-control/)
- [部分列更新](https://doris.apache.org/docs/4.x/data-operate/update/partial-column-update/)
- [更新与删除](https://doris.apache.org/docs/4.x/data-operate/update/update-overview/)
- [DELETE](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-modification/DML/DELETE/)
- [Compaction 原理](https://doris.apache.org/docs/4.x/admin-manual/trouble-shooting/compaction-principles/)
