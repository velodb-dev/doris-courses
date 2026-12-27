<a id="module-8-views-and-materialized-views"></a>

# 模块 8　视图与物化视图

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 数据仓库 · 第 2 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 模块 1 的课程沙箱。需要实验 7 的 `orders_current` 和 `order_events` |
| 预计用时 | 约 117 分钟，阅读 42 分钟，实验 65 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 8](lab08_views_and_materialized_views.ipynb) · [测验 8](quiz08_views_and_materialized_views.ipynb)

<a id="module-goal"></a>

## 模块目标

统一每日订单口径，按需存储结果，通过状态、数据和计划核实刷新与查询改写。

<a id="learning-objectives"></a>

## 学习目标

1. 区分普通视图保存的查询与物化视图保存的结果。
2. 按时效要求和刷新成本选择触发方式及刷新范围。
3. 创建物化视图后核实状态与数据。
4. 从 EXPLAIN 判断查询是否改写为读取物化视图，并分析未改写的原因。
5. 更换实现时保持已发布视图的列名和含义稳定。
6. 判断重复查询节省的成本能否抵消存储与维护开销。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 8.1 第二阶段用哪些数据？ | 5 分钟 | 选择合适的数据集并区分各自金额 |
| 8.2 同一个问题，两种口径 | 8 分钟 | 解释为何两种每日订单数不同 |
| 8.3 什么时候保存结果？ | 9 分钟 | 选择普通、同步或异步物化视图 |
| 8.4 刷新时机与范围 | 8 分钟 | 确定刷新时机与重算范围 |
| 8.5 如何证明查询发生了改写？ | 8 分钟 | 查看扫描对象并定位未改写的原因 |
| 8.6 保持接口约定 | 4 分钟 | 替换底层实现时保护接口 |
| 实验 8 | 65 分钟 | 统一指标口径，存储计算结果并验证查询改写 |
| 测验 8 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="81-the-data-of-level-2"></a>

## 8.1 第二阶段用哪些数据？

| 数据 | 使用范围 | 规模与口径 |
| --- | --- | --- |
| 实验 7 的 `orders_current`、`order_events` | 模块 8 至 12 的主线 | 11 单、1510.00。排除已取消的 900002 后为 10 单、1310.00。已付 250.00，已退 150.00 |
| 实验 9 导入的 `datasets/warehouse_case.json` | 实验 9 第 5 至 7 节、实验 10 第 5 至 6 节和实验 11 选修仪表板 | 10 次投递，8 单、850.00。排除取消后 7 单、800.00。统计窗口内支付 660.00 |
| 实验 5 的 WWI 历史包 | 实验 9 经 `customers` 取得客户维度 | 2013 至 2016 年共 701,846 行，其中客户 663 行 |

第一阶段仅跨两天、两笔支付，适合演示每日指标。另设案例研究跨期支付和复购，不能与主线金额相加。测性能时实验 10 另造十万笔订单。

<a id="82-one-question-two-definitions"></a>

## 8.2 同一个问题，两种口径

运营按订单最近一次事件日期统计每日订单。

```sql
SELECT DATE(event_time) AS order_date, COUNT(*) AS order_count, SUM(order_amount) AS gross_amount
FROM orders_current
GROUP BY DATE(event_time);
```

财务按创建事件日期统计，并排除已取消订单。

```sql
SELECT DATE(e.event_time) AS order_date, COUNT(*) AS order_count, SUM(o.order_amount) AS gross_amount
FROM orders_current o
JOIN order_events e ON e.order_id = o.order_id AND e.event_version = 1
WHERE o.status <> 'CANCELLED'
GROUP BY DATE(e.event_time);
```

| 日期 | 最近事件日（笔数、金额） | 创建日且未取消（笔数、金额） |
| --- | --- | --- |
| 2026-01-01 | 7、950.00 | 9、1200.00 |
| 2026-01-02 | 4、560.00 | 1、110.00 |

900001、900002、900003 都在 1 月 2 日更新，分别送达、取消和退款。第一种方法将三单都计入当天，第二种把未取消的订单归到下单日。两条 SQL 都能执行，给仪表板命名之前必须先统一含义。

课程采用第二种口径，用普通视图统一日期、过滤条件和报表列。

**SQL 示例，仅供阅读。** 实验 8 已包含此操作，请勿重复执行。

<!-- reading-only-example -->
```sql
CREATE VIEW orders_view_l2 AS
SELECT o.order_id,
       DATE(e.event_time) AS order_date,
       o.customer_id, o.status, o.order_amount, o.paid_amount, o.refund_amount, o.region
FROM orders_current o
JOIN order_events e ON e.order_id = o.order_id AND e.event_version = 1
WHERE o.status <> 'CANCELLED';
```

视图每次在最新基表上运行已保存的查询，不存行，也不自动授权（模块 12 将授权）。共十单、1310.00。`order_amount` 是税前订单金额，900003 即使已退款仍有 150.00。支付和退款另计。接口约定要写明列含义、单位、时区、空值含义和变更责任人。

<a id="83-store-a-result"></a>

## 8.3 什么时候保存结果？

![保存查询定义与保存计算结果的区别](images/01-view-materialized-comparison.png)

*图 1　普通视图按需执行查询，异步物化视图直接提供上次刷新时算好的行。*

**图中术语**　Regular view（普通视图） · Consumer query（使用方查询） · Saved definition（已保存的定义） · Base tables（基表） · Compute every query（每次查询重新计算） · Asynchronous materialized view（异步物化视图） · Refresh（刷新） · Stored daily rows（已存储的每日结果） · Read stored result（读取已保存的结果）

仪表板每几分钟重复同一连接和聚合，若能容忍适当延迟且有人维护刷新，存储结果可减少重复计算。一次性探索、查询形态多变或数据变化快于刷新时未必合算。

| 对象 | 何时计算 | 代价与限制 |
| --- | --- | --- |
| 普通视图 | 每次查询 | 每次承担查询成本 |
| 同步物化视图 | 随基表导入维护单表聚合或不同列序 | 增加写入开销，唯一键表上不能聚合 |
| 异步物化视图 | 刷新时计算单表或多表结果 | 需权衡时效与刷新成本 |

实验按相同的表、连接和过滤条件保存每日汇总。

**SQL 示例，仅供阅读。** 实验 8 已包含此操作，请勿重复执行。

<!-- reading-only-example -->
```sql
CREATE MATERIALIZED VIEW orders_daily_mv_l2
BUILD IMMEDIATE
REFRESH AUTO ON MANUAL
AS
SELECT DATE(e.event_time) AS order_date,
       COUNT(*) AS order_count,
       SUM(o.order_amount) AS gross_amount
FROM orders_current o
JOIN order_events e ON e.order_id = o.order_id AND e.event_version = 1
WHERE o.status <> 'CANCELLED'
GROUP BY DATE(e.event_time);
```

`BUILD IMMEDIATE` 触发首次构建，`REFRESH AUTO` 让 Doris 选择重算范围，`ON MANUAL` 使后续刷新由 `REFRESH MATERIALIZED VIEW` 触发。CREATE 成功只表示定义被接受，任务仍在后台运行。通过 `mv_infos('database'='<db>')` 确认 State 为 NORMAL、RefreshState 为 SUCCESS、SyncWithBaseTables 为 1，分别表示可用、最近刷新成功、仍与基表同步。再直接查表核对两天的笔数和金额。失败或超时时，从 `tasks('type'='mv')` 查看 Status、ErrorMsg。

<a id="84-refresh-when-and-how-much"></a>

## 8.4 刷新时机与范围

批次到齐后手动触发适合要求批次完整的报表。持续到达且容许延迟时，可用 `ON SCHEDULE EVERY 10 MINUTE` 定时刷新，但到点不代表迟到的批次已经到达。

分区增量刷新会重新计算受影响的分区。若一天金额从 200.00 变为 180.00，应重算得到 180.00，不能将两者相加。

![根据变更能映射到的范围刷新](images/02-partition-refresh-scope.png)

*图 2　事实表 2 月 2 日分区新增订单，只需重算对应一天（PARTIAL）。未分区客户表中客户 1 改了区域，无法定位日期，两天均重算（COMPLETE）。*

**图中术语**　Fact partition change（事实表分区变更） · One mapped date（映射到一天） · Materialized view（物化视图） · Unchanged（不变） · Recomputed（重新计算） · Partial（局部刷新） · Unpartitioned dimension（未分区的维度表） · Customer region change（客户区域变更） · No date mapping（无法映射日期） · Complete / Both partitions（全量刷新两个分区）

即使 2 月 2 日的金额未变，仍可能重新发布。用任务的 `NeedRefreshPartitions` 和新 `PartitionId` 查证。手动刷新的副本在追加订单后仍显示一笔、100.00，而普通视图马上显示两笔、150.00。同步物化视图在写入时维护，没有这段延迟。

<a id="85-prove-a-rewrite"></a>

## 8.5 如何证明查询发生了改写？

仪表板仍查 `orders_view_l2`，优化器可以透明改写为扫描物化结果。创建完成、刷新成功、直接读取结果正确，都不能证明原查询实际选择了它。

![用 EXPLAIN 确认实际选择的扫描对象](images/03-transparent-rewrite-evidence.png)

*图 3　EXPLAIN 中的扫描节点说明读取的是物化视图还是基表。候选项分为已选择、可用但未选、不可用。*

**图中术语**　Dashboard SQL（仪表板查询） · Regular view（普通视图） · Optimizer（优化器） · If chosen（选中时） · Otherwise（未选中时） · Scan target（扫描对象） · Ready ≠ Chosen（就绪不等于被选中）

| 查询 | 实验中的扫描结果 | 原因 |
| --- | --- | --- |
| 每日汇总 | orders_daily_mv_l2 | 口径吻合且被选中 |
| 每日各区域订单金额 | orders_current 和 order_events | 缺少 region，无法还原维度 |
| 仅 1 月 1 日 | 两张基表 | 无法补偿谓词 |

第三种情况中，Doris 4.1.3 先将 `DATE(event_time) = '2026-01-01'` 转为当天 00:00:00 至 23:59:59 的 `event_time` 范围。物化结果只有 `order_date`，无法执行原时间列过滤。换成模块 9 事实表的真实 DATE 列，同版本实测可改写。若基表很小，优化器仍可能因成本选择基表。未改写时依次检查状态、粒度、列和谓词覆盖范围，最后比较候选选择情况。

<a id="86-keep-the-contract"></a>

## 8.6 保持接口约定

替换底层表或改用物化视图时，保持列名、类型和含义，在相同数据上比较新旧结果。将 `gross_amount` 改名 `revenue`，或在每日一行中加入 `customer_id` 都会影响使用方，要事先沟通。每日分区域的需求应新增接口和更细粒度的物化视图，同时考虑额外存储和刷新维护。

<a id="lab-8-share-one-definition-store-its-result-and-check-the-rewrite"></a>

## 实验 8　统一指标口径，存储计算结果并验证查询改写

打开[实验 8　统一指标口径，存储计算结果并验证查询改写](lab08_views_and_materialized_views.ipynb)。统一每日订单口径，对比三份计划，在独立小表上观察过期结果、同步维护和分区刷新。最后按日期和区域构建第二张物化视图。实验对象以 `_l2` 结尾，不改实验 7 的表。

<a id="summary"></a>

## 小结

- 普通视图保存共享查询，物化视图同时保存结果。先统一创建日和取消订单口径。
- 手动或定时决定何时刷新。AUTO 能映射受影响日期时才可按分区重算。
- 分别核实物化视图可用性、上次刷新、与基表的同步状态和实际行值。
- 查看 EXPLAIN 的扫描对象和候选原因，区分维度或谓词不匹配与成本选择。
- 更换底层实现时要保留列名、类型和含义。新增区域粒度应提供独立接口。
- 重复且昂贵的查询更可能值得物化，仍需衡量写入成本、刷新延迟和维护负担。

<a id="quiz-8"></a>

## 测验 8

[测验 8　视图与物化视图](quiz08_views_and_materialized_views.ipynb) 含 6 道单选题，无需启动实验环境。

接下来学习[模块 9　数仓建模与表连接](../module09-modeling-and-joins/course.md)。

<a id="references"></a>

## 参考资料

- [CREATE VIEW](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/table-and-view/view/CREATE-VIEW/)
- [同步物化视图](https://doris.apache.org/docs/4.x/query-acceleration/materialized-view/sync-materialized-view/)
- [异步物化视图概述](https://doris.apache.org/docs/4.x/query-acceleration/materialized-view/async-materialized-view/overview/)
- [异步物化视图最佳实践](https://doris.apache.org/docs/4.x/query-acceleration/materialized-view/async-materialized-view/use-guide/)
- [CREATE ASYNC MATERIALIZED VIEW](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/table-and-view/async-materialized-view/CREATE-ASYNC-MATERIALIZED-VIEW/)
