"use strict";
const view = document.querySelector("#view"),
  statusEl = document.querySelector("#status");
let tab = "control",
  data,
  busy = false;
const h = (tag, txt, cls) => {
  const n = document.createElement(tag);
  if (txt != null) n.textContent = txt;
  if (cls) n.className = cls;
  return n;
};
const box = (title, ...children) => {
  const n = h("section");
  n.append(h("h2", title), ...children);
  return n;
};
const button = (text, fn, cls) => {
  const n = h("button", text, cls);
  n.type = "button";
  n.addEventListener("click", fn);
  return n;
};
const wrap = (text, control) => {
  const n = h("label", text);
  n.append(control);
  return n;
};
const input = (type, name, value) => {
  const n = h("input");
  n.type = type;
  n.name = name;
  n.value = value ?? "";
  return n;
};
const select = (items, name) => {
  const n = h("select");
  n.name = name;
  for (const [value, desc] of items) {
    const op = h("option", desc);
    op.value = value;
    n.append(op);
  }
  return n;
};
const siteOptions = () =>
  [...new Set(data.stock.map((x) => x.site))].map((s) => [s, s]);
const skuOptions = () => [
  ...new Map(data.stock.map((x) => [x.sku, x.sku + " · " + x.name])),
];
function table(cols, rs) {
  const outer = h("div", null, "scroller"),
    t = h("table"),
    tr = h("tr"),
    header = h("thead"),
    body = h("tbody");
  for (const c of cols) tr.append(h("th", c));
  header.append(tr);
  for (const row of rs) {
    const r = h("tr");
    row.forEach((v) => {
      const td = h("td");
      td.append(
        v instanceof Node ? v : document.createTextNode(String(v ?? "—")),
      );
      r.append(td);
    });
    body.append(r);
  }
  if (!rs.length) {
    const r = h("tr"),
      td = h("td", "Nothing to show.", "muted");
    td.colSpan = cols.length;
    r.append(td);
    body.append(r);
  }
  t.append(header, body);
  outer.append(t);
  return outer;
}
function msg(s, error = false) {
  statusEl.textContent = s;
  statusEl.className = error ? "error" : "";
}
async function refresh() {
  const r = await fetch("/api/snapshot");
  if (!r.ok) throw Error("Could not load current data.");
  data = await r.json();
  render();
}
async function submit(body) {
  if (busy) return;
  busy = true;
  view.querySelectorAll("button").forEach((b) => (b.disabled = true));
  try {
    const token =
      globalThis.crypto?.randomUUID?.() ||
      "flow-" + Date.now() + "-" + Math.random();
    const r = await fetch("/api/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...body, token }),
    });
    const d = await r.json();
    if (!r.ok) throw Error(d.error || "Action failed.");
    msg("Saved #" + d.id + " · " + d.status.replaceAll("_", " ") + ".");
    try {
      await refresh();
    } catch {
      msg(
        "Action saved, but the screen could not refresh. Reload before retrying.",
        true,
      );
    }
  } catch (e) {
    msg(e.message, true);
  } finally {
    busy = false;
    view.querySelectorAll("button").forEach((b) => (b.disabled = false));
  }
}
function formAction(name, handler) {
  const f = h("form");
  f.addEventListener("submit", (e) => {
    e.preventDefault();
    try {
      handler(new FormData(f));
    } catch (err) {
      msg(err.message, true);
    }
  });
  const b = h("button", name, "primary");
  b.type = "submit";
  return [f, b];
}
function composer(kind) {
  const [f, go] = formAction(
    kind === "purchase" ? "Create purchase order" : "Reserve stock",
    (m) => {
      const lines = [...list.children].map((row) => ({
        sku: row.querySelector("[name=sku]").value,
        site: row.querySelector("[name=site]").value,
        qty: Number(row.querySelector("[name=qty]").value),
      }));
      submit({ action: kind, party: String(m.get("party")), lines });
    },
  );
  const party = input("text", "party");
  party.required = true;
  party.maxLength = 100;
  const list = h("div");
  const add = () => {
    if (list.children.length >= 20) return;
    const row = h("div", null, "line"),
      q = input("number", "qty", 1);
    q.min = 1;
    q.max = 100000;
    q.required = true;
    row.append(
      wrap("SKU", select(skuOptions(), "sku")),
      wrap("Warehouse", select(siteOptions(), "site")),
      wrap("Units", q),
      button("Remove", () => {
        if (list.children.length > 1) row.remove();
      }),
    );
    list.append(row);
  };
  add();
  const buttons = h("div", null, "actions");
  buttons.append(button("+ Add item", add), go);
  f.append(
    wrap(kind === "purchase" ? "Supplier" : "Customer", party),
    list,
    buttons,
  );
  return f;
}
function commandLine(w, action) {
  const ls = w.lines.filter((l) =>
    action === "receive" ? l.qty > l.done : l.done > 0,
  );
  if (!ls.length) return h("p", "No units remaining.", "muted");
  const [f, go] = formAction(
    action === "receive" ? "Receive units" : "Process return",
    (m) => {
      const l = ls[Number(m.get("item"))];
      submit({
        action,
        id: w.id,
        lines: [{ sku: l.sku, site: l.site, qty: Number(m.get("qty")) }],
        ...(action === "return"
          ? { restock: m.get("disposition") === "restock" }
          : {}),
      });
    },
  );
  f.className = "row";
  const pick = select(
    ls.map((l, i) => [
      i,
      l.sku +
        " · " +
        l.site +
        " (" +
        (action === "receive" ? l.qty - l.done : l.done) +
        " available)",
    ]),
    "item",
  );
  const q = input("number", "qty", 1);
  q.min = 1;
  q.required = true;
  const sync = () => {
    const l = ls[Number(pick.value)];
    q.max = action === "receive" ? l.qty - l.done : l.done;
  };
  pick.addEventListener("change", sync);
  sync();
  f.append(wrap("Line", pick), wrap("Units", q));
  if (action === "return")
    f.append(
      wrap(
        "Condition",
        select(
          [
            ["restock", "Resalable → restock"],
            ["damaged", "Damaged → do not restock"],
          ],
          "disposition",
        ),
      ),
    );
  f.append(go);
  return f;
}
function workCards(kind) {
  const list = h("div");
  for (const w of data.work.filter((x) => x.kind === kind)) {
    const c = h("article"),
      top = h("div", null, "row");
    top.append(
      h("h3", "#" + w.id + " · " + w.party),
      h("span", w.status.replaceAll("_", " "), "pill"),
    );
    const units =
      kind === "purchase"
        ? "Received"
        : kind === "transfer"
          ? "Moved"
          : "Shipped, not returned";
    c.append(
      top,
      table(
        ["SKU", "Warehouse", "Quantity", units],
        w.lines.map((l) => [l.sku, l.site, l.qty, l.done]),
      ),
    );
    if (kind === "purchase" && ["open", "partial"].includes(w.status))
      c.append(commandLine(w, "receive"));
    if (kind === "order" && w.status === "open") {
      const a = h("div", null, "actions");
      a.append(
        button(
          "Ship all",
          () => submit({ action: "ship", id: w.id }),
          "primary",
        ),
        button("Cancel and release", () =>
          submit({ action: "cancel", id: w.id }),
        ),
      );
      c.append(a);
    }
    if (kind === "order" && ["shipped", "part_return"].includes(w.status))
      c.append(commandLine(w, "return"));
    list.append(c);
  }
  if (!list.children.length) list.append(h("p", "No work items yet.", "muted"));
  return list;
}
function overview() {
  const grid = h("div", null, "grid");
  for (const [key, title] of Object.entries({
    in_stock: "Units on hand",
    reserved: "Units reserved",
    inbound: "Units still inbound",
    low: "Low SKU/site pairs",
  })) {
    const a = h("article", title);
    a.append(h("b", data.kpis[key], "big"));
    grid.append(a);
  }
  const body = h("div"),
    filter = select([["", "All warehouses"], ...siteOptions()], "warehouse");
  const query = input("search", "sku", ""),
    mode = select(
      [
        ["all", "All positions"],
        ["incoming", "Awaiting receipts"],
        ["low", "At or below minimum"],
        ["gap", "Below minimum after receipts"],
      ],
      "mode",
    );
  query.placeholder = "Name or SKU";
  const details = h("div", null, "stock-tools"),
    count = h("p", null, "muted");
  count.setAttribute("role", "status");
  details.append(
    wrap("Location", filter),
    wrap("Stock status", mode),
    wrap("Find a product", query),
  );
  function redraw() {
    const rows = data.stock.filter(
      (r) =>
        (!filter.value || r.site === filter.value) &&
        (r.name + " " + r.sku)
          .toLowerCase()
          .includes(query.value.toLowerCase().trim()) &&
        {
          all: true,
          incoming: r.incoming > 0,
          low: r.available <= r.minimum,
          gap: r.gap > 0,
        }[mode.value],
    );
    const sum = (k) => rows.reduce((n, r) => n + r[k], 0);
    count.textContent =
      rows.length +
      " positions · " +
      sum("available") +
      " available now · " +
      sum("incoming") +
      " inbound · " +
      sum("projected") +
      " after receipts";
    body.replaceChildren(
      table(
        [
          "Warehouse",
          "SKU",
          "Product",
          "On hand",
          "Reserved",
          "Available",
          "Inbound",
          "Projected",
          "Minimum",
        ],
        rows.map((r) => [
          r.site,
          r.sku,
          r.name,
          r.on_hand,
          r.reserved,
          h("b", r.available, r.available <= r.minimum ? "low" : "ok"),
          r.incoming ? "+" + r.incoming : "—",
          h("b", r.projected, r.gap ? "low" : ""),
          r.minimum,
        ]),
      ),
    );
  }
  filter.onchange = mode.onchange = query.oninput = redraw;
  redraw();
  const breakdown = h("div");
  const max = Math.max(1, ...data.by_status.map((x) => x.count));
  for (const b of data.by_status) {
    const r = h("div", null, "metric"),
      p = h("progress");
    p.max = max;
    p.value = b.count;
    p.setAttribute("aria-label", b.kind + " " + b.status);
    r.append(
      h("span", b.kind + " · " + b.status.replaceAll("_", " ")),
      p,
      h("b", b.count),
    );
    breakdown.append(r);
  }
  return [
    grid,
    box("Inventory position", details, count, body),
    box("Work by status", breakdown),
  ];
}
function movement() {
  const [f, go] = formAction("Transfer available stock", (m) =>
    submit({
      action: "transfer",
      sku: m.get("sku"),
      source: m.get("source"),
      dest: m.get("dest"),
      qty: Number(m.get("qty")),
    }),
  );
  f.className = "row";
  const src = select(siteOptions(), "source"),
    dst = select(siteOptions(), "dest"),
    q = input("number", "qty", 1);
  dst.selectedIndex = 1;
  q.min = 1;
  q.required = true;
  f.append(
    wrap("SKU", select(skuOptions(), "sku")),
    wrap("From", src),
    wrap("To", dst),
    wrap("Units", q),
    go,
  );
  return f;
}
function audit() {
  const r = data.reconciliation;
  const check = h(
    "p",
    r.length
      ? r.length + " stock rows do not match their ledger."
      : "All stock rows match their ledger totals.",
    r.length ? "error" : "ok",
  );
  return [
    box(
      "Ledger reconciliation",
      check,
      ...(r.length
        ? [
            table(
              ["SKU", "Site", "Stock", "Ledger", "Reserved", "Ledger reserved"],
              r.map((x) => [
                x.sku,
                x.site,
                x.on_hand,
                x.ledger_hand,
                x.reserved,
                x.ledger_reserved,
              ]),
            ),
          ]
        : []),
    ),
    box(
      "Recent inventory movements",
      table(
        ["Work #", "Event", "SKU", "Site", "On-hand Δ", "Reserved Δ", "UTC"],
        data.ledger.map((x) => [
          x.work_id,
          x.event,
          x.sku,
          x.site,
          x.on_hand_delta,
          x.reserved_delta,
          x.at,
        ]),
      ),
    ),
    box(
      "Recent workflow transitions",
      table(
        ["Work #", "Transition", "UTC"],
        data.audit.map((x) => [x.work_id, x.action, x.at]),
      ),
    ),
  ];
}
function render() {
  for (const n of document.querySelectorAll("nav button"))
    n.setAttribute("aria-pressed", String(n.dataset.tab === tab));
  let nodes =
    tab === "control"
      ? overview()
      : tab === "audit"
        ? audit()
        : tab === "transfer"
          ? [
              box("Move inventory", movement()),
              box("Recent transfers", workCards("transfer")),
            ]
          : [
              box(
                tab === "purchase" ? "New purchase order" : "New sales order",
                composer(tab),
              ),
              box("Work queue", workCards(tab)),
            ];
  view.replaceChildren(...nodes);
}
for (const n of document.querySelectorAll("nav button"))
  n.addEventListener("click", () => {
    if (data && !busy) {
      tab = n.dataset.tab;
      msg("");
      render();
    }
  });
refresh().catch((e) => msg(e.message, true));
