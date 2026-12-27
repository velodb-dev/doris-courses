<a id="module-10-controlling-storage-cost-and-data-lifecycle-in-apache-doris"></a>

# 模块 10　管理 Apache Doris 存储成本与数据生命周期

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 实时分析 · 第 3 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 先停止模块 9 的集群，再用课程沙箱和实验 4 的 `events_modelled` |
| 预计用时 | 约 115 分钟，阅读 60 分钟，实验 45 分钟，测验 10 分钟。选做实验还需等到下一个整点 |

[课程说明](../../README.md) · [实验 10](lab10_manage_data.ipynb) · [测验 10](quiz10_data_lifecycle_and_recovery.ipynb)

<a id="module-goal"></a>

## 模块目标

事件表持续增长。哪些数据必须在线，哪些可以移到低成本存储？超过保留期的事件如何处理？如果删错分区，要靠什么恢复？先把业务规则写清，再用实验验证存储和生命周期行为。

<a id="learning-objectives"></a>

## 学习目标

1. 区分列编码与 Page 压缩，根据资源瓶颈选择算法。
2. 控制输入、布局、导入批次和副本数，公平比较压缩效果。
3. 按分区的创建和删除方式选择手动、自动或动态分区。
4. 根据时间单位、偏移量和时区计算动态分区窗口，预测迟到数据的处理结果。
5. 区分参数生效、调度执行、查询可见性变化与物理空间回收。
6. 判断何时可用回收站，何时需要独立备份或源端重放。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 10.1 制定生命周期策略 | 6 分钟 | 明确访问频率、保留期、迟到和恢复要求 |
| 10.2 理解压缩层次 | 9 分钟 | 区分列编码与 Page 压缩 |
| 10.3 对照测试压缩算法 | 8 分钟 | 在相同输入和布局下解读存储报告 |
| 10.4 管理分区 | 7 分钟 | 选择手动、自动或动态分区 |
| 10.5 滚动窗口与迟到事件 | 9 分钟 | 计算边界并确定窗口外数据的去向 |
| 10.6 验证分区过期 | 8 分钟 | 区分配置、调度、在线范围和物理回收 |
| 10.7 分层存储 | 5 分钟 | 判断能否将冷数据转到更低成本的介质 |
| 10.8 恢复路径 | 8 分钟 | 区分回收站、独立备份和上游重放 |
| 实验 10 | 45 分钟 | 比较压缩算法并验证分区生命周期 |
| 测验 10 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="101-define-the-lifecycle-before-choosing-a-feature"></a>

## 10.1 制定生命周期策略

![压缩、分区、保留、分层、回收站和独立备份各自处理生命周期中的不同问题。](images/01-lifecycle-responsibilities.png)

*压缩减少字节，分层改变存放位置，保留策略决定哪些时间段还在线，备份决定故障后能恢复什么。*

**图中术语**　Compression（压缩） · Retention（保留策略） · Recycle bin（回收站） · Partition design（分区设计） · Tiered storage（分层存储）

<a id="ask-the-operational-questions-first"></a>

### 先问清运行需求

最近多久的数据常被查询？事件最晚可能迟到多久？常规保留规则有哪些业务或合规例外？瓶颈是空间、读取 I/O、写入 CPU 还是查询 CPU？

再明确恢复点目标（RPO，最多能丢失多久的数据）和恢复时间目标（RTO，最多能等待多久）。确认权威事件源能否重放缺失区间。

<a id="use-partition-as-the-lifecycle-unit"></a>

### 按分区管理生命周期

![表按时间范围分区，每个分区内按桶组织 Tablet，副本存放在各 BE。](images/02-partition-lifecycle-unit.png)

*分区既能用于扫描裁剪，也可作为整段添加、迁移、替换或删除的单位。*

**图中术语**　Time range（时间范围） · Replica of Tablet A0（分片 A0 的一份副本） · Removed from online table（从在线表移除）

模块 7 已介绍行更新、删除、清空与覆盖。本模块主要处理历史范围的存储与保留。

<a id="102-understand-where-doris-compresses-data"></a>

## 10.2 理解压缩层次

![各列先按值编码，再由表指定的压缩算法对每个 Page 的字节序列进行压缩。](images/03-encoding-page-compression.png)

*关掉 Page 压缩时，列编码和存储元数据仍然存在。*

**图中术语**　Column encoding（列编码） · Dictionary（字典） · Encoded stream（编码后的数据流） · Page compression（页压缩） · Compressed Page bytes（压缩后的页字节）

<a id="column-encoding-represents-values-efficiently"></a>

### 列编码利用值的特点

```text
cart, cart, purchase, cart, purchase, cart, ...
```

若字典把 `cart` 映射为 0、`purchase` 映射为 1，就可以存紧凑的编号序列。还需要字典、位置和其他元数据才能逐行还原。连续重复值还可能适合游程编码。具体编码取决于存储格式和数据特点。

<a id="page-compression-finds-repeated-byte-patterns"></a>

### Page 压缩寻找重复字节

```text
{"source":"commerce-web","schema":"event-v1","event_id":"101",...}
{"source":"commerce-web","schema":"event-v1","event_id":"102",...}
```

每条 JSON 的事件编号不同，但字段名、来源、版本等字节重复。完整字符串不重复，仍有可能压缩得很好。

<a id="the-table-property-chooses-one-compression-family"></a>

### 表属性指定算法

```sql
PROPERTIES (
    "compression" = "ZSTD"
)
```

`compression` 对全表各列的 Page 生效，不能在这份 DDL 中逐列指定不同算法。可选 none、LZ4、LZ4F、LZ4HC、ZSTD、Snappy 和 Zlib。课程 4.1.3 环境将不做 Page 压缩显示为 `NO_COMPRESSION`。4.x 默认 ZSTD，管理员可更改 [default_compression_type](https://doris.apache.org/docs/4.x/admin-manual/config/fe-config/)，应以实际定义为准。

<a id="choose-from-the-constrained-resource"></a>

### 从瓶颈出发选择候选

| 关注点 | 建议对照 | 仍要测量 |
| --- | --- | --- |
| 高频读取且解压开销高 | LZ4、Snappy | CPU、I/O、并发和延迟 |
| 兼顾空间和查询 | ZSTD、LZ4F | 占用字节和实际查询 |
| 冷数据节约空间 | ZSTD、Zlib、LZ4HC | 导入 CPU、读延迟和总成本 |
| 建立基准 | 不做 Page 压缩 | 保留编码和表开销后占用的空间 |

文件小可能减少读取 I/O，但解压还会消耗 CPU。选择还取决于所查列、介质、缓存和并发。详见[数据压缩](https://doris.apache.org/docs/4.x/table-design/column-compression/)。

<a id="103-compare-compression-choices-with-controlled-input"></a>

## 10.3 对照测试压缩算法

固定列定义、可空性、模型、键序、分区、分桶和副本数，写入相同记录与派生字段，保持批次大小和次数一致，并在上报稳定后统一采样。

<a id="design-data-that-exposes-two-different-patterns"></a>

### 构造两种重复模式

实验复制一天的事件，生成 `event_context`。类型取值少，完整上下文因 `event_id` 不同而各异，JSON 的字段名、来源和消息文本却相同。

```sql
SELECT event_type,
       COUNT(*) AS event_count,
       COUNT(DISTINCT event_context) AS distinct_contexts
FROM compression_example
GROUP BY event_type;
```

对比每类事件数与不同上下文数，区分“整值重复”和“部分字节重复”。

<a id="read-the-storage-report-conservatively"></a>

### 谨慎解读空间报告

用 `SHOW CREATE TABLE` 核实生效算法，用 [SHOW DATA](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/table-and-view/data-and-status-management/SHOW-DATA/) 对照当前表大小。它包含所有副本的总量，因而副本数必须一致。后台合并、统计上报时机和表元数据都会影响读数。

<a id="make-only-the-decision-supported-by-the-test"></a>

### 限定结论

对照实验可以说明这批数据在该布局下的整表空间差异，不能拆出某一列的精确节省，也不能排出查询速度或导入 CPU 的高低。

<a id="104-choose-how-partitions-are-created-and-removed"></a>

## 10.4 管理分区

| 模式 | 创建依据 | 场景 |
| --- | --- | --- |
| 手动分区 | 建表或 ALTER TABLE 显式指定 | 需审批才能关闭的会计期间 |
| 自动分区 | 写入数据的实际分区值 | 稀疏、不可预测的日期或类别 |
| 动态分区 | 当前时钟及相对偏移量 | 按时间滚动保留并预建未来范围 |

<a id="keep-partition-creation-and-retention-separate"></a>

### 分开设计创建和保留规则

自动范围分区可按需创建历史区间。另设 `partition.retention_count = N` 后，FE 调度器保留值最新的 N 个历史范围，并保留当前和未来范围。该规则按范围个数计算，日期有空缺时无法等同于最近 N 天，同表也不能与动态分区并用。

<a id="understand-the-dynamic-partition-limits"></a>

### 动态分区的限制

动态分区基于 Range，使用单个 `DATE` 或 `DATETIME` 分区键。时间单位有 `HOUR`、`DAY`、`WEEK`、`MONTH`、`YEAR`，最小为小时，无分钟级或逐行 TTL。见[手动分区](https://doris.apache.org/docs/4.x/table-design/data-partitioning/manual-partitioning/)、[自动分区](https://doris.apache.org/docs/4.x/table-design/data-partitioning/auto-partitioning/)和[动态分区](https://doris.apache.org/docs/4.x/table-design/data-partitioning/dynamic-partitioning/)。

<a id="105-define-a-rolling-window-and-its-late-data-policy"></a>

## 10.5 滚动窗口与迟到事件

网店要求保留含今天的最近七个自然日，并提前准备明天的分区。

```sql
PROPERTIES (
    "dynamic_partition.enable" = "true",
    "dynamic_partition.time_unit" = "DAY",
    "dynamic_partition.start" = "-6",
    "dynamic_partition.end" = "1",
    "dynamic_partition.create_history_partition" = "true",
    "dynamic_partition.time_zone" = "Asia/Shanghai"
)
```

![相对今天 D0，从 D-6 到 D0 保持七个在线日，另建 D+1 接收提前写入。](images/04-partition-rolling-window.png)

*启用历史创建后，共有八个完整的日分区。每个范围左闭右开。*

**图中术语**　Manual（手动） · Auto（自动） · Dynamic（动态） · Scheduler（调度器） · History enabled（已启用历史分区创建） · Tomorrow prepared（已预建明天的分区）

```text
[2026-09-22 00:00:00, 2026-09-23 00:00:00)
```

恰在 2026-09-23 零时的事件属于下一个分区。

<a id="read-each-property-as-a-decision"></a>

### 逐项解读属性

`time_unit` 决定单位，`start` 指定最早保留的偏移，`end` 指定预建到多远，`time_zone` 定义计算边界所用的时钟。`create_history_partition` 控制初始化时是否建历史分区，`reserved_history_periods` 可列出免于常规删除的历史区间。

<a id="a-row-expires-with-its-whole-day"></a>

### 一行随整个自然日过期

若上海时间为 2026-09-28，事件 `2026-09-22 09:20:00` 落在最早分区。9 月 29 日零时窗口前移，它和 22 日的所有事件一起进入可删除范围，等下一次调度。无需等到每行分别满七个 24 小时。

<a id="define-what-happens-to-late-data"></a>

### 处理迟到数据

时间仍落在在线分区或特意保留的历史分区时可以写入。若无匹配分区，普通插入会失败。应事先约定拒收、转入迟到数据通道、显式管理历史分区或重放至其他系统。

<a id="map-the-policy-to-an-observable-lab-window"></a>

### 缩短实验周期

实验改用 `HOUR`，`start = -3`、`end = 1`，在最早的小时范围放入已知事件。可以调整起点观察清理，也可以等待真实整点。生产示例仍以天为单位。

<a id="106-separate-configuration-scheduling-visibility-and-reclamation"></a>

## 10.6 验证分区过期

FE 根据 `dynamic_partition_check_interval_seconds` 检查动态分区。默认 600 秒，实际值可调整。检查周期影响调度发现变化的时间，不改变分区边界。

<a id="use-a-four-layer-evidence-sequence"></a>

### 收集四层证据

| 层次 | 检查方式 |
| --- | --- |
| 策略 | `SHOW CREATE TABLE` 查看规则 |
| 调度 | `SHOW DYNAMIC PARTITION TABLES` 查看启用状态、调度时间和建删错误 |
| 在线范围 | `SHOW PARTITIONS` 确认实际存在的边界 |
| 业务可见性 | 针对目标事件执行 `SELECT` |

![依次检查配置、调度器、分区清单和业务查询结果。](images/05-expiry-evidence-layers.png)

*ALTER 成功只说明规则已接受，分区是否移除要继续验证。*

**图中术语**　Policy definition（策略定义） · Scheduler（调度器） · Online ranges（在线范围） · Business visibility（业务数据可见性） · Background storage work（后台存储任务）

<a id="observe-expiry-by-moving-the-window-or-by-waiting-for-the-clock"></a>

### 移动起点或等待时钟

快捷路径把 `start` 从 -3 改到 -2，并在隔离环境暂时将 FE 检查周期设为 10 秒，等旧分区消失后恢复。此操作会删除所有被排除的范围，检查周期对整个 FE 生效，不要在共享生产环境照搬。

可选路径保持规则不变，记下最早范围和下一边界。整点后在有限时间内等待调度器移除旧范围，测到的是达到过期条件后的调度延迟。

<a id="logical-disappearance-is-not-physical-reclamation"></a>

### 在线消失与物理回收

分区不再列出且 SQL 查不到行，说明数据已离开在线范围。回收站、元数据清理和 BE 后台工作可能采用不同周期。一次空间变化也不能证明所有旧字节已回收。

<a id="107-treat-tiered-storage-as-a-deployment-decision"></a>

## 10.7 分层存储

<a id="local-ssd-and-hdd-tiering"></a>

### 本地 SSD 与 HDD

存算一体部署中，若 BE 配有真实的 SSD 和 HDD 路径，可用 `storage_medium` 与 `storage_cooldown_time` 让分区先在 SSD，冷却后转入 HDD。

<a id="local-and-remote-tiering"></a>

### 本地与远程

Storage Policy 可将冷数据移至 S3 兼容对象存储或 HDFS，热数据留在本地。需要考虑远端可用性、网络、安全和查询延迟。冷数据仍属于在线表，不会因此保留历史快照。存算分离另有共享存储和缓存模型。

单盘 Docker 沙箱没有独立介质或远程存储，本实验不演示迁移。详见[分层存储](https://doris.apache.org/docs/4.x/table-design/tiered-storage/overview/)。

<a id="108-establish-the-recovery-boundary-before-data-is-removed"></a>

## 10.8 恢复路径

![短时节点故障靠副本修复，符合条件的误删用回收站，范围更大的故障依靠备份或重放。](images/06-recovery-boundary.png)

*已提交的删除也会传播到所有副本。回收站只在原集群且条目仍有效时可用。*

**图中术语**　Temporary BE loss（BE 暂时离线） · Eligible recent object drop（近期仍可恢复的对象删除） · Independent backup（独立备份） · Source replay（源端重放）

<a id="use-the-recycle-bin-for-an-eligible-object-drop"></a>

### 从回收站恢复符合条件的对象

不用 `FORCE` 删除的库、表或正式分区可能进入回收站。恢复前先检查。

```sql
SHOW CATALOG RECYCLE BIN
WHERE NAME = 'p_recover';
```

核对 `Type`、`Name`、`DbId`、`TableId`、`PartitionId` 和 `DropTime`。`catalog_trash_expire_second` 默认 86,400 秒，即 24 小时。这是可配置的保留上限，条目可能提前被清理或失效。

<a id="understand-name-only-recovery"></a>

### 只按名称恢复会选中哪个对象

有多个同名对象时，按名称恢复会选最近删除的匹配项。实验只恢复刚删除的目标。实际操作如有歧义，应结合 ID 和删除时间确认。恢复后重新核对结构和业务数据。

<a id="keep-cleanup-syntax-out-of-the-recovery-lesson"></a>

### 区分重置和恢复语句

为方便重复运行，实验有时会清理自己创建的临时表。**FORCE 会绕过回收站。**

```sql
DROP TABLE IF EXISTS lab_owned_table FORCE;
```

演示恢复时另用手动分区表，明确不加 FORCE。

```sql
ALTER TABLE recovery_example
DROP PARTITION p_recover;
```

<a id="the-recycle-bin-is-not-a-backup"></a>

### 准备独立备份

误用 FORCE、超出恢复窗口、误改数据或整个集群丢失时，应根据情况纠正、从独立 Repository 快照恢复或从权威来源重放。动态过期也要有计划地归档，不能依赖碰巧留下的回收站条目。

本课程版本的这条备份路径不支持存算分离和使用 Storage Policy 的表。恢复后需重建异步物化视图、重新配置 `colocate_with`、重新开启动态分区。制定操作手册时先核对目标版本。详见[从回收站恢复](https://doris.apache.org/docs/4.x/admin-manual/data-admin/recyclebin/)、[RECOVER](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/recycle/RECOVER/)和[备份与恢复](https://doris.apache.org/docs/4.x/admin-manual/data-admin/backup-restore/overview/)。

<a id="lab-10-compare-compression-and-verify-a-partition-lifecycle"></a>

## 实验 10　比较压缩算法并验证分区生命周期

打开[实验 10　比较压缩算法并验证分区生命周期](lab10_manage_data.ipynb)，预计用时 45 分钟。

停止模块 9 的集群，回到单节点 `doris-rta`。用 `events_modelled` 的一天数据比较三种压缩方式，不改源表，也不访问 S3。创建五个小时分区，验证最早范围移出及迟到事件写入失败，再从回收站恢复另一个手动删除的分区。

选做真实时钟实验时，越过整点后不要重新执行建表准备步骤，否则新窗口会替换原始证据。最后预测一组按天滚动的范围并验证。

<a id="summary"></a>

## 小结

- 列编码先表示每列的值，Page 压缩再处理编码后的字节。按空间、读写 CPU 和 I/O 瓶颈选候选算法。
- 固定输入、布局、批次和副本数，才能比较整表空间差异。空间数据无法直接推算查询速度。
- 手动分区由显式操作管理，自动分区随数据创建，动态分区随时钟滚动。
- 起止偏移与时区决定完整的左闭右开范围。无法落入在线分区的迟到事件需要另行处理。
- 规则获准、调度执行、分区离线和物理空间回收是四件事，需分别核对。
- 回收站只能在原集群的有效期内撤销符合条件的删除。强制删除、条目过期或集群丢失需要独立备份或权威源重放。

<a id="quiz-10-controlling-storage-cost-and-data-lifecycle-in-apache-doris"></a>

## 测验 10　管理 Apache Doris 存储成本与数据生命周期

打开[测验 10　管理 Apache Doris 存储成本与数据生命周期](quiz10_data_lifecycle_and_recovery.ipynb)。回到[课程说明](../../README.md)，按清理指南释放资源。

测验有六道单选题，无需启动 Doris。

<a id="where-the-course-leaves-you"></a>

## 课程回顾

第一阶段从环境、架构到三类导入和安全重试。第二阶段把事件建模为明细和汇总，完成窗口分析与商品连接，维护订单状态。第三阶段在结果不变的前提下减少扫描工作，观察多节点故障与恢复，并验证保留策略和误删恢复。

在自己的数据上也可以沿用同一习惯，先核对业务答案，再看执行计划，最后用 Profile 检查实际工作。结束后按课程说明清理容器、卷和网络。继续学习可查阅[Apache Doris 概述](https://doris.apache.org/docs/4.x/getting-started/what-is-apache-doris/)，也可以进入数据仓库、可观测性或 AI 集成课程。

<a id="references"></a>

## 参考资料

- [数据压缩](https://doris.apache.org/docs/4.x/table-design/column-compression/)
- [default_compression_type](https://doris.apache.org/docs/4.x/admin-manual/config/fe-config/)
- [SHOW DATA](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/table-and-view/data-and-status-management/SHOW-DATA/)
- [手动分区](https://doris.apache.org/docs/4.x/table-design/data-partitioning/manual-partitioning/)
- [自动分区](https://doris.apache.org/docs/4.x/table-design/data-partitioning/auto-partitioning/)
- [动态分区](https://doris.apache.org/docs/4.x/table-design/data-partitioning/dynamic-partitioning/)
- [分层存储](https://doris.apache.org/docs/4.x/table-design/tiered-storage/overview/)
- [从回收站恢复](https://doris.apache.org/docs/4.x/admin-manual/data-admin/recyclebin/)
- [RECOVER](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/recycle/RECOVER/)
- [备份与恢复](https://doris.apache.org/docs/4.x/admin-manual/data-admin/backup-restore/overview/)
- [SHOW CATALOG RECYCLE BIN](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/recycle/SHOW-CATALOG-RECYCLE-BIN/)
