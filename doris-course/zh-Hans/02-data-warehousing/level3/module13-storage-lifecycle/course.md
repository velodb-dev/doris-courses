<a id="module-13-storage-and-lifecycle-management"></a>

# 模块 13　存储与生命周期管理

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 数据仓库 · 第 3 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 模块 1 的课程沙箱。选修备份演练另启动本地对象存储 |
| 预计用时 | 约 108 分钟，阅读 38 分钟，实验 60 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 13](lab13_storage_and_lifecycle.ipynb) · [测验 13](quiz13_storage_lifecycle.ipynb)

<a id="module-goal"></a>

## 模块目标

按月处理过期数据，记录分区维护前后的变化，并实际验证恢复步骤。

<a id="learning-objectives"></a>

## 学习目标

1. 根据保留规则和查询过滤的时间列划分分区。
2. 解释一行数据与分区、Tablet、副本、Rowset 和 Segment 的关系。
3. 用 SHOW PARTITIONS、SHOW TABLETS 和 SHOW CREATE TABLE 留存变更前后的证据。
4. 区分查询可见性、元数据变更和空间回收，解释 Compaction 的作用。
5. 从回收站恢复删除或清空的分区，判断何时必须依赖备份或归档。
6. 编写包含范围、检查、证据和已验证恢复路径的维护手册。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 13.1 按保留规则分区 | 8 分钟 | 用自然月划分保留范围，选择清空或删除 |
| 13.2 一行订单存在哪里？ | 6 分钟 | 估算 Tablet 和副本数 |
| 13.3 留存维护前后的证据 | 6 分钟 | 区分实时数据与上报统计 |
| 13.4 TRUNCATE 改变了什么？ | 6 分钟 | 核实可见性、元数据和文件的变化 |
| 13.5 怎样恢复？ | 8 分钟 | 按名称或 ID 恢复，比较备份与归档 |
| 13.6 编写维护手册 | 4 分钟 | 列明范围、操作、验收和恢复步骤 |
| 实验 13 | 60 分钟 | 分区维护与数据恢复 |
| 测验 13 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="131-partition-by-the-retention-rule"></a>

## 13.1 按保留规则分区

一张有两年数据的订单表要保留当月及此前 12 个自然月。2026 年 2 月维护时，若直接执行 `DELETE FROM orders WHERE order_date < '2025-02-01'`，旧订单很快就查不到了，但磁盘几乎没变。条件若写错，也不能指望撤销语句。先确定每行代表什么、保留多久、按哪个时间淘汰以及如何恢复。

![按自然月执行保留规则](images/01-monthly-retention-boundary.png)

*图 1　每行一笔订单。2026 年 2 月维护时保留 2025 年 2 月至 2026 年 2 月共 13 个自然月，2025 年 1 月到期。*

**图中术语**　Expired（已过期） · Retained partitions（保留的分区） · January 2025（2025 年 1 月） · First month kept（保留的首月） · Current month（当月） · Partition by order date（按下单日分区）

按下单日 `order_date` 分区。若按导入日分区，迟到的 1 月订单会落入 2 月，清理 1 月会漏掉它，过滤下单日也不便裁剪。自然月与滚动 365 天边界不同，后者未必能整月移除。

按月分区可只删除 `p202501`。按年分区要在 2025 年内执行条件 DELETE，不分区则影响全表。明细表的条件 DELETE 会写入带删除谓词的新版本，可查 `SHOW DELETE`。合并前每次查询相关分区都要应用谓词，积压会拖慢读取。

| 操作 | 结果与用途 |
| --- | --- |
| `TRUNCATE TABLE ... PARTITION (p202501)` | 同名同范围的新空分区，适合重装该月 |
| `ALTER TABLE ... DROP PARTITION p202501` | 连定义一起移除，适合已核实归档的过期月份 |

动态分区能定期创建未来分区，需通过 `dynamic_partition.start` 指定历史保留范围才会清理旧分区。无论手动还是自动，都应提前回读归档。

<a id="132-where-a-row-lives"></a>

## 13.2 一行订单存在哪里？

以 2025-01-15 的订单 130001 为例。`ops_orders_l3` 的 `p202501` 分区包含该日期，`HASH(order_id) BUCKETS 1` 将它放入唯一的 Tablet。`replication_num=1` 表示只有一个 BE 上的一份副本。INSERT 生成带版本的 Rowset，列数据落在 Segment 文件中。维护 1 月只影响该月的 Tablet。

| 表 | 分区 | 每区桶数 | 副本数 | Tablet 数 | SHOW TABLETS 行数 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 实验表 | 3 | 1 | 1 | 3 | 3 |
| 生产示例 | 13 | 8 | 3 | 104 | 312 |

每份副本返回一行。桶太少会形成大 Tablet、并行度不足，太多则小分片和元数据调度负担增大。还要观察倾斜、副本健康、版本和合并压力。单副本仅用于沙箱。

<a id="133-evidence-before-and-after-maintenance"></a>

## 13.3 留存维护前后的证据

| 检查 | 可验证的内容 |
| --- | --- |
| `SHOW PARTITIONS FROM t` | 名称、范围、PartitionId、VisibleVersion 和 State |
| `SHOW TABLETS FROM t PARTITION (p)` | 副本所属 Tablet、BE、版本和状态，需显式指定分区 |
| `SHOW CREATE TABLE t` | 模型、分区、分桶及副本配置 |
| `SELECT COUNT(*) FROM t PARTITION (p)` | 当前可查行数 |

VisibleVersion 在导入发布后即更新，RowCount、DataSize 等依赖约每分钟一次的 BE 报告，刚导入时行数可能是 -1 或 0。上述结果均不能证明文件已释放、归档有效或合并完成。存储大小的含义还与部署架构有关，本课采用存算一体。

<a id="134-what-truncate-changes"></a>

## 13.4 TRUNCATE 改变了什么？

实验 13 清空 1 月。

**SQL 示例，仅供阅读。** 实验 13 已包含此操作，请勿重复执行。

<!-- reading-only-example -->
```sql
TRUNCATE TABLE ops_orders_l3 PARTITION (p202501);
```

![立即清空，稍后回收文件](images/02-truncate-visibility-storage.png)

*图 2　新空分区立即生效，旧分区和 Tablet 暂留在 FE 回收站中，文件稍后由 BE 异步清理。*

**图中术语**　Original January（原来的 1 月分区） · New empty January（新的 1 月空分区） · Visible now（目前可见） · FE recycle bin（FE 回收站） · Old tablets + files（旧 Tablet 及文件） · Retention expires（保留期结束） · BE cleanup asynchronous（BE 异步清理） · February/March unchanged（2 月和 3 月不变）

此时仅剩 2 月和 3 月两笔、500.00。只有 `p202501` 的 PartitionId 改变，VisibleVersion 重置为 1。回收站保留时间由 `catalog_trash_expire_second` 控制，默认 86400 秒，即一天。`TRUNCATE ... FORCE` 会跳过回收站。

TRUNCATE 替换分区，不逐行删除，也不等待 Compaction。后台合并会将多个 Rowset 合并并移除满足删除谓词的行，这解释了条件 DELETE 后空间回收滞后的现象。结合 VersionCount、导入和查询速率长期观察压力。

<a id="135-ways-back"></a>

## 13.5 怎样恢复？

1. `SHOW CATALOG RECYCLE BIN WHERE NAME = 'p202501'` 会列出多个表和历次操作的同名记录。用变更前记录的 PartitionId 定位目标。
2. 若新分区还在，按名称恢复会报 `partition[p202501] already exist in table[ops_orders_l3]`。先检查替代分区仍为空，若已有新写入，不能直接删。
3. 删除空分区，它也会进入回收站。此时应按原 ID 恢复。

**SQL 示例，仅供阅读。** 实验 13 已包含此操作，请勿重复执行。

<!-- reading-only-example -->
```sql
ALTER TABLE ops_orders_l3 DROP PARTITION p202501;
RECOVER PARTITION p202501 <the recorded PartitionId> FROM ops_orders_l3;
```

![按记录的分区 ID 恢复](images/03-recover-truncated-partition.png)

*图 3　核实同名分区为空后移除，凭原始 ID 恢复 1 月，表中重新有三笔订单、600.00。*

**图中术语**　Record original PartitionId（记录原分区 ID） · New empty replacement（同名空分区） · Check no new rows（检查没有新行） · Drop empty replacement（移除空分区） · Recycle bin（回收站） · Recover recorded ID（按原 ID 恢复）

Doris 4.1.3 按名称恢复会选最新同名项，此时是刚删的空分区。第二张表只做一次不带 FORCE 的 DROP，回收站中该表只有一个同名分区，可以按名恢复。

| 恢复路径 | 能恢复到哪里 |
| --- | --- |
| 回收站 | 默认一天内的非强制删除或清空 |
| `BACKUP SNAPSHOT` 与 `RESTORE SNAPSHOT` | 远程仓库中快照记录的时点，不含后续写入 |
| 归档 | 从已导出并回读验证的 Parquet 等文件重新导入 |
| 上游重放 | 取决于源批次与日志的保留范围 |

选修实验在本地 Silo 注册备份仓库，备份普通内表，用 FORCE 删除源表，再到另一数据库换名恢复并逐行比对。Doris 和 Silo 同机，无法应对主机丢失。生产备份应隔离故障域，管理凭据和保留周期，验证恢复点与恢复时间。本演练不覆盖存算分离、集群配置或外部湖表。

<a id="136-a-maintenance-runbook"></a>

## 13.6 编写维护手册

- 范围限于 `ops_orders_l3.p202501`。
- 变更前确认全表三笔，1 月一笔 100.00。记录各分区 ID 和可见版本，生产还需审批并回读归档与分区逐行比对。
- 清空 1 月后核实只剩两笔 500.00，且只有 1 月 ID 变化。
- 一天内先确认替代分区没有新写入，再移除它并按原 ID 恢复。过期后从已验证的归档重装。

先演练恢复，再执行维护。练习以 2026-02-15 为维护日，用 SQL 算出首个保留月 2025-02-01，列出上界不晚于该日期的分区，确认后非强制删除并验证剩余 13 个月。

<a id="lab-13-partition-maintenance-and-recovery"></a>

## 实验 13　分区维护与数据恢复

打开[实验 13　分区维护与数据恢复](lab13_storage_and_lifecycle.ipynb)。记录分区、Tablet 和定义。分别恢复 TRUNCATE 和 DROP 的分区，再检查并执行保留计划。选修备份演练另启本地对象存储，保留快照，实验中附清理步骤。

<a id="summary"></a>

## 小结

- 按下单日划分自然月，让清理范围匹配保留规则。当月加此前十二个月共十三个月。
- 每区每桶对应一个 Tablet，每份副本各占 SHOW TABLETS 一行，写入生成带版本的 Rowset 与 Segment。
- 变更前后对比分区 ID、可见版本、Tablet 和表定义。实时行数要用 COUNT(*) 核实。
- TRUNCATE 立即替换空分区，旧文件稍后清理。条件 DELETE 的删除谓词则由后台合并处理。
- 恢复清空的分区先确认替代分区仍为空，再按原 ID 找回。回收站失效后需依赖备份或归档。
- 维护手册写明范围、审批、前后检查、恢复路径与证据，执行前先回读归档并演练恢复。

<a id="quiz-13"></a>

## 测验 13

[测验 13　存储与生命周期管理](quiz13_storage_lifecycle.ipynb) 含 6 道单选题，无需启动实验环境。

接下来学习[模块 14　资源隔离与查询保护](../module14-resource-isolation/course.md)。

<a id="references"></a>

## 参考资料

- [分区与分桶](https://doris.apache.org/docs/4.x/key-features/partitioning-and-bucketing/)
- [动态分区](https://doris.apache.org/docs/4.x/table-design/data-partitioning/dynamic-partitioning)
- [删除数据](https://doris.apache.org/docs/4.x/data-operate/delete/delete-manual/)
- [清空表或分区](https://doris.apache.org/docs/4.x/data-operate/delete/truncate-manual/)
- [回收站](https://doris.apache.org/docs/4.x/admin-manual/data-admin/recyclebin/)
- [备份](https://doris.apache.org/docs/4.x/admin-manual/data-admin/backup-restore/backup/)
- [恢复](https://doris.apache.org/docs/4.x/admin-manual/data-admin/backup-restore/restore/)
- [数据合并](https://doris.apache.org/docs/4.x/key-features/data-compaction/)
