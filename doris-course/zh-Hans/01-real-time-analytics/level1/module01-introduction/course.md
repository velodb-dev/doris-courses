<a id="module-1-introduction-to-apache-doris"></a>

# 模块 1　Apache Doris 入门

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 实时分析 · 第 1 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | Docker 至少分配 4 个 CPU 和 8 GB 内存，实验 1 中启动课程沙箱 |
| 预计用时 | 约 70 分钟，阅读 30 分钟，实验 30 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 1](lab01_start_doris_and_build_baseline.ipynb) · [测验 1](quiz01_doris_fundamentals.ipynb)

<a id="module-goal"></a>

## 模块目标

一家网店需要实时统计各地区的销售额。先看哪些请求适合交给 Doris，再启动沙箱，导入后续模块共用的电商事件数据。

<a id="learning-objectives"></a>

## 学习目标

1. 说明 Apache Doris 如何基于 MPP 架构提供开源的实时分析与搜索能力。
2. 根据请求读写数据的方式区分 OLAP 与 OLTP。
3. 判断实时仪表板、面向客户的分析、可观测性、湖仓分析和 CDC 报表为何适合 Doris。
4. 说明 FE 与 BE 如何协作处理查询。
5. 比较存算一体和存算分离两种架构。
6. 通过兼容 MySQL 的协议连接 Doris，建表、导入并用聚合查询核对结果。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 1.1 什么是 Apache Doris | 7 分钟 | 说明数据新鲜度和查询延迟的区别 |
| 1.2 OLAP 与 OLTP | 8 分钟 | 按读写方式判断请求类型 |
| 1.3 Doris 的适用场景 | 7 分钟 | 划分分析系统与业务系统的职责 |
| 1.4 初识 Doris 架构 | 8 分钟 | 说明 FE、BE 分工和两种部署方式 |
| 实验 1 | 30 分钟 | 启动 Doris 并建立基准数据集 |
| 测验 1 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="11-what-is-apache-doris"></a>

## 1.1 什么是 Apache Doris

Apache Doris 是基于**大规模并行处理（MPP）架构的开源实时分析与搜索数据库**。客户端通过兼容 MySQL 的协议提交 SQL，可以低延迟分析刚写入的数据。

<a id="open-source"></a>

### 开源

Apache Doris 是 Apache 软件基金会的顶级项目，源码、问题记录、发行版本和开发过程都向公众开放。开源描述项目的治理方式，工作负载则取决于应用怎样读写数据。

<a id="real-time-analytics"></a>

### 实时分析

**数据新鲜度**衡量新数据多快可以查到，**查询延迟**衡量发出请求后要等多久。每天才刷新一次的报表，即使查询很快也会过时。逐条接收事件却要算几分钟才出结果，同样难以满足交互式分析需求。

<a id="mpp-execution"></a>

### MPP 执行

大规模并行处理（Massively Parallel Processing）把大查询拆成能在多个节点、多个 CPU 核心上同时执行的任务，再汇总局部结果。试读下面的查询。

```sql
SELECT
    region,
    COUNT(*) AS purchase_count,
    SUM(revenue) AS total_revenue
FROM events
WHERE event_type = 'purchase'
GROUP BY region;
```

按地区统计购买次数和收入，每个地区只返回一行，却可能要扫描数百万行。这类任务有充分的并行空间，按主键查一个订单则不同。

<a id="columnar-storage-and-vectorized-execution"></a>

### 列式存储与向量化执行

内表按列存储，扫描时可以跳过无关列。向量化引擎让每个算子成批处理列值，减少逐行开销。结合 MPP，Doris 能高效地完成大范围扫描、过滤、连接和聚合。

![事件流写入列式存储，多个 BE 并行扫描、过滤并聚合，最后合并结果。](images/01-fresh-data-to-analytical-answers.png)

*从新数据到分析结果，Data freshness 对应写入后多久可查，Query latency 对应查一次要多久。*

**图中术语**　Event stream（事件流） · Columnar data（列式数据） · MPP execution（大规模并行处理） · Scan（扫描） · Filter（过滤） · Aggregate（聚合）

> 熟悉的 SQL 和兼容 MySQL 的协议背后，是针对分析负载设计的存储和执行引擎。产品定义与能力见[Apache Doris 项目简介](https://github.com/apache/doris)和[Apache Doris 概述](https://doris.apache.org/docs/4.x/getting-started/what-is-apache-doris/)。

<a id="12-olap-and-oltp-workloads"></a>

## 1.2 OLAP 与 OLTP

在线事务处理（OLTP）和在线分析处理（OLAP）描述请求的工作模式。同一个产品可以执行两类请求。

<a id="compare-the-unit-of-work"></a>

### 看一次请求需要做哪些工作

| 比较项 | 典型 OLTP | 典型 OLAP |
| --- | --- | --- |
| 目标 | 记录一次业务动作 | 分析大量动作的规律 |
| 数据范围 | 一行或少量行，常涉及大部分列 | 成千上万乃至数百万行，常只读少数列 |
| 操作 | 按键查找、少量插入、单点更新 | 扫描、过滤、连接、分组、聚合、排名 |
| 写入 | 大量并发小事务 | 批量、微批、流式或 CDC 导入 |
| 响应 | 尽快提交一次操作 | 大量计算后仍能交互式查看汇总、趋势、群组或明细 |
| 例子 | 提交订单 `91827` | 统计过去 24 小时各地区收入 |

下面的查询读取 2019 年 12 月的 4,768,620 个事件，只返回一个值 18,134,559.98。课程数据只有 2019 和 2020 年的记录，所以使用固定日期，按 `NOW()` 往回查近期数据会找不到记录。

```sql
SELECT SUM(revenue)
FROM events
WHERE event_time >= '2019-12-01 00:00:00'
  AND event_time <  '2020-01-01 00:00:00';
```

反过来，按已知编号导出 1,000 份订单仍可能是业务操作。单看输出行数无法分类。

<a id="one-business-process-two-workloads"></a>

### 同一次结账中的两种负载

顾客确认订单后，应用核对库存和付款，业务数据库提交订单并更新状态。变更数据捕获（CDC）持续把已提交的变更传给 Doris，仪表板据此重算收入、转化率和地区需求。结账需要快速提交事务，仪表板则需要分析大量记录。

![客户请求在 OLTP 数据库提交后，经 CDC 流进入 Doris 供分析。](images/02-one-business-process-two-workloads.png)

*CDC 连接事务与分析系统，让大规模报表扫描留在下游。*

**图中术语**　Customer request（客户请求） · Operational commit（业务事务提交） · Committed changes（已提交的变更） · Analytical serving（分析查询服务）

<a id="workload-classification-practice"></a>

### 分类练习

| 请求 | 类型 | 理由 |
| --- | --- | --- |
| 修改订单 `91827` 的收货地址 | OLTP | 小事务只改一个实体 |
| 分地区、分小时统计购买次数 | OLAP | 大范围扫描和分组 |
| 查询一位顾客当前的密码重置令牌 | OLTP | 按键读取敏感业务状态 |
| 展示 5,000 家商户近 30 天的转化趋势 | OLAP | 按时间扫描、分组和并发查询 |

Doris 也支持事务、更新和删除。选型时应先看应用主要做哪类工作，仅凭是否使用 SQL 无法判断。

<a id="13-where-doris-fits"></a>

## 1.3 Doris 的适用场景

当大量用户或应用需要同时用 SQL 交互式查询海量数据或最新数据时，可以考虑 Doris。

![业务数据库、事件流、日志、指标和对象存储经 Doris 为多类分析应用提供数据。](images/03-where-apache-doris-fits.png)

*左侧是持续变化的数据源，右侧是需要快速响应的分析应用。*

**图中术语**　Sources（数据源） · Operational databases（业务数据库） · Object storage（对象存储） · Analytical consumers（分析结果使用方） · Customer-facing analytics（面向客户的分析）

<a id="real-time-dashboards"></a>

### 实时仪表板

订单量、转化率、库存风险、销售额可能每秒都在变。各面板需要及时读到新数据，反复过滤、聚合最近一段时间的数据时也要快速返回。

<a id="customer-facing-analytics"></a>

### 面向客户的分析

商户门户、广告平台、用量仪表板和合作伙伴报表 API 把分析结果直接交给客户。并发访问量可能很高，查询延迟直接影响产品体验。详见[面向客户的分析](https://doris.apache.org/use-cases/customer-facing-analytics/)。

<a id="observability"></a>

### 可观测性

日志、调用链、指标和应用事件持续涌入。工程师既要全文搜索特定错误，也要按服务统计失败次数、计算延迟分位数、比较部署前后的表现。详见[可观测性架构](https://doris.apache.org/docs/4.x/observability/overview/)。

<a id="lakehouse-analytics"></a>

### 湖仓分析

数据已存放在对象存储或开放表格式的表中时，可以用 Catalog 或表值函数原地查询，也可以把经常分析的数据导入内表，用同一套 SQL 访问两类数据。

![Doris 直接读取湖仓数据，或先把选定数据写入内表，再服务分析客户端。](images/04-lakehouse-query-and-load.png)

*直接查询省去复制，选择性导入便于控制常用报表的性能。*

**图中术语**　Lakehouse（湖仓） · Federated query（联邦查询） · Selected load（选择性导入） · Internal tables（内表） · BI / SQL clients（BI 工具或 SQL 客户端）

<a id="cdc-driven-reporting"></a>

### 通过 CDC 生成报表

业务数据库保存权威记录，Flink CDC 等工具持续将插入、更新和删除传给 Doris。业务方能快速分析变更，又能让源端专注于事务。导入方法见模块 3 和[数据导入概述](https://doris.apache.org/docs/4.x/data-operate/import/load-manual/)。

<a id="when-doris-is-not-the-first-component-to-choose"></a>

### 哪些工作应由其他组件承担

支付授权需要短事务，跨服务结账需要流程协调，原始文件需要对象存储，图表展示需要可视化工具。Doris 可以为这些系统提供分析能力。

<a id="14-a-first-look-at-doris-architecture"></a>

## 1.4 初识 Doris 架构

<a id="frontend-fe"></a>

### Frontend（FE）

FE 接受客户端连接，认证用户并检查权限，解析和分析 SQL，生成并优化分布式执行计划，将计划片段分配给 BE。它还管理库、表和表结构等 SQL 层元数据，协调节点和查询执行。

FE 是 SQL 入口，名称中的 Frontend 与图形界面无关。默认查询端口为 `9030`。沙箱把主机上的 `127.0.0.1:19030` 转发到这个端口。

<a id="backend-be"></a>

### Backend（BE）

BE 用向量化引擎执行分配到的计划片段。存算一体部署中，BE 还在本地存储内表数据。多个 BE 可以并行扫描、聚合同一张表的不同部分。

![客户端提交 SQL，FE 分发计划片段，BE 并行执行后返回合并结果。](images/05-sql-execution-through-fe-and-be.png)

*FE 负责计划和协调，BE 负责执行。完整分工见[系统架构](https://doris.apache.org/docs/4.x/features-architecture/system-architecture/)。*

**图中术语**　Parse（解析） · Analyze（分析） · Optimize（优化） · Coordinate（协调） · Plan fragments（计划片段） · Partial results（局部结果）

<a id="integrated-storage-and-compute-architecture"></a>

### 存算一体

BE 在本地磁盘持久保存数据，增加 BE 时存储和计算能力一起增长。适合希望简化部署、优先使用本地 I/O 而且无需独立扩缩容的场景。实验 1 的 All-in-One 单节点沙箱只有一个 FE 和一个 BE，每个 Tablet 只保留一份副本。这套部署仅供学习。

<a id="decoupled-storage-and-compute-architecture"></a>

### 存算分离

部分文档称之为 Shared Storage。表数据保存在对象存储或 HDFS 等共享存储中，BE 作为无状态计算节点，用本地盘缓存热点数据。不同计算组（Compute Group）共享一份持久数据，按需扩缩容、隔离负载。

Meta Service 管理 Tablet、Rowset 和导入事务等数据层元数据。FE 仍负责 SQL 入口、计划和 SQL 层元数据。这种架构适合计算需求与数据量变化不同步，或需要多个独立计算池的场景。

![存算一体的 BE 在本地持久存储数据，存算分离的各计算组共享存储并使用本地缓存。](images/06-two-apache-doris-architectures.png)

*决定扩容方式的关键是持久数据放在哪里。*

**图中术语**　Integrated storage and compute（存算一体） · Decoupled storage and compute（存算分离） · Compute Group（计算组） · Local cache（本地缓存） · Shared persistent storage（共享持久化存储）

<a id="compare-the-two-architectures"></a>

### 比较两种架构

| 问题 | 存算一体 | 存算分离 |
| --- | --- | --- |
| 数据放在哪里 | BE 本地盘 | 共享存储层 |
| BE 承担什么工作 | 存储和计算 | 计算与缓存 |
| 如何扩容 | 同步扩展 | 分别扩展 |
| 主要优势 | 组件少、本地 I/O | 弹性计算、负载隔离 |

<a id="lab-1-start-doris-and-build-a-baseline-dataset"></a>

## 实验 1　启动 Doris 并建立基准数据集

打开[实验 1　启动 Doris 并建立基准数据集](lab01_start_doris_and_build_baseline.ipynb)，预计用时 30 分钟。

预留 20 GiB 空间，首次运行还需下载约 1.9 GB 的镜像。启动官方 All-in-One 容器，通过 MySQL 协议连接 FE，运行 `SHOW FRONTENDS` 和 `SHOW BACKENDS` 检查服务。用 S3 TVF 抽查远程 Parquet 数据，创建 `doris_course.events` 内表，导入并核验 10,158,080 行，按事件类型汇总数量和收入。

练习先猜哪天购买收入最高，再在空单元中写查询。折叠的参考答案也支持 Run All，不改变实验数据。可选的停止和重启步骤用来确认命名卷保留了 FE 元数据和 BE 表数据。

<a id="dataset-source-and-attribution"></a>

### 数据来源与署名

课程使用 Michael Kechinov 发布、REES46 Marketing Platform 提供的 **eCommerce behavior data from multi-category store** 的转换子集。参见[Kaggle 原始数据集](https://www.kaggle.com/datasets/mkechinov/ecommerce-behavior-data-from-multi-category-store/data)、[REES46 公开数据集](https://rees46.com/en/datasets)和[Firebolt 电商分析入门](https://www.firebolt.io/free-sample-datasets/e-commerce)。

转换保留 `event_time`、`event_type`、`product_id`、`user_id`，生成稳定的 `event_id`，为每位用户固定分配一个虚构的 `region`，只在购买事件中将价格计入 `revenue`。虚构地区不代表用户位置。

40 个 Parquet 文件共约 72 MiB，位于 AWS `us-east-1` 的 `doris-public-dataset` 公开存储桶，可匿名读取。

<a id="what-the-data-looks-like"></a>

### 数据分布

| 项目 | 课程副本中的分布 |
| --- | --- |
| 日期 | 2019-12-01 至 12-15、2020-03-01 至 03-11，共 26 天，1 月和 2 月无记录 |
| 购买 | 131,072 次，12 月 1 至 4 日、3 月 1 至 3 日。其余 19 天收入为 0.00 |
| 浏览 | 9,437,184 次，12 月 5 至 11 日、3 月 3 至 8 日 |
| 加购物车 | 589,824 次，12 月 1 至 4 日和 12 至 15 日、3 月 1 至 3 日和 8 至 11 日 |
| 地区 | `region_01` 到 `region_08`，各约 127 万个事件 |
| 用户和商品 | 1,580,057 位用户，204,231 种商品 |

只有 2020-03-03 三类事件齐全，此前有购买的日期都没有浏览。因此这个子集不适合计算每日浏览到购买的转化率，后续只比较事件类型、地区和日期。

<a id="summary"></a>

## 小结

- Apache Doris 用 MPP、列式存储和向量化执行支持实时分析与搜索。既要尽快读到新数据，也要尽快返回查询结果。
- 判断 OLTP 与 OLAP，要看请求是提交一次业务动作，还是分析大量记录。返回行数不足以区分二者。
- 实时仪表板、面向客户的分析、可观测性、湖仓分析和 CDC 报表都需要对新数据或大规模数据做交互式分析。
- FE 接收和规划 SQL，分配计划片段。BE 执行扫描、过滤和聚合。
- 存算一体的 BE 用本地盘保存数据。存算分离把持久数据放在共享存储上，计算组可单独扩缩容。
- 实验经兼容 MySQL 的协议连接 Doris，通过 S3 TVF 导入 10,158,080 行，再用时间范围和分组汇总验证结果。

<a id="quiz-1-introduction-to-apache-doris"></a>

## 测验 1　Apache Doris 入门

打开[测验 1　Apache Doris 入门](quiz01_doris_fundamentals.ipynb)。接下来学习[模块 2　深入理解 Apache Doris 架构](../module02-architecture/course.md)。

测验有六道单选题，无需启动 Doris。

<a id="references"></a>

## 参考资料

- [Apache Doris 项目简介](https://github.com/apache/doris)
- [Apache Doris 概述](https://doris.apache.org/docs/4.x/getting-started/what-is-apache-doris/)
- [面向客户的分析](https://doris.apache.org/use-cases/customer-facing-analytics/)
- [可观测性架构](https://doris.apache.org/docs/4.x/observability/overview/)
- [数据导入概述](https://doris.apache.org/docs/4.x/data-operate/import/load-manual/)
- [系统架构](https://doris.apache.org/docs/4.x/features-architecture/system-architecture/)
- [S3 表值函数](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/table-valued-functions/s3/)
- [All-in-One 镜像](https://doris.apache.org/community/developer-guide/all-in-one-image/)
