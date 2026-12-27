<a id="module-2-deep-dive-into-apache-doris-architecture"></a>

# 模块 2　深入理解 Apache Doris 架构

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 实时分析 · 第 1 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 实验 1 的沙箱和 `events` 表 |
| 预计用时 | 约 75 分钟，阅读 40 分钟，实验 25 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 2](lab02_scan_less_data.ipynb) · [测验 2](quiz02_doris_architecture_and_physical_design.ipynb)

<a id="module-goal"></a>

## 模块目标

同样的查询，改变排序键后为什么可能少读几百万行？跟踪一条 SQL 从 FE 到 BE 的路径，再用执行计划和实际扫描量验证判断。

<a id="learning-objectives"></a>

## 学习目标

1. 追踪 FE 制订计划、分发计划片段和 BE 执行查询的全过程。
2. 解释列式存储与向量化执行如何减少扫描开销。
3. 说明表、分区、Tablet、Rowset 与 Segment 的层级关系以及 Compaction 的作用。
4. 比较明细、唯一键和聚合模型处理重复键的方式。
5. 区分分区、分桶、排序键和前缀索引的用途。
6. 结合 `EXPLAIN` 和查询 Profile 区分计划裁剪范围和实际扫描量。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 2.1 从 SQL 到分布式执行 | 7 分钟 | 跟踪一条查询如何拆分和调度 |
| 2.2 列存与向量化 | 6 分钟 | 说明按列读取和成批处理的作用 |
| 2.3 存储层级 | 8 分钟 | 定位分区、Tablet、Rowset 和 Segment |
| 2.4 导入事务与合并 | 6 分钟 | 解释新版本何时可见及为何需要合并 |
| 2.5 表模型与重复键 | 5 分钟 | 预测相同键再次写入的结果 |
| 2.6 如何减少扫描 | 8 分钟 | 区分分区裁剪、分桶裁剪与 Tablet 内跳读 |
| 实验 2 | 25 分钟 | 让 Doris 少扫描数据 |
| 测验 2 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="21-from-sql-to-distributed-pipelines"></a>

## 2.1 从 SQL 到分布式执行

用实验 1 的事件表按地区汇总收入。客户端只提交一条 SQL，集群可以拆成多项工作。

```sql
SELECT
    region,
    SUM(revenue) AS total_revenue
FROM events
WHERE event_time >= '2020-03-01 00:00:00'
  AND event_time <  '2020-03-02 00:00:00'
  AND event_type = 'purchase'
GROUP BY region;
```

<a id="fe-create-the-distributed-query-plan"></a>

### FE 制订分布式计划

FE 解析语法，解析名称和类型并检查权限，然后改写查询、选择物理算子、比较不同执行策略。它根据元数据裁掉不可能命中的分区和 Tablet，安排扫描、过滤、聚合、交换和结果收集，再把计划片段分发给合适的 BE。

| 层次 | 计划或源码中的名称 | 含义 |
| --- | --- | --- |
| 完整计划 | `PLAN` | 一条 SQL 的全部物理工作 |
| 计划片段 | `FRAGMENT`、`PlanFragment` | 可分发的部分，如多个 BE 并行执行局部聚合，另一片段完成最终汇总 |
| 物理算子 | `PLAN NODE`、`PlanNode` | 片段中的扫描、聚合、连接、交换等操作 |

<a id="be-execute-the-assigned-plan-fragments"></a>

### BE 执行计划片段

BE 执行分配到的算子。下游需要重新分区或收集结果时，Exchange 负责在片段间传输中间数据。

![FE 分配片段，多个 BE 计算局部汇总，经 Exchange 汇合得到最终结果。](images/01-sql-to-distributed-plan-fragments.png)

*MPP 把工作分到多个 BE，Pipeline 在单个 BE 内把算子任务调度到多个 CPU 核心。*

**图中术语**　Prune（裁剪） · Assign fragments（分配片段） · Scan fragment（扫描片段） · Partial aggregate（局部聚合） · Exchange（数据交换） · Root fragment（根片段）

FE 生成片段执行参数，BE 内部服务把片段交给管理器执行。可从[Apache Doris 项目简介](https://github.com/apache/doris)中的 [internal_service.cpp](https://github.com/apache/doris/blob/4.1.3/be/src/service/internal_service.cpp) 追踪这一过程。

<a id="22-columnar-and-vectorized-processing"></a>

## 2.2 列存与向量化

开头的查询只需 `event_time`、`event_type`、`region` 和 `revenue`，无需读取事件、用户和商品编号。

<a id="row-oriented-and-column-oriented-access"></a>

### 行存和列存

行存把一行各字段放在一起，适合读取或修改少量行中的大部分列。

```text
Row 1: event_time | event_id | user_id | event_type | region | revenue
Row 2: event_time | event_id | user_id | event_type | region | revenue
```

列存把同一列的值连续放置。Doris 内表默认用这种方式，能够裁掉无关列，同类值便于压缩，CPU 也能连续处理而无需反复拆开整行。

```text
event_time:  t1 | t2 | t3 | ...
event_type:  view | cart | purchase | ...
region:      region_01 | region_03 | region_01 | ...
revenue:     0.00 | 0.00 | 42.50 | ...
```

<a id="vectorized-execution"></a>

### 向量化执行

算子之间传递成批的列值，一次过滤一批事件类型或加总一批收入，减少逐行处理开销，还可以在适用时使用 CPU 向量指令。

![从列式 Segment 读出所需列，按批传给过滤与聚合算子。](images/02-column-batches-through-operators.png)

*列存减少读入的字节，向量化提高内存中处理这些值的效率。*

**图中术语**　Columnar segment（列式数据文件） · Selected column batch（选中列的一批值） · Vectorized execution（向量化执行）

宽表点查还可额外保留一份行存副本，同时保留列存。需权衡新增的存储与写入开销，详见[存储布局](https://doris.apache.org/docs/4.x/table-design/storage-layout-overview/)。

<a id="23-how-doris-organizes-stored-data"></a>

## 2.3 存储层级

`internal.doris_course.events` 依次指出内置 Catalog、数据库和表。再往下看它的物理组织。

![表内划分分区，每个桶对应一个 Tablet，Tablet 内有多个 Rowset，每个 Rowset 包含 Segment。](images/03-storage-hierarchy.png)

*按层次依次看生命周期、数据分布、版本和不可变文件。*

**图中术语**　Partition（分区） · Distribution slot（分桶位置） · Physical shard（物理分片） · Version unit（版本单位） · Immutable columnar file（不可变的列式文件）

<a id="partition"></a>

### 分区（Partition）

常按日期划定分区，方便整批删除过期数据，也让 FE 排除不相关的时间段。不显式分区时仍有一个默认分区。除了预先建好，还能用 `AUTO PARTITION BY RANGE (date_trunc(event_time, 'day'))`，首次写入某天时才创建该日分区。实验数据跨 26 个有记录的日期，最终有 26 个分区。

<a id="bucket-and-tablet"></a>

### 分桶与 Tablet

桶是分区内按分布规则确定的槽位，Tablet 是对应的物理分片。每个分区 10 桶，26 个分区共 260 个 Tablet。Hash 分桶令同一键值落入同一桶，合适的等值谓词可用于裁剪。随机分桶没有分桶键，无法据此裁剪。

Tablet 是分布、均衡和并行扫描的基本单位。存算一体模式下，可在多个 BE 放置副本。沙箱只放一份，生产环境按可用性与存储要求选择。

<a id="rowset"></a>

### Rowset 与数据版本

Rowset 是单个 Tablet 内带版本的数据集合。一次导入可能涉及多个 Tablet，在各自内部产生 Rowset。

<a id="segment"></a>

### Segment 列式文件

每个 Rowset 可包含多个不可变的列式 Segment 文件，其中有列数据、元数据和扫描使用的索引。数量取决于写入量与方式。另见[分区与分桶](https://doris.apache.org/docs/4.x/table-design/data-partitioning/basic-concepts/)与[数据分桶](https://doris.apache.org/docs/4.x/table-design/data-partitioning/data-bucketing/)。

<a id="24-load-transactions-and-compaction"></a>

## 2.4 导入事务与合并

<a id="from-incoming-rows-to-a-visible-version"></a>

### 从写入到可见

存算一体模式下，先为每行确定分区，再按分桶规则定位 Tablet。BE 缓冲数据并按键排序，刷盘形成 Rowset 内的 Segment。导入事务提交并发布版本后，查询就能读到这个事务的结果。无法单凭 SQL 条数推算 Rowset 和 Segment 数量。

![一次导入在多个 Tablet 发布新版本，后台在每个 Tablet 内把多个小 Rowset 改写成较少的大 Rowset。](images/04-load-transaction-and-compaction.png)

*发布决定事务何时可见，后台合并减少后续读取开销。*

**图中术语**　Incoming rows（待写入的行） · Commit + publish（提交并发布） · Visible data（可见数据） · Background compaction（后台合并） · Same logical result（逻辑结果不变）

<a id="why-compaction-is-necessary"></a>

### 为什么需要 Compaction

小批量高频导入留下许多小 Rowset，扫描时要打开和归并更多输入，增加读放大和元数据开销。BE 在后台选择同一 Tablet 内的 Rowset 合并，按表模型处理重复键并清理过期数据，保持逻辑结果不变。重写也消耗 I/O，因此系统会自行调度。

用 `SHOW TABLETS` 观察可见版本和 `VersionCount`，可以判断版本压力，不能直接数出 Rowset 或 Segment。详见[Compaction 原理](https://doris.apache.org/docs/4.x/admin-manual/trouble-shooting/compaction-principles/)和[数据合并](https://doris.apache.org/docs/4.x/key-features/data-compaction/)。

<a id="25-table-models-and-repeated-keys"></a>

## 2.5 表模型与重复键

同样三行输入，用户 1001 在同一天有两条记录。三种模型会给出什么结果？

```text
user_id | event_date | revenue
1001    | 2026-01-01 | 10.00
1002    | 2026-01-01 | 20.00
1001    | 2026-01-01 | 15.00   <- repeated Key
```

<a id="duplicate-key-model"></a>

### 明细模型（Duplicate Key）

保留每行，键用于排序，无唯一性约束。适合事件、日志等追加型数据。

```text
1001 | 2026-01-01 | 10.00
1001 | 2026-01-01 | 15.00
1002 | 2026-01-01 | 20.00
```

<a id="unique-key-model"></a>

### 唯一键模型（Unique Key）

同键 upsert 后只暴露最新的一行，适合会变化的实体状态和 CDC 数据。

```text
1001 | 2026-01-01 | 15.00
1002 | 2026-01-01 | 20.00
```

<a id="aggregate-key-model"></a>

### 聚合模型（Aggregate Key）

建表时指定值列的聚合方式。若 `revenue` 声明为 `SUM`，两笔金额会合并。

```text
1001 | 2026-01-01 | 25.00
1002 | 2026-01-01 | 20.00
```

也可按列选择 `MIN`、`MAX`、`REPLACE` 等函数，特殊类型还有其他选择。

<a id="choose-by-row-semantics"></a>

### 先确定一行的含义

要追溯每个事件用[明细模型](https://doris.apache.org/docs/4.x/table-design/data-model/duplicate/)，保留当前状态用[唯一键模型](https://doris.apache.org/docs/4.x/table-design/data-model/unique/)，按键预汇总用[聚合模型](https://doris.apache.org/docs/4.x/table-design/data-model/aggregate/)。三者都可以按键排序，优先保证语义正确。

<a id="26-how-doris-skips-work"></a>

## 2.6 如何减少扫描

<a id="four-design-tools-four-responsibilities"></a>

### 四种设计各管什么

| 设计 | 可以减少哪些工作 |
| --- | --- |
| 按天分区 | 查一天时排除其他天 |
| 按用户 Hash 分桶 | `user_id = 610871788` 在每个分区只选一个 Tablet |
| 排序键 | 把频繁过滤的值集中在相邻范围 |
| 前缀索引 | 根据排序键开头的值缩小 Tablet 内候选范围 |

<a id="prefix-index-and-leading-key-filters"></a>

### 前缀索引和首列

Doris 自动在排序键开头建立稀疏前缀索引。受类型和长度限制，列的次序很重要。比较下面两种定义。

```sql
-- Baseline sort key
DUPLICATE KEY(event_time, event_id, user_id)

-- User-first sort key
DUPLICATE KEY(user_id, event_time, event_id)
```

仅用时间范围过滤时第一种更合适。仅按用户等值查询时第二种更合适。把键加长并不能同等加速每个条件。详见[前缀索引](https://doris.apache.org/docs/4.x/table-design/index/prefix-index/)。

<a id="fe-pruning-and-be-scan-reduction"></a>

### FE 裁剪与 BE 跳读

FE 在规划时排除完整分区和 Tablet。BE 在已选中的 Tablet 内，用排序键、前缀索引、ZoneMap 最小值与最大值以及适用的二级索引跳过部分范围。谓词下推表示 BE 在扫描算子附近尽早过滤，单凭它无法判断 FE 是否做了裁剪。

![FE 根据元数据排除不相关分区和 Tablet，BE 继续跳过 Tablet 内不匹配的范围。](images/05-pruning-and-scan-reduction.png)

*先看计划要读哪些分片，再看执行时在分片内读了多少。*

**图中术语**　Query predicates（查询谓词） · FE metadata pruning（基于元数据的裁剪） · Selected tablet（选中的分片） · Candidate rows（候选行） · Predicate pushdown（谓词下推）

<a id="read-explain-as-planned-evidence"></a>

### 从 EXPLAIN 看计划

```text
partitions=1/26
tablets=1/10
PREDICATES: event_time >= ... AND user_id = ...
```

`partitions=1/26` 表示选了 26 天中的一天，`tablets=1/10` 表示在这一天的 10 个分片中选了一个。分母只包括选中分区内的 Tablet。仅按用户过滤时，可能出现 `partitions=26/26`、`tablets=26/260`，即每天选一个。`PREDICATES` 表示扫描时应用的过滤条件。

<a id="use-runtime-evidence-for-executed-work"></a>

### 用实际执行记录验证

[EXPLAIN](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-query/EXPLAIN/) 只展示计划。保持数据和结果一致，每次只改一项设计。对比计划中的比例，再从[查询 Profile](https://doris.apache.org/docs/4.x/query-acceleration/query-profile/)检查扫描行数、字节数、过滤后返回行数及耗时。缓存、Compaction 和版本会影响读数，最后还要核对两条查询的结果。详见[数据裁剪](https://doris.apache.org/docs/4.x/key-features/data-pruning/)。

<a id="lab-2-make-doris-scan-less-data"></a>

## 实验 2　让 Doris 少扫描数据

打开[实验 2　让 Doris 少扫描数据](lab02_scan_less_data.ipynb)，预计用时 25 分钟。

复用实验 1 的全部 10,158,080 行，无需访问 S3。检查存储层级，建立用户列排在首位的 `events_v2`，手动捕获 Profile，比较按用户和时间过滤的扫描量。再建立按天自动分区、按用户分桶的 `events_v3`，从存储元数据和计划判断裁剪范围。核对结果后，向三种模型写入相同的重复键。

最后先预测地区过滤能裁掉哪些分区和 Tablet，在空单元中验证。折叠的参考答案支持 Run All，不改变表数据。

<a id="summary"></a>

## 小结

- FE 制订分布式计划。BE 通过 Pipeline 执行各片段，Exchange 在片段间传递数据。
- 列存让扫描跳过无关列，向量化让算子成批处理列值。
- 表按分区和桶划分为 Tablet。每个 Tablet 内的 Rowset 包含不可变的 Segment，Compaction 通过合并 Rowset 减少读放大。
- 同键重复写入，明细模型保留每行，唯一键模型显示最新状态，聚合模型按声明的函数合并值。
- 分区与 Hash 分桶可裁掉整个存储范围，排序键与前缀索引可缩小分片内的候选范围。
- 用 `EXPLAIN` 看计划选了哪些分片，再用 Profile 看实际扫描量。先确认两次查询答案一致。

<a id="quiz-2-deep-dive-into-apache-doris-architecture"></a>

## 测验 2　深入理解 Apache Doris 架构

打开[测验 2　深入理解 Apache Doris 架构](quiz02_doris_architecture_and_physical_design.ipynb)。接下来学习[模块 3　将数据导入 Apache Doris](../module03-loading-data/course.md)。

测验有六道单选题，无需启动 Doris。

<a id="references"></a>

## 参考资料

- [Apache Doris 项目简介](https://github.com/apache/doris)
- [internal_service.cpp](https://github.com/apache/doris/blob/4.1.3/be/src/service/internal_service.cpp)
- [存储布局](https://doris.apache.org/docs/4.x/table-design/storage-layout-overview/)
- [分区与分桶](https://doris.apache.org/docs/4.x/table-design/data-partitioning/basic-concepts/)
- [数据分桶](https://doris.apache.org/docs/4.x/table-design/data-partitioning/data-bucketing/)
- [Compaction 原理](https://doris.apache.org/docs/4.x/admin-manual/trouble-shooting/compaction-principles/)
- [数据合并](https://doris.apache.org/docs/4.x/key-features/data-compaction/)
- [明细模型](https://doris.apache.org/docs/4.x/table-design/data-model/duplicate/)
- [唯一键模型](https://doris.apache.org/docs/4.x/table-design/data-model/unique/)
- [聚合模型](https://doris.apache.org/docs/4.x/table-design/data-model/aggregate/)
- [前缀索引](https://doris.apache.org/docs/4.x/table-design/index/prefix-index/)
- [数据裁剪](https://doris.apache.org/docs/4.x/key-features/data-pruning/)
- [EXPLAIN](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-query/EXPLAIN/)
- [查询 Profile](https://doris.apache.org/docs/4.x/query-acceleration/query-profile/)
- [系统架构](https://doris.apache.org/docs/4.x/features-architecture/system-architecture/)
- [自动分区](https://doris.apache.org/docs/4.x/table-design/data-partitioning/auto-partitioning/)
