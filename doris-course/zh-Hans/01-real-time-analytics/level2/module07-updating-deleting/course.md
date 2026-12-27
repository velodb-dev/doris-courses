<a id="module-7-updating-and-deleting-data-in-apache-doris"></a>

# 模块 7　在 Apache Doris 中更新与删除数据

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 实时分析 · 第 2 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 实验 1 的沙箱 |
| 预计用时 | 约 65 分钟，阅读 30 分钟，实验 25 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 7](lab07_update_delete_data.ipynb) · [测验 7](quiz07_state_changes_and_deletion.ipynb)

<a id="module-goal"></a>

## 模块目标

订单已经发货，迟到的付款消息却刚刚送达。让 Doris 按源端版本维护当前状态，再根据变更范围选择补写字段、删除记录或替换整个分区。

<a id="learning-objectives"></a>

## 学习目标

1. 根据变更形式和字段维护权选择整行 upsert、部分列更新、`UPDATE` 或 `MERGE INTO`。
2. 用 Sequence 列按源端版本确定最终状态，避免乱序到达的影响。
3. 预测整行写入与部分列写入如何处理省略列，区分省略和显式 `NULL`。
4. 按删除目标的标识方式选择谓词 `DELETE` 或删除标记。
5. 选择 `TRUNCATE` 或 `INSERT OVERWRITE` 清空或替换完整分区。
6. 区分变更发布后查询可见的内容与后续 Compaction 清理的物理数据。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 7.1 定义状态 | 4 分钟 | 区分历史与当前值 |
| 7.2 整行 upsert | 4 分钟 | 按源端顺序同步完整状态 |
| 7.3 部分列更新 | 5 分钟 | 保留其他系统负责的字段 |
| 7.4 用 UPDATE 纠错 | 3 分钟 | 按条件改少量记录 |
| 7.5 用 MERGE INTO 合并变更 | 5 分钟 | 按匹配结果更新、删除或插入 |
| 7.6 定位删除目标 | 3 分钟 | 根据谓词或输入键删除 |
| 7.7 管理完整范围 | 3 分钟 | 清空或替换整个分区 |
| 7.8 逻辑可见与物理清理 | 3 分钟 | 解读隐藏标记和版本信息 |
| 实验 7 | 25 分钟 | 维护当前状态并安全删除数据 |
| 测验 7 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="71-define-the-state-contract-before-choosing-an-operation"></a>

## 7.1 定义状态

一笔订单从 `created` 变为 `paid` 再到 `shipped`，明细模型可以保存全部三次事件，唯一键模型只展示一个当前状态，聚合模型则按列合并贡献。聚合表的 `REPLACE_IF_NOT_NULL` 有自己的合并规则，不能与这里的订单状态维护混用。

写入前先明确业务键、上游提供的字段、版本依据、同一批次是否可能多次命中一个键，以及处理范围是单个键、条件选中的记录、分区还是整表。

<a id="72-synchronize-complete-states-with-unique-key-upsert"></a>

## 7.2 整行 upsert

数据源能提供完整状态、负责全部值列时，可批量写入唯一键表。新键插入，已有键更新。

![新订单插入，旧订单替换状态，迟到的 paid 因版本较小无法覆盖 shipped。](images/01-sequence-source-order.png)

*普通查询只返回每个业务键当前胜出的状态。*

**图中术语**　New key（新键） · Existing key（已有键） · Arrival order（到达顺序） · Arrives last（最后到达） · Winning state（最终生效的状态）

<a id="make-source-order-explicit"></a>

### 明确版本的来源

实验声明 `"function_column.sequence_col" = "updated_at"`。仅取这个列名不足以建立顺序。应使用权威来源提供、在各业务键内单调递增的版本号、时间戳或偏移量。若值相同，还需源端规定如何决胜。

频繁单行写入会产生大量事务与存储版本。尽量批量同步持续变更，兼顾新鲜度、失败恢复和重试安全。

<a id="73-preserve-unowned-fields-with-partial-column-update"></a>

## 7.3 部分列更新

物流系统只负责状态和更新时间。若让它重建完整订单，可能覆盖金额与配送地区。

![整行写入将省略字段重置为默认值，部分列更新保留已有值。](images/02-full-row-vs-partial-update.png)

*实验中前者得到 0.00 和 UNASSIGNED，后者保留 88.00 和 CN-WEST。*

**图中术语**　Full-row upsert（整行写入或更新） · Partial column update（部分列更新） · Omitted fields use defaults（省略字段取默认值） · Omitted fields keep values（省略字段保留原值）

显式传 `NULL` 与省略一列不同。可空列可以写入空值，非空列应先转换或拒绝非法输入。

<a id="turn-on-partial-updates-for-sql-or-for-a-load"></a>

### 在 SQL 或导入中启用部分列更新

部分列更新要求写时合并（Merge-on-Write）唯一键表。Doris 4.x 创建唯一键表时默认使用写时合并，但写操作仍需明确启用部分列更新。仅列出一部分列，默认仍按整行写入。

```sql
SET enable_unique_key_partial_update = true;
INSERT INTO order_state (order_id, status, updated_at)
VALUES (1003, 'shipped', '2026-09-12 10:30:00');
```

实验用完后会恢复会话设置。Stream Load 通过请求头 `partial_columns:true` 指定更新方式，`columns` 列出输入字段。Broker Load 和 Routine Load 也可设置相应属性。

```bash
curl --location-trusted -u root: \
  -H "Expect:100-continue" \
  -H "partial_columns:true" \
  -H "column_separator:," \
  -H "columns:order_id,status" \
  -T status_patch.csv \
  -X PUT http://127.0.0.1:18030/api/doris_course/order_state/_stream_load
```

这种写法每行必须携带全部键列，且同一次写入修改相同的列。遇到新键，默认 `partial_update_new_key_behavior = APPEND` 插入新行，其他列取默认值或允许的 `NULL`。若有非空列无默认值，写入失败。若只准修改已有订单，将会话变量或同名导入属性设为 `ERROR`，遇到新键会报 `Can't append new rows in partial update`。需要每行 JSON 更新不同列时参阅[部分列更新](https://doris.apache.org/docs/4.x/data-operate/update/partial-column-update/)中的灵活列更新。

<a id="74-correct-a-small-selected-set-with-sql-update"></a>

## 7.4 用 UPDATE 纠错

没有替换记录，只有 SQL 条件能定位问题时，可直接纠正。

```sql
UPDATE order_state
SET shipping_region = 'CN-NORTH'
WHERE order_id = 1001;
```

`WHERE` 选择行，`SET` 指定值列。`UPDATE` 适用于唯一键表，不能修改键列。业务键变化时删除旧键，再插入新键。每条语句都要查找记录并提交事务，高频变更应优先合批导入。

<a id="75-apply-conditional-actions-with-merge-into"></a>

## 7.5 用 MERGE INTO 合并变更

本地暂存表中既有新订单，也有更新和删除。

![订单 4001 命中后更新，4002 命中后删除，4004 未命中则插入。](images/03-merge-conditional-actions.png)

*按 WHEN 顺序执行第一个符合条件的动作。仅在目标表出现的 4003 保持原状。*

**图中术语**　Staged changes（暂存的变更） · Matched（已匹配） · Not matched（未匹配） · Deleted（已删除） · Unchanged（未变化） · Inserted（新增）

目标必须是写时合并的唯一键表。执行者需对源表与目标表拥有 `SELECT_PRIV`，对目标表拥有 `LOAD_PRIV`。

```sql
MERGE INTO order_merge_target AS t
USING order_merge_changes AS s
ON t.order_id = s.order_id
WHEN MATCHED AND s.change_type = 'DELETE' THEN DELETE
WHEN MATCHED AND s.change_type = 'UPSERT' THEN UPDATE SET
    status = s.status,
    amount = s.amount,
    shipping_region = s.shipping_region,
    updated_at = s.updated_at
WHEN NOT MATCHED AND s.change_type = 'UPSERT' THEN INSERT
    (order_id, status, amount, shipping_region, updated_at)
VALUES
    (s.order_id, s.status, s.amount, s.shipping_region, s.updated_at);
```

`WHEN MATCHED` 可更新指定列或删除，`WHEN NOT MATCHED` 可插入。没有附加 `AND` 条件的分支必须放在同类分支最后。MERGE 适合处理已落在表或子查询中的一批条件变更。高吞吐持续写入仍可使用流式导入。

<a id="require-deterministic-source-matching"></a>

### 确保源端匹配唯一

Doris 4.x 不会自动检查同一目标是否匹配多条源记录，结果可能不确定。先按权威版本去重，或拒绝这批数据。实验先比较总行数和去重订单数。

<a id="76-choose-how-deleted-rows-are-identified"></a>

## 7.6 定位删除目标

- SQL 能描述待删除集合时用谓词 `DELETE`，如 `status = 'test'`。三种表模型均可在各自限制下使用。聚合表的删除条件限于键列。
- 批次或 CDC 已给出待删除的唯一键时，导入隐藏列 `__DORIS_DELETE_SIGN__ = 1`。写空值、省略字段和普通 upsert 都不表示删除。

Delete Sign 是写入接口的隐藏标记，与写时合并内部按 Rowset 维护的删除位图不同。

<a id="77-match-the-operation-to-a-complete-lifecycle-scope"></a>

## 7.7 管理完整范围

![按键补列、按谓词更新或删除、清空分区和覆盖写入对应不同变更范围。](images/04-operation-change-scope.png)

*先核实整批数据应替换的范围。分区选错时，即使输入完整也会覆盖错误的数据。*

**图中术语**　Incoming key + fields（输入键和字段） · Predicate correction（按条件纠错） · Selected set（选定集合） · Complete obsolete range（整段过期范围）

整表或整个过期分区用 `TRUNCATE`。回填已提供目标范围的完整正确数据时，用 `INSERT OVERWRITE` 原子替换，旧数据中未出现在新集合的行不会留下。普通明细表 `INSERT INTO` 会继续追加。实验查看操作后的结果，未用并发读者观察切换瞬间。

<a id="78-separate-logical-visibility-from-physical-cleanup"></a>

## 7.8 逻辑可见与物理清理

![变更发布后新查询立即看到胜出状态并跳过已删行，旧物理版本留待后台 Compaction 回收。](images/05-logical-visibility-physical-cleanup.png)

*查询可见性与磁盘空间释放发生在不同时间。*

**图中术语**　After publication（发布后） · Deleted rows excluded（排除已删除行） · Old physical versions（旧物理版本） · Space reclaimed（已回收空间）

| 证据 | 能确认 | 无法据此确认 |
| --- | --- | --- |
| 普通查询 | 当前状态和行数 | 旧字节是否回收 |
| Delete Sign | 当前隐藏标记 | 内部删除位图 |
| `SHOW TABLETS` | 新版本发布 | 精确可见行数、未来版本数 |

后台任务会改变 `VersionCount`，Tablet 的 `RowCount` 不能替代 `COUNT(*)`。

<a id="lab-7-maintain-current-state-and-remove-data-safely"></a>

## 实验 7　维护当前状态并安全删除数据

打开[实验 7　维护当前状态并安全删除数据](lab07_update_delete_data.ipynb)，预计用时 25 分钟。

实验只创建本模块的小型订单表。用 `order_state` 比较版本、整行和部分列写入及 SQL 纠错。用 `order_merge_target` 和 `order_merge_changes` 合并变更。用 `order_deletions` 比较按条件和按键删除，再用 `order_lifecycle` 练习分区清空与替换。最后用 Stream Load 给订单补写状态，无需外部 CDC 或对象存储。

<a id="summary"></a>

## 小结

- 按键同步完整状态、局部补列、按条件纠错和处理混合批次，分别适合整行 upsert、部分列更新、UPDATE 和 MERGE INTO。
- Sequence 列让源端版本决定最终状态，迟到的旧消息无法覆盖新版本。
- 整行写入会按列定义填充省略项，部分列更新保留已有值。显式传入空值则受可空性限制。
- 谓词 DELETE 适合按条件找目标，删除标记适合上游已提供待删唯一键的批次。
- TRUNCATE 清空完整范围，INSERT OVERWRITE 用完整的新集合替换旧集合。
- 发布后新查询即可看到变化。删除标记和 Tablet 版本不能证明后台已回收旧数据。

<a id="quiz-7-updating-and-deleting-data-in-apache-doris"></a>

## 测验 7　在 Apache Doris 中更新与删除数据

打开[测验 7　在 Apache Doris 中更新与删除数据](quiz07_state_changes_and_deletion.ipynb)。接下来学习[模块 8　用 Apache Doris 加速查询](../../level3/module08-query-acceleration/course.md)。

测验有六道单选题，无需启动 Doris。

<a id="references"></a>

## 参考资料

- [部分列更新](https://doris.apache.org/docs/4.x/data-operate/update/partial-column-update/)
- [更新与删除](https://doris.apache.org/docs/4.x/key-features/data-update-delete/)
- [唯一键模型](https://doris.apache.org/docs/4.x/key-features/unique-key/)
- [通过导入更新唯一键表](https://doris.apache.org/docs/4.x/data-operate/update/update-of-unique-model/)
- [UPDATE](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-modification/DML/UPDATE/)
- [MERGE INTO](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-modification/DML/MERGE-INTO/)
- [删除操作](https://doris.apache.org/docs/4.x/data-operate/delete/delete-manual/)
- [批量删除](https://doris.apache.org/docs/4.x/data-operate/delete/batch-delete-manual/)
- [清空操作](https://doris.apache.org/docs/4.x/data-operate/delete/truncate-manual/)
- [INSERT OVERWRITE](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-modification/DML/INSERT-OVERWRITE/)
- [OlapTable.java](https://github.com/apache/doris/blob/4.1.3/fe/fe-core/src/main/java/org/apache/doris/catalog/OlapTable.java)
- [InternalCatalog.java](https://github.com/apache/doris/blob/4.1.3/fe/fe-core/src/main/java/org/apache/doris/datasource/InternalCatalog.java)
