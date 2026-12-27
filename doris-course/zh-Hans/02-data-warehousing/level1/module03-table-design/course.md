<a id="module-3-doris-table-models-partitioning-and-bucketing"></a>

# 模块 3　Doris 表模型、分区与分桶

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 数据仓库 · 第 1 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 模块 1 的课程沙箱 |
| 预计用时 | 约 60 分钟，阅读 25 分钟，实验 25 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 3](lab03_models_and_pruning.ipynb) · [测验 3](quiz03_models_and_data_distribution.ipynb)

<a id="module-goal"></a>

## 模块目标

按一行数据所代表的业务对象选择表模型，再根据查询条件设计分区和分桶。

<a id="learning-objectives"></a>

## 学习目标

1. 预测同一批数据写入明细模型、唯一键模型和聚合模型后的结果。
2. 为明细、当前状态和可累加指标选择表模型与键列。
3. 区分分区、分桶、排序键与业务唯一键。
4. 通过 EXPLAIN 区分分区裁剪和分桶裁剪。
5. 说明写时合并（Merge-on-Write）在唯一键表中的作用。
6. 区分计划扫描范围缩小与实测性能提升。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 3.1 三种表模型 | 7 分钟 | 预测同键写入的三种结果 |
| 3.2 先定义一行的含义 | 4 分钟 | 为明细、当前状态和指标选键 |
| 3.3 写时合并 | 3 分钟 | 解释唯一键表如何保留最新行 |
| 3.4 分区、分桶与排序键 | 6 分钟 | 区分数据布局与业务唯一性 |
| 3.5 解读执行计划 | 5 分钟 | 区分两种裁剪和实测提速 |
| 实验 3 | 25 分钟 | 比较表模型并验证分区和分桶裁剪 |
| 测验 3 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="31-three-key-models"></a>

## 3.1 三种表模型

WWI 订单 1 原价 2300.00，假设更正为 2250.00，订单 2 为 405.00。在独立实验表中依次写入原金额、更正金额和订单 2，每次等上次提交完成。若键列是订单号，三张表会给出怎样的答案？

| 模型 | 订单 1 | 订单 2 | 同键处理 |
| --- | --- | --- | --- |
| 明细模型（Duplicate Key） | 2300.00 和 2250.00 | 405.00 | 保留每一行，键只决定排序 |
| 唯一键模型（Unique Key） | 2250.00 | 405.00 | 无 Sequence 列且顺序提交时，后写覆盖先写 |
| 聚合模型（Aggregate Key） | 4550.00 | 405.00 | 按指定函数合并，本例用 SUM |

![同一批写入在三种模型下的结果](images/01-three-key-models.png)

*图 1　同样写入三行，明细表留下三条记录，唯一键表留下两笔订单的当前值，聚合表按键求和。*

**图中术语**　Ordered writes（按顺序写入） · Duplicate Key / Keep every row（明细模型保留每行） · Unique Key / Current value（唯一键模型保留当前值） · Aggregate Key / SUM（聚合模型按键求和）

4550.00 的加法正确，但两版金额不代表两笔销售。完成实验后逐表验证。

```sql
SELECT id, amount FROM orders_duplicate ORDER BY id, amount;
SELECT id, amount FROM orders_unique ORDER BY id;
SELECT id, amount FROM orders_aggregate ORDER BY id;
```

<a id="32-choose-a-model-by-what-a-row-means"></a>

## 3.2 先定义一行的含义

原始投递用明细模型保留每次输入，另记投递编号。当前状态用 `order_id` 作唯一键，模块 7 会加业务版本来处理乱序。事件历史也能用唯一键，但键应是 `event_id`，这样重复投递同一事件只留一条，不同事件也不会互相覆盖。按日期、商品等维度组合累加指标时可选聚合模型并声明 `SUM` 等函数。

<a id="33-merge-on-write"></a>

## 3.3 写时合并

旧行可能仍存在于早期 Rowset 中。写时合并（Merge-on-Write，MoW）在写入时找到旧行并标记为已替换，查询直接读取最新行，后台合并再清理旧数据。Doris 4.x 新建唯一键表默认开启，实验中显式设置。

```text
UNIQUE KEY(id)
"enable_unique_key_merge_on_write" = "true"
```

MoW 决定何时合并。哪一行更新由提交顺序或 Sequence 列决定。

<a id="34-partitions-buckets-and-sort-keys"></a>

## 3.4 分区、分桶与排序键

日报按日期分区，让昨天的查询只读昨天的数据。分区内部按订单号哈希分桶，多个 Tablet 可并行扫描。表内先按日期再按订单号排序。业务唯一键要单独考虑，若日期可更正，把日期纳入当前订单的唯一键就会把更正前后当成两笔。

**以下定义仅供阅读，由实验 3 创建和重置，实验后请勿重复执行。**

<!-- reading-only-example -->
```sql
CREATE TABLE orders_partitioned (
    order_date DATE, order_id BIGINT, amount DECIMAL(18,2)
) DUPLICATE KEY(order_date, order_id)
PARTITION BY RANGE(order_date) (
    PARTITION p_day1 VALUES [('2013-01-01'), ('2013-01-02')),
    PARTITION p_day2 VALUES [('2013-01-02'), ('2013-01-03'))
)
DISTRIBUTED BY HASH(order_id) BUCKETS 4
PROPERTIES("replication_num"="1");
```

`DUPLICATE KEY` 保留历史明细。`RANGE` 左闭右开，2013-01-02 的订单都进 `p_day2`，再按订单号哈希落到四个桶之一。桶数与 BE 数无关。单副本只适合教学沙箱。

![两个分区共八个 Tablet](images/02-partition-tablet-layout.png)

*图 2　两个日期分区各四桶，基础索引共八个 Tablet。这里没有 Rollup 或同步物化视图的额外副本。*

**图中术语**　Base index（基础索引） · P_DAY1, P_DAY2（两天的分区名） · HASH(order_id)（按订单号哈希） · Bucket 1–4（第 1 至 4 桶） · Bucket = Tablet（每区一桶对应一个 Tablet）

桶越多，能并行扫描的分片越多，管理成本也越高，应按数据量选择，参阅[分区与分桶](https://doris.apache.org/docs/4.x/table-design/data-partitioning/basic-concepts/)。

<a id="35-read-the-plan"></a>

## 3.5 解读执行计划

```sql
EXPLAIN SELECT * FROM orders_partitioned;
EXPLAIN SELECT * FROM orders_partitioned WHERE order_date = '2013-01-01';
EXPLAIN SELECT * FROM orders_partitioned
WHERE order_date = '2013-01-01' AND order_id = 1;
```

在扫描节点 `VOlapScanNode` 中查看以下字段，版本不同名称可能略有差别。

| 条件 | partitions= | tablets= |
| --- | --- | --- |
| 无 | 2/2 | 8/8 |
| 指定日期 | 1/2 | 4/4 |
| 指定日期和订单号 | 1/2 | 1/4 |

![先裁剪分区，再裁剪桶](images/03-partition-and-bucket-pruning.png)

*图 3　日期条件先裁掉一个分区，分桶列的等值条件再把剩余四个 Tablet 缩到一个。分母只统计保留的分区。*

**图中术语**　No filter（无过滤条件） · Date filter（仅按日期过滤） · Date + Order ID（同时指定日期和订单号）

<a id="pruning-must-not-change-the-answer-and-is-not-yet-a-speedup"></a>

### 裁剪要保持结果，提速需实测

```sql
SELECT COUNT(*) AS sample_orders, SUM(amount) AS order_amount
FROM orders_partitioned
WHERE order_date = '2013-01-01';
```

第一天五笔，共 3944.20。加上 `order_id = 1` 后只剩一笔 2300.00，更正发生在另一组表中。增加查询条件会改变答案，裁剪必须保持相同条件下的结果。读四分之一的 Tablet 未必快四倍，还要考虑每个 Tablet 的大小、缓存和固定开销。十笔订单很难看出差异，应在同一台机器和同一数据上结合 Profile 实测。

<a id="lab-3-model-semantics-partitioning-and-bucketing"></a>

## 实验 3　比较表模型并验证分区和分桶裁剪

打开[实验 3　比较表模型并验证分区和分桶裁剪](lab03_models_and_pruning.ipynb)。比较三种模型，观察三个计划，再为查询订单当前金额选择表模型。[拓展实验](../extensions/extension23_physical_design.ipynb) 会把相同的设计用到十万行数据上。

<a id="summary"></a>

## 小结

- 同样三次写入，明细表保留三行，唯一键表保留两笔当前订单，聚合表将订单 1 的两版金额加成 4550.00。
- 当前状态按订单号唯一，历史事件按事件号唯一，可加指标按维度组合聚合。
- 分区决定范围，分桶决定分片，排序键决定存储顺序，业务唯一性还需单独设计。
- 日期条件让计划保留 1/2 的分区，再加订单号等值条件可只读该区 1/4 的 Tablet。
- 写时合并在写入时标记同键旧行，查询读取最新行，旧数据稍后回收。
- 计划缩小只意味着预计工作量减少，应先核对结果，再在相同数据和机器上计时。

<a id="quiz-3"></a>

## 测验 3

[测验 3　Doris 表模型、分区与分桶](quiz03_models_and_data_distribution.ipynb) 含 6 道单选题，无需启动实验环境。

接下来学习[模块 4　查询外部数据与关联湖表](../module04-external-access/course.md)。

<a id="references"></a>

## 参考资料

- [明细模型](https://doris.apache.org/docs/4.x/table-design/data-model/duplicate/)
- [唯一键模型](https://doris.apache.org/docs/4.x/table-design/data-model/unique/)
- [聚合模型](https://doris.apache.org/docs/4.x/table-design/data-model/aggregate/)
- [分区与分桶](https://doris.apache.org/docs/4.x/table-design/data-partitioning/basic-concepts/)
- [数据分桶](https://doris.apache.org/docs/4.x/table-design/data-partitioning/data-bucketing/)
- [EXPLAIN](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-query/EXPLAIN/)
