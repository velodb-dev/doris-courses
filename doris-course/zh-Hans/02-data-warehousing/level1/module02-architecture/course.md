<a id="module-2-doris-storage-architecture-and-write-mechanisms"></a>

# 模块 2　Doris 存储架构与写入机制

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 数据仓库 · 第 1 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 模块 1 的课程沙箱 |
| 预计用时 | 约 55 分钟，阅读 25 分钟，实验 20 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 2](lab02_observe_storage.ipynb) · [测验 2](quiz02_storage_and_write_batches.ipynb)

<a id="module-goal"></a>

## 模块目标

跟踪一条查询从 FE 到 BE 的执行过程，观察同样十笔订单分批写入后在存储层留下的差异。

<a id="learning-objectives"></a>

## 学习目标

1. 沿查询路径说明 FE 如何制订计划、BE 如何执行。
2. 说明表、分区、Tablet、Rowset 和 Segment 的层级关系。
3. 解释何时能查到导入的行，以及随后的 Compaction 会改变什么。
4. 控制其他条件，比较批量写入和逐行写入。
5. 根据 Tablet 的版本和 Rowset 判断写入批次和合并情况。
6. 用 EXPLAIN 查看查询计划，用 Query Profile 核对实际扫描量。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 2.1 查询路径与列式存储 | 5 分钟 | 跟踪查询执行并解释列裁剪 |
| 2.2 Tablet、Rowset 与 Segment | 6 分钟 | 说明一行数据写入后的存储位置 |
| 2.3 数据可见性与 Compaction | 4 分钟 | 区分数据发布与后台合并 |
| 2.4 写一批还是写十次？ | 4 分钟 | 控制实验变量，解读版本与 Rowset |
| 2.5 计划与实际工作量 | 6 分钟 | 对照 EXPLAIN 和扫描计数 |
| 实验 2 | 20 分钟 | 观察数据存储与写入批次 |
| 测验 2 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="21-the-query-path-and-columnar-storage"></a>

## 2.1 查询路径与列式存储

完成实验 2 后，试着只查订单 1 的金额。

```sql
SELECT order_id, order_amount
FROM orders_batch
WHERE order_id = 1;
```

预期一行，金额 2300.00。

![FE 规划查询，BE 扫描数据](images/01-query-execution-path.png)

*图 1　客户端提交一条 SQL，FE 生成计划并下发执行片段，BE 扫描和过滤数据。*

**图中术语**　SQL client（SQL 客户端） · SQL statement（SQL 语句） · Parse（解析） · Optimize（优化） · Plan fragments（执行计划片段） · Scan（扫描） · Filter（过滤） · Result（结果）

大查询可以分给多个 BE 分别扫描和聚合，再合并结果。单机沙箱能演示分工，不能验证扩展能力。即使 FE 成功规划查询，BE 执行时仍可能失败。

<a id="why-analysis-reads-only-some-columns"></a>

### 为什么只读部分列？

订单表还有客户、日期、商品行数和来源，本查询只用两列。列式存储把同一列的值放在一起，因此能省去其他列的读取。列裁剪减少读取的列，过滤则排除不匹配的行或块，2.5 节将分别测量。

<a id="22-tablets-rowsets-and-segments"></a>

## 2.2 Tablet、Rowset 与 Segment

![一行数据的存储位置](images/02-storage-hierarchy.png)

*图 2　表按日期等条件分区，每个分区再分桶。每个桶对应一个 Tablet，内部有带版本的 Rowset，数据保存在列式 Segment 文件中。*

**图中术语**　SQL table（数据表） · Partition（分区） · Range of rows（行的取值范围） · Bucket = Tablet（每个分区内的一桶对应一个 Tablet） · One shard（一个分片） · Rowset（带版本的数据集） · Segment（数据段） · Immutable columnar file（不可变的列式文件）

| 层级 | 订单表中的例子 |
| --- | --- |
| 分区 | 一段日期范围。省略 `PARTITION BY` 时也有一个分区 |
| Tablet | 分区内的分片。副本是同一个 Tablet 在不同 BE 上的拷贝 |
| Rowset | 一次写入给某个 Tablet 新增的带版本的数据集 |
| Segment | 存储列数据的文件，较大的 Rowset 可包含多个文件 |

两天各一个分区，每区四桶，基础索引共有八个 Tablet。沙箱只有一个 BE，故每个 Tablet 一份副本。同步物化视图或 Rollup 另有自己的 Tablet。在实验的单桶表中，一次写入十单增加一个 Rowset，分十次写入增加十个。行数、写入次数与文件数各有含义。

<a id="23-visibility-and-compaction"></a>

## 2.3 数据可见性与 Compaction

导入事务提交并发布新版本后，查询就能读到新行。小批写入多，查询需读取并合并许多小 Rowset，后台 Compaction 会将其合为较大的 Rowset。

![合并前数据已可见](images/03-visibility-and-compaction.png)

*图 3　三个已发布的 Rowset 在后台合为一个。合并前即可查询，合并后结果保持不变。*

**图中术语**　Commit（提交） · Publish（发布） · Queryable（可查询） · One tablet（单个 Tablet） · Write A/B/C（三次写入） · Cumulative compaction（累积合并） · Same query result（查询结果相同）

旧 Rowset 暂列为 `stale`，稍后由 BE 删除。查不到导入的数据时先查事务，再检查文件。参阅[Compaction 原理](https://doris.apache.org/docs/4.x/admin-manual/trouble-shooting/compaction-principles/)。

<a id="24-one-batch-or-ten-writes"></a>

## 2.4 写一批还是写十次？

将同样十笔订单写入列定义相同、单桶单副本的两张表。`orders_batch` 一次插入十行，`orders_rowwise` 每次一行，共十次。两表都关闭 Group Commit（`off_mode`），保证每次独立提交。先确认两表各十行、金额均为 12220.60，再看存储。

<a id="what-versions-and-rowsets-show"></a>

### 如何解读版本与 Rowset？

```sql
SHOW PARTITIONS FROM orders_batch;
SHOW TABLETS FROM orders_batch;
SHOW TABLETS FROM orders_rowwise;
```

`TabletId` 标识分片。`Version` 从空表的 1 开始，每次导入加一，合并不会让它回退。`VersionCount` 来自 BE 约每分钟一次的上报，既不等于写入次数也不能用来推算文件数。

执行 `SHOW TABLET <TabletId>` 后，运行 `DetailCmd` 给出的 `SHOW PROC`，从副本的 `CompactionStatus` 地址只读查看 BE 状态。切勿手工触发合并或操作存储文件。参阅[查看 Tablet 状态](https://doris.apache.org/docs/4.x/admin-manual/trouble-shooting/tablet-local-debug/)。

| 表 | 刚写入时 | 累积合并后 |
| --- | --- | --- |
| orders_batch | 初始 `[0-1]` 和 `[2-2]`，版本 2 | 只有一次导入，无需合并 |
| orders_rowwise | `[0-1]` 及 `[2-2]` 至 `[11-11]`，版本 11 | `[0-1]` 和 `[2-11]`，旧的十个暂列为 stale |

`[2-11]` 是版本范围。沙箱常在几秒内完成合并，观察时点会影响所见状态。要测吞吐量，需要扩大数据量、固定并发，长期观测版本、延迟和合并进度。

<a id="25-the-plan-and-the-work"></a>

## 2.5 计划与实际工作量

```sql
EXPLAIN SELECT order_id, order_amount
FROM orders_batch
WHERE order_id = 1;
```

`EXPLAIN` 显示 FE 计划读取的表、列、过滤条件、分区与 Tablet 数，不执行查询。实测时设 `enable_profile = true`，执行查询后立即用 `SELECT last_query_id()` 取得查询 ID，即 Profile ID。可从 FE 获取文本，或在 Web 界面查看 QueryProfile。实验还会关闭 SQL 缓存，结束后恢复两项设置。

`ScanRows` 是从 Segment 读取的行数，`RowsKeyRangeFiltered` 是排序键索引跳过的行数，`RowsVectorPredFiltered` 是读出后过滤的行数，`RowsRead` 是通过过滤的行数。查订单 1 时按排序键 `order_id = 1` 只读一行，按 `customer_id = 832` 则读十行再过滤九行。相同条件下取全部列比取两列读的字节更多。比较速度时要控制机器、数据和缓存，参阅[Query Profile](https://doris.apache.org/docs/4.x/query-acceleration/query-profile/)。

<a id="lab-2-observe-storage-and-write-batches"></a>

## 实验 2　观察数据存储与写入批次

打开[实验 2　观察数据存储与写入批次](lab02_observe_storage.ipynb)。在模块 1 的沙箱中对比两种写法，核对总额、版本、Rowset 与扫描计数。再筛选同一天的订单，解释为何排序键帮不上忙。[批次、分区与 Profile 拓展实验](../extensions/extension23_physical_design.ipynb) 将样本扩大到十万行。

<a id="summary"></a>

## 小结

- FE 规划和分发任务，BE 读取所需列、过滤并聚合。能生成计划不保证执行成功。
- 表分区后再分桶，每区每桶对应一个 Tablet。写入生成 Rowset，列数据保存在 Segment 文件中。
- 事务发布后即可查询，后台 Compaction 减少 Rowset 数量，保持可见结果不变。
- 比较写法时固定数据、表结构与会话参数，先核实两表均为十笔、12220.60。
- 一次批量写入让版本升到 2，十次逐行写入升到 11，合并后的 [2-11] 表示版本范围。
- EXPLAIN 看计划，Query Profile 看实际扫描与跳过的行。十笔订单只能演示机制。

<a id="quiz-2"></a>

## 测验 2

[测验 2　Doris 存储架构与写入机制](quiz02_storage_and_write_batches.ipynb) 含 6 道单选题，无需启动实验环境。

接下来学习[模块 3　Doris 表模型、分区与分桶](../module03-table-design/course.md)。

<a id="references"></a>

## 参考资料

- [系统架构](https://doris.apache.org/docs/4.x/features-architecture/system-architecture/)
- [分区与分桶](https://doris.apache.org/docs/4.x/table-design/data-partitioning/basic-concepts/)
- [Compaction 原理](https://doris.apache.org/docs/4.x/admin-manual/trouble-shooting/compaction-principles/)
- [EXPLAIN](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-query/EXPLAIN/)
- [Query Profile](https://doris.apache.org/docs/4.x/query-acceleration/query-profile/)
- [Group Commit](https://doris.apache.org/docs/4.x/data-operate/import/load-best-practices/group-commit-manual/)
