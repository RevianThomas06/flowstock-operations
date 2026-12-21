# <picture><source media="(prefers-color-scheme: dark)" srcset="docs/logo-on-dark.svg"><img src="docs/logo-on-light.svg" alt="" width="34" height="34" align="absmiddle"></picture> FlowStock Operations Desk

<!-- release -->
**Separate available and inbound units.** Inspect inventory by warehouse and SKU. A pending receipt can close a projected shortfall while leaving current availability unchanged.

[Read the full case study](docs/case-study.md) · [Available stock](docs/workspace.jpg) · [Purchasing](docs/purchasing.jpg) · [Ledger & audit](docs/ledger-audit.jpg)

[![Available stock](docs/workspace.jpg)](docs/workspace.jpg)

The dashboard separates on-hand, reserved and inbound units. The Awaiting receipts filter narrows the table to items with deliveries still due.

| Purchasing | Ledger & audit |
| --- | --- |
| [![Purchasing](docs/purchasing.jpg)](docs/purchasing.jpg) | [![Ledger & audit](docs/ledger-audit.jpg)](docs/ledger-audit.jpg) |
| A purchase order records expected supply. A partial receipt updates stock and leaves the balance open for a later delivery. | The reconciliation view compares the stock position with recorded inventory movements and shows the events behind a discrepancy. |

**Try it locally**  
Select Awaiting receipts and choose a warehouse. Compare available stock with inbound units and the projected balance. Complete a receipt and check the ledger.

FlowStock is a local retail operations demo. A warehouse team can buy stock, reserve it for orders, ship it, receive returns and rebalance inventory across sites from one web app. Every stock movement is recorded in SQLite and reconciled against the inventory ledger.

## Why use it?

A spreadsheet says how many units are present but can hide which are reserved or why balances changed. FlowStock separates **on hand**, **reserved**, and **available**, blocks overselling and makes every change traceable. Use it as a portfolio demonstration of transactional operations and analytics, not as a production ERP.

## Business use case

An online electronics retailer sells from several warehouses. A manager needs to know whether an order can ship today, when inbound stock will arrive, and why the available quantity changed after returns or transfers. FlowStock brings those decisions into one dashboard and gives each change a traceable record.

## Problems it solves

| Problem | FlowStock response |
| --- | --- |
| Two orders try to buy the last units | Atomic reservation and a database check prevent overselling |
| A supplier delivers less than ordered | Partial receipts increase stock only by units received and leave the balance open |
| Cancelled orders tie up inventory | Cancellation releases the reservation immediately |
| Damaged returns inflate available stock | Returns distinguish resalable and damaged items |
| Transfer errors create phantom stock | Source debit and destination credit are written in the same transaction |
| Stock discrepancies are hard to explain | A movement ledger and workflow audit show what changed and reconciliation flags mismatches |

## Run the demo

Python 3.10+; no installation beyond Python. From the project directory:

```bash
python app.py
```

Open http://127.0.0.1:8010. On Windows, use `py app.py` if needed. Run `python -m unittest -v` for tests. To start a separate clean demo database, use `python app.py --db fresh-demo.db`.

## Walk through the workflows

1. **Overview.** Filter inventory by warehouse. Spot low available stock, units reserved for sales and units still due from suppliers.
2. **Purchasing.** Create a multi-item purchase order. Receive one line partially, then complete the remaining lines. A receipt updates stock only for the units actually received.
3. **Order reservation.** Add items across warehouses. Submitting the order reserves every line in one transaction or rejects the order without partial reservations.
4. **Fulfillment or cancellation.** Ship an order to reduce physical and reserved inventory together, or cancel it to release reservations without changing physical stock.
5. **Returns.** Return part or all of the shipped quantity. A resalable return goes back into stock; a damaged return is logged but not restocked. Returning more than was shipped is blocked.
6. **Transfer.** Move available stock between warehouses. The source debit and destination credit succeed or fail together. Reserved inventory cannot be transferred.
7. **Ledger and audit.** Inspect recent movement entries and workflow transitions. Compare each stock balance and reservation with its ledger totals.

## Architecture

```text
Responsive HTML/CSS/JS
      | GET snapshot / POST action
Python JSON API
      |
SQLite transaction (one writer at a time)
      +-- product and stock position
      +-- purchase/order/transfer headers and lines
      +-- movement ledger and status audit
      +-- request-id table for safe exact replay
      |
Reconciliation, stock KPIs and workflow counts
```

A transaction includes both business state and the movement ledger. The backend enforces quantity bounds, known SKUs and warehouses, valid state transitions, and the invariant that reserved stock never exceeds on-hand stock. The request token prevents the same request from applying twice; changing the payload while reusing its token is rejected. The browser disables duplicate clicks while a request is in flight. If a network connection drops, check the work queue before submitting a new request.

## Tests

The test suite exercises partial and final receipts, overreceipt rejection, rollbacks on multi-line failures, reservation, cancellation, shipment, both return dispositions, transfer conservation, idempotency, and concurrent oversell prevention. Each test also checks reconciliation. The local HTTP route supports a separate smoke test via `python smoke_http.py`.

## Scope and future work

Synthetic inventory only. The demo is bound to localhost and has no login, tax, payment gateway or production integrations. The history screen shows recent entries rather than paginating all data. Next steps: role-based access, time-based fulfillment analytics, barcode intake, exception assignments, reorder suggestions, and Postgres for a multi-user deployment.

<details>
<summary>Archive · Previous interface and walkthrough</summary>

![Inventory overview](docs/overview.png)

The overview separates physical stock, reservations and inbound units. Filter by warehouse to find where stock is actually available.

![Purchase and order workflow](docs/workflow.png)

The work queue shows partially received purchases, reserved orders, and orders with returns. A receipt or return changes only the affected quantities.

![Inventory ledger and reconciliation](docs/ledger.png)

The ledger explains why inventory changed. Reconciliation compares the ledger totals with the current stock and reservations. These are rendered previews using the project's synthetic outputs.

</details>
