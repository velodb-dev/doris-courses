<a id="further-reading-wwi-invoices-and-account-receipts-optional"></a>

# 选读　WWI 发票与账户收款

[返回模块 5](course.md)

请先在实验 5 导入十张历史表。以下查询只读，帮助区分金额口径。

<a id="do-not-mix-three-kinds-of-amounts"></a>

## 区分三种金额

| 数据 | 业务含义 | 使用方式 |
| --- | --- | --- |
| 订单和商品行 | 订购数量与单价 | 将 Quantity × UnitPrice 求和，得到税前订单金额 |
| 发票和发票行 | 开票记录 | 解读发票字段，不能当作收款 |
| 客户账户流水 | 各交易类型记入账户的金额 | 保留账面正负号，不强行分摊到订单 |

<a id="inspect-account-records-by-transaction-type"></a>

## 按交易类型检查账户记录

```sql
SELECT t.TransactionTypeName, COUNT(*) AS rows_count,
       SUM(c.TransactionAmount) AS ledger_amount,
       SUM(CASE WHEN c.InvoiceID IS NULL THEN 1 ELSE 0 END) AS no_invoice_link
FROM wwi_customer_transactions c
JOIN wwi_transaction_types t ON c.TransactionTypeID=t.TransactionTypeID
GROUP BY t.TransactionTypeName ORDER BY t.TransactionTypeName;
```

`CASE` 对未关联发票的记录返回 1，其他返回 0，再用 `SUM` 计数。注意收款的符号和 `no_invoice_link`。本样本中的负数收款并不意味着订单退款。缺少逐单支付关系时，金额相符也不足以支持分摊。模块 6 将继续练习用 CASE 分类。

```sql
SELECT SUM(TransactionAmount) AS ledger_balance,
       SUM(OutstandingBalance) AS outstanding_balance
FROM wwi_customer_transactions;
SELECT COUNT(*) AS delivered_invoices
FROM wwi_invoices WHERE ConfirmedDeliveryTime IS NOT NULL;
```

固定样本第一条查询两列均为 267011.44，第二条返回 70426。这些数字仅用于核对该样本，不能推导普遍的会计恒等式。账户余额和已交付发票数也不能代表订单支付金额。模块 7 的模拟支付和退款使用独立交易记录。

来源及 MIT 许可证见[数据集](../../README.md#dataset)，表和字段详见 `datasets/wwi/manifest.json`。
