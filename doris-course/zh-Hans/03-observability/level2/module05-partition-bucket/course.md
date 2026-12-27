# 模块 5　可观测性数据的分区与分桶

<a id="module-5-partitioning-and-bucketing-for-observability-data"></a>

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 可观测性 · 第 2 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 模块 1 中的 DOG 技术栈和 OpenTelemetry 演示应用，已开启支付故障模拟 |
| 预计用时 | 约 75 分钟，阅读 30 分钟，实验 35 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 5](lab05_partition_and_bucket.ipynb) · [测验 5](quiz05_partition_and_bucket_choices.ipynb)

<a id="module-goal"></a>

## 模块目标

让故障时段的查询只读可能命中的分区和 Tablet，并为遥测表选择分区、分桶与保留策略。

<a id="learning-objectives"></a>

## 学习目标

1. 解释分区、分桶与 Tablet 的关系。
2. 根据分区列上的过滤条件预测查询读取的分区。
3. 判断动态分区会创建和删除哪些分区。
4. 按保留期与查询模式选择分区粒度和方式。
5. 按过滤条件和数据分布选择 HASH 或 RANDOM 分桶。
6. 说明 Doris 如何确定各分区的桶数。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 任务 |
| --- | ---: | --- |
| 5.1 分区、分桶与 Tablet | 4 分钟 | 理解两级切分 |
| 5.2 遥测数据的时间分区 | 5 分钟 | 掌握动态分区和保留期 |
| 5.3 分区裁剪 | 5 分钟 | 读懂执行计划 |
| 5.4 选择分区粒度 | 4 分钟 | 比较小时、日、月分区 |
| 5.5 自动分区 | 3 分钟 | 按需建分区 |
| 5.6 HASH 与 RANDOM 分桶 | 6 分钟 | 权衡裁剪和均衡 |
| 5.7 桶数怎么定 | 3 分钟 | 估算 Tablet 大小与桶数 |
| 实验 5 | 35 分钟 | 比较故障查询的三种分桶方案 |
| 测验 5 | 10 分钟 | 完成 6 道单选题 |

<a id="51-partitions-buckets-and-tablets"></a>

## 5.1 分区、分桶与 Tablet

支付故障发生后，我们关注故障以来的订单和支付服务的扣款。少读无关数据，查询更快，也给其他查询留出资源。Doris 将表切分两次。

- **分区**按分区列的值划分数据，例如每天一个分区。查询可跳过不可能命中的分区，过期时整区删除，无需改写其他数据。
- **分桶**在每个分区内部按哈希或随机方式再次划分。每个桶是一个 **Tablet**，也是 BE 存储、复制、合并和扫描的单位。5 个分区各 10 桶就有 50 个 Tablet，同一分区内可以并行扫描。

Tablet 内的数据在 Segment 中按键排序，还有 Zone Map 和索引，模块 6 会继续探讨。分区和分桶决定查询要打开哪些 Tablet。

![时间条件选出日分区，哈希分桶列的等值条件进一步定位每个分区内的一个 Tablet。](images/01-partitions-tablets-and-pruning.png)

*先按时间缩小分区范围，再看能否裁剪桶。*

**图中术语**　PARTITION PRUNING（分区裁剪） · THEN BUCKET PRUNING（随后进行分桶裁剪） · TIME FILTER（时间过滤） · TELEMETRY TABLE（遥测数据表） · Day 1/2/3（第 1、2、3 天） · PARTITION（分区） · TABLETS（数据分片） · BUCKET PRUNING（分桶裁剪） · ILLUSTRATIVE（示意） · T1–T4（四个 Tablet 的编号）

<a id="52-time-partitions-for-telemetry"></a>

## 5.2 遥测数据的时间分区

导出器使用 `PARTITION BY RANGE(timestamp)`，启用按天划分的动态分区。

| 属性 | 取值 | 含义 |
| --- | --- | --- |
| `dynamic_partition.time_unit` | `DAY` | 每天一个分区，如 `p20261020` |
| `dynamic_partition.time_zone` | `UTC` | UTC 零点分界，与写入时间一致 |
| `dynamic_partition.end` | `1` | 提前建到明天 |
| `dynamic_partition.start` | `-7` | 删除早于七天前的分区，源自 `history_days: 7` |
| `dynamic_partition.history_partition_num` | `3` | 初始创建过去三天的分区，源自 `create_history_days: 3` |
| `dynamic_partition.buckets` | `10` | 随表创建的每个分区有十个桶 |

FE 的 `dynamic_partition_check_interval_seconds` 默认 600，即每十分钟检查一次，补建至 `end`，删除 `start` 之前的分区文件。时间早于最早分区的行无处写入，导入时会被拒绝。

`history_partition_num` 受 `start` 限制。例如 `start = -7` 时，即使设置 `history_partition_num = 10`，也只会创建过去七天的分区。实验中的 `otel_traces` 初始有过去三天、今天和明天共五个分区，可用 `SHOW PARTITIONS` 和 `SHOW DYNAMIC PARTITION TABLES` 查看。

![FE 清理早于第 -7 天的日分区，提前建到明天，初始仅回建三天。](images/02-dynamic-partition-retention.png)

*保留窗口按 UTC 日期滚动，初始回建天数由另一个属性指定。*

**图中术语**　DYNAMIC PARTITIONS UTC DAYS（按 UTC 日动态分区） · FE SCHEDULER EVERY 10 MINUTES（FE 每 10 分钟调度一次） · DYNAMIC PARTITION WINDOW（动态分区窗口） · BEFORE -7（七天以前） · DAY -7（七天前） · DAY -1（昨天） · TODAY（今天） · TOMORROW（明天） · DROP OLD（清理旧分区） · CREATE AHEAD（提前创建） · INITIAL CREATION（建表时创建） · 3 PAST DAYS + TODAY + TOMORROW（过去三天、今天和明天）

<a id="53-partition-pruning"></a>

## 5.3 分区裁剪

过滤分区列时，Doris 只读范围可能匹配的分区。用 `EXPLAIN` 查看计划，无需实际执行查询。

```text
0:VOlapScanNode
   TABLE: otel.otel_traces(otel_traces)
   PREDICATES: ((service_name = 'payment') AND (timestamp >= '2026-10-20 23:24:01.850805'))
   partitions=1/5 (p20261020)
   tablets=10/10
```

`partitions=read/total` 表示读取数和总数。示例读取五个分区中的今天，扫描该分区全部十个 Tablet。理解计划时要考虑三点。

1. Doris 也会跳过空分区。新环境中即使不按时间过滤，也可能显示 `1/5`，因为只有今天有数据。积累一周后，无时间限制的查询会读全部非空分区，短时间窗口可能仍只读一两个。
2. 过滤值必须在规划时可知。常量和 `UTC_TIMESTAMP() - INTERVAL 1 HOUR` 可用于裁剪。Doris 4.1.3 在规划时不计算 `UTC_DATE()`，可能会扫描全部非空分区。实验用 Python 预先算出昨天的边界并写成常量。
3. 只命中空分区时计划甚至没有扫描节点。

因此 Discover、仪表板和告警规则都应限定查询时段。

<a id="54-choosing-the-partition-grain"></a>

## 5.4 选择分区粒度

| 粒度 | 七天的分区数示例 | 每区十桶的 Tablet 数 | 场景 |
| --- | ---: | ---: | --- |
| 小时 | 168 | 1,680 | 日数据量大，只保留几天，按小时查 |
| 天 | 7 | 70 | 多数遥测查询，查几分钟到几天，按天清理 |
| 月 | 1（同月内） | 10 | 数据量小，保留数年 |

FE 要在内存中保存分区和 Tablet 元数据，BE 要打开、合并并上报各 Tablet 的文件。小时分区使数量增加到日分区的 24 倍。月分区也能按天查，但分区裁剪只能缩小到月份，清理也只能整月进行。无论选哪种粒度，都应设置保留策略，避免磁盘持续增长直至写满。

<a id="55-auto-partition"></a>

## 5.5 自动分区

`AUTO PARTITION` 建表时可以没有分区。导入时，Doris 按数据自动创建缺少的分区。

```sql
CREATE TABLE spans_by_service (...)
DUPLICATE KEY(timestamp, service_name)
AUTO PARTITION BY RANGE (date_trunc(timestamp, 'day')) ()
DISTRIBUTED BY HASH(service_name) BUCKETS 10
PROPERTIES ("partition.retention_count" = "7")
```

不必为无数据的历史日期或明天预建空分区，适合不定期或迟到的数据。很早的记录也能触发建分区。分区列必须为 `NOT NULL`。

自动分区本身不清理旧数据。`partition.retention_count = 7` 保留最近七个历史分区，当天和未来的分区始终保留，FE 同样每十分钟检查一次。另一种做法是搭配动态分区，预建未来分区并按 `start` 清理，模块 7 的 Litefuse 就采用这种方式。`partition.retention_count` 不能与动态分区同时使用。

<a id="56-hash-or-random-buckets"></a>

## 5.6 HASH 与 RANDOM 分桶

| 对比项 | `DISTRIBUTED BY HASH(column)` | `DISTRIBUTED BY RANDOM` |
| --- | --- | --- |
| 行的去向 | 按列值的哈希确定 | 任意桶 |
| `column = value` | 可裁剪至一桶 | 读取全部桶 |
| 均衡性 | 热门值可能造成倾斜 | 通常较均匀 |
| 适用模型 | 全部 | 明细表和不含 `REPLACE` 列的聚合表 |

实验把 Span 复制到按 `HASH(service_name)` 分十桶的表。查 `payment` 只读 `1/10`，但某次测量中 `flagd`、`frontend-proxy`、`accounting` 共占一桶，达到总行数的 38%，另一桶占 28%，还有空桶，支付所在桶却只有几十行。导入、合并和全分区扫描都可能受最大 Tablet 拖累。原表 `otel_traces` 用 RANDOM，每个 Tablet 约占十分之一。

多数查询用 `=` 或 `IN` 过滤某列，且该列取值多、分布较均匀时才适合作哈希键。例如 Litefuse 常逐条链路查询，按链路 ID 分桶。原始遥测多按时间查，服务流量又不均，用 RANDOM 更稳妥，桶内还可用 `service_name` 的倒排索引定位。

RANDOM 将一批行发到一个 Tablet，再把下一批发到下一个 Tablet，多批后趋于均衡。Stream Load 请求头设 `load_to_single_tablet: true` 时，每次导入集中到一个 Tablet，下次再换，适合频繁导入时减少小文件。课程导出器未开启此项。

![按服务名哈希能将等值查询缩到一个桶，但热门服务会造成倾斜。随机分桶更均衡，查询需要全部桶。](images/03-hash-versus-random-buckets.png)

*同时检查计划和各桶的行数，不能只看裁剪比例。*

**图中术语**　HASH OR RANDOM: PRUNING AND BALANCE（哈希与随机分桶的裁剪和均衡效果） · Bucket 1/2/3（第 1、2、3 个桶） · ONE BUCKET READ（只读一个桶） · VALUES CAN SKEW（值可能倾斜） · ALL BUCKETS READ（读取所有桶） · MORE EVEN ROWS（各桶行数更均衡） · ILLUSTRATIVE（示意）

<a id="57-how-many-buckets"></a>

## 5.7 桶数怎么定

建议压缩后每个 Tablet 约 1 至 20 GB，唯一键表尽量不超过 10 GB，Tablet 数量与集群磁盘数大致相当。过小会增加元数据和小文件，过大则复制、均衡和恢复较慢。

`BUCKETS AUTO` 根据已有非空分区的压缩大小估算新分区桶数。约 100 MB 以内一个，至 1 GB 两个，再往上每 5 GB 一个，受磁盘数及 128 的上限约束。课程表初始使用 `dynamic_partition.buckets` 的 10 桶。后续分区只有几 MB，估算为 1，小于上一分区桶数的一半，Doris 会忽略这次估算，沿用 10。生产中日数据达到 GB 级，估算会随数据增长调整。

<a id="lab-5-partitions-and-buckets-for-the-incident-window"></a>

## 实验 5　为故障时段的数据分区和分桶

打开[实验 5　为故障时段的数据分区和分桶](lab05_partition_and_bucket.ipynb)，按顺序运行各单元格。

以第一笔失败订单确定故障起点，查看动态分区，对比故障窗口、昨天和不限时间的计划。比较随机分桶、服务名哈希和链路 ID 哈希的分布与计划，查看自动创建的分区，最后查询一笔失败订单的链路。保持模块 1 的环境和故障运行。

<a id="summary"></a>

## 小结

- 分区和桶共同确定 Tablet。用 `EXPLAIN` 区分按条件裁剪和跳过空分区。
- 动态分区按时间窗口管理，自动分区随数据创建，二者都要考虑清理策略。
- 哈希分桶兼顾查询与均衡时收益最大。自动桶数参考既有分区，并对异常偏低的估计作保护。

<a id="quiz-5"></a>

## 测验 5

打开[测验 5　可观测性数据的分区与分桶](quiz05_partition_and_bucket_choices.ipynb)。共 6 道单选题，无需启动实验环境。

接着学习[模块 6　表属性、物化视图与索引](../module06-property-mv-index/course.md)。

<a id="references"></a>

## 参考资料

- [数据分区概述](https://doris.apache.org/docs/4.x/table-design/data-partitioning/overview/)
- [基本概念](https://doris.apache.org/docs/4.x/table-design/data-partitioning/basic-concepts/)
- [动态分区](https://doris.apache.org/docs/4.x/table-design/data-partitioning/dynamic-partitioning/)
- [自动分区](https://doris.apache.org/docs/4.x/table-design/data-partitioning/auto-partitioning/)
- [数据分桶](https://doris.apache.org/docs/4.x/table-design/data-partitioning/data-bucketing/)
- [Stream Load 参数（含 load_to_single_tablet）](https://doris.apache.org/docs/4.x/data-operate/import/import-way/stream-load-manual/)
- [EXPLAIN](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-query/EXPLAIN/)
