<a id="unit-u.5a108b192f1f4ff98a51f21893422259"></a>

<a id="optional-reading-continuous-ingestion"></a>

# Дополнительное чтение. Непрерывная загрузка

| Сведения о материале | Значение |
| --- | --- |
| Курс | Хранилища данных на Apache Doris · Уровень 1 · Модуль 5 |
| Doris | Apache Doris 4.1.3 |
| Лабораторные работы | Дополнительно — [лабораторная работа 5A](optional05_kafka_routine_load.ipynb) (Kafka, 8 ГиБ памяти Docker) и [лабораторная работа 5B](optional05_flink_mysql_cdc.ipynb) (MySQL и Flink CDC, 10 ГиБ) |
| Примерное время | Около 40 минут (чтение — 30, тест — 10). Работы займут ещё 30 и 40 минут |

[Урок модуля 5](course.md) · [Открыть тест](quiz05_continuous_ingestion.ipynb)

<a id="unit-u.d0408b5ad0b44734b7e7cdca9ae82bde"></a>

<a id="goal"></a>

## Цель

Разберитесь, как Doris непрерывно загружает поток сообщений или изменений базы данных и как возобновить такую загрузку без потерь и повторов.

Материал необязателен для модулей 6 и 7 и основного теста. Отдельный тест проверяет перечисленные ниже навыки. Если хватает памяти, в лабораторных работах 5A и 5B можно испытать два способа загрузки.

<a id="unit-u.0e84234bf38f47cbb5031319eb06c555"></a>

<a id="learning-objectives"></a>

## Чему вы научитесь

Прочитав этот материал, вы освоите следующие навыки.

1. Объяснять, зачем заданию непрерывной загрузки собственная позиция чтения и чем она отличается от версии из бизнес-системы.
2. Проверять состояние и ход выполнения Routine Load и выбирать, когда приостановить, возобновить или остановить задание.
3. Объяснять переход конвейера CDC от снимка к потоку изменений и содержимое контрольных точек (checkpoint) и точек сохранения (savepoint).
4. Выбирать начальную позицию чтения для нового непрерывного задания — с начала, с текущего момента или с сохранённой позиции.
5. Объяснять, как удаление в исходной базе отражается в таблице Unique Key в Doris.
6. Объяснять, как задание непрерывной загрузки обнаруживает новые файлы и почему пропускает поздно поступивший файл с более ранним именем.

<a id="unit-u.056e1f4cce8b43529fcf2c56de1236df"></a>

<a id="structure"></a>

## Структура

| Раздел | Время | Результат |
| --- | ---: | --- |
| Задание хранит позицию чтения | 4 мин | Смещения, позиции и их отличие от версий |
| Kafka и Routine Load | 8 мин | Задание для чтения топика и управление им |
| Flink CDC и коннектор Doris | 7 мин | Снимок, изменения, контрольные точки и удаления |
| Начальная позиция нового задания | 4 мин | С начала, с текущего момента или с сохранённой позиции |
| Streaming Jobs и CDC_STREAM | 4 мин | Выполнение тех же действий средствами Doris |
| Новые файлы в объектном хранилище | 3 мин | Как задание обнаруживает новые файлы |
| Тест | 10 мин | Шесть вопросов по целям урока |

<a id="unit-u.28230e7fe8bd403493932056117c2116"></a>

<a id="progress-belongs-to-the-job"></a>

## Задание хранит позицию чтения

Файл загружается один раз, а поток не заканчивается. Задание должно помнить, до какого места оно загрузило данные, чтобы после паузы, перезапуска или сбоя продолжить оттуда без пропусков и повторов. Эта позиция отражает **ход выполнения задания**.

В Kafka **топик** — поток сообщений, разбитый на **партиции**. У каждого сообщения есть **смещение** (offset) — номер в своей партиции, начиная с 0. Routine Load хранит последнее загруженное смещение каждой партиции. По смещениям из разных партиций нельзя определить взаимный порядок событий. У задания CDC позиция относится к журналу изменений базы, например это имя файла binlog MySQL и позиция в нём.

Позиция показывает, до какого места задание прочитало поток. Чтобы узнать, какое состояние заказа новее, нужна версия из бизнес-системы, например `event_version` из модуля 7. Подтверждение доставки может прийти раньше запоздалого события оплаты. Позиция продвинется вперёд, но состояние заказа не должно откатиться. Сохраняйте оба значения.

<a id="unit-u.c20ea9321dfa42708811b96f9546e3e2"></a>

<a id="kafka-and-routine-load"></a>

## Kafka и Routine Load

Задание **Routine Load** работает внутри Doris. Оно читает топик Kafka, пишет данные в таблицу небольшими пакетами, каждый в отдельной транзакции, и сохраняет позицию при каждой фиксации. Позиция хранится в Doris отдельно от зафиксированного смещения обычной группы потребителей Kafka.

```text
Producers ──> Kafka topic (partitions, offsets)
                  │ the job reads continuously
                  ▼
           Routine Load job: a load task every few seconds, progress saved with each commit
                  │
                  ▼
            Doris table
```

Команда `SHOW ROUTINE LOAD FOR <job>` показывает состояние `State` (RUNNING, PAUSED, STOPPED или NEED_SCHEDULE между задачами), позицию `Progress` (последнее загруженное смещение каждой партиции), отставание `Lag` (сколько сообщений ждёт в каждой партиции), статистику `Statistic` (загруженные и отклонённые строки). При автоматической паузе смотрите также `ReasonOfStateChanged` и `ErrorLogUrls`. Приостановка, возобновление и остановка действуют только на задание. Doris продолжает работать.

| Команда | Результат | Позиция |
| --- | --- | --- |
| `PAUSE ROUTINE LOAD FOR <job>` | Чтение приостановлено, сообщения ждут в Kafka | Сохраняется |
| `RESUME ROUTINE LOAD FOR <job>` | Чтение продолжается с сохранённой позиции | Сохраняется |
| `STOP ROUTINE LOAD FOR <job>` | Задание окончательно завершено, возобновить его нельзя | Теряется вместе с заданием |

Для перезапуска не удаляйте и не создавайте задание заново. Новое задание начнёт с настроенных смещений и может повторно загрузить старые сообщения.

Задание может приостановиться само. При `max_error_number` = 0 это произойдёт на первой строке, не подходящей таблице. В лабораторной работе 5A увидим границы отката. Корректные строки той же задачи загружаются, а позиция уже прошла ошибочное сообщение. Поэтому `RESUME` продолжит со следующего сообщения, а исправленное придётся отправить заново. Для сравнения, пакет Stream Load при `max_filter_ratio` = 0 в такой ситуации не загружает ничего.

**Пример для внешней среды. В блокноте он не выполняется.** Создайте отдельный топик и отправьте два CSV-сообщения без заголовка — `901001,180.00` и `901002,80.00`. Задание сопоставит первое значение с идентификатором заказа, второе — с суммой.

<!-- external-service-example -->
```sql
CREATE TABLE orders_kafka_demo (
    order_id BIGINT, order_amount DECIMAL(18,2)
) DUPLICATE KEY(order_id)
DISTRIBUTED BY HASH(order_id) BUCKETS 1
PROPERTIES("replication_num"="1");

CREATE ROUTINE LOAD orders_kafka_job ON orders_kafka_demo
COLUMNS TERMINATED BY ",",
COLUMNS(order_id, order_amount)
PROPERTIES("strict_mode"="true", "max_error_number"="0")
FROM KAFKA(
    "kafka_broker_list"="<broker>:9092",
    "kafka_topic"="<dedicated_topic>",
    "property.kafka_default_offsets"="OFFSET_BEGINNING"
);
SHOW ROUTINE LOAD FOR orders_kafka_job;
SELECT COUNT(*) AS orders, SUM(order_amount) AS amount FROM orders_kafka_demo;
```

После загрузки обоих сообщений ожидаются 2 строки на сумму 260.00. Для топика с одной партицией поле `Progress` покажет `{"0":"1"}`. Когда сообщения закончатся, задание останется ждать новых. См. [Routine Load](https://doris.apache.org/docs/4.x/data-operate/import/import-way/routine-load-manual/).

<a id="unit-u.96d0478a3bb74308a48432b87b08dbf1"></a>

<a id="flink-cdc-and-the-doris-connector"></a>

## Flink CDC и коннектор Doris

**CDC** (захват изменений данных) читает зафиксированные вставки, обновления и удаления из журнала изменений операционной базы, например binlog MySQL. Задание Flink с коннектором MySQL CDC читает таблицу. Коннектор Doris записывает результат в Doris.

```text
MySQL: the table's rows, then its binlog
        │
        ▼
Flink job: MySQL CDC source ── processing ── Doris sink
        │ checkpoints: binlog position and operator state
        ▼
Doris Unique Key table
```

Новое задание обычно читает существующие строки — **снимок**, затем переходит к binlog за всеми последующими изменениями. Через равные интервалы задание сохраняет **контрольную точку** (checkpoint) с позицией в binlog и состоянием операторов. При двухфазной фиксации приёмник Doris фиксирует строки в одной транзакции Doris по завершении контрольной точки. Перезапуск с этой точки не теряет и не дублирует строки. **Точка сохранения** (savepoint) создаётся по запросу, например командой `flink stop`, чтобы остановить задание и позднее восстановить его с той же позиции. В обоих случаях binlog должен содержать все последующие изменения. Удалённый журнал воспроизвести нельзя.

Обновление в MySQL создаёт в Doris новое состояние того же ключа. В Unique Key оно хранится в одном экземпляре. Удаление нужно передать именно как удаление. При включённом `sink.enable-delete` коннектор Doris отправляет строку с меткой удаления, а таблица Unique Key удаляет ключ. В модуле 7 изучим эту метку при загрузке и её влияние на версии. Сверьте первичный ключ источника, Unique Key приёмника и настройки коннектора. Прежде чем полагаться на конвейер, проверьте вставку, обновление, удаление и перезапуск. См. [Flink Doris Connector](https://doris.apache.org/docs/4.x/connection-integration/data-integration/flink-doris-connector/).

Команда `SHOW MASTER STATUS` в MySQL показывает конец binlog — до какого места MySQL записал изменения. Позиции читателей она не показывает. В лабораторной работе 5B пройдём весь путь от снимка и изменений до точки сохранения на работающем источнике и восстановления с обработкой накопившихся изменений.

<a id="unit-u.d1b1e183b30348eda6bcf2a0b397ef18"></a>

<a id="where-a-new-job-starts"></a>

## Начальная позиция нового задания

Задание возобновляется с сохранённой позиции. Routine Load использует собственную позицию, Flink — контрольную точку или точку сохранения. Новому заданию нужна начальная позиция. От неё зависит состав загружаемых данных.

| Старт | Routine Load | MySQL CDC во Flink | Что получит приёмник |
| --- | --- | --- | --- |
| С начала | `kafka_default_offsets` = `OFFSET_BEGINNING` | `scan.startup.mode` = `initial` — снимок, затем binlog | Все существующие данные, затем каждое изменение |
| С текущего момента | `OFFSET_END` | `latest-offset` | Только данные после запуска. Более ранние данные пропущены |
| С сохранённой позиции | Собственная позиция задания | Контрольная точка, точка сохранения или `specific-offset` с файлом и позицией в binlog | Всё, что идёт сразу за этой позицией |

Запуск с заданного времени, например в режиме `timestamp` коннектора CDC, находит первое изменение с указанной временной меткой. Нельзя узнать, какие изменения за эту секунду уже загружены. Используйте этот режим для нового задания, а для возобновления берите сохранённую позицию. Если одно задание уже заполнило таблицу с начала, второе не должно повторять этот путь. Иначе в Duplicate Key все данные сохранятся дважды.

<a id="unit-u.4bb653f9bf7947daba267fcb85fab0aa"></a>

<a id="streaming-jobs-and-cdc_stream"></a>

## Streaming Jobs и CDC_STREAM

**Версия и область применения.** Непрерывная синхронизация доступна с Doris 4.1. В официальной документации поддержка MySQL и PostgreSQL отмечена как экспериментальная. В курсе пример не выполняется. Для запуска подготовьте исходную базу данных, драйвер JDBC и учётную запись синхронизации для своей версии Doris. См. [Синхронизация одной таблицы MySQL](https://doris.apache.org/docs/4.x/data-operate/import/import-way/streaming-job/continuous-load-mysql-table/).

Этапы те же — снимок, изменения и сохранение позиции. На этот раз всё делает Doris. Задание **Streaming Job**, созданное через `CREATE JOB ... ON STREAMING`, непрерывно выполняет `INSERT INTO ... SELECT`, а табличная функция `CDC_STREAM` читает строки и изменения источника.

```text
MySQL rows and binlog ──> CDC_STREAM ──> SELECT maps the columns ──> Doris Unique Key table
                     └──── Streaming Job runs it continuously and records its progress ────┘
```

При `"offset"="initial"` сначала читаются существующие строки, затем изменения. При `"offset"="latest"` читаются только последующие изменения. Для группы таблиц со структурой источника рассмотрите `FROM MYSQL (...) TO DATABASE ...`. Эта команда создаёт целевые таблицы. Отдельно проверьте, как отслеживать дальнейшие изменения схемы. См. [CDC_STREAM](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/table-valued-functions/cdc-stream/) и [Синхронизация всей базы MySQL](https://doris.apache.org/docs/4.x/data-operate/import/import-way/streaming-job/continuous-load-mysql-database/).

**Пример для внешней среды. В блокноте он не выполняется.** В исходной таблице `demo.orders` с первичным ключом `order_id` и полем `status` изначально одна строка — `(901001, 'CREATED')`.

<!-- external-service-example -->
```sql
CREATE TABLE orders_cdc_demo (
    order_id BIGINT NOT NULL, status VARCHAR(20)
) UNIQUE KEY(order_id)
DISTRIBUTED BY HASH(order_id) BUCKETS 1
PROPERTIES("replication_num"="1");

CREATE JOB orders_mysql_job ON STREAMING DO
INSERT INTO orders_cdc_demo (order_id, status)
SELECT order_id, status FROM CDC_STREAM(
    "type"="mysql", "jdbc_url"="jdbc:mysql://<mysql_host>:3306",
    "driver_url"="<driver_jar_url>", "driver_class"="com.mysql.cj.jdbc.Driver",
    "user"="<sync_user>", "password"="<sync_password>",
    "database"="demo", "table"="orders", "offset"="initial"
);
SELECT * FROM jobs("type"="insert")
WHERE ExecuteType = 'STREAMING' AND Name = 'orders_mysql_job';
SELECT order_id, status FROM orders_cdc_demo ORDER BY order_id;
```

Сначала придёт строка CREATED. После смены статуса в MySQL на PAID запрос должен показать одну строку, теперь со статусом PAID. Unique Key хранит одну строку на заказ. Смотрите состояние и позицию задания в `jobs()`, бизнес-результат — в таблице. Приостановите задание командой `PAUSE JOB WHERE jobName = 'orders_mysql_job'` и возобновите через `RESUME JOB WHERE jobName = 'orders_mysql_job'`. См. [Управление заданиями непрерывной загрузки](https://doris.apache.org/docs/4.x/data-operate/import/import-way/streaming-job/continuous-load-overview/).

<a id="unit-u.0a316f1955794326a164f5f42c3705ae"></a>

<a id="new-files-in-object-storage"></a>

## Новые файлы в объектном хранилище

Фиксированный набор файлов загружается один раз (модуль 5). Если каталог постоянно пополняется, нужно обнаруживать новые файлы. Streaming Job с табличной функцией `S3` определяет их по имени. Файл считается новым, если при сортировке его имя следует за именем последнего загруженного файла.

| Поступивший файл | Действие задания |
| --- | --- |
| `orders-001.parquet` в 09:00 | Загружает файл и сохраняет его имя как текущую позицию |
| `orders-002.parquet` в 09:05 | Имя идёт после текущей позиции, файл загружается |
| `orders-000.parquet` в 09:10 | Имя предшествует текущей позиции, файл пропускается. Загрузите его отдельно |

Публикуйте файлы с возрастающими именами, например с номерами пакетов фиксированной длины. Это касается и опоздавших данных. Вчерашний заказ, полученный сегодня, попадёт в сегодняшний файл. Перезапись файла со старым именем не создаёт нового пакета. Поле `CurrentOffset` указывает последний обработанный файл, `EndOffset` — конец текущего пакета. Если файл поступил, а строки не появились, первым делом сравните его имя с этими полями. См. [Непрерывная загрузка из объектного хранилища](https://doris.apache.org/docs/4.x/data-operate/import/import-way/streaming-job/continuous-load-s3/).

**Пример для внешней среды. В блокноте он не выполняется.** Используйте таблицу из двух столбцов из примера Routine Load и каталог только с новыми файлами.

<!-- external-service-example -->
```sql
CREATE TABLE orders_files_demo LIKE orders_kafka_demo;
CREATE JOB orders_files_job ON STREAMING DO
INSERT INTO orders_files_demo (order_id, order_amount)
SELECT order_id, order_amount FROM S3(
    "uri"="s3://<bucket>/incremental/orders-*.parquet",
    "s3.endpoint"="<endpoint>", "s3.region"="<region>",
    "s3.access_key"="<access_key>", "s3.secret_key"="<secret_key>",
    "format"="parquet"
);
SELECT * FROM jobs("type"="insert")
WHERE ExecuteType = 'STREAMING' AND Name = 'orders_files_job';
SELECT order_id, order_amount FROM orders_files_demo ORDER BY order_id;
```

Опубликуйте `orders-001.parquet` со строкой `(901001, 180.00)`, дождитесь её появления, затем опубликуйте `orders-002.parquet` со строкой `(901002, 80.00)`. Должны появиться две строки на сумму 260.00 без ручного запуска `INSERT`. Закончив, приостановите задание командой `PAUSE JOB WHERE jobName = 'orders_files_job'`, чтобы оно перестало подбирать файлы.

<a id="unit-u.64678a054e884fe4b4752c73118db12c"></a>

<a id="summary"></a>

## Итоги

- Непрерывное задание хранит смещения Kafka или позицию в binlog для возобновления без пропусков и повторов. Более новое состояние записи определяется отдельно по версии из бизнес-системы.
- Проверяйте `State`, `Progress`, `Lag` и `Statistic` задания Routine Load. Для сохранения позиции используйте паузу и возобновление. Останавливайте задание только для окончательного завершения. При паузе из-за ошибочной строки позиция уже прошла эту строку.
- CDC читает снимок, затем журнал изменений. Контрольная точка или точка сохранения фиксирует позицию и состояние операторов. Для восстановления в журнале должны остаться все последующие изменения.
- Новое задание может начать с начала, с текущего момента или с сохранённой позиции. При старте с текущего момента более ранние данные пропускаются. Время не заменяет сохранённую позицию.
- Для передачи удаления из источника в Doris коннектор помечает строку на удаление, и таблица Unique Key удаляет ключ.
- Задание непрерывной загрузки файлов читает имена, следующие при сортировке за сохранённой позицией. Пропущенный файл с более ранним именем нужно загрузить отдельно.

<a id="unit-u.680d8e39a02c41cbb6e9c27515af6088"></a>

<a id="quiz"></a>

## Тест

Откройте [тест по непрерывной загрузке](quiz05_continuous_ingestion.ipynb). В нём шесть вопросов с одним правильным ответом. Запускать учебную среду не нужно.

Вернитесь к [уроку модуля 5](course.md) или переходите к разделу [Модуль 6. Качество данных и проверка схемы](../module06-data-quality/course.md).

<a id="unit-u.c7ae0bdfa8cd4ebabb92095ad470f4fb"></a>

<a id="references"></a>

## Дополнительные материалы

- [Apache Doris: Routine Load](https://doris.apache.org/docs/4.x/data-operate/import/import-way/routine-load-manual/)
- [Apache Doris: Flink Doris Connector](https://doris.apache.org/docs/4.x/connection-integration/data-integration/flink-doris-connector/)
- [Flink CDC 3.4: Коннектор MySQL](https://nightlies.apache.org/flink/flink-cdc-docs-release-3.4/docs/connectors/flink-sources/mysql-cdc/)
- [Apache Doris: Обзор непрерывной загрузки](https://doris.apache.org/docs/4.x/data-operate/import/import-way/streaming-job/continuous-load-overview/)
- [Apache Doris: CREATE STREAMING JOB](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/job/CREATE-STREAMING-JOB/)
- [Apache Doris: Табличная функция CDC_STREAM](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/table-valued-functions/cdc-stream/)
- [Apache Doris: Непрерывная загрузка из объектного хранилища](https://doris.apache.org/docs/4.x/data-operate/import/import-way/streaming-job/continuous-load-s3/)
