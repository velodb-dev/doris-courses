<a id="module-1-meet-doris-and-analyze-your-first-orders"></a>

# 模块 1　初识 Doris，分析第一批订单

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 数据仓库 · 第 1 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 本实验启动课程沙箱 |
| 预计用时 | 约 55 分钟，阅读 20 分钟，实验 25 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 1](lab01_connect_and_query.ipynb) · [测验 1](quiz01_doris_fundamentals.ipynb)

<a id="module-goal"></a>

## 模块目标

启动 Doris，导入十笔订单，用 SQL 算出每天的订单数和订单金额。

<a id="learning-objectives"></a>

## 学习目标

1. 区分处理一笔交易和分析一批订单。
2. 说明 Doris 如何在业务数据库与分析用户之间提供服务。
3. 说明存算一体架构中 Frontend（FE）和 Backend（BE）的分工。
4. 说明通过 MySQL 协议连接 Doris 能做什么、有哪些限制。
5. 用 SQL 筛选订单并按日期汇总。
6. 解释订单税前金额的含义和样本总额的适用范围。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 1.1 什么是 Apache Doris？ | 5 分钟 | 区分事务和分析，说明 FE 与 BE 的分工 |
| 1.2 Doris 在订单数仓中的作用 | 5 分钟 | 解释数仓的作用和 MySQL 协议的适用范围 |
| 1.3 订单表 | 4 分钟 | 读懂一行一单的表定义 |
| 1.4 筛选和汇总订单 | 6 分钟 | 用 WHERE 和 GROUP BY 查询并核对结果 |
| 实验 1 | 25 分钟 | 连接 Doris，查询第一批订单 |
| 测验 1 | 10 分钟 | 通过六道单选题检验学习成果 |

首次启动还需预留几分钟下载镜像。

<a id="11-what-is-apache-doris"></a>

## 1.1 什么是 Apache Doris？

Apache Doris 是开源的实时分析数据库，可以用 SQL 查明细、连接多张表、计算汇总。本课先回答一个问题，**每天有多少笔订单，合计多少钱？** 参阅[产品介绍](https://doris.apache.org/docs/4.x/getting-started/what-is-apache-doris/)。

<a id="how-do-transactions-differ-from-analytics"></a>

### 交易与分析有何区别？

客户提交订单时，交易处理（OLTP）要确保这一笔正确落库。分析处理（OLAP）则关注一批订单的共同特征，比如按天统计笔数和金额。两者都可能用 `SELECT`。查地址供客户修改属于交易，按日汇总即使只返回两行也属于分析。

<a id="what-do-the-fe-and-the-be-do"></a>

### FE 和 BE 如何分工？

课程在一个容器中运行一个 Frontend（FE）和一个 Backend（BE）。在这种**存算一体**架构下，BE 同时负责存储和计算。Doris 也支持由共享存储保存数据的存算分离架构，本课不使用。

![FE 制订计划，BE 执行](images/01-fe-be-roles.png)

*图 1　客户端提交 SQL，FE 管理表定义等元数据、规划和协调查询，BE 存储表数据并执行扫描、过滤与聚合，最后返回结果。*

**图中术语**　SQL client（SQL 客户端） · Metadata（元数据） · Plan（执行计划） · Store（存储） · Scan（扫描） · Filter（过滤） · Aggregate（聚合） · Result（结果）

模块 2 会跟踪查询的完整执行路径。

<a id="12-doris-in-an-order-data-warehouse"></a>

## 1.2 Doris 在订单数仓中的作用

![从订单到分析结果](images/02-warehouse-role.png)

*图 2　业务系统处理下单等交易，将订单副本导入 Doris，供分析人员和报表反复查询。*

**图中术语**　Business system（业务系统） · Orders（订单） · Transactions（事务） · Loading（导入） · SQL analysis（SQL 分析） · Reports（报表）

订单数仓把订单和分析所需的数据放在一起。可以查一笔订单的客户、日期和金额，按日期或客户汇总笔数和金额，还可以关联客户和商品。本模块先用单表完成前两项，模块 4 至 7 再处理外部数据、导入、质量检查和状态变化。

<a id="what-the-mysql-protocol-gives-you"></a>

### MySQL 协议能做什么？

MySQL 客户端、带 MySQL 驱动的 BI 工具和实验中的 Python 包 `pymysql` 都能连接 FE、提交 SQL。注意两点。

- Doris 有自己的 SQL 语法、表模型和参数。两套系统的语句未必通用。`SELECT VERSION()` 返回的 `5.7.99` 是报告给 MySQL 客户端的协议版本。查看 `SHOW FRONTENDS` 和 `SHOW BACKENDS` 的 `Version` 列，沙箱的 Doris 版本是 `doris-4.1.3-rc02-7126cf65d96`。
- 连接成功不会自动复制业务库数据。模块 5 将演示如何导入和同步。

<a id="13-the-order-table"></a>

## 1.3 订单表

微软发布的 Wide World Importers（WWI）模拟批发业务。取十笔历史订单放入 `orders_sample`，**一行代表一笔订单**。

| 字段 | 含义 |
| --- | --- |
| order_id | 订单编号 |
| customer_id | 客户编号 |
| order_date | 下单日期 |
| order_amount | 各商品行的数量乘单价后求和，得到税前订单金额 |
| line_count | 商品明细行数 |
| data_source | 数据来源，本批为 WWI |

一笔订单可以有多行商品。税前金额表示订购了多少钱，判断是否收款还得查支付或账户记录。

<a id="the-table-definition-in-the-lab"></a>

### 读懂实验中的表定义

实验 1 会显示并执行完整的 `CREATE TABLE` 和 `INSERT`。留意这些设置。

| 语法 | 在实验中的作用 |
| --- | --- |
| BIGINT、DATE、DECIMAL(18,2) | 分别保存整数、日期、两位小数的金额 |
| NOT NULL | 不允许空值 |
| DUPLICATE KEY(order_id) | 保留每次插入的行，相同订单号也不去重 |
| BUCKETS 1 | 十笔订单放入一个 Tablet 即可 |
| replication_num=1 | 每份副本需独立 BE，沙箱只有一台，故只存一份 |

模块 3 会讲解模型、分区和分桶。建表后这样查看定义。

```sql
SHOW CREATE TABLE orders_sample;
```

<a id="14-filter-and-summarize-orders"></a>

## 1.4 筛选和汇总订单

**先在实验 1 建表并插入十行，再在同一实验库中执行以下查询。**

<a id="view-one-order"></a>

### 查看一笔订单

```sql
SELECT order_id, customer_id, order_date, order_amount, line_count
FROM orders_sample
WHERE order_id = 4;
```

`FROM` 指定表，`WHERE` 选中订单 4，`SELECT` 列出所需字段。结果应只有一行，即客户 57 于 2013-01-01 下的订单，有 3 行商品，税前金额 445.20。

| order_id | customer_id | order_date | order_amount | line_count |
| --- | --- | --- | --- | --- |
| 4 | 57 | 2013-01-01 | 445.20 | 3 |

<a id="filter-higher-value-orders"></a>

### 筛选高金额订单

```sql
SELECT order_id, order_date, order_amount
FROM orders_sample
WHERE order_amount >= 1000.00
ORDER BY order_id;
```

`>=` 包含恰好等于 1000.00 的订单，`ORDER BY` 按订单号排序。实验 1 要求你自己写出这条查询，核对以下三笔，合计 9658.40。

| order_id | order_date | order_amount |
| --- | --- | ---: |
| 1 | 2013-01-01 | 2300.00 |
| 80 | 2013-01-02 | 1138.00 |
| 83 | 2013-01-02 | 6220.40 |

<a id="count-orders-and-total-their-amounts-by-day"></a>

### 每天有几笔订单，合计多少钱？

```sql
SELECT order_date,
       COUNT(*) AS sample_orders,
       SUM(order_amount) AS order_amount
FROM orders_sample
GROUP BY order_date
ORDER BY order_date;
```

`GROUP BY` 把同日订单归为一组。`COUNT(*)` 统计组内行数，因一单一行才等于订单数。`SUM` 累加组内金额，`AS` 为结果列命名。`ORDER BY` 只排序，不做汇总。

| 日期 | 样本订单数 | 税前订单金额 |
| --- | ---: | ---: |
| 2013-01-01 | 5 | 3944.20 |
| 2013-01-02 | 5 | 8276.40 |
| 合计 | 10 | 12220.60 |

SQL 返回上面两行日期，合计行供手动核对。

![从订单明细到每日汇总](images/03-orders-to-daily-summary.png)

*图 3　按日聚合把十笔订单变成两行，每个日期一行，各五笔。*

**图中术语**　10 order rows（十行订单） · GROUP BY order_date（按下单日分组） · COUNT(*)（统计行数） · SUM(order_amount)（订单金额求和） · Orders（订单数） · Amount（金额） · Check total（核对总额）

<a id="check-the-result-and-what-it-means"></a>

### 核对结果和适用范围

```sql
SELECT COUNT(*) AS order_count,
       SUM(order_amount) AS total_amount
FROM orders_sample;
```

应有 **10 行，金额 12220.60**。两笔金额一高一低可能恰好抵消，所以实验还要逐字段比对。这个数字只代表样本的税前订单金额，不能推算全天营业额或实际收款。

切勿单独重跑十行 `INSERT`。明细表会追加到 20 行，金额变成 24441.20。重做时先运行实验中的建表步骤重置 `orders_sample`，再插入。后续模块会讲重试和去重。

<a id="lab-1-connect-to-doris-and-query-your-first-orders"></a>

## 实验 1　连接 Doris，查询第一批订单

打开[实验 1　连接 Doris，查询第一批订单](lab01_connect_and_query.ipynb)。预留约 8 GB Docker 内存。载入工具、启动单容器沙箱并连接实验库，确认 FE 和 BE 存活并查看版本。建表后插入十笔订单，逐字段核对，按天汇总。最后先筛选金额至少 1000.00 的订单，再筛选第二天金额至少 300 的订单。

样本来自[微软官方发布的数据集](https://github.com/microsoft/sql-server-samples/releases/tag/wide-world-importers-v1.0)，采用 MIT 许可证，详见[数据集说明](../../README.md#dataset)。

<a id="summary"></a>

## 小结

- 交易处理关心一笔业务能否正确完成。即使只返回两行，按日汇总仍属于分析。
- 业务库负责下单，Doris 接收订单副本，供分析人员和报表反复查询。
- 在存算一体架构下，FE 管理元数据、规划并协调查询，BE 存储数据并执行计算。
- MySQL 协议让现有工具能连接 Doris，不会自动导入数据，也不保证所有 SQL 通用。
- WHERE 筛选订单，GROUP BY 配合 COUNT 和 SUM 计算每天的笔数和金额，ORDER BY 只排序。
- 十笔样本的税前订单金额为 12220.60，无法据此判断收款或全天营业额。总额一致后还要查明细。

<a id="quiz-1"></a>

## 测验 1

[测验 1　初识 Doris，分析第一批订单](quiz01_doris_fundamentals.ipynb) 含 6 道单选题，无需启动实验环境。

接下来学习[模块 2　Doris 存储架构与写入机制](../module02-architecture/course.md)。

<a id="references"></a>

## 参考资料

- [什么是 Apache Doris](https://doris.apache.org/docs/4.x/getting-started/what-is-apache-doris/)
- [系统架构](https://doris.apache.org/docs/4.x/features-architecture/system-architecture/)
- [SELECT](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-query/SELECT/)
- [明细模型](https://doris.apache.org/docs/4.x/table-design/data-model/duplicate/)
- [数据类型](https://doris.apache.org/docs/4.x/table-design/data-type/)
- [All-in-One 镜像](https://doris.apache.org/community/developer-guide/all-in-one-image/)
