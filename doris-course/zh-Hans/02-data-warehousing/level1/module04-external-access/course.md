<a id="module-4-querying-external-data-and-joining-lake-tables"></a>

# 模块 4　查询外部数据与关联湖表

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 数据仓库 · 第 1 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 模块 1 的课程沙箱。实验 4 另启动本地数据湖 |
| 预计用时 | 约 65 分钟，阅读 25 分钟，实验 30 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 4](lab04_query_iceberg.ipynb) · [测验 4](quiz04_internal_files_and_lake_tables.ipynb)

<a id="module-goal"></a>

## 模块目标

直接查询数据湖中的 Iceberg 表和对象存储中的文件，再判断何时应把数据导入 Doris 内表。

<a id="learning-objectives"></a>

## 学习目标

1. 区分 Doris 内表、Parquet 文件、Iceberg 表和外部 Catalog。
2. 通过 Catalog 找到湖表并用 catalog.database.table 引用。
3. 查看 Iceberg 快照与文件，判断查询会读取哪些文件。
4. 选择直接查询外部数据或导入内表。
5. 用 S3 表值函数读取对象存储文件，用 INSERT INTO SELECT 导入数据。
6. 比较连接前后的结果，找出重复或缺失的维度记录。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 4.1 文件、表与 Catalog | 5 分钟 | 辨别四类对象 |
| 4.2 连接 Catalog 并查找湖表 | 6 分钟 | 配置两个地址并按三级名称查表 |
| 4.3 快照和数据文件 | 4 分钟 | 确定当前快照读取的文件 |
| 4.4 直接查还是导入？ | 3 分钟 | 权衡直接查询与复制入库 |
| 4.5 没有表的文件如何查？ | 3 分钟 | 读取固定文件集并写入内表 |
| 4.6 验证连接结果 | 4 分钟 | 识别维度键重复和缺失 |
| 实验 4 | 30 分钟 | 查询 Iceberg 表及其数据文件 |
| 测验 4 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="41-files-tables-and-catalogs"></a>

## 4.1 文件、表与 Catalog

历史订单已经在湖中，客户表在 Doris，如何不复制全部历史就一起查询？

| 对象 | 职责 |
| --- | --- |
| Doris 内表 | Doris 管理表定义和数据，是导入的目标 |
| Parquet 文件 | 记录单个文件的列和行，可以独立读取 |
| Iceberg 表 | 通过元数据和快照组织多个数据文件，决定当前应读哪些文件 |
| 外部 Catalog | 让 Doris 发现并用 SQL 查询其他系统的表 |

![读取外部数据并保存选定的行](images/01-external-read-and-load-paths.png)

*图 1　表值函数或外部 Catalog 可以直接返回查询结果，再用 INSERT INTO SELECT 将返回的行复制到内表。*

**图中术语**　Object storage（对象存储） · Parquet files（Parquet 文件） · S3 table function（S3 表值函数） · Iceberg table（Iceberg 表） · External Catalog（外部 Catalog） · SQL result（SQL 查询结果） · SELECT stores nothing（只查不写） · INSERT INTO ... SELECT（写入内表）

<a id="42-connect-a-catalog-and-find-a-table"></a>

## 4.2 连接 Catalog 并查找湖表

Iceberg REST Catalog 需要两类地址，一类用于查表、快照和文件清单，一类供 BE 读取对象存储里的数据。实验准备步骤会显示实际执行的 SQL。**以下模板仅供外部环境参考，实验中不要为同一组表再建一个 Catalog。**

<!-- external-service-example -->
```sql
CREATE CATALOG <catalog_name> PROPERTIES (
    "type"="iceberg", "iceberg.catalog.type"="rest",
    "iceberg.rest.uri"="<rest_service_url>",
    "warehouse"="s3://<warehouse_bucket>/",
    "s3.endpoint"="<object_storage_url>", "s3.region"="us-east-1",
    "s3.access_key"="<access_key>", "s3.secret_key"="<secret_key>",
    "use_path_style"="true", "iceberg.rest.view-enabled"="false"
);
```

- `type`、`iceberg.catalog.type` 指定 Iceberg 和 REST。`iceberg.rest.uri` 在实验网络内是 `http://course-lake-rest:8181`。
- `warehouse` 必须与 REST 服务配置一致。`s3.endpoint` 指向 `http://course-lake-silo:9000`，配合区域和密钥使用。`use_path_style` 把桶名放入 URL 路径。课程不用 Iceberg 视图，故关闭 `iceberg.rest.view-enabled`。

这些名称由 Docker 网络内的 Doris 解析。课程使用 Pigsty 项目维护、兼容 S3 的 MinIO 开源分支 [Silo](https://github.com/pgsty/silo)，因为 MinIO 已停止发布社区容器镜像。能看到表却读不到行时分开检查两类地址。真实凭据仅放在运行环境中，切勿写入笔记或 Notebook。参阅[Iceberg Catalog](https://doris.apache.org/docs/4.x/lakehouse/catalogs/iceberg-catalog/)。

<a id="catalogdatabasetable"></a>

### 使用三段式表名 catalog.database.table

Doris 内表属于 `internal`。`wwi_lake.sales.orders` 表示 Catalog、外部库和湖表组成的三级名称。用 `SHOW CATALOGS`、`SHOW DATABASES FROM <catalog>`、`SHOW TABLES FROM <catalog>.<database>` 逐级查找，再用 `SHOW CREATE TABLE` 查看 `ENGINE=ICEBERG_EXTERNAL_TABLE` 和 `LOCATION`。

```sql
SELECT order_date, COUNT(*) AS sample_orders, SUM(order_amount) AS amount
FROM wwi_lake.sales.orders
GROUP BY order_date
ORDER BY order_date;
```

两天各五笔，金额分别为 3944.20 和 8276.40。查询不会写入内表。实验用 `source` 保存实际全名。

<a id="43-snapshots-and-data-files"></a>

## 4.3 快照和数据文件

![当前快照决定读取哪些文件](images/02-iceberg-snapshot-files.png)

*图 2　查询沿 Iceberg 元数据找到当前快照，只读该快照所列的数据文件。*

**图中术语**　External Catalog（外部 Catalog） · Metadata（元数据） · Current snapshot（当前快照） · File list（文件清单） · Parquet files（Parquet 文件） · Older file / Outside current snapshot（旧文件不在当前快照中）

查看 `<table>$snapshots` 可知提交时间、父快照和操作，`<table>$files` 列出当前文件、格式及记录数，`<table>$history` 记录各快照何时生效。实验由 Doris 插入十笔订单，生成一次 `append` 快照和一个 Parquet 文件。实际湖表也常由 Spark 或 Flink 写入。计划出现 `icebergPredicatePushdown` 表示条件已下推，Iceberg 可根据列统计跳过不匹配的文件。

<a id="44-query-in-place-or-load"></a>

## 4.4 直接查还是导入？

首次探索或跨 Catalog 关联客户，可直接查询，先确认服务、网络、权限和键的匹配情况。若反复查询同一快照，可用 `INSERT INTO ... SELECT` 存到内表，同时权衡存储和刷新成本。复制只反映查询时的状态，后续变更需另行同步。

<a id="45-files-without-a-table-the-s3-table-function"></a>

## 4.5 没有表的文件如何查？

`S3(...)` 表值函数按文件路径（可带 `*`）、格式、地址和密钥读取固定文件。用 `DESC FUNCTION S3(...)` 看 Parquet 列，`SELECT` 直接查，`INSERT INTO <table> SELECT ... FROM S3(...)` 导入内表。

实验将 `$files` 所列文件读入 `orders_from_file`。函数不解析快照，若后续快照删除了行，直接读旧文件仍可能看到它们。因此固定文件可用 [S3 表值函数](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/table-valued-functions/s3/)，需要当前表状态则走 Catalog。模块 5 将比较 Broker Load。

<a id="46-check-a-join"></a>

## 4.6 验证连接结果

![重复的维度键导致连接结果倍增](images/03-duplicate-dimension-join.png)

*图 3　同一客户若有两条维度记录，金额 100.00 的订单会匹配两次，汇总变成 200.00。*

**图中术语**　One order（一笔订单） · Customer row A/B（同一客户的两条记录） · Joined row（连接结果行） · Total 4600.00（重复计算后合计 4600.00）

`customers_sample` 使用唯一键，确保最多匹配一条。客户缺失时 `INNER JOIN` 会丢掉订单，`LEFT JOIN` 则保留订单、将客户字段置为 `NULL`。实验后检查缺失数。

```sql
SELECT COUNT(*) AS missing_customers
FROM orders_from_lake o
LEFT JOIN customers_sample c ON o.customer_id = c.customer_id
WHERE c.customer_id IS NULL;
```

应为 0，否则先核对客户键和数据范围。还应逐字段比较，核实连接前后的笔数和总额，再用内表复算湖表的每日结果。

```sql
SELECT order_date, COUNT(*) AS sample_orders, SUM(order_amount) AS amount
FROM orders_from_lake
GROUP BY order_date
ORDER BY order_date;
```

<a id="lab-4-query-an-iceberg-table-and-its-files"></a>

## 实验 4　查询 Iceberg 表及其数据文件

打开[实验 4　查询 Iceberg 表及其数据文件](lab04_query_iceberg.ipynb)。使用模块 1 的十笔 WWI 订单（MIT 许可）。首次运行下载 Silo 和 Iceberg REST Catalog，分别绑定 127.0.0.1 的 51900 和 51818 端口。查找湖表、读快照、关联客户，分别从表和文件导入。最后核对第二天的缺失客户数及两种查询计划。端口和停止方法见[环境](../../README.md#environment)与[清理](../../README.md#clean-up)。

<a id="summary"></a>

## 小结

- Parquet 保存文件内容，Iceberg 用元数据组织表，外部 Catalog 提供访问入口，内表由 Doris 管理。
- 按 Catalog、数据库和表逐级查找，再从表定义核实引擎和文件位置。
- 查 Iceberg 表要根据当前快照选文件，直接查旧文件可能仍读到表中已删除的数据。
- 探索时可直接在湖上查询。反复使用固定结果可导入内表，后续变化需另行同步。
- S3 表值函数直接读取指定文件，用 INSERT INTO SELECT 才会把结果写进内表。
- 用左连接查缺失客户，再检查键唯一性、笔数、金额和明细，防止连接漏算或多算。

<a id="quiz-4"></a>

## 测验 4

[测验 4　查询外部数据与关联湖表](quiz04_internal_files_and_lake_tables.ipynb) 含 6 道单选题，无需启动实验环境。

接下来学习[模块 5　批量导入与持续导入](../module05-ingestion/course.md)。

<a id="references"></a>

## 参考资料

- [Catalog 概述](https://doris.apache.org/docs/4.x/lakehouse/catalog-overview/)
- [Iceberg Catalog](https://doris.apache.org/docs/4.x/lakehouse/catalogs/iceberg-catalog/)
- [S3 表值函数](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/table-valued-functions/s3/)
- [INSERT INTO SELECT](https://doris.apache.org/docs/4.x/data-operate/import/import-way/insert-into-manual/)
