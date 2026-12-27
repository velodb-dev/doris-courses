<a id="module-6-joining-data-in-apache-doris"></a>

# 模块 6　在 Apache Doris 中连接数据

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 实时分析 · 第 2 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 课程沙箱和实验 4 的 `events_modelled` |
| 预计用时 | 约 95 分钟，阅读 55 分钟，实验 30 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 6](lab06_join_data.ipynb) · [测验 6](quiz06_join_semantics_and_execution.ipynb)

<a id="module-goal"></a>

## 模块目标

把事件表与商品表连接，按类别和地区汇总购买收入。先确定哪些行该保留、每行出现几次，再看 BE 如何找到匹配项、在节点间移动数据并过滤候选行。

<a id="learning-objectives"></a>

## 学习目标

1. 按两侧的粒度和键基数推算结果粒度及匹配次数。
2. 按要保留的行选择内连接、外连接、半连接、反连接、交叉连接或 ASOF Join。
3. 判断 `NULL` 键能否匹配，以及右表条件应写入 `ON` 还是 `WHERE`。
4. 解释哈希连接和嵌套循环连接的适用条件，以及构建侧和探测侧的分工。
5. 比较 Broadcast、Partition Shuffle、Bucket Shuffle 和 Colocate Join 的数据移动和布局要求。
6. 区分 `EXPLAIN` 中的连接策略和运行时过滤器与查询 Profile 中的执行记录。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 6.1 确认两表关系 | 6 分钟 | 预测同键记录能产生几对匹配 |
| 6.2 按保留规则选择连接 | 6 分钟 | 区分内、外、半、反、交叉和 ASOF 连接 |
| 6.3 空键与过滤条件 | 6 分钟 | 判断相等规则和谓词位置的影响 |
| 6.4 从连接条件到物理实现 | 7 分钟 | 解释哈希连接和嵌套循环连接 |
| 6.5 广播小表 | 5 分钟 | 评估每个执行实例的内存需求 |
| 6.6 双侧重分布 | 5 分钟 | 按连接键重新分配两侧数据 |
| 6.7 复用一侧分桶 | 5 分钟 | 只移动另一侧输入 |
| 6.8 预先让两侧同桶共置 | 4 分钟 | 判断能否使用本地连接 |
| 6.9 运行时过滤 | 6 分钟 | 在探测侧提前排除无关行 |
| 6.10 分开看计划和实际效果 | 5 分钟 | 通过执行记录验证候选行是否减少 |
| 实验 6 | 30 分钟 | 用 Doris 连接数据 |
| 测验 6 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="61-establish-the-relationship-before-adding-attributes"></a>

## 6.1 确认两表关系

两表各自一行是什么？哪些字段共同决定匹配？同键各有几行？如果一行产生多对匹配，哪些指标会被重复计算？

<a id="predict-matching-multiplicity"></a>

### 预测匹配次数

![三行事件与两行同键商品版本两两匹配，得到六行。](images/01-join-multiplicity.png)

*同一键左侧有 m 行、右侧有 n 行，纯等值内连接可产生 m × n 对。*

**图中术语**　Three event rows（三条事件） · Two product versions（两个商品版本） · Matching pair（匹配对） · revenue（收入）

一对一时每个键至多匹配一次。多对一时，每个事件至多补充一份商品信息。若商品有多个历史版本，就可能一对多或多对多。实验主表 `dim_products` 用唯一键保证每件商品一行，另用小表为商品 20 准备两个版本。

<a id="protect-measures-as-well-as-row-count"></a>

### 保护度量和行数

一笔 29.95 的收入若匹配两个版本，连接后合计就可能变成 59.90。`SUM(DISTINCT revenue)` 也可能误删金额恰好相同的两笔真实购买。应先选当前版本、补上版本条件、按事件发生时间匹配，或明确接受每对匹配的粒度。

<a id="separate-enrichment-from-existence"></a>

### 补充属性还是只查是否存在

要类别和品牌时用能返回右侧列的连接。只问商品定义是否存在时用半连接，右表有多个匹配也只保留一次对应的左行。

<a id="62-choose-the-logical-join-operator-from-the-rows-the-answer-must-retain"></a>

## 6.2 按保留规则选择连接

<a id="choose-among-matched-and-unmatched-rows"></a>

### 保留哪些匹配或不匹配的行

| 写法 | 保留的行 |
| --- | --- |
| `INNER JOIN` | 匹配的每一对 |
| `LEFT OUTER JOIN` | 全部左行，无匹配时右列补空 |
| `RIGHT OUTER JOIN` | 全部右行，无匹配时左列补空 |
| `FULL OUTER JOIN` | 匹配对及两侧各自未匹配的行 |
| `LEFT SEMI JOIN` | 存在匹配的左行，只返回左列 |
| `LEFT ANTI JOIN` | 找不到匹配的左行，只返回左列 |
| `CROSS JOIN` | 全部可能的组合 |

![同一输入下，内连接保留匹配对，左外连接补上未匹配左行，左半和左反连接分别保留有、无匹配的左行。](images/02-join-row-retention.png)

*右半连接和右反连接按同一规则保留右侧行。*

**图中术语**　Event input（事件输入） · Product input（商品输入） · INNER JOIN（内连接） · LEFT OUTER JOIN（左外连接） · LEFT SEMI JOIN（左半连接） · LEFT ANTI JOIN（左反连接）

100 行与 20 行交叉连接会产生 2,000 行，适合生成日期和地区的完整小网格。大表应仔细检查连接条件。

<a id="match-historical-attributes-at-the-correct-time"></a>

### 匹配事件发生时的属性

若商品分类会变化，应查当时已生效的最近版本。生效时间可能早于事件，不能只看时间戳相等。

```sql
FROM product_events e
ASOF LEFT JOIN product_history h
MATCH_CONDITION(e.event_time >= h.effective_time)
ON e.product_id = h.product_id
```

对每个商品，上例找生效时间不晚于事件的最近一条历史记录。方向由比较符决定。没有合格版本时 ASOF LEFT 保留事件并补空，ASOF INNER 丢弃事件。实验只查当前版本。详见[ASOF Join](https://doris.apache.org/docs/4.x/query-data/asof-join/)。

<a id="63-define-what-missing-keys-and-predicates-mean"></a>

## 6.3 空键与过滤条件

<a id="choose-ordinary-or-null-safe-equality"></a>

### 普通相等与空值安全相等

普通等号遇到空值时得到未知，不能构成匹配。

```text
9 = 9       → TRUE
9 = NULL    → UNKNOWN
NULL = NULL → UNKNOWN
```

空值安全相等运算符允许两侧都为空时匹配。

```text
9 <=> 9       → TRUE
9 <=> NULL    → FALSE
NULL <=> NULL → TRUE
```

只有业务上把两个缺失键归为同一组时才用 `<=>`。若空值表示身份不明，强行匹配可能产生大量虚假的多对多记录。

<a id="distinguish-anti-join-from-not-in-with-null"></a>

### 反连接与包含 NULL 的 NOT IN

右侧集合包含 `NULL` 且没有确定相等项时，`NOT IN` 的判断可能为未知。普通反连接只关心是否找到匹配。Doris 的 `NULL AWARE LEFT ANTI JOIN` 会专门处理空值，包括忽略匹配列为空的左行。先明确空值语义再改写。

<a id="place-outer-join-predicates-deliberately"></a>

### 外连接中条件的位置

```sql
-- Preserve every event; only active product rows can match.
LEFT JOIN dim_products d
  ON e.product_id = d.product_id
 AND d.is_active = 1
```

```sql
-- The WHERE predicate removes the NULL-extended unmatched rows.
LEFT JOIN dim_products d
  ON e.product_id = d.product_id
WHERE d.is_active = 1
```

第一种写法在 `ON` 中限定能匹配的商品，商品缺失或不活跃时仍保留事件。第二种在连接后用 `WHERE` 过滤，补空的行无法通过，效果与此条件下的内连接相同。

<a id="64-connect-the-join-condition-to-its-physical-implementation"></a>

## 6.4 从连接条件到物理实现

局部匹配算法决定如何找候选行。分发策略决定如何让可能匹配的两行到达同一执行实例。

<a id="build-and-probe-an-equi-join"></a>

### 等值连接的构建与探测

```sql
e.product_id = d.product_id
```

![用商品键构建哈希表，用事件中的商品键查找候选项，检查条件后输出匹配对。](images/03-hash-join-build-probe.png)

*Build 侧构建，Probe 侧探测。参与的实例各自处理分配到的输入。*

**图中术语**　Probe input（探测侧输入） · Build input（构建侧输入） · Hash table（哈希表） · Matching pairs（匹配对） · No match（无匹配）

过滤后的维表经常较小，适合做构建侧。优化器可以按连接语义、统计信息、过滤和投影调整顺序，需看计划确认实际角色。

<a id="recognize-when-nested-loop-evaluation-is-needed"></a>

### 何时使用嵌套循环

纯不等式没有可直接用作哈希键的等值条件。

```sql
e.amount > band.minimum_amount
```

若还有等值条件，就能先用它找到候选，再检查其余条件。

```sql
e.product_id = d.product_id
AND e.event_time > d.effective_time
```

嵌套循环连接适用范围广，但可能比较大量行对。实验只在小表上查看计划，详见[Doris 连接](https://doris.apache.org/docs/4.x/query-data/join/)。

<a id="move-rows-so-matching-keys-can-meet"></a>

### 让同键的行相遇

![键 10 的商品在 BE 2，相关事件却在 BE 1 和 BE 3。](images/04-initial-join-placement.png)

*各节点只查本地就会漏掉匹配。分布式计划要复制、重分布或预先共置输入。*

**图中术语**　Local rows（本地行） · Events（事件） · Products（商品） · Matching keys begin apart（同键的行起初分散在不同节点）

<a id="65-use-broadcast-when-the-build-input-is-small-enough-to-replicate"></a>

## 6.5 广播小表

![完整的小表发送到所有连接实例，各实例在原地探测本地的大表数据。](images/05-broadcast-build-input.png)

*Broadcast 避免移动探测侧，每个参与者都需要容纳完整构建侧。*

**图中术语**　Small filtered build（过滤后的小型构建侧） · Complete build copy（完整构建侧副本） · Local probe（本地探测） · Stays in place（留在原地）

<a id="compare-post-filter-inputs"></a>

### 看过滤和投影后的大小

选取少量行列后的维表可能很小，但维表也可能大到无法复制。参与实例越多，总内存和网络开销越大。右外、右反、右半哈希连接不采用广播。实验的 204,231 行商品再筛选为一个类别，与 10,158,080 行事件连接，默认计划显示 `broadcast`。

<a id="66-use-partition-shuffle-when-both-inputs-need-redistribution"></a>

## 6.6 双侧重分布

两侧都大且现有布局不能复用时，Partition Shuffle 可按等值连接键把两侧行送往相同的执行分区。

![事件和商品同时按键哈希路由，键 10 的记录到 P1，键 20 的记录到 P2。](images/06-partition-shuffle-both-inputs.png)

*执行分区用于这次数据交换，与按月管理数据的表分区不同。*

**图中术语**　Both inputs move（两侧都移动） · Execution partition（执行分区） · Local Hash Join（本地哈希连接）

每个实例只需构建和探测本分区。代价是两侧数据都可能经过 Exchange，同一热点键仍可能让一个实例承担过多工作。

<a id="67-use-bucket-shuffle-when-one-existing-layout-can-be-reused"></a>

## 6.7 复用一侧分桶

![保留事件侧已有桶，将维表行按连接键发送到对应位置。](images/07-bucket-shuffle-one-input.png)

*Bucket Shuffle 只重新分布一侧，前提是另一侧的分桶布局可用。*

**图中术语**　Dimension rows（维表行） · One input moves（仅移动一侧） · Existing event Bucket（事件表中已有的桶） · Local event rows（本地事件行）

除了等值条件是否包含分桶列，还要看桶映射、连接方向和物理放置。实验的事件表按用户分桶，商品表按商品编号分桶。优化器可调整方向，实测加 `[shuffle]` 的对照计划显示 `shuffleBucket`。布局或统计变化后，应重新核对计划。详见[调整连接的数据分发方式](https://doris.apache.org/docs/4.x/query-acceleration/tuning/tuning-plan/adjusting-join-shuffle/)。

<a id="68-use-colocate-for-a-stable-repeated-join-relationship"></a>

## 6.8 预先让两侧同桶共置

![订单与客户的对应桶已放在同一 BE，连接可以本地执行。](images/08-colocate-local-joins.png)

*Colocate 用预先安排的放置关系，减少反复按同一个键连接大表时的交换。*

**图中术语**　Stable colocation group（稳定的共置组） · Orders Bucket（订单表的桶） · Customers Bucket（客户表的桶） · No Join-input exchange（连接输入无需交换）

两表需在同一 Colocation Group，分布列和类型、桶数及副本配置兼容，对应桶副本实际共置。重平衡期间还要确认组已稳定。单 BE 上所有分片本来就在本地，本实验不建共置组。

<a id="compare-the-four-strategies"></a>

### 比较四种策略

| 策略 | 移动范围 | 前提 |
| --- | --- | --- |
| Broadcast | 复制全部构建侧 | 过滤后足够小，类型支持 |
| Partition Shuffle | 两侧 | 有等值键 |
| Bucket Shuffle | 一侧 | 一侧已有可复用布局 |
| Colocate | 连接输入可在本地匹配 | 两侧满足稳定共置要求 |

<a id="69-reduce-probe-candidates-with-a-runtime-filter"></a>

## 6.9 运行时过滤

统计某日 `category_1` 所属商品的事件数。扫描事件表之前，静态条件还不知道有哪些商品入选。

```sql
SELECT COUNT(*)
FROM events_modelled AS e
INNER JOIN dim_products AS d
  ON e.product_id = d.product_id
WHERE d.category = 'category_1'
  AND e.event_time >= '2020-03-01 00:00:00'
  AND e.event_time <  '2020-03-02 00:00:00';
```

构建哈希表时可把入选商品键送回事件扫描算子，提前排除不可能匹配的行。探测侧大、构建侧筛选效果好、过滤器及时到达时受益最多。若探测已接近结束或候选覆盖多数键，构建和分发成本可能得不偿失，优化器也可能裁掉过滤器。

<a id="follow-the-build-keys-to-the-probe-scan"></a>

### 从构建键追到扫描算子

![商品键形成运行时过滤器并传给事件扫描算子，减少到达哈希连接的行。](images/09-runtime-filter.png)

*在计划中按同一 RF 编号配对 build RFs 和 apply RFs。编号可能随计划变化。*

**图中术语**　Filtered build keys（过滤后的构建键） · Runtime Filter（运行时过滤器） · Probe candidates（探测候选行） · Keep（保留） · Reject（排除）

In 过滤器可检查精确集合，Bloom 过滤器可能留下假阳性，Min-Max 可排除范围外的键。最终仍要检查连接条件。运行时过滤器与广播等分发策略可以同时出现。

<a id="610-read-plan-evidence-separately-from-runtime-effect"></a>

## 6.10 分开看计划和实际效果

`EXPLAIN SHAPE PLAN` 显示连接类型、分布方式、交换与过滤器的产生和使用位置。只有执行后 Profile 才能回答有多少行进入探测侧。

<a id="read-the-lab-profile-without-overstating-it"></a>

### 解读实验中的 Profile

一次实测中 `ScanRows` 为 75,259，一个过滤器从 75,259 行中拒绝了 61,934 行，另一个拒绝 0 行。扫描的 `RowsProduced` 与连接的 `ProbeRows` 都为 13,325。可见到达连接的行减少了，却不能据此说少从磁盘读了 61,934 行。按各过滤器的 ID 配对 `InputRows` 与 `FilterRows`，不要累加不同阶段的输入。详见[运行时过滤器](https://doris.apache.org/docs/4.x/query-acceleration/optimization-technology-principle/runtime-filter/)。

<a id="use-hints-as-controlled-comparisons"></a>

### 用提示做对照

记录默认计划，再增加提示，在 `Hint log` 中确认是否生效。先核对结果，再结合目标集群上的运行记录判断效果。单节点耗时不能比较跨机网络成本。

<a id="lab-6-joining-data-in-apache-doris"></a>

## 实验 6　用 Doris 连接数据

打开[实验 6　用 Doris 连接数据](lab06_join_data.ipynb)，预计用时 30 分钟。

从实验 4 的明细生成商品维表。先观察未匹配键和重复版本，再按类别、地区汇总收入。对比等值与非等值计划，追踪运行时过滤器。最后预测只按键连接、在 ON 中增加版本条件、在 WHERE 中增加版本条件时各返回几行。

<a id="summary"></a>

## 小结

- 同键多对多连接会放大行数和度量，应先确认每个业务键的匹配次数。
- 内外连接控制匹配对与未匹配行，半连接与反连接检查存在性，交叉连接列举全部组合，ASOF 处理方向明确的时间匹配。
- 普通相等不匹配空值。外连接的 ON 决定哪些行可以匹配，WHERE 还可能删除补空的结果行。
- 等值键可用哈希表构建和探测，纯非等值条件可能需要比较更多行对。
- 广播复制构建侧，Partition Shuffle 重分布两侧，Bucket Shuffle 复用一侧布局，稳定共置时两侧输入都能留在本地。
- 计划显示过滤器的产生和应用位置。Profile 显示实际拒绝的行数，不能直接换算成节省的磁盘 I/O。

<a id="quiz-6-joining-data-in-apache-doris"></a>

## 测验 6　在 Apache Doris 中连接数据

打开[测验 6　在 Apache Doris 中连接数据](quiz06_join_semantics_and_execution.ipynb)。接下来学习[模块 7　在 Apache Doris 中更新与删除数据](../module07-updating-deleting/course.md)。

测验有六道单选题，无需启动 Doris。

<a id="references"></a>

## 参考资料

- [ASOF Join](https://doris.apache.org/docs/4.x/query-data/asof-join/)
- [Doris 连接](https://doris.apache.org/docs/4.x/query-data/join/)
- [调整连接的数据分发方式](https://doris.apache.org/docs/4.x/query-acceleration/tuning/tuning-plan/adjusting-join-shuffle/)
- [运行时过滤器](https://doris.apache.org/docs/4.x/query-acceleration/optimization-technology-principle/runtime-filter/)
- [SELECT](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-query/SELECT/)
- [EXPLAIN](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-query/EXPLAIN/)
- [HashJoinNode.java](https://github.com/apache/doris/blob/4.1.3/fe/fe-core/src/main/java/org/apache/doris/planner/HashJoinNode.java)
- [RuntimeFilter.java](https://github.com/apache/doris/blob/4.1.3/fe/fe-core/src/main/java/org/apache/doris/planner/RuntimeFilter.java)
