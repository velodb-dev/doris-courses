<a id="module-5-analyzing-data-in-apache-doris"></a>

# 模块 5　用 Apache Doris 分析数据

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 实时分析 · 第 2 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 课程沙箱和实验 4 的 `events_modelled` |
| 预计用时 | 约 90 分钟，阅读 50 分钟，实验 30 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 5](lab05_analyze_data.ipynb) · [测验 5](quiz05_analytical_query_semantics.ipynb)

<a id="module-goal"></a>

## 模块目标

运营团队要比较 2020 年 3 月 1 至 3 日各地区的活动和购买情况。沿着输入行、分组结果、窗口计算逐步写出报表，确保每个数字都回答了预定的问题。

<a id="learning-objectives"></a>

## 学习目标

1. 根据输入、输出及行数变化选择标量、聚合、窗口、表函数或表值函数。
2. 用条件聚合确定统计范围，用 `WHERE` 过滤行、`HAVING` 过滤分组。
3. 判断组内任意值均有业务意义时才使用 `ANY_VALUE`。
4. 用 CTE 为各阶段命名并说明结果粒度。
5. 为前值、累计值和排名选择窗口分区、排序、范围及排名函数。
6. 在内置函数、Lambda 表达式、别名函数和自定义函数间选择复用方案。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 5.1 定义分析结果 | 6 分钟 | 先写清统计范围、粒度、指标与排序 |
| 5.2 选择函数类别 | 6 分钟 | 判断输入输出、行数变化和外部依赖 |
| 5.3 用标量函数派生维度 | 5 分钟 | 在保留事件行的同时生成日期和标签 |
| 5.4 为各项指标设计聚合 | 9 分钟 | 确定统计对象和过滤时机 |
| 5.5 把集合展开为多行 | 5 分钟 | 区分表函数和表值函数 |
| 5.6 用 CTE 表达分析步骤 | 6 分钟 | 标明每个中间结果的粒度 |
| 5.7 用窗口函数比较各行 | 8 分钟 | 选择分区、顺序、窗口范围和并列规则 |
| 5.8 复用或扩展函数 | 5 分钟 | 选用内置函数、Lambda、别名函数或自定义实现 |
| 实验 5 | 30 分钟 | 选择函数并编写分析查询 |
| 测验 5 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="51-define-the-analytical-answer-before-choosing-functions"></a>

## 5.1 定义分析结果

报表使用左闭右开区间 `[2020-03-01, 2020-03-04)`。每个日期和地区一行，显示事件数、活跃人数、购买人数、购买收入、该地区上一条日收入、累计收入及当天地区排名。最后按日期、名次、地区排序。

<a id="trace-the-report-grain-through-the-query"></a>

### 跟踪粒度变化

![过滤明细并派生日期，按日期和地区分组，再添加窗口值，最后排序展示。](images/01-trace-report-grain.png)

*三天、每天八个地区，共 24 行。每天单独给八个地区排名与直接对全部 24 行排名是两个问题。*

**图中术语**　Event detail（事件明细） · Daily-region rows（每天每地区一行） · Previous（上一行的值） · Cumulative（累计值） · Rank（名次） · Presentation only（只改变展示顺序）

<a id="separate-result-meaning-from-result-delivery"></a>

### 区分结果含义与交付方式

导出时另行确定目的地、格式、权限和凭证。选择 CSV、Parquet 或 ORC 都无法修正错误的统计口径。实验只显示结果，导出方法见[SELECT INTO OUTFILE](https://doris.apache.org/docs/4.x/data-operate/export/outfile/)。

<a id="52-choose-a-function-category-from-the-required-work"></a>

## 5.2 选择函数类别

<a id="follow-the-row-shape-through-the-analysis"></a>

### 跟踪行数变化

| 类别 | 输入和输出 | 例子 |
| --- | --- | --- |
| 标量函数 | 每行得到一个值 | `LOWER(event_type)` |
| 聚合函数 | 每组得到一个值 | `SUM(revenue)` |
| 聚合组合器 | 调整状态合并或数组聚合方式 | `SUM_FOREACH(metric_array)` |
| 窗口函数 | 保留当前粒度，按关联行计算 | `ROW_NUMBER() OVER (...)` |
| 表函数 | 将当前行中的一个值展开成零到多行 | `EXPLODE(tags)` |
| 表值函数（TVF） | 直接在 FROM 中提供一张关系表 | `NUMBERS(...)` |
| AI 函数 | 通过已配置的 AI Resource 调用模型 | `AI_SENTIMENT(resource, text)` |

![标量函数逐行派生值，聚合函数合并行，表函数展开行，窗口函数保留行并增加计算列。](images/02-function-row-shapes.png)

*预测行数变化，有助于判断一条 SQL 是否改变了统计粒度。*

**图中术语**　Scalar（标量函数） · One-to-one（一对一） · Many-to-one（多对一） · One-to-many（一对多） · Rows retained（行数不变） · Running total（累计和）

<a id="some-categories-describe-different-dimensions"></a>

### 分类依据可以重叠

`SUM` 单独分组时合并行，配合 `OVER` 时按窗口计算。`AI_SENTIMENT` 的输出具有标量特征，但同时依赖模型服务。

<a id="treat-ai-calls-as-an-external-dependency"></a>

### 考虑 AI 的外部依赖

调用模型需要配置资源、凭证和服务访问权限，还要考虑数据能否发送给外部服务。实验只做分类，不执行 AI 调用。详见[AI 函数](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/ai-functions/overview/)。

<a id="53-use-scalar-functions-to-derive-explainable-dimensions"></a>

## 5.3 用标量函数派生维度

<a id="distinguish-time-meaning-from-time-presentation"></a>

### 区分时间含义和显示格式

`TO_DATE(event_time)` 提取自然日，`DATE_TRUNC(event_time, 'hour')` 保留日期并对齐到整点，`EXTRACT(HOUR FROM event_time)` 只取小时分量。需要日期比较或间隔计算时保留时间类型，展示时再用 `DATE_FORMAT` 生成字符串。先约定业务时区和日期边界。

<a id="separate-normalization-labeling-and-matching"></a>

### 区分规范化、标签和匹配

`LOWER`、`UPPER`、`TRIM` 可规范字符串，`REPLACE` 可制作标签。`LIKE`、`REGEXP` 只判断是否匹配。不要轻易改变区分大小写的标识符。若经常清洗同一种类别，考虑导入时统一。八行事件派生日期后仍是八行。

<a id="54-use-aggregate-functions-to-answer-defined-metric-questions"></a>

## 5.4 为各项指标设计聚合

<a id="define-the-population-for-every-measure"></a>

### 为每项指标确定统计对象

| 指标 | 表达式 |
| --- | --- |
| 事件数 | `COUNT(*)` |
| 活跃人数 | `COUNT(DISTINCT user_id)` |
| 购买人数 | `COUNT(DISTINCT CASE WHEN event_type = 'purchase' THEN user_id END)` |
| 购买收入 | `SUM(CASE WHEN event_type = 'purchase' THEN revenue ELSE 0 END)` |

若提前过滤掉非购买事件，事件数和活跃人数也会改变。各组独立去重，跨日期或地区相加可能重复计数。

<a id="choose-the-statistic-that-matches-the-question"></a>

### 按问题选统计量

“平均收入”可能按每次购买、每位购买用户或每天计算，必须说清分母。方差描述离散程度，协方差描述两项指标共同变化的程度，相关系数则消除量纲。它们都不能证明因果关系。还需声明观测粒度、样本或总体、缺失值和极端值处理规则。

<a id="put-filters-at-the-stage-they-are-meant-to-affect"></a>

### 在合适的阶段过滤

![WHERE 在聚合前筛选事件，HAVING 在聚合后筛选分组。](images/03-where-vs-having.png)

*找出某天销售额至少 120,000 的商品，先用 WHERE 限制当天的购买事件，再用 HAVING 检查每种商品的总额。*

**图中术语**　Event rows（事件行） · Product total（商品合计） · threshold（阈值） · Qualifying groups（满足条件的分组）

`WHERE revenue >= 120000` 检查的是单笔金额。

<a id="use-any_value-only-under-a-real-constraint"></a>

### 何时可以使用 ANY_VALUE

只按地区分组却直接选择 `event_time`，Doris 会拒绝这种有歧义的写法。若日期过滤已确保每行同日，取任意事件日期都成立。[ANY_VALUE](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/aggregate-functions/any-value/) 选任意非空值，全空才返回 `NULL`。跨多天时应按日期分组或明确用 `MIN`、`MAX` 等规则，不能用它取最新一条。

<a id="introduce-a-combinator-only-for-its-specialized-behavior"></a>

### 何时需要组合器

用 [STATE](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/combinators/state/) 生成中间聚合状态，用 [MERGE](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/combinators/merge/) 合并状态。数组相同下标有对应含义时，[FOREACH](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/combinators/foreach/) 可以逐位置聚合。普通收入合计直接用 `SUM(revenue)`。

<a id="55-use-a-table-function-to-expand-values-into-rows"></a>

## 5.5 把集合展开为多行

<a id="expand-a-value-belonging-to-each-input-row"></a>

### 展开当前行的值

事件 41 有 `['mobile', 'promotion']` 两个标签，事件 42 只有 `['desktop']`。借助 `LATERAL VIEW` 和 [EXPLODE](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/table-functions/explode/)，得到 41 对应两行、42 对应一行。此时每行是一次事件与标签的关联，直接累加收入会重复计算事件 41。空集合和 `NULL` 的保留规则也要提前确认。

与此不同，[NUMBERS](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/table-valued-functions/numbers/) 和 [S3 表值函数](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/table-valued-functions/s3/) 可直接写在 `FROM` 中，独立提供数据。`NUMBERS("number" = "4")` 无需事件表就能生成四行。

<a id="56-use-ctes-to-express-the-stages-of-a-complex-analysis"></a>

## 5.6 用 CTE 表达分析步骤

[公用表表达式](https://doris.apache.org/docs/4.x/query-data/cte/)（CTE）在本语句中为中间结果命名。`filtered` 选出三天的事件并派生日期。`daily_region` 按日期、地区汇总。`scored` 计算上一条收入、累计收入和排名。最外层控制展示顺序。

```sql
WITH filtered AS (
    -- select the input population and derive event_date
),
daily_region AS (
    -- establish the daily-region grain and calculate measures
),
scored AS (
    -- retain those rows and add window calculations
)
SELECT ...
FROM scored
ORDER BY ...;
```

CTE 本身不创建持久表，也不保证物化或提速。

<a id="preserve-missing-period-meaning"></a>

### 保留缺失时段的含义

一天有浏览却无购买，可以有一行收入为零的结果。若根本没有事件，分组结果就没有该行。需要每天一行时先构造日期序列，并明确缺失是否可以补零。

<a id="57-use-window-functions-to-compare-rows-without-losing-their-grain"></a>

## 5.7 用窗口函数比较各行

![按地区分区可以沿时间比较，按日期分区可以比较当天各地区。](images/04-window-populations.png)

*PARTITION BY 划定比较范围，窗口内 ORDER BY 决定先后顺序，窗口边界限定哪些位置参与计算。*

**图中术语**　By region over time（按地区看时间变化） · By date across regions（同日跨地区比较） · Cumulative SUM（累计求和） · Revenue DESC（收入降序）

<a id="compare-each-region-with-its-previous-observed-row"></a>

### 比较地区内的上一条观测

```sql
LAG(purchase_revenue, 1, 0) OVER (
    PARTITION BY region
    ORDER BY event_date
)
```

偏移量 1 表示上一行，找不到时采用默认值 0。若日期不连续，上一行未必是昨天。

<a id="state-the-cumulative-frame"></a>

### 明确累计窗口

```sql
SUM(purchase_revenue) OVER (
    PARTITION BY region
    ORDER BY event_date
    ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
)
```

从分区首行累加到当前行。`ROWS BETWEEN 2 PRECEDING AND CURRENT ROW` 最多包含三行，只有每天恰好一行且日期连续时才对应三个自然日。

<a id="choose-the-intended-tie-behavior"></a>

### 决定并列规则

东、西、北的收入分别是 100、100、80。仅按收入降序用 `RANK` 得到 1、1、3。若要为每行分配唯一且稳定的序号，使用 `ROW_NUMBER` 并增加地区作为次排序键。按日期分区即可每天重新排名。详见[窗口函数](https://doris.apache.org/docs/4.x/query-data/window-function/)。

<a id="58-choose-the-right-extension-for-missing-reusable-logic"></a>

## 5.8 复用或扩展函数

<a id="compare-reuse-and-extension-choices"></a>

### 选择复用方式

先查内置函数。一次性的组合用普通表达式或 CTE。`ARRAY_MAP(x -> x * 2, [1, 2, 3, 4])` 逐元素加倍，`ARRAY_FILTER` 按条件保留元素，都不改变外层表行数。需复用受支持的表达式可定义[别名函数](https://doris.apache.org/docs/4.x/query-data/udf/alias-function/)。

<a id="match-the-user-defined-family-to-its-row-behavior"></a>

### 按行数选择自定义函数

UDF 为每行计算一个值，如专有风险分。UDAF 为一组维护并合并状态。UDWF 对每个保留行计算窗口值。UDTF 将一行编码内容拆成零到多行。

![Java 实现打包成 JAR，节点可访问后通过 CREATE FUNCTION 注册，查询时由 BE 执行。](images/05-java-udf-deployment.png)

*注册 SQL 签名和部署可执行文件是两项独立工作。*

**图中术语**　Java method（Java 方法） · Implementation artifact（实现文件） · SQL signature（SQL 签名） · Artifact location（文件位置） · Query invocation（查询调用）

注册时声明参数、返回类型、空值行为、文件位置和实现类。只有同样输入始终返回相同输出才能标为 `immutable`。部署前评估权限、安全、资源、故障处理、兼容与升级负担。4.1.3 的 Python UDF、UDAF、UDTF 仍属实验性功能。见[Java 自定义函数](https://doris.apache.org/docs/4.x/query-data/udf/java-user-defined-function/)、[Python 自定义函数](https://doris.apache.org/docs/4.x/query-data/udf/python-user-defined-function/)及[CREATE FUNCTION](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/function/CREATE-FUNCTION/)。

<a id="lab-5-explore-doris-functions-and-build-analytical-queries"></a>

## 实验 5　选择函数并编写分析查询

打开[实验 5　选择函数并编写分析查询](lab05_analyze_data.ipynb)，预计用时 30 分钟。

读取实验 4 保留的 `events_modelled`，不改表。先对比函数输入与输出，再从明细逐步生成 24 行报表。跟踪 `region_02` 在 3 月 2 日的前值、累计值和当日排名。调整查询构建器时，一次只改一个条件，先预测哪些事件会被统计。

最后用 `LAG` 和 `RANK` 找出单日收入增长最多的地区。实验只展示 Java 注册模板，不部署用户代码。

<a id="summary"></a>

## 小结

- 标量与窗口计算可保留行，聚合合并行，表函数展开当前行，表值函数独立提供数据源。
- 条件聚合让不同统计范围的指标共用结果行。`WHERE` 筛选输入，`HAVING` 筛选聚合结果。
- 只有组内任意代表值都符合业务含义时，才可用 `ANY_VALUE`。
- CTE 命名中间结果，各阶段应能明确说出粒度。是否物化要另查执行方案。
- 按地区分区可比较时间序列，按日期分区可比较各地区。计算前值和累计值还要明确定义顺序与窗口范围。
- 已有表达式可通过内置函数、Lambda 或别名函数复用。自定义实现需考虑行数行为和部署成本。

<a id="quiz-5-analyzing-data-in-apache-doris"></a>

## 测验 5　用 Apache Doris 分析数据

打开[测验 5　用 Apache Doris 分析数据](quiz05_analytical_query_semantics.ipynb)。接下来学习[模块 6　在 Apache Doris 中连接数据](../module06-joining/course.md)。

测验有六道单选题，无需启动 Doris。

<a id="references"></a>

## 参考资料

- [SELECT INTO OUTFILE](https://doris.apache.org/docs/4.x/data-operate/export/outfile/)
- [AI 函数](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/ai-functions/overview/)
- [ANY_VALUE](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/aggregate-functions/any-value/)
- [STATE](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/combinators/state/)
- [MERGE](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/combinators/merge/)
- [FOREACH](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/combinators/foreach/)
- [EXPLODE](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/table-functions/explode/)
- [NUMBERS](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/table-valued-functions/numbers/)
- [S3 表值函数](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/table-valued-functions/s3/)
- [公用表表达式](https://doris.apache.org/docs/4.x/query-data/cte/)
- [窗口函数](https://doris.apache.org/docs/4.x/query-data/window-function/)
- [别名函数](https://doris.apache.org/docs/4.x/query-data/udf/alias-function/)
- [Java 自定义函数](https://doris.apache.org/docs/4.x/query-data/udf/java-user-defined-function/)
- [Python 自定义函数](https://doris.apache.org/docs/4.x/query-data/udf/python-user-defined-function/)
- [CREATE FUNCTION](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/function/CREATE-FUNCTION/)
- [SHOW FUNCTIONS](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/function/SHOW-FUNCTIONS/)
- [SELECT](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-query/SELECT/)
- [ARRAY_MAP](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/scalar-functions/array-functions/array-map/)
- [ARRAY_FILTER](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/scalar-functions/array-functions/array-filter/)
