<a id="module-4-modeling-data-in-apache-doris"></a>

# 模块 4　在 Apache Doris 中建模

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 实时分析 · 第 2 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 实验 1 的沙箱和 `events` 表 |
| 预计用时 | 约 90 分钟，阅读 50 分钟，实验 30 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 4](lab04_model_data.ipynb) · [测验 4](quiz04_schema_and_modeling_choices.ipynb)

<a id="module-goal"></a>

## 模块目标

网店既要保留每个事件，又要快速生成每日收入报表。先定义各表一行的含义，再选择模型、类型和物理布局，最后验证两表是否吻合。

<a id="learning-objectives"></a>

## 学习目标

1. 从源数据约定确定表的粒度，分开存放明细和汇总数据。
2. 按重复键的业务含义选择明细、唯一键或聚合模型。
3. 从报表需求推导维度与可加指标，并与明细核对。
4. 按取值和运算需求为标识符、时间、金额、类别和嵌套值选型。
5. 用 `NULL`、`NOT NULL` 和 `DEFAULT` 区分缺失、省略与非法输入。
6. 结合时间过滤、生命周期、数据分布和规模设计分区、分桶与排序键。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 4.1 定义粒度 | 5 分钟 | 说明一行代表什么 |
| 4.2 选择表模型 | 6 分钟 | 按重复键的含义作决定 |
| 4.3 设计汇总表 | 6 分钟 | 推导可加指标并对账 |
| 4.4 选择数据类型 | 7 分钟 | 把业务取值和运算需求映射到列 |
| 4.5 处理缺失与非法值 | 6 分钟 | 确定可空性、默认值及转换规则 |
| 4.6 划定时间分区 | 6 分钟 | 选择分区粒度及创建方式 |
| 4.7 在分区内分桶 | 5 分钟 | 选择分布键和桶数 |
| 4.8 安排排序键 | 4 分钟 | 让常用范围过滤利用存储顺序 |
| 4.9 映射复杂类型 | 5 分钟 | 判断哪些字段应独立成列 |
| 实验 4 | 30 分钟 | 为分析场景建模 |
| 测验 4 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="41-define-what-one-row-represents"></a>

## 4.1 定义粒度

<a id="separate-three-common-data-products"></a>

### 区分三类数据

| 用途 | 一行代表什么 | 能回答什么问题 |
| --- | --- | --- |
| 事件历史 | 一次有效事件 | 9 点到 10 点发生了哪些购买？ |
| 当前状态 | 一个实体当前可见的状态 | 订单 7842 现在的状态和地址是什么？ |
| 汇总指标 | 一组维度值 | 每天各地区每种事件有多少次？ |

<a id="do-not-mix-detail-and-summary-grain"></a>

### 分开保存明细和汇总

![两笔购买明细分别收入 12.00、18.00，按日汇总后另存为 30.00。](images/01-three-data-product-grains.png)

*若在同一张表对三行直接求和，结果会变成 60.00。每条查询都要过滤行类型才能避免重复计算。*

**图中术语**　Event history（事件历史） · Current state（当前状态） · Summary metrics（汇总指标） · Separate tables（分表存放） · Mixed grain（混合粒度）

<a id="use-observations-to-verify-a-declared-contract"></a>

### 用观测值验证源端约定

重复的 `event_id` 可能是脏数据、仅在某范围内唯一的编号，也可能是同一事件重复投递。仅靠样本无法确定语义。实验用 `COUNT(*)` 和列元数据检查源表是否可用，粒度由源端约定确定。

<a id="42-choose-a-table-model-from-repeated-key-semantics"></a>

## 4.2 选择表模型

先问同键数据再次到达时应该发生什么。已有表无法直接改换模型，业务语义变化时需要建新表并安排切换。见[表模型概述](https://doris.apache.org/docs/4.x/table-design/data-model/intro/)和[表模型实践](https://doris.apache.org/docs/4.x/table-design/data-model/tips/)。

<a id="event-history-duplicate-key"></a>

### 事件历史用明细模型

```sql
DUPLICATE KEY(event_time, event_id, user_id)
```

`events_modelled` 每行对应一条通过校验的事件记录。[明细模型](https://doris.apache.org/docs/4.x/table-design/data-model/duplicate/)中的键决定排序，键值相同的两行都会保留。

<a id="current-state-unique-key"></a>

### 当前状态用唯一键模型

以 `order_id` 为键，订单 7842 从 `paid` 更新为 `shipped` 后，普通查询只看到新状态。Doris 4.x 的[唯一键模型](https://doris.apache.org/docs/4.x/table-design/data-model/unique/)默认使用[写时合并](https://doris.apache.org/docs/4.x/table-design/data-model/merge-on-write/)。CDC 可能重试或迟到，可用 Sequence 列按源端版本判断新旧，详见模块 7。

<a id="summary-metrics-aggregate-key"></a>

### 汇总指标用聚合模型

![明细表保留两行，唯一键表替换状态，聚合表把同键的 4 次和 3 次合成 7 次。](images/02-table-model-repeated-key-semantics.png)

*聚合键兼作排序键和分组键，值列分别声明合并方法。*

**图中术语**　Same key（相同键值） · Both rows retained（两行全部保留） · One current row（只显示当前一行） · Aggregate Key（聚合模型）

[聚合模型](https://doris.apache.org/docs/4.x/table-design/data-model/aggregate/)无法恢复没保留的事件编号或时间。相同贡献加载两次就会累加两次，需沿用模块 3 的重试保护。

<a id="43-derive-a-summary-model-from-the-reporting-requirement"></a>

## 4.3 设计汇总表

<a id="define-dimensions-and-measures-separately"></a>

### 先定维度再定度量

每天按地区和事件类型出报表，聚合键就是下面这组维度。

```text
(event_date, region, event_type)
```

`event_count BIGINT SUM` 累加事件数，`total_revenue DECIMAL(18,2) SUM` 累加收入。汇总金额通常需要比单笔 `DECIMAL(12,2)` 更大的整数范围，应按预期分组规模估算。

<a id="store-only-measures-that-combine-correctly"></a>

### 只合并能正确组合的量

去重人数不能直接相加，跨批次可能出现同一用户。精确去重可考虑 Bitmap，近似去重可考虑 HLL。平均值、比率要保留分子和分母，汇总后再相除。最小值和最大值分别用 `MIN`、`MAX` 合并。

<a id="reconcile-at-the-summary-grain"></a>

### 按汇总粒度对账

明细表的 `COUNT(*)` 是事件数，汇总表的 `COUNT(*)` 是维度组合数。实验中两者分别为 10,158,080 和 280。按以下方式核对。

```text
COUNT(*) from events_modelled
        = SUM(event_count) from daily_event_metrics
        = 10,158,080 represented events

SUM(revenue) from events_modelled
        = SUM(total_revenue) from daily_event_metrics
        = 39,984,455.64 represented revenue
```

实验一次性写入预分组结果，能验证可加指标的一致性，无法据此判断跨批次合并效果或加速幅度。

<a id="44-choose-data-types-from-business-meaning"></a>

## 4.4 选择数据类型

<a id="keep-identifiers-consistent"></a>

### 保持标识符类型一致

纯数字编号选留有增长空间的整数，如 `BIGINT`。字母、前导零或格式本身有意义时用字符串。同一个 `product_id` 在事实、维度和状态表中应使用兼容类型，避免每次连接都转换。

<a id="represent-time-at-the-required-precision"></a>

### 时间精度与时区

只有自然日时用 `DATE`，需要时分秒时用 [DATETIME](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/date-time/DATETIME/)。`DATETIME(p)` 的小数秒精度取决于源数据。另行约定 UTC 或业务时区，才能明确定义一天的边界。

<a id="use-exact-fixed-point-values-for-money-and-deliberate-approximation-for-measurements"></a>

### 金额需要精确小数

`DECIMAL(12,2)` 总共 12 位，其中小数 2 位。精度须覆盖未来取值、中间运算和汇总范围。温度、信号强度或评分若允许近似，可选 `FLOAT` 或 `DOUBLE`。二进制浮点数不能精确表示所有十进制小数，加法次序也可能影响结果，不宜充当精确连接键。参见[DECIMAL](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/numeric/DECIMAL/)与[浮点类型](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/numeric/FLOATING-POINT/)。

<a id="bound-category-strings-without-confusing-two-concepts"></a>

### 限制分类字段长度

地区只有八种取值，这是基数。每个标签允许占多少字节则由 [VARCHAR](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/string-type/VARCHAR/) 的长度决定。应为将来的合法标签留出余量。

<a id="45-give-missing-omitted-and-invalid-values-different-rules"></a>

## 4.5 处理缺失与非法值

<a id="choose-nullability-from-allowed-business-states"></a>

### 哪些业务状态允许为空

商品不适用时可以允许 `product_id` 为 `NULL`。`COUNT(product_id)` 会忽略空值，而 `COUNT(*)` 仍会数这一行。每条有效记录都必须提供的列用 `NOT NULL`。

<a id="use-default-only-for-an-agreed-omission-rule"></a>

### 只为省略列约定默认值

```sql
region VARCHAR(16) NOT NULL DEFAULT "unknown"
```

插入时省略地区列，Doris 才可按约定补 `unknown`。显式传入 `NULL` 违反此列的非空约束，应提前转换或拒绝。

<a id="establish-a-typed-ingestion-boundary"></a>

### 在导入时确定类型

金额文本 `not-a-number` 是非法值。`TRY_CAST` 失败会给出 `NULL`，`SUM` 又会忽略它，因此必须单独计数并拒绝或隔离。通过校验后，下游直接用 `SUM(revenue)`。详见[CAST 与 TRY_CAST](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/conversion/cast-expr/)。

![商品缺失可保留 NULL，地区省略时采用默认值，非空列显式传空和金额非法须另行处理。](images/03-typed-ingestion-boundary.png)

*输入形式不同，处理规则也不同，不能用一个默认值掩盖所有问题。*

**图中术语**　Absent product_id（缺少商品编号） · Omitted region（省略地区列） · Explicit NULL（显式空值） · Invalid revenue（非法金额） · Route or reject（分流或拒绝）

<a id="46-choose-time-partitions-from-query-and-lifecycle-boundaries"></a>

## 4.6 划定时间分区

<a id="treat-partition-as-a-value-range-that-contains-tablets"></a>

### 一个分区对应一个范围

![按事件时间选中月份，按用户编号 Hash 定位十个 Tablet 之一，再按时间为首的键排序。](images/04-partition-bucket-sort-layout.png)

*例如 2020 年 3 月分区包含从 3 月 1 日零时至 4 月 1 日零时之前的事件。*

**图中术语**　Select time range（选择时间范围） · Monthly partition（月分区） · No source rows（无源数据行） · No generated partition（不建对应分区） · Sort key（排序键）

分区既能让 FE 跳过无关时间，也能作为过期删除或回填替换的单位。

<a id="choose-a-useful-time-grain"></a>

### 确定时间粒度

日分区便于精细控制保留期，但对象更多、分片更小。月分区减少元数据，适合整月管理。粒度过粗会让精确替换或清理变难。

<a id="use-auto-range-partitioning-for-rule-driven-arrival"></a>

### 按到达数据创建范围分区

```sql
AUTO PARTITION BY RANGE (date_trunc(event_time, 'month'))
```

只会创建有记录的 2019 年 12 月和 2020 年 3 月。若范围、名称需要提前审批或严格控制，应手动管理。详见[自动分区](https://doris.apache.org/docs/4.x/table-design/data-partitioning/auto-partitioning/)。

<a id="47-use-buckets-to-distribute-data-within-every-partition"></a>

## 4.7 在分区内分桶

<a id="choose-a-hash-key-that-can-spread-the-workload"></a>

### 选择能分散负载的 Hash 键

`region` 只有八个值，各约 127 万行，10 个桶最多也只能用到八个。`user_id` 有约 158 万个值，分布更容易均衡，但热点用户仍可能导致倾斜。

随机分布不保留按键放置的关系。Doris 4.x 支持明细表和不含 `REPLACE`、`REPLACE_IF_NOT_NULL` 值列的聚合表使用随机分布。唯一键表和包含上述替换列的聚合表必须使用 Hash 分布。

<a id="choose-bucket-count-as-a-capacity-decision"></a>

### 按容量和并行度选桶数

评估每个分区的行数和字节数、集群规模、并发、增长和合并压力。实验为便于观察选择 10 桶。

```text
2 generated Partitions × 10 Buckets per Partition = 20 Tablets
20 Tablets × 1 replica in the sandbox = 20 Tablet replicas
```

单 BE 只能验证分片数量和行分布。多机放置见模块 9，另参阅[数据分桶](https://doris.apache.org/docs/4.x/table-design/data-partitioning/data-bucketing/)。

<a id="48-align-the-sort-key-with-the-main-access-path"></a>

## 4.8 安排排序键

<a id="begin-the-event-sort-key-with-the-common-range-filter"></a>

### 让常用的时间范围列排在前面

```sql
DUPLICATE KEY(event_time, event_id, user_id)
```

常按时间查询，就让相邻时间的数据靠近。选择性低或很少过滤的列放得太靠前，可能让后面的条件难以利用索引。唯一键和聚合键还承担标识业务实体或分组的职责。

<a id="keep-the-three-layout-questions-separate"></a>

### 分清三个问题

分区回答属于哪个时间段，分桶决定放到哪一片，排序键规定片内顺序。Hash 分布不保证唯一性，按月分区也不等于按时间排序。

<a id="49-map-complex-types-from-the-application-structure"></a>

## 4.9 映射复杂类型

同类有序标签可用 [ARRAY](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/semi-structured/ARRAY/)，固定字段的设备信息用 [STRUCT](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/semi-structured/STRUCT/)，名称多变但键值类型稳定的营销属性用 [MAP](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/semi-structured/MAP/)。需要保留并查询原始文档可用 [JSON](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/semi-structured/JSON/)，子字段不断演变时可考虑 [VARIANT](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/semi-structured/VARIANT/)。

<a id="promote-stable-analytical-fields"></a>

### 把稳定的分析字段提成普通列

频繁用于过滤、分区、分桶、排序、连接、分组或计算指标的字段，例如事件时间、用户、地区、收入，宜设为有明确类型的列。本实验不建复杂类型列，实验 5 用数组常量演示相关操作。

<a id="lab-4-model-data-for-analytical-workloads"></a>

## 实验 4　为分析场景建模

打开[实验 4　为分析场景建模](lab04_model_data.ipynb)，预计用时 30 分钟。

保留 `events` 基准表。先把 `modeling_raw_events` 的五行文本转成 `modeling_typed_events` 中四行有效数据，再构建完整的 `events_modelled` 和 `daily_event_metrics`。观察两个月分区共 20 个 Tablet，比较两表实际行数、代表的事件数和收入。最后单独核对 2020 年 3 月 1 日。

后续模块 5、6、8、10 要用 `events_modelled`。停止沙箱时请保留命名卷。

<a id="summary"></a>

## 小结

- 源端约定决定一行是什么。明细和汇总分表存放可避免重复计算。
- 同键是新事件、状态替换还是指标贡献，决定采用明细、唯一键还是聚合模型。
- 280 个日、地区和类型组合代表 10,158,080 个事件。核对汇总表时要加总事件数，不能只数行。
- 编号按标识规则选型，时间要约定精度和时区，金额宜用 DECIMAL。常参与分析的字段适合独立成列。
- 省略列可触发默认值，显式空值由可空性约束，非法输入需单独识别和处理。
- 两个月分区各分十桶得到 20 个 Tablet。月、用户编号和事件时间分别决定生命周期范围、分片归属和排序。

<a id="quiz-4-modeling-data-in-apache-doris"></a>

## 测验 4　在 Apache Doris 中建模

打开[测验 4　在 Apache Doris 中建模](quiz04_schema_and_modeling_choices.ipynb)。接下来学习[模块 5　用 Apache Doris 分析数据](../module05-analyzing/course.md)。

测验有六道单选题，无需启动 Doris。

<a id="references"></a>

## 参考资料

- [表模型概述](https://doris.apache.org/docs/4.x/table-design/data-model/intro/)
- [表模型实践](https://doris.apache.org/docs/4.x/table-design/data-model/tips/)
- [明细模型](https://doris.apache.org/docs/4.x/table-design/data-model/duplicate/)
- [唯一键模型](https://doris.apache.org/docs/4.x/table-design/data-model/unique/)
- [写时合并](https://doris.apache.org/docs/4.x/table-design/data-model/merge-on-write/)
- [聚合模型](https://doris.apache.org/docs/4.x/table-design/data-model/aggregate/)
- [DATETIME](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/date-time/DATETIME/)
- [DECIMAL](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/numeric/DECIMAL/)
- [VARCHAR](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/string-type/VARCHAR/)
- [CAST 与 TRY_CAST](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/conversion/cast-expr/)
- [自动分区](https://doris.apache.org/docs/4.x/table-design/data-partitioning/auto-partitioning/)
- [数据分桶](https://doris.apache.org/docs/4.x/table-design/data-partitioning/data-bucketing/)
- [ARRAY](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/semi-structured/ARRAY/)
- [MAP](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/semi-structured/MAP/)
- [STRUCT](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/semi-structured/STRUCT/)
- [JSON](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/semi-structured/JSON/)
- [VARIANT](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/semi-structured/VARIANT/)
- [建表指南](https://doris.apache.org/docs/4.x/table-design/overview/)
- [KeysType.java](https://github.com/apache/doris/blob/4.1.3/fe/fe-core/src/main/java/org/apache/doris/catalog/KeysType.java)
- [AggregateType.java](https://github.com/apache/doris/blob/4.1.3/fe/fe-core/src/main/java/org/apache/doris/catalog/AggregateType.java)
- [数据类型](https://doris.apache.org/docs/4.x/table-design/data-type/)
- [CREATE TABLE](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/table-and-view/table/CREATE-TABLE/)
