<a id="module-10-metric-processing-and-delivery"></a>

# 模块 10　指标计算与交付

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 数据仓库 · 第 2 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 模块 1 的课程沙箱。需要实验 9 的订单事实表和案例的 DWD 表 |
| 预计用时 | 约 146 分钟，阅读 46 分钟，实验 90 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 10](lab10_metric_processing.ipynb) · [测验 10](quiz10_metric_processing.ipynb)

<a id="module-goal"></a>

## 模块目标

把每日订单和支付 GMV 的口径写清楚，建立可复用的指标服务表，并与明细对账。

<a id="learning-objectives"></a>

## 学习目标

1. 写 SQL 前定义统计范围、粒度、度量、时间规则和比率算法。
2. 按约定粒度构建服务表，重跑时重建结果以免重复计入同一批。
3. 用全外连接核对服务表与明细。
4. 用窗口函数和条件聚合保持结果粒度。
5. 区分支付 GMV、订单金额和净收款，保留各比率的分子和分母。
6. 选择精确或近似去重，核对结果并实测工作量来验证优化。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 10.1 写清指标口径 | 9 分钟 | 定义范围、粒度、度量、时间和比率 |
| 10.2 按约定粒度构建服务表 | 8 分钟 | 保存笔数与总额并支持重建 |
| 10.3 与明细对账 | 7 分钟 | 用全外连接识别缺失的日期 |
| 10.4 窗口、条件与比率 | 8 分钟 | 保留计算粒度并正确合并比率 |
| 10.5 订单金额、支付 GMV 与净收款 | 8 分钟 | 计算窗口支付、创建转化率和复购率 |
| 10.6 精确去重、近似估计与实测 | 6 分钟 | 对照精确和近似计数，按 Profile 验证工作量 |
| 实验 10 | 90 分钟 | 构建并核对服务表，计算支付指标 |
| 测验 10 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="101-write-the-metric-contract"></a>

## 10.1 写清指标口径

三个团队都叫「平均订单金额」，一个用总额除以总笔数，一个取每日均值的平均，另一个保留取消订单。写 SQL 前先把约定列出来。

| 项目 | 每日订单指标的约定 |
| --- | --- |
| 范围 | `orders_fact_l2` 中状态不为 CANCELLED 的订单 |
| 粒度 | 每个下单日期和销售区域一行 |
| 度量 | `order_count` 为订单数，`gross_amount` 为税前订单金额之和，收款另计 |
| 时间 | 按会话时区 +08:00，取版本 1 创建事件的日期 `order_date` |
| 比率 | 在所需粒度上，用汇总金额除以汇总订单数 |
| 零与缺失 | 无订单时比率为 NULL。某天缺行不能直接当作零 |

无重复时，金额和订单数可跨天、区域、客户相加。余额属于半可加指标，能跨客户相加，却不能按天重复累加同一笔钱。比率不可加，应保留分子与分母，按报表粒度再相除。

<a id="102-a-service-table-at-the-contracts-grain"></a>

## 10.2 按约定粒度构建服务表

明细可支持多种问题，但重复扫描代价高。服务表把常用度量按约定粒度存为更少的行。

实验 10 创建以下聚合表。

**SQL 示例，仅供阅读。** 实验 10 已包含此操作，请勿重复执行。

<!-- reading-only-example -->
```sql
CREATE TABLE daily_order_metrics_l2 (
    order_date DATE NOT NULL,
    region VARCHAR(16) NOT NULL,
    order_count BIGINT SUM NOT NULL DEFAULT "0",
    gross_amount DECIMAL(18,2) SUM NOT NULL DEFAULT "0.00"
)
AGGREGATE KEY(order_date, region)
DISTRIBUTED BY HASH(order_date) BUCKETS 1
PROPERTIES ("replication_num"="1");
```

| 日期 | 区域 | 订单数 | 税前金额 |
| --- | --- | ---: | ---: |
| 2026-01-01 | EAST | 5 | 720.00 |
| 2026-01-01 | WEST | 4 | 480.00 |
| 2026-01-02 | EAST | 1 | 110.00 |

合计十笔、1310.00，与模块 8 一致。SUM 会持续累加同键值。若同一批导入两遍，首日 EAST 就成十笔、1440.00。实验每次删除并从明细重建。生产中可替换受影响分区，或记录已导入批次以避免重复。

需要清洗、质检和发布流程时，用作业构建服务表，明确重跑范围和对账步骤。查询稳定且可交给 Doris 管理刷新时用异步物化视图。只需共享定义且能接受每次计算时用普通视图。务必保留明细作为独立核对依据。

<a id="103-reconcile-with-the-detail"></a>

## 10.3 与明细对账

一侧从明细独立计算，另一侧读服务表。按日期和区域这两个完整键做全外连接。

```sql
WITH detail AS (
    SELECT order_date, region, COUNT(*) AS order_count, SUM(order_amount) AS gross_amount
    FROM orders_fact_l2
    WHERE status <> 'CANCELLED'
    GROUP BY order_date, region
), serving AS (
    SELECT order_date, region, SUM(order_count) AS order_count, SUM(gross_amount) AS gross_amount
    FROM daily_order_metrics_l2
    GROUP BY order_date, region
)
SELECT COALESCE(d.order_date, s.order_date) AS order_date,
       COALESCE(d.region, s.region) AS region,
       d.order_count AS detail_orders, s.order_count AS serving_orders,
       d.gross_amount AS detail_amount, s.gross_amount AS serving_amount
FROM detail d
FULL OUTER JOIN serving s ON s.order_date = d.order_date AND s.region = d.region
ORDER BY order_date, region;
```

![用全外连接发现缺失日期](images/01-detail-service-reconciliation.png)

*图 1　服务表漏掉 1 月 2 日 EAST 时，内连接只比较首日两个吻合的区域。全外连接还能看到明细的一笔 110.00，服务表一侧为 NULL。*

**图中术语**　Detail recomputed（从明细重新计算） · Service table（服务表） · Date / Region（日期与区域） · Orders / Amount（订单数与金额） · FULL OUTER JOIN（全外连接） · Missing group（缺失分组）

在找出原因前保留 NULL。调优之前先检查行数、金额、日期和关键维度。

<a id="104-windows-conditions-and-ratios"></a>

## 10.4 窗口、条件与比率

GROUP BY 将多行合成一组，窗口函数则在相关行之间计算且保留每行。先用 CTE 汇成每天一行，再用 `SUM ... OVER` 从首行累加到当前行，用 `LAG` 取上一行。

```sql
WITH daily AS (
    SELECT order_date, SUM(order_count) AS order_count, SUM(gross_amount) AS gross_amount
    FROM daily_order_metrics_l2
    GROUP BY order_date
)
SELECT order_date, order_count, gross_amount,
       SUM(gross_amount) OVER (ORDER BY order_date ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS cumulative_amount,
       LAG(gross_amount) OVER (ORDER BY order_date) AS previous_day_amount
FROM daily
ORDER BY order_date;
```

累计金额依次为 1200.00、1310.00。第二行的上期金额为 1200.00。若直接在服务行上做窗口，仍会保留区域粒度。若把每日累计值复制到每单再求和，则会重复计数。日期有缺口时上一行未必是昨天，日环比应先补齐日历。排名需约定并列规则，移动窗口需明确边界。

`SUM(CASE WHEN region = 'EAST' THEN order_count ELSE 0 END)` 让每日 EAST 笔数与总笔数并列，首日为九单中的五单。`WHERE` 在分组前筛选输入，`HAVING` 在分组后筛选结果。

![先汇总再相除](images/02-ratio-from-sums.png)

*图 2　首日 EAST 五笔共 720.00，均值 144.00。WEST 四笔共 480.00，均值 120.00。直接平均得到 132.00，每单等权则为 1200.00 ÷ 9，约 133.33。*

**图中术语**　EAST / WEST（东区和西区） · Orders（订单数） · Amount（金额） · Order-weighted（按订单数加权） · Equal region weights（区域等权）

若一组一笔共 100，另一组一百笔共 1000，两种算法会得到 55.00 和 10.89，偏差更大。

<a id="105-order-amount-is-not-paid-gmv"></a>

## 10.5 订单金额、支付 GMV 与净收款

回到模块 9 的独立案例。按 Asia/Shanghai 的 `[2026-01-01, 2026-01-04)` 统计成功支付。已退款订单也曾支付，不能凭当前状态还原支付事实。

| 指标 | 计算方式与结果 |
| --- | --- |
| 未取消的订单金额 | 800.00 |
| 支付 GMV | 窗口内按支付 ID 去重后共 660.00，涉及五单、三名客户 |
| 创建订单转化率 | 窗口内创建且截止前已支付的订单除以全部新建订单，5/8 = 0.62500 |
| 复购率 | 至少有两笔不同支付订单的客户除以付款客户，2/3，示例显示 0.66666 |
| 净收款 | 支付 GMV 减同期退款，不代表利润 |

![支付统计窗口与不同度量](images/03-payments-window-contract.png)

*图 3　重复支付只计一次，1 月 5 日的支付排除在外。窗口内支付 660.00，扣除退款 50.00 后净收款 610.00。*

**图中术语**　Deduplicated successful payments（去重后的成功支付） · Paid GMV（支付交易总额） · Refunds（退款） · Net collections（净收款） · January 5 payment / Outside window（1 月 5 日的支付在窗口外） · Order amount（订单金额）

取消单虽不计入订单报表，却确实创建过，须留在转化率分母中。每日付款人数相加为 4，窗口内仅 3 人，因一人跨日支付。发布时同时给出分子和分母。

<a id="106-exact-counts-sketches-and-measured-work"></a>

## 10.6 精确去重、近似估计与实测

| 方法 | 适用场景 |
| --- | --- |
| `COUNT(DISTINCT id)` | 精确对账，需保留不同 ID |
| `BITMAP_UNION_COUNT(TO_BITMAP(id))` | 非负整数 ID，复用精确集合 |
| `HLL_UNION_AGG(HLL_HASH(id))` | 用小型摘要换取规模优势，需允许估算误差 |

十万行中有两万个不同 ID。两种精确方法均为 20,000，HLL 本次为 19,834，相对误差 0.0083。单次误差不能当成上限，小样本恰好相等也不能证明精确。

性能实验先逐行确认 32 天的结果相同，再从 Query Profile 对比明细扫描 100,000 行与服务表扫描 32 行。关闭结果缓存，预热后串行各跑 20 次，两边实测 P95 都是几毫秒。扫描量降低不保证耗时同比降低，单机结果也不能作为生产承诺。

<a id="lab-10-build-and-reconcile-a-service-table-and-measure-payments"></a>

## 实验 10　构建并核对服务表，计算支付指标

打开[实验 10　构建并核对服务表，计算支付指标](lab10_metric_processing.ipynb)。构建服务表，按日上卷，验证漏日检测、窗口和均值。再对账支付指标、比较去重方法并测扫描量，最后从明细求客户每日订单。模块 11 将发布 `daily_order_metrics_l2`。

<a id="summary"></a>

## 小结

- 每日订单按创建日与区域统计未取消订单，保留笔数和税前金额，按需要再计算均值。
- 聚合模型持续累加，重跑要重建或替换受影响范围，避免重复计入同一批。
- 按日期和区域全外连接独立计算的明细与服务表，才能保留单侧缺失的分组。
- 先确定窗口输入粒度，再累加或取前值。条件聚合可在同一行比较区域与总量。
- 案例订单金额 800.00、支付 GMV 660.00、净收款 610.00。转化率和复购率各有自己的分母。
- 精确对账可选 COUNT DISTINCT 或适用的 Bitmap，估算可用 HLL。优化先核对答案，再查扫描量和耗时。

<a id="quiz-10"></a>

## 测验 10

[测验 10　指标计算与交付](quiz10_metric_processing.ipynb) 含 6 道单选题，无需启动实验环境。

接下来学习[模块 11　面向 BI 和 AI 的数据接口与使用边界](../module11-bi-and-ai/course.md)。

<a id="references"></a>

## 参考资料

- [窗口函数](https://doris.apache.org/docs/4.x/query-data/window-function/)
- [聚合模型](https://doris.apache.org/docs/4.x/table-design/data-model/aggregate/)
- [Bitmap 精确去重](https://doris.apache.org/docs/4.x/query-acceleration/distinct-counts/bitmap-precise-deduplication/)
- [HLL 近似去重](https://doris.apache.org/docs/4.x/query-acceleration/distinct-counts/hll-approximate-deduplication/)
- [Query Profile](https://doris.apache.org/docs/4.x/query-acceleration/query-profile/)
