# FlowStock

[Repository guide](../README.md) · [All projects](https://github.com/RevianThomas06/data-analytics-portfolio)

**How much stock can a warehouse promise today?**

I built an operations desk for purchases, reservations, shipments, returns and transfers. It calculates the stock available at each warehouse and the projected balance after open receipts. Each movement is recorded in a SQLite ledger for reconciliation.

SQLite · Inventory control · Python

## How many units can a warehouse still promise to a customer?

Tracking reserved, available and transferred stock across sites.

## Project tour

Application screenshots.

### Available stock

The dashboard separates on-hand, reserved and inbound units. The Awaiting receipts filter narrows the table to items with deliveries still due.

[![Available stock](workspace.jpg)](workspace.jpg)

### Purchasing

A purchase order records expected supply. A partial receipt updates stock and leaves the balance open for a later delivery.

[![Purchasing](purchasing.jpg)](purchasing.jpg)

### Ledger & audit

The reconciliation view compares the stock position with recorded inventory movements and shows the events behind a discrepancy.

[![Ledger & audit](ledger-audit.jpg)](ledger-audit.jpg)

## Following a unit through the warehouse

A purchase order creates an expectation. The quantity becomes physical stock only when the warehouse records receipt. A sales reservation reduces the amount available to promise, while shipment reduces the physical count. Returns and transfers have their own movements so the history remains explainable.

## Avoiding double counting

I grouped outstanding receipts by warehouse and product before combining them with the stock position. Otherwise several open order lines can multiply an inventory row. The interface shows the position today beside the projected balance after receipts and compares both with the minimum stock level.

## Reading the example

The demo opens with 184 units on hand and nine reserved. That leaves 175 available across the network. Another 24 are inbound. Those units may cover a future gap, but a customer order still depends on the correct product at the correct warehouse.

## Failure handling

I tested partial receipts, attempts to receive too much, cancellation, returns, duplicate requests and multi-line rollback. Ledger reconciliation provides a second check after a movement. The dataset is simulated and the application has no connection to a live warehouse or payment service.
