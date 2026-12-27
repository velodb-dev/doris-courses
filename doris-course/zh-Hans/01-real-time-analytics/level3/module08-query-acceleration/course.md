<a id="module-8-accelerating-queries-in-apache-doris"></a>

# 模块 8　用 Apache Doris 加速查询

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 实时分析 · 第 3 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 课程沙箱、实验 4 的 `events_modelled` 和实验 6 的 `dim_products` |
| 预计用时 | 约 120 分钟，阅读 55 分钟，实验 55 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 8](lab08_accelerate_queries.ipynb) · [测验 8](quiz08_acceleration_choices.ipynb)

<a id="module-goal"></a>

## 模块目标

仪表板反复统计收入，客服则偶尔追查一件商品的事件。前者可能受益于预计算，后者更需要快速定位明细。用相同输入和完整结果检验每项设计。

<a id="learning-objectives"></a>

## 学习目标

1. 区分普通视图、手动写入的汇总表、同步物化视图和异步物化视图。
2. 按 SQL 范围、时效性、写入及刷新成本选择同步或异步物化。
3. 检查已有结果是否保留新查询所需的维度与指标状态。
4. 根据谓词选择倒排索引、BloomFilter 或 NGram BloomFilter 索引。
5. 分别核实构建状态、计划选择、统计信息和执行证据。
6. 判断节省的读取成本能否抵消存储、写入及刷新开销。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 8.1 明确答案与证据 | 6 分钟 | 固定数据范围和粒度 |
| 8.2 普通视图 | 5 分钟 | 判断哪些查询逻辑可以复用 |
| 8.3 同步物化视图 | 8 分钟 | 让单表汇总随写入更新 |
| 8.4 异步物化视图 | 8 分钟 | 控制多表结果的刷新与时效 |
| 8.5 判断能否改写 | 7 分钟 | 检查维度、粒度和指标状态 |
| 8.6 二级索引 | 9 分钟 | 根据谓词选择明细访问路径 |
| 8.7 理解优化器 | 6 分钟 | 检查可用状态、统计信息与成本选择 |
| 8.8 评估收益 | 6 分钟 | 权衡读取节省与存储、写入、刷新开销 |
| 实验 8 | 55 分钟 | 用视图和索引加速查询 |
| 测验 8 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="81-define-the-answer-before-reducing-the-work"></a>

## 8.1 明确答案与证据

<a id="keep-the-population-explicit"></a>

### 固定统计范围

地区报表按地区统计指定时间内的购买事件总数和精确收入。类别报表还要连接商品维表，内连接会排除未匹配的商品。先写清每行含义、数据需要多新、查询频次和当前资源瓶颈。

<a id="separate-three-kinds-of-evidence"></a>

### 分别收集三类证据

完整结果检验行和值是否正确。`EXPLAIN` 说明计划读取什么表、索引或物化视图。Query Profile 记录一次执行中各算子、实例实际承担的工作。

![先验证基准结果，再改动一个因素，核对完整输出，然后对比计划和运行计数。](images/01-acceleration-evidence-loop.png)

*结果相同、计划选中目标结构、执行工作量下降是三项不同的结论。*

**图中术语**　Define the answer（定义目标结果） · Record a baseline（记录基准） · Change one variable（只改一个因素） · Selected physical path（选中的物理路径）

<a id="82-reuse-query-logic-with-a-regular-view"></a>

## 8.2 普通视图

把多个报表共用的购买条件定义为普通视图。

```sql
CREATE VIEW purchase_events AS
SELECT event_time, event_id, user_id, product_id, region, revenue
FROM event_detail
WHERE event_type = 'purchase';
```

再通过该视图汇总收入。

```sql
SELECT region,
       COUNT(*) AS event_count,
       SUM(revenue) AS total_revenue
FROM purchase_events
GROUP BY region;
```

<a id="do-not-confuse-four-forms-of-reuse"></a>

### 区分四种复用方式

![CTE 在语句内命名，普通视图保存定义，手动汇总表和物化视图都保存计算结果。](images/02-four-forms-of-reuse.png)

*手动汇总表需要外部流程维护。物化视图由 Doris 按机制维护或刷新。*

**图中术语**　Statement scope（语句范围） · Regular view（普通视图） · Manual summary（手动汇总） · External process（外部流程） · Materialized view（物化视图）

CTE 只在当前语句有效，不承诺物化。普通视图可被多条语句引用，每次查询仍需读取当前源数据。

<a id="what-the-evidence-should-show"></a>

### 如何验证

先对比直接查询和通过视图查询的全部地区及指标，再查计划选中的扫描对象和 Profile 中基表扫描的实际行数。只有定义相同，无法推断物理工作量变少。

<a id="83-keep-a-supported-single-table-summary-current"></a>

## 8.3 同步物化视图

同步物化视图在一张基表下维护另一个物理表示，适合需要随写入保持最新的单表汇总。

![同步物化索引随基表写入维护，异步物化视图单独刷新事件与商品的连接汇总。](images/03-sync-vs-async-materialization.png)

*先确认定义是否受支持，再确认允许多长的刷新延迟。*

**图中术语**　Write maintenance（随写入维护） · Event detail index（事件明细索引） · Materialized index（物化索引） · Added write work（额外写入负担）

按地区与事件类型保存计数及收入。

```sql
CREATE MATERIALIZED VIEW regional_event_metrics AS
SELECT region AS mv_region,
       event_type AS mv_event_type,
       COUNT(*) AS mv_event_count,
       SUM(revenue) AS mv_total_revenue
FROM event_detail
GROUP BY region, event_type;
```

报表继续查询基表。

```sql
SELECT region,
       COUNT(*) AS event_count,
       SUM(revenue) AS total_revenue
FROM event_detail
WHERE event_type = 'purchase'
GROUP BY region;
```

若计划选中了物化索引，扫描行中会同时出现基表名和索引名。不必把报表改为直接查询同步视图。

<a id="check-the-supported-scope-first"></a>

### 先检查支持范围

在课程使用的 Doris 4.x 中，定义限单表 SELECT，不支持 `JOIN`、`HAVING`、`LIMIT`、`LATERAL VIEW`。聚合表达式和列别名也有约束。唯一键表可用同步视图改变列序，不能用它做聚合。每增加一份结构都可能增加导入开销。详见[同步物化视图](https://doris.apache.org/docs/4.x/query-acceleration/materialized-view/sync-materialized-view/)。

<a id="build-completion-plan-selection-and-maintenance-are-separate"></a>

### 分开验证构建、选择和维护

创建定义后要等新作业完成。核对 Job ID、基表、Rollup 索引名、终态与错误信息，避免误认旧作业。完成后运行原报表，核对全部结果、计划选中的索引和 Profile 扫描量。再写入一条能唯一识别、可安全重试的购买，不发刷新命令，直接检查报表增量和索引选择。

<a id="84-store-a-multi-table-result-with-an-asynchronous-materialized-view"></a>

## 8.4 异步物化视图

商品类别来自另一张表。若业务允许一定延迟，可以把连接与汇总结果保存在异步物化视图中。先确定立即构建还是延后，按手动、定时或其他支持方式触发，以及完整重算还是在支持范围内按分区增量刷新。实验采用延迟构建、手动触发和全量刷新。

<a id="direct-query-and-transparent-rewrite-are-different-paths"></a>

### 直接查询与透明改写

![应用可直接读取保存的视图结果，也可继续查源表，由优化器决定是否替换读取路径。](images/04-async-query-paths.png)

*独立核对视图与源表时，关闭源查询的透明改写，避免视图与自身比较。*

**图中术语**　Direct query（直接查询） · Stored materialized result（已存物化结果） · Optimizer decision（优化器决策） · Eligible and chosen（可用且被选中）

<a id="freshness-includes-dimension-changes"></a>

### 维度变化也会使结果过时

先刷新并逐组对账。只修改实验维表中一件商品的类别，暂不刷新。源查询里原有购买随之转入新组，视图仍显示原类别。确认总次数和收入不变，再提交一次刷新，核对本次 Task ID 成功后逐组比较。任务成功和数据正确需要分别验证。

<a id="define-the-tolerated-staleness"></a>

### 确定可接受的延迟

内表透明改写会检查物化结果和源表是否一致。`grace_period` 为 0 时要求完全一致，正值可按规则容忍一定延迟。直接查异步视图仍可能读到上次完成的快照。业务必须明确要求源表当前结果、上次快照还是允许有限延迟的改写。详见[异步物化视图](https://doris.apache.org/docs/4.x/query-acceleration/materialized-view/async-materialized-view/overview/)和[常见问题](https://doris.apache.org/docs/4.x/query-acceleration/materialized-view/async-materialized-view/faq/)。

<a id="85-decide-whether-a-materialized-result-can-answer-the-query"></a>

## 8.5 判断能否改写

先核对源表、过滤范围和连接语义，再看保留的维度能否支持过滤和分组、目标粒度能否由现有粒度汇总、指标状态能否合并。

<a id="a-coarser-additive-report-can-be-eligible"></a>

### 可加指标能向更粗粒度汇总

![类别和地区粒度的次数、收入可按类别累加，精确去重则需要用户标识或去重状态。](images/05-materialized-view-eligibility.png)

*删去地区维度后，只需在每个类别内累加各地区的计数与金额。*

**图中术语**　Additive rollup（可加指标再汇总） · Built + refreshed（已构建和刷新） · Rewrite candidate（改写候选） · Cost-based choice（基于成本的选择）

<a id="a-missing-distinct-state-makes-another-query-ineligible"></a>

### 缺少去重状态就无法恢复人数

```text
group A users: {10, 20}
group B users: {10, 30}

COUNT(*) states do not reveal that user 10 appears in both groups.
```

两组人数都是 2，但用户 10 重复出现，总共只有 3 人。仅有事件数和收入无法推导 `COUNT(DISTINCT user_id)`。换成保留身份或可合并的精确去重状态的结构，才可能支持。

<a id="read-the-rewrite-decision-in-stages"></a>

### 逐步核对改写结果

刷新完成后，还要通过语义匹配、生成候选并在成本比较中胜出。查看 `EXPLAIN` 的 `MATERIALIZATIONS`，区分匹配且选中、匹配未选中和匹配失败。再核对实际的扫描算子。详见[异步物化视图透明改写](https://doris.apache.org/docs/4.x/query-acceleration/tuning/tuning-plan/transparent-rewriting-with-async-mv/)。

<a id="86-narrow-selective-detail-lookups-with-a-secondary-index"></a>

## 8.6 二级索引

按时间排序的事件表也可能需要按商品编号查少量原始事件。

```sql
SELECT event_time, event_id, user_id, event_type, region, revenue
FROM event_detail
WHERE product_id = ?;
```

<a id="understand-the-segment-local-lookup"></a>

### 在 Segment 内定位行

![倒排索引在单个 Tablet 副本的 Segment 中，把值或词项对应到行号列表和位图。](images/06-segment-local-inverted-index.png)

*位图中的位置只在当前 Segment 有意义，与分区号、桶号和业务编号无关。*

**图中术语**　Selected Tablet replica（选中的分片副本） · Posting for v（值 v 对应的倒排记录） · Local Row IDs（本地行号） · Bitmap positions（位图位置）

先裁剪分区、选择 Tablet 副本，再检查各 Segment、探测索引并读取候选行。二级索引不会重排分区或改变分桶方式。

<a id="choose-the-index-from-the-predicate"></a>

### 按谓词选择索引

| 结构 | 适用条件与局限 |
| --- | --- |
| 前缀索引 | 过滤条件匹配排序键前缀。更换键序一般需重建表 |
| ZoneMap | 按块的最小值、最大值排除范围。区间高度重叠时作用小 |
| 倒排索引 | 选择性强的等值、范围、IN、数组成员或受支持的全文条件，可定位候选行 |
| BloomFilter | 常用于高基数等值或 IN 判断。能排除一定不存在的块，可能误判，不给出行号 |
| NGram BloomFilter | 支持特定子串搜索，如前导通配符 LIKE，效果受 N 元组长度和误判设置影响 |

分词器可将 `payment failed` 拆为 `payment` 和 `failed`，供 `MATCH_*` 查询。按词匹配与 `LIKE '%fail%'` 子串匹配含义不同。

<a id="keep-persistent-indexes-separate-from-runtime-filters"></a>

### 持久索引与运行时过滤器

```text
persistent index: created before the query, maintained with table data
Runtime Filter:   created by one query execution, discarded afterward
```

持久索引随表数据保存，后续查询可重复利用。运行时过滤器由一次查询中连接构建侧的值产生，执行结束后释放。

<a id="use-a-controlled-comparison"></a>

### 控制比较条件

保持列、类型、模型、键序、分区、分桶、输入、导入过程、过滤和返回列相同，唯一区别是有没有索引。核对全部事件后，查 `RowsInvertedIndexFiltered` 是否为正。新数据可在写入时建索引，历史数据可能还需单独构建，应检查覆盖状态。见[倒排索引](https://doris.apache.org/docs/4.x/key-features/inverted-index/)、[BloomFilter 索引](https://doris.apache.org/docs/4.x/table-design/index/bloomfilter/)和[索引优化](https://doris.apache.org/docs/4.x/query-acceleration/tuning/tuning-plan/optimizing-table-index/)。

<a id="87-give-the-optimizer-reliable-inputs"></a>

## 8.7 理解优化器

成本优化器依据 SQL、表属性和统计信息估计各个候选计划的代价。

```text
statistics estimate likely input sizes
EXPLAIN shows the resulting chosen plan
Query Profile reports one actual execution
```

如果预期结构未被采用，依次检查语义与谓词支持、当前构建或刷新状态、统计信息是否及时、候选是否在成本比较中落选、实际计划是否一致。

仅对相关表运行 `ANALYZE TABLE ... WITH SYNC`，等采集完成后用 `SHOW COLUMN STATS` 查行数、不同值数量 `ndv`、空值数和边界。实验中事件类型有两个值，若缺少各值频率，优化器可能假定一半是购买，实际只有约四分之一。连接估算接近实际的两倍，商品侧仍然适合广播。见[统计信息采集与管理](https://doris.apache.org/docs/4.x/query-acceleration/optimization-technology-principle/statistics/)和[EXPLAIN](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-query/EXPLAIN/)。

<a id="88-decide-whether-the-read-savings-justify-the-cost"></a>

## 8.8 评估收益

普通视图统一逻辑，手动汇总表需独立维护，同步物化视图增加存储和写入负担，异步物化视图要管理刷新资源和滞后，二级索引也有构建、维护与空间成本。根据查询频率、减少的工作量、时效要求及长期维护责任决定是否保留。

<a id="control-caches-without-overstating-the-experiment"></a>

### 控制缓存并限定结论

暂时关闭 SQL Cache、Query Cache 和 Condition Cache，记录并在采集后恢复设置。操作系统页缓存、Doris 存储和倒排索引缓存仍可能命中。合并与明细计数有重叠，不要累加，也不能把并行实例耗时当作串行时间相加。

<a id="record-the-final-decision"></a>

### 记录决策

```text
The selected structure preserved the complete answer and reduced the relevant
scan rows in this controlled execution. It adds storage and maintenance work.
The experiment does not establish a production latency ratio or concurrency
capacity.
```

可报告本次执行中完整结果一致、相关扫描行数下降，并列出新增成本。单 BE 的扫描比较无法证明生产延迟会按固定比例下降，也不能推算并发能力。

<a id="lab-8-accelerate-queries-with-views-and-indexes"></a>

## 实验 8　用视图和索引加速查询

打开[实验 8　用视图和索引加速查询](lab08_accelerate_queries.ipynb)，预计用时 55 分钟。

先完成实验 4 和 6。只复制一天的 75,259 个事件和相关商品，后续修改均限制在 `m08_*` 对象。实验 6 刻意排除的一个商品有 501 次购买，导致单表地区报表与内连接类别报表统计范围不同。

对普通视图、同步和异步物化视图、倒排索引逐项核对结果、作业、计划与执行计数。最后尝试用已有异步视图回答另一个粒度的问题。Run All 只需几分钟，主要时间用来解读证据。

<a id="summary"></a>

## 小结

- 普通视图保存定义，手动汇总表由外部流程维护，物化视图由 Doris 管理保存的结果。
- 同步物化索引支持范围有限但随写入更新。异步物化视图可以保存多表结果，必须约定刷新与可容忍延迟。
- 类别和地区的计数与收入可以累加，缺少买家身份或去重状态则不能恢复去重人数。
- 按选择性和匹配方式选索引。倒排索引定位候选行，BloomFilter 排除无关块，NGram BloomFilter 可用于支持的子串过滤。
- 分别验证构建与刷新任务、计划选择、统计估计和实际扫描量，并用全部结果确认正确性。
- 节省的读取工作要结合查询频次衡量，再与存储、写入和刷新成本比较。

<a id="quiz-8-accelerating-queries-in-apache-doris"></a>

## 测验 8　用 Apache Doris 加速查询

打开[测验 8　用 Apache Doris 加速查询](quiz08_acceleration_choices.ipynb)。接下来学习[模块 9　Apache Doris 的分片、副本与分布式执行](../module09-sharding-replication/course.md)。

测验有六道单选题，无需启动 Doris。

<a id="references"></a>

## 参考资料

- [同步物化视图](https://doris.apache.org/docs/4.x/query-acceleration/materialized-view/sync-materialized-view/)
- [异步物化视图](https://doris.apache.org/docs/4.x/query-acceleration/materialized-view/async-materialized-view/overview/)
- [常见问题](https://doris.apache.org/docs/4.x/query-acceleration/materialized-view/async-materialized-view/faq/)
- [异步物化视图透明改写](https://doris.apache.org/docs/4.x/query-acceleration/tuning/tuning-plan/transparent-rewriting-with-async-mv/)
- [倒排索引](https://doris.apache.org/docs/4.x/key-features/inverted-index/)
- [BloomFilter 索引](https://doris.apache.org/docs/4.x/table-design/index/bloomfilter/)
- [索引优化](https://doris.apache.org/docs/4.x/query-acceleration/tuning/tuning-plan/optimizing-table-index/)
- [统计信息采集与管理](https://doris.apache.org/docs/4.x/query-acceleration/optimization-technology-principle/statistics/)
- [EXPLAIN](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-query/EXPLAIN/)
- [物化视图](https://doris.apache.org/docs/4.x/query-acceleration/materialized-view/intro/)
- [管理和查询异步物化视图](https://doris.apache.org/docs/4.x/query-acceleration/materialized-view/async-materialized-view/functions-and-demands/)
- [NGram BloomFilter 索引](https://doris.apache.org/docs/4.x/table-design/index/ngram-bloomfilter-index/)
