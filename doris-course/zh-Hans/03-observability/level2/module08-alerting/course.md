# 模块 8　使用 Grafana 配置告警

<a id="module-8-alerting-with-grafana"></a>

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 可观测性 · 第 2 阶段 |
| Doris | Apache Doris 4.1.3 |
| Grafana | Grafana 11.4.0，使用本地邮件服务器 Mailpit |
| 实验环境 | 模块 1 中的 DOG 技术栈和 OpenTelemetry 演示应用，已开启支付故障模拟 |
| 预计用时 | 约 95 分钟，阅读 30 分钟，实验 55 分钟（含 3 次等待，每次 3 至 6 分钟），测验 10 分钟 |

[课程说明](../../README.md) · [实验 8](lab08_alerting.ipynb) · [测验 8](quiz08_alerting_rules.ipynb)

<a id="module-goal"></a>

## 模块目标

用 Grafana 定时查询 Doris，为主机 CPU 和支付故障设置告警，验证邮件通知，保存规则代码。关闭支付故障并观察告警恢复。

<a id="learning-objectives"></a>

## 学习目标

1. 编写能准确衡量告警对象的查询。
2. 判断告警实例在 Normal、Pending 和 Alerting 之间如何转换。
3. 区分联系点、通知策略和告警规则的职责。
4. 保留值班人员处理告警所需的标签。
5. 选择缺失数据的处理方式，检测停止上报的数据源。
6. 将告警规则保存为代码并发送给 Grafana。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 任务 |
| --- | ---: | --- |
| 8.1 从仪表板到告警 | 3 分钟 | 理解告警的作用 |
| 8.2 编写告警查询 | 5 分钟 | 按实例计算指标 |
| 8.3 规则、评估和状态 | 6 分钟 | 判断触发和恢复时机 |
| 8.4 联系点和通知策略 | 5 分钟 | 配置通知对象、方式和频率 |
| 8.5 数据中断时怎么办 | 4 分钟 | 区分无数据与个别来源中断 |
| 8.6 用代码管理规则 | 4 分钟 | 导出规则并用 API 配置 |
| 8.7 监测用户感受到的故障 | 3 分钟 | 监测下单失败率 |
| 实验 8 | 55 分钟 | 触发并恢复两条规则，结束支付故障 |
| 测验 8 | 10 分钟 | 完成 6 道单选题 |

<a id="81-from-a-dashboard-to-an-alert"></a>

## 8.1 从仪表板到告警

模块 3 的仪表板需要有人查看。夜间无人盯屏时，可以让 Grafana 定时通过同一数据源查询 Doris，超过阈值后通知值班人员。实验会配置三个部分。

| 组件 | 决定什么 |
| --- | --- |
| 告警规则（Alert rule） | 检查内容、频率和触发条件 |
| 通知策略（Notification policy） | 发送到哪个联系点，如何分组、何时通知 |
| 联系点（Contact point） | 用邮件、聊天消息或 Webhook 等何种方式通知 |

<a id="82-the-alert-query"></a>

## 8.2 编写告警查询

**测量目标量。** 第一条规则要求主机 CPU 持续繁忙。`otel_metrics_gauge` 中的 `system.cpu.utilization` 每行只描述某个核心在某种状态的时间占比。若逐行与 90% 比较，`idle` 接近 1 的空闲核心反而最容易告警。应选取 DOG Collector 主机指标接收器中带 `host.name` 的数据，按主机计算最近一分钟各核心的平均空闲比例，再用 1 减去它。

```sql
SELECT CAST(resource_attributes['host.name'] AS STRING) AS host,
       ROUND((1 - AVG(value)) * 100, 1) AS cpu_busy_percent
FROM otel_metrics_gauge
WHERE metric_name = 'system.cpu.utilization'
  AND attributes['state'] = 'idle'
  AND scope_name LIKE '%hostmetricsreceiver%'
  AND resource_attributes['host.name'] IS NOT NULL
  AND timestamp >= UTC_TIMESTAMP() - INTERVAL 1 MINUTE
GROUP BY host
```

**每个实例一行。** Grafana 将 Table 格式查询的每一行视为一个告警实例，文本列成为标签。`GROUP BY host` 为每台主机生成带 `host=...` 的实例。主机可以独立触发和恢复，通知能指明是哪台机器，策略也能按主机分组。若把所有机器一起取平均，就会失去这个信息。

**窗口截止到现在。** 表中使用 UTC。这里查 `UTC_TIMESTAMP()` 前一分钟，不能以最新一行的时间为终点。主机停止上报时，旧记录就会退出窗口，规则不会一遍遍检查过期值。

<a id="83-rules-evaluation-and-states"></a>

## 8.3 规则、评估和状态

告警规则属于文件夹下的评估组（Evaluation group），实验中每 30 秒评估一次。先执行查询 A，再执行阈值表达式 C（Threshold）`A IS ABOVE 90`，将其作为告警条件。Table 查询已为每个实例返回一个数，无需默认建议的 Reduce 表达式。

| 状态 | 变化条件 |
| --- | --- |
| Normal（正常） | 条件不成立 |
| Pending（等待） | 条件成立，但持续时间未满等待期（Pending period） |
| Alerting（触发） | 等待期内每次评估都满足条件，开始发送告警通知 |
| 恢复 Normal | 再次不满足条件即恢复，无需等待，已触发的告警会发恢复通知 |

实验把等待期设为一分钟。生产中可按需延长到十分钟等，以免短暂尖峰打扰值班人员。十分钟内有三次高值并不代表连续超标十分钟，任一次条件不成立都会重置计时。若数值在阈值附近波动造成反复触发和恢复，可设置恢复阈值（Recovery threshold），例如超过 90 触发，低于 80 才恢复。

![条件成立进入 Pending，持续整个等待期后才触发。等待期间一旦条件不成立即回到 Normal 并重新计时。](images/01-alert-instance-state-transitions.png)

*等待期内每轮检查都必须满足条件。*

**图中术语**　ALERT STATES: CONTINUOUS PENDING（告警状态与连续等待） · NORMAL（正常） · PENDING（等待中） · ALERTING/FIRING（告警触发） · CONDITION TRUE（条件成立） · TRUE AT EVERY EVALUATION（每次评估均成立） · FULL PENDING PERIOD（完整等待期） · ONE FALSE EVALUATION RESET TIMER（一次不满足就重新计时） · CONDITION FALSE RESOLVED（条件不再成立，告警解除） · 30s（30 秒） · 1m（1 分钟）

<a id="84-contact-points-and-notification-policies"></a>

## 8.4 联系点和通知策略

DOG 用 `GF_SMTP_*` 环境变量配置邮件发送。实验联系点 `doris-course-email` 通过本地邮件服务器 Mailpit 发往 `oncall@example.com`，邮件不会离开本机。点击 **Test** 仅能证明这一次投递成功，仍需分别验证规则触发、路由和恢复通知。

通知策略按标签选择联系点，未命中其他策略的告警遵循默认策略。实验为所有规则添加 `team = doris-course`，用一个子策略匹配。

| 设置 | 实验值 | 含义 |
| --- | --- | --- |
| Group by | `grafana_folder`、`alertname`、`host` | 同一文件夹、规则和主机的告警合并通知 |
| Group wait | 10s | 新组首次通知前等待其他告警 |
| Group interval | 1m | 组内状态变化后再次通知的间隔，如恢复通知 |
| Repeat interval | 4h | 持续告警时重复提醒的间隔 |

保留 `host`、`severity` 等值班所需标签，用它们路由。处理问题时，可从告警邮件链接创建 **Silence**，在一段时间内按标签暂停通知。每周维护窗口等周期场景可在策略上设置 **Mute timing**。两者只暂停通知，规则照常评估，实例状态仍会变化。

![Grafana 规则评估 Doris 返回的值，策略按标签选择路由，再由联系点向本地 Mailpit 发邮件。](images/02-rule-policy-contact-point.png)

*规则决定是否触发，策略决定发给谁和何时发送，联系点负责投递。*

**图中术语**　GRAFANA ALERTING: EVALUATE ROUTE DELIVER（Grafana 告警的评估、路由与投递） · EVALUATION（评估） · ROUTING（路由） · DELIVERY（投递） · ALERT RULE（告警规则） · WHAT FIRES?（什么情况触发？） · NOTIFICATION POLICY（通知策略） · WHERE + WHEN?（发往哪里、何时发送？） · GROUP + TIME（分组和时间） · CONTACT POINT（联系点） · HOW?（如何发送？） · SILENCE + MUTE（静默与免打扰） · EVALUATION CONTINUES（仍继续评估） · host（主机）

<a id="85-when-data-stops"></a>

## 8.5 数据中断时怎么办

主机停报后查询为空，无法与 90 比较。规则中的 **Alert state if no data or all values are null** 默认选 **No Data**。Grafana 另外发出 `DatasourceNoData` 告警，带有数据源和查询标识，缺少主机标签，走通知策略。实验将停止 DOG Collector 观察此状态。查询执行失败或超时由 **Alert state if execution error or timeout** 控制，默认为 `Error`。

只要其他主机仍有结果，一台主机停报不会触发整条规则的 No Data。其旧实例可能在两轮评估后消失，没有相应的无数据通知。应另查每台主机最近一次采样距今多少秒。缺少 CPU 数据值得关注，而五分钟没有订单时自然没有失败订单，实验的失败率规则将无数据设为 `OK`。

![整个查询为空时进入规则级 No Data。只剩主机 A 返回数据时，需要单独检查主机 B 是否停报。](images/03-no-data-versus-missing-host.png)

*部分来源中断要靠单独的数据新鲜度检查。*

**图中术语**　MISSING TELEMETRY: TWO DIFFERENT CASES（遥测数据缺失的两种情况） · BOTH SILENT（两台主机均未上报） · ONE HOST SILENT（一台主机未上报） · Host A/B（主机 A 和 B） · EMPTY RESULT（空结果） · HOST A ROWS（主机 A 的数据） · HOST A STILL EVALUATED（继续评估主机 A） · NEWEST TIMESTAMP PER HOST（每台主机的最新时间戳） · FRESHNESS CHECK（时效检查） · DatasourceNoData（数据源无数据告警）

<a id="86-rules-as-code"></a>

## 8.6 用代码管理规则

在 Grafana 中导出规则，可得到包含评估组、文件夹、间隔及表单配置的 YAML。把文件放在 `provisioning/alerting`，Grafana 启动时加载并标记为已预配，后续编辑以文件为准，页面只读。团队可以纳入版本控制，审查修改后应用到各环境。

也可以用具备权限的账号通过预配 HTTP API 提交 JSON。

| 请求 | 作用 |
| --- | --- |
| `POST /api/v1/provisioning/alert-rules` | 创建规则并指定 `uid` |
| `PUT /api/v1/provisioning/folder/{folder uid}/rule-groups/{group}` | 更新评估间隔和整组规则，提交后只保留请求中的规则 |
| `GET /api/v1/provisioning/alert-rules/{uid}/export` | 按文件格式导出单条规则 |

按组 `PUT` 只能更新已存在的 `uid`，新规则先用 `POST` 创建。API 创建的规则默认也标记为已预配，带上 `X-Disable-Provenance: true` 可保留网页编辑能力。本实验用 JSON 定义第二条规则，并用 `lab.provision_alert_rule_group(...)` 发送和展示每个请求。

<a id="87-alerting-on-what-users-see"></a>

## 8.7 监测用户感受到的故障

CPU 规则监测可能的原因。第二条规则直接监测结果，计算最近五分钟结束的订单中失败的比例，超过 10% 并持续一分钟就触发。五分钟约有十笔订单，比例更稳定。即使主机很闲、服务没上报错误日志、顾客也没看到提示，失败率仍能揭示故障。

支付故障从模块 1 一直持续，规则约两分钟内触发。随后在开关页将 `paymentFailure` 恢复为 `off`，新订单都应成功。窗口内仍有旧失败订单，要等它们陆续退出，约五分钟内才会恢复，之后收到恢复邮件。这是使用较长窗口换取稳定性的代价。

<a id="lab-8-configure-grafana-alerting"></a>

## 实验 8　配置 Grafana 告警

打开[实验 8　配置 Grafana 告警](lab08_alerting.ipynb)，按顺序运行各单元格。

保持模块 1 环境和支付故障运行。检查 CPU 查询，配置并测试联系点和策略。创建 `Host CPU busy` 规则，施加负载，核实告警与恢复邮件，再中断指标采集观察无数据状态。导出规则，用代码创建 `Failed orders` 并验证触发。关闭故障，观察告警恢复。最后练习查找停报主机。第 4 至 6 步及第 11 步需要浏览器操作。

<a id="summary"></a>

## 小结

- 查询按实例返回指标和可定位问题的标签，用当前时间限定窗口。
- 等待期过滤瞬时尖峰，恢复阈值减少反复触发。分别验证规则、策略和实际送达。
- 无数据时按业务含义处理，另行检测个别来源中断。
- 将规则纳入版本管理。直接关注失败订单等用户可感知的结果，即使原因未知也能发现故障。

<a id="quiz-8"></a>

## 测验 8

打开[测验 8　使用 Grafana 配置告警](quiz08_alerting_rules.ipynb)。共 6 道单选题，无需启动实验环境。

课程到此结束。你已经在商店中模拟故障，把排查所需的数据导入 Doris，在 Grafana 中追踪故障，按查询需求建表汇总，用 SQL 衡量影响并配置了告警。参见[课程说明](../../README.md)停止并移除环境。

<a id="references"></a>

## 参考资料

- [Grafana 告警概览](https://grafana.com/docs/grafana/v11.4/alerting/)
- [查询、条件与恢复阈值](https://grafana.com/docs/grafana/v11.4/alerting/fundamentals/alert-rules/queries-conditions/)
- [告警状态与健康度](https://grafana.com/docs/grafana/v11.4/alerting/fundamentals/alert-rule-evaluation/state-and-health/)
- [通知策略](https://grafana.com/docs/grafana/v11.4/alerting/fundamentals/notifications/notification-policies/)
- [告警静默](https://grafana.com/docs/grafana/v11.4/alerting/configure-notifications/create-silence/)
- [静音时段](https://grafana.com/docs/grafana/v11.4/alerting/configure-notifications/mute-timings/)
- [用 HTTP API 管理告警资源](https://grafana.com/docs/grafana/v11.4/alerting/set-up/provision-alerting-resources/http-api-provisioning/)
- [配置文件](https://grafana.com/docs/grafana/v11.4/alerting/set-up/provision-alerting-resources/file-provisioning/)
- [邮件配置（SMTP）](https://grafana.com/docs/grafana/v11.4/setup-grafana/configure-grafana/#smtp)
- [Mailpit](https://mailpit.axllent.org/)
