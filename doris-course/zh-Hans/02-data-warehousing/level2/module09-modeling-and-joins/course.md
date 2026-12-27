<a id="module-9-warehouse-modeling-and-joins"></a>

# 模块 9　数仓建模与表连接

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 数据仓库 · 第 2 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 模块 1 的课程沙箱。需要实验 6 的 `customers` 及实验 7 的 `orders_current`、`order_events` |
| 预计用时 | 约 112 分钟，阅读 42 分钟，实验 60 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 9](lab09_modeling_and_joins.ipynb) · [测验 9](quiz09_modeling_and_joins.ipynb)

<a id="module-goal"></a>

## 模块目标

将订单建成事实表，将客户建成维度表，验证连接结果，再搭建一套可重建的分层数仓。

<a id="learning-objectives"></a>

## 学习目标

1. 连接前说明事实表和维度表各自的粒度。
2. 根据源数据是追加记录还是替换当前状态，选择模型和键。
3. 用行数、不同键数和金额检查连接是否丢行或重复。
4. 用左连接或反连接找出缺少维度记录的事实。
5. 从 EXPLAIN 读取连接类型和分布方式，说明哪些指标还需要实测。
6. 将原始投递、校验后的明细和汇总分层存放，支持逐层重建。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 9.1 数仓各层的职责 | 8 分钟 | 区分 ODS、DWD、DWS 和 ADS 的职责 |
| 9.2 声明粒度 | 8 分钟 | 说明每行事实或维度的含义并选键 |
| 9.3 连接为何会丢行或重复？ | 8 分钟 | 定位重复和遗漏的订单 |
| 9.4 计划如何执行连接？ | 6 分钟 | 判断连接时哪些数据会移动 |
| 9.5 如何验收连接？ | 5 分钟 | 同时检查维度唯一性、匹配、笔数和金额 |
| 9.6 独立案例的分层处理 | 7 分钟 | 按层重建并对账 |
| 实验 9 | 60 分钟 | 构建订单事实表、客户维度表与数仓处理流程 |
| 测验 9 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="91-give-each-layer-a-job"></a>

## 9.1 数仓各层的职责

假设一批订单中有一笔金额损坏。仪表板要显示有效总额，数据团队还得找到原文、修正并重跑。只留汇总会丢掉证据，只留原始输入又会让每份报表重复清洗。

![数仓各层的分工](images/01-warehouse-layers.png)

*图 1　从源系统依次进入 ODS 原始层、DWD 明细层、DWS 汇总层和 ADS 应用层，原始记录可追溯，汇总可复用。*

**图中术语**　Sources（来源） · ODS / Every delivery（保留每次投递） · DWD / Valid detail（合格明细） · DWS / Reused aggregates（复用汇总） · ADS / Consumer interface（使用方接口） · Rejected records（拒收记录） · Detail drill-down（下钻到明细）

| 层次 | 回答的问题 | 课程中的例子 |
| --- | --- | --- |
| ODS（Operational Data Store） | 源端送来了什么？ | orders_raw、event_deliveries、ods_* |
| DWD（Data Warehouse Detail） | 哪些业务记录已通过校验？ | orders_clean、orders_current、order_events、orders_fact_l2 |
| DWS（Data Warehouse Summary） | 哪些汇总可以共用？ | daily_order_metrics_l2、dws_orders_region_day_l2 |
| ADS（Application Data Service） | 使用方看到什么？ | bi_order_metrics_l2、ads_orders_region_day_l2 |

这是建模约定。各层可用表或视图实现。还要写明层间计算、刷新时机、拒收处理和失败重跑方法。第一阶段已完成前两层，实验 9 至 11 补齐后两层。

<a id="92-declare-the-grain"></a>

## 9.2 声明粒度

事实记录业务事件或度量，维度描述客户名称、商品类别等属性。**粒度**说明一行代表什么。`orders_fact_l2` 每笔当前订单一行，日期取创建日，区域取下单时销售区域。`order_events` 每个事件一行，`payments` 每次支付一行。`customers_dim_l2` 保存 663 名 WWI 客户的当前属性。

订单事实保留全部 11 笔，包括已取消的 900002，报表自行过滤。需要保留重复投递时用明细模型，需要按客户号替换当前属性时用唯一键模型，只累加增量时可用聚合模型配合 SUM。实验每次从当前表重建明细模型的订单事实，须比对 `COUNT(*)` 和 `COUNT(DISTINCT order_id)`，模型本身不防重复。

若需还原下单当时的客户属性，保存每名客户互不重叠的 `valid_from`、`valid_to` 区间，按事件时间匹配适用版本。只选 `valid_to IS NULL` 得到的是当前属性。

<a id="93-joins-that-lose-or-double-rows"></a>

## 9.3 连接为何会丢行或重复？

下面客户 1 在维度中出现两次，客户 2 出现一次。

```sql
WITH facts AS (
    SELECT 1 AS order_id, 1 AS customer_id, 100 AS amount
    UNION ALL SELECT 2, 2, 200
), dim AS (
    SELECT 1 AS customer_id, 'Tailspin Toys (Head Office)' AS customer_name
    UNION ALL SELECT 1, 'Tailspin Toys, head office'
    UNION ALL SELECT 2, 'Tailspin Toys (Sylvanite, MT)'
)
SELECT COUNT(*) AS joined_rows, COUNT(DISTINCT f.order_id) AS orders, SUM(f.amount) AS joined_amount
FROM facts f
JOIN dim d ON f.customer_id = d.customer_id;
```

两单原值 300，连接后 3 行、2 单、400。只看不同订单数会漏掉放大，`SUM(DISTINCT amount)` 又会误合并金额相同的不同订单。需同时比较行数、不同键数、金额和维度键唯一性。

| 连接 | 保留的记录 |
| --- | --- |
| INNER JOIN | 两侧匹配的组合，缺客户的订单会消失 |
| LEFT JOIN | 全部左侧订单，无匹配的客户字段为 NULL |
| FULL OUTER JOIN | 另保留两侧未匹配的行，适合对账 |
| LEFT SEMI JOIN | 有匹配的左侧记录，每条保留一次 |
| LEFT ANTI JOIN | 只保留无匹配的左侧记录 |

实验后可用左连接加空值条件实现反连接，找出缺少客户的订单。

```sql
SELECT f.customer_id, COUNT(*) AS orders_without_customer
FROM orders_fact_l2 f
LEFT JOIN customers_dim_l2 d ON d.customer_id = f.customer_id
WHERE d.customer_id IS NULL
GROUP BY f.customer_id;
```

空结果表示每单都能找到客户。内连接恰好排除了待查订单。

<a id="94-how-the-plan-joins"></a>

## 9.4 计划如何执行连接？

![各连接策略如何移动数据](images/02-join-distribution-strategies.png)

*图 2　Broadcast 广播一侧，Shuffle 重分布两侧，Bucket Shuffle 只移动一侧，Colocate 利用已在同一位置的桶。*

**图中术语**　Schematic keys（示意键值） · Dimension（维度表） · Fact（事实表） · Broadcast（广播一侧） · Partitioned / Shuffle（按键重分布两侧） · Bucket Shuffle（按已有分桶移动一侧） · Colocate（同组本地连接）

小维表连接大事实表时，`BROADCAST` 把维表发给扫描事实表的每个实例。两侧都大时可按连接键 `PARTITIONED`。若一侧已按连接键分桶，`BUCKET_SHUFFLE` 可将另一侧发往相应桶。`COLOCATE` 需同一 Colocation Group 和匹配的分桶，仅两表都有 `HASH(customer_id)` 不够。

在 EXPLAIN 中找 `join op: INNER JOIN(BROADCAST)[]`、`customer_id` 条件和发送客户数据的 Exchange。计划由数据与统计信息决定，实际代价看 Query Profile。单 BE 单桶沙箱无法比较集群性能。执行时还可从一侧连接键生成 Runtime Filter，让另一侧扫描提前跳过不可能匹配的行。它不改变答案，也不能修复重复维度键。

<a id="95-accept-a-join"></a>

## 9.5 如何验收连接？

正确维度有 663 行和 663 个客户。反连接为空，左连接前后均为 11 行、11 单、1510.00。若去掉客户 2，再重复客户 1，会怎样？

| 连接 | 行数 | 不同订单数 | 金额 | 未匹配订单 |
| --- | ---: | ---: | ---: | ---: |
| LEFT JOIN | 12 | 11 | 1610.00 | 1 |
| INNER JOIN | 11 | 10 | 1410.00 | 0 |

内连接少了一笔又重复一笔，行数刚好相等。验收必须同时确认维度键唯一、事实无缺失、行数与不同键数以及金额都一致。

<a id="96-a-chain-on-a-case-of-its-own"></a>

## 9.6 独立案例的分层处理

`datasets/warehouse_case.json` 用三天内五位客户的八单研究跨期支付和复购，包含重复、迟到、坏金额、截止后支付和部分退款。

| 层次 | 表或视图 | 内容 |
| --- | --- | --- |
| ODS | ods_order_deliveries_l2、ods_payment_deliveries_l2 | 十次订单投递和七次支付投递，原文保留 |
| DWD | dwd_orders_l2、dwd_payments_l2 | 按版本取八笔当前订单，支付按 ID 去重得六笔 |
| DWS | dws_orders_region_day_l2 | 排除取消后按日期、区域汇总 |
| ADS | ads_orders_region_day_l2 | 用仪表板约定的列名发布五行 |

窗口函数 `ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY event_version DESC, input_id DESC)` 给每单的投递排序并编号，只取第一名。因此 2102 迟来的版本 1 无法把 PARTIALLY_REFUNDED 改回 CREATED。重复支付 ID 在本案例中内容一致，若金额不同应按冲突处理。

![粒度改变，金额仍可核对](images/03-grain-through-warehouse-chain.png)

*图 3　十次订单投递得到八笔当前订单，850.00 减去已取消的 50.00，五行汇总仍对应七单、800.00。*

**图中术语**　ODS（原始层） · DWD（明细层） · Schematic rows（示意记录） · Exclude cancelled（排除取消单） · DWS（汇总层） · ADS（应用层） · Rebuild（重建）

每次都从 ODS 重建各层，避免再次追加汇总导致翻倍。实验批处理不涉及调度、CDC 或跨层事务。

<a id="lab-9-order-facts-customer-dimensions-and-a-warehouse-chain"></a>

## 实验 9　构建订单事实表、客户维度表与数仓处理流程

打开[实验 9　构建订单事实表、客户维度表与数仓处理流程](lab09_modeling_and_joins.ipynb)。建表后核实粒度，查找缺失客户、分区域汇总、读计划并修复错误维度。另将独立案例逐层发布并对账。模块 10 使用订单事实和案例 DWD 表。

<a id="summary"></a>

## 小结

- 订单事实每单一行，客户维度每位客户一行，查历史属性还需按事件时间匹配有效版本。
- 原始投递可用明细模型，当前属性可按业务键替换，可累加指标可用 SUM 聚合。
- 连接前后应同时比较行数、不同订单数和金额。内连接漏一单又重复一单时，行数可能不变。
- 左连接保留无匹配订单，反连接可专门找出缺失客户。
- 逻辑连接决定保留哪些行，分布方式决定哪些数据要移动，实际代价看 Profile。
- 从 ODS 重建后，十次投递得到八单，排除取消后发布五行、七单、800.00。粒度不同，金额仍可对账。

<a id="quiz-9"></a>

## 测验 9

[测验 9　数仓建模与表连接](quiz09_modeling_and_joins.ipynb) 含 6 道单选题，无需启动实验环境。

接下来学习[模块 10　指标计算与交付](../module10-metric-processing/course.md)。

<a id="references"></a>

## 参考资料

- [表连接](https://doris.apache.org/docs/4.x/query-data/join/)
- [表模型概览](https://doris.apache.org/docs/4.x/table-design/data-model/intro/)
- [Colocation Join](https://doris.apache.org/docs/4.x/query-acceleration/colocation-join/)
- [运行时过滤器](https://doris.apache.org/docs/4.x/query-acceleration/optimization-technology-principle/runtime-filter/)
- [Query Profile](https://doris.apache.org/docs/4.x/query-acceleration/query-profile/)
