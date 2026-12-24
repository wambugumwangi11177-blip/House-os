/* House OS navigation and household views. Keep the original operational reports available. */
const oldHome = views.home;
pages.overview = [
  "Daily overview",
  "calendar-days",
  "Detailed household activity",
];
views.overview = oldHome;
pages.forecast = ["Forecast", "sparkles", "Stock, electricity and water"];
pages.automate[0] = "Automations";
pages.orders[0] = "Orders & Boda";
pages.meals[0] = "Kitchen";
const ownerMenu = {
  "Quick access": ["stock", "finance"],
  Plan: ["forecast", "orders", "meals", "recipes", "planner"],
  Household: ["chores", "team", "meters", "appliances", "automate", "work"],
  Records: [
    "overview",
    "quick",
    "inbox",
    "history",
    "budget",
    "bills",
    "mpesa",
    "steward",
  ],
  "Shopping & stock": ["route", "bodas", "log", "shelf", "capture", "risk"],
  "Settings & access": ["settings", "access", "alerts", "policy", "admin"],
};
function houseHeader(tab, role) {
  const keys = owner()
    ? ["home", "stock", "finance", "all"]
    : ["home", "inbox", canStock() ? "quick" : "work", "all"];
  const labels = owner()
    ? ["Ask", "Stock", "Money", "More"]
    : ["Today", "Tasks", canStock() ? "Log" : "Book", "More"];
  const active = keys.includes(tab) ? tab : "all";
  return `<header>${brand}<div class="tools"><button class="account" onclick="go('all')">${role} ⌄</button><button class="bell" aria-label="Notifications" onclick="go('inbox')">${icon("bell")}<span id="bellCount"></span></button></div></header><nav class="primary">${keys.map((k, i) => btn(k, icon(k === "all" ? "menu" : k === "home" && owner() ? "sparkles" : pages[k][1]) + labels[i], active === k ? "active" : "")).join("")}</nav>`;
}
allTools = function () {
  const allowedKeys = allowed();
  return (
    '<div class="between"><h1>More</h1><button onclick="themeToggle()">Light / dark</button></div><input type="search" placeholder="Find a tool" aria-label="Find a tool" oninput="filterTools(this.value)">' +
    Object.entries(ownerMenu)
      .map(([title, keys]) => {
        const list = keys.filter(
          (k) =>
            allowedKeys.includes(k) && (!owner() || title !== "Quick access"),
        );
        return list.length
          ? `<section class="toolset"><h3>${title}</h3><div class="rows">${list.map((k) => task(k, toolLabel(k)[0], toolLabel(k)[1])).join("")}</div></section>`
          : "";
      })
      .join("") +
    '<div id="indexBook"></div><button class="logout" onclick="reviewExit(this)">Sign out</button>'
  );
};
function filterTools(value) {
  for (const group of document.querySelectorAll(".toolset")) {
    const list = [...group.querySelectorAll("button")];
    for (const b of list)
      b.hidden = !b.textContent
        .toLowerCase()
        .includes(value.trim().toLowerCase());
    group.hidden = list.every((b) => b.hidden);
  }
  $("#indexBook").hidden = !!value;
}
function sheetDialog(title, content) {
  const dialog = document.createElement("dialog");
  dialog.className = "living";
  dialog.setAttribute("aria-label", title);
  dialog.innerHTML =
    '<div class="between"><h2>' +
    esc(title) +
    '</h2><button aria-label="Close" onclick="this.closest(\'dialog\').close()">×</button></div>' +
    content;
  document.body.append(dialog);
  dialog.onclose = () => dialog.remove();
  dialog.showModal();
  return dialog;
}
const questions = {
  Stock: [
    "What's running low?",
    "What could expire soon?",
    "What should I restock?",
    "How long will my stock last?",
    "What is at risk of running out?",
    "What can I cook before food expires?",
  ],
  Money: [
    "Which bills are due?",
    "How much have we spent?",
    "What is our budget?",
    "Which payments are overdue?",
    "Compare supplier prices",
    "How much have we spent on purchases?",
  ],
  Utilities: [
    "How much electricity are we using?",
    "How much water are we using?",
    "How long will my tokens last?",
  ],
  Kitchen: [
    "What can I cook for dinner?",
    "What meals can I prepare?",
    "What food is expiring soon?",
  ],
  Chores: [
    "Which chores are due?",
    "How is cleaning progressing?",
    "What tasks are done?",
  ],
  Planning: [
    "Give me my household briefing",
    "What's on my calendar?",
    "When are guests arriving?",
  ],
};
function browseQuestions() {
  const dialog = sheetDialog(
    "All questions",
    '<input type="search" placeholder="Search questions" aria-label="Search questions"><div class="chips"></div><div class="between">Show per page<select aria-label="Show per page"><option>5</option><option>10</option><option>20</option></select></div><div class="matches"></div><div class="between pagination"></div>',
  );
  const find = (s) => dialog.querySelector(s);
  let topic = "All",
    page = 0;
  function draw() {
    const size = Number(find("select").value);
    const rows = (
      topic === "All" ? Object.values(questions).flat() : questions[topic]
    ).filter((q) =>
      q.toLowerCase().includes(find("input").value.trim().toLowerCase()),
    );
    find(".chips").innerHTML = ["All", ...Object.keys(questions)]
      .map(
        (k) =>
          '<button class="' +
          (k === topic ? "pri" : "") +
          '">' +
          k +
          "</button>",
      )
      .join("");
    find(".chips").onclick = (e) => {
      if (e.target.tagName === "BUTTON") {
        topic = e.target.textContent;
        reset();
      }
    };
    const start = page * size;
    find(".matches").innerHTML =
      rows
        .slice(start, start + size)
        .map((q) => "<button>" + esc(q) + "</button>")
        .join("") || message("No matches. Try a different topic or search.");
    find(".matches").onclick = (e) => {
      if (e.target.tagName === "BUTTON" && fillAsk(e.target.textContent)) {
        dialog.close();
        $("#q").focus();
      }
    };
    find(".pagination").innerHTML =
      `<button ${page ? "" : "disabled"}>Previous</button> ${rows.length ? start + 1 : 0}–${Math.min(start + size, rows.length)} of ${rows.length} <button ${start + size >= rows.length ? "disabled" : ""}>Next</button>`;
    find(".pagination").onclick = (e) => {
      if (e.target.tagName === "BUTTON") {
        page += e.target.textContent === "Next" ? 1 : -1;
        draw();
      }
    };
  }
  function reset() {
    page = 0;
    draw();
  }
  find("input").oninput = reset;
  find("select").onchange = reset;
  draw();
}
function fillAsk(q) {
  const input = $("#q");
  if (
    input.value.trim() &&
    input.value !== q &&
    !confirm("Replace your current question?")
  )
    return false;
  input.value = q;
  input.focus();
  return true;
}
views.home = async () => {
  if (!owner()) return oldHome();
  const target = $("#v");
  target.innerHTML = `<section class="askHero"><div class="dateline">${new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", timeZone: "Africa/Nairobi" })}</div><h1>Ask <em>OS</em></h1>
<form id="composer"><input id="q" required maxlength="500" autocomplete="off" aria-label="Ask OS" placeholder="Ask about your home…"><button aria-label="Send question" class="pri">↑</button></form>
<div id="ans" aria-live="polite"></div><div class="chips"><button>What’s low?</button><button>What’s due?</button><button>All questions ›</button></div><div id="cloudChoice"></div><div id="deviceOption"></div></section><div id="daily">Checking your household…</div>`;
  const form = $("#composer");
  form.onsubmit = async (e) => {
    e.preventDefault();
    const b = form.querySelector("button");
    if (b.disabled || !$("#q").value.trim()) return;
    b.disabled = true;
    await askQ();
    b.disabled = false;
    if (
      target.isConnected &&
      /stock|buy|low|shop|order/i.test(form.querySelector("input").value)
    )
      $("#ans").insertAdjacentHTML(
        "beforeend",
        way(
          "orders",
          "Review shopping list",
          "Check items and quantities before approval",
        ),
      );
  };
  target
    .querySelectorAll(".chips button")
    .forEach(
      (b, i) =>
        (b.onclick = i === 2 ? browseQuestions : () => fillAsk(b.textContent)),
    );
  const [p, items, utils, status, w] = await Promise.all([
    snapshot(),
    api("/items"),
    api("/utilities"),
    plus("status"),
    api("/work"),
  ]);
  if (!target.isConnected) return;
  if (status.cloud)
    $("#cloudChoice").innerHTML =
      '<label><input type="checkbox" id="cloud"> Use cloud AI for this question. Shares your question, stock, recipes, bills and usage with OpenRouter and its provider.</label>';
  showDeviceOption();
  const ideas = [];
  const soon = p.d.expiring.find((x) => !x.expired);
  if (soon)
    ideas.push([
      "meals",
      "Use " + soon.name + " first",
      soon.qty +
        " " +
        soon.unit +
        " expires " +
        displayDay(soon.expiry_date) +
        ". Check your meal plan.",
    ]);
  const next = sortedStock(items).find(
    (x) => x.name !== soon?.name && x.qty > 0 && x.days_left != null,
  );
  if (next)
    ideas.push([
      "forecast",
      "Plan ahead for " + next.name,
      num(next.qty) +
        " " +
        next.unit +
        " left at " +
        num(next.burn_per_day) +
        " " +
        next.unit +
        " per day. " +
        coverText(next) +
        ".",
    ]);
  for (const k of ["electricity", "water"]) {
    const u = utils[k];
    if (u.daily > 0)
      ideas.push([
        "meters",
        k === "water" ? "Check water use" : "Plan your next top-up",
        num(u.daily * 7) +
          " " +
          u.unit +
          " expected this week based on " +
          num(u.daily) +
          " " +
          u.unit +
          " per day.",
      ]);
  }
  if (!ideas.length)
    ideas.push([
      "stock",
      "Start with your essentials",
      "Add the items you buy often to get shortage predictions.",
    ]);
  const pending = inboxItems(w, p.orders).work.length;
  if (pending)
    p.list.unshift(
      task("inbox", "Review household updates", count(pending, "submission")),
    );
  const total = p.list.length;
  const first = p.orders.find(
    (o) => o.kind === "order" && o.status === "draft",
  );
  if (first) {
    const index = p.list.findIndex((s) =>
      s.includes("Order #" + first.id + "<"),
    );
    if (index >= 0) p.list.splice(index, 1);
    p.list.unshift(
      task(
        "orders",
        "Review shopping list",
        first.payload.lines
          .slice(0, 3)
          .map((l) => l.name + " · " + l.qty + " " + l.unit)
          .join(", "),
      ),
    );
  }

  $("#bellCount").textContent = total || "";
  $("#daily").innerHTML =
    `<div class="between"><h2>Ideas for you</h2>${ideas.length > 1 ? '<button class="link" onclick="nextIdea()">Next idea →</button>' : ""}<button class="link" onclick="go('forecast')">Forecast ›</button></div><div class="ideas" tabindex="0" aria-label="Household ideas">${ideas.map((x) => task(...x)).join("")}</div>
<div class="between"><h2>Suggestions & alerts</h2>${btn("orders", "Orders ›", "link")}</div><div class="rows">${p.list.join("") || message("Nothing needs attention right now.")}</div><div class="chips">${btn("quick", "+ Quick log")}${btn("overview", "Daily overview")}${btn("meals", "Kitchen")}</div>`;
};
const advancedForecast = views.forecast;
pages.analysis = [
  "Forecast accuracy",
  "sparkles",
  "Historical results and simulations",
];
views.analysis = advancedForecast;
let livingStock = [];
function itemDetails(id) {
  const x = livingStock.find((i) => i.id === id);
  if (!x) return;
  const d = sheetDialog(
    x.name,
    line("Remaining", num(x.qty) + " " + x.unit) +
      line("Minimum", num(x.par_level) + " " + x.unit) +
      line(
        "Daily use",
        x.burn_per_day ? num(x.burn_per_day) + " " + x.unit : "No logs",
      ) +
      message(coverText(x)) +
      "<div id=packState></div>" +
      (x.expiry_date ? line("Expiry", displayDay(x.expiry_date)) : "") +
      `<button class="pri" onclick="logItem(${id})">Log use or restock</button>` +
      (owner()
        ? way("forecast", "Forecast", "Check expected use") +
          way("orders", "Shopping list", "Check the draft") +
          way("history", "History", "Review stock movements")
        : ""),
  );
  if (owner()) {
    const area = d.querySelector("#packState");
    area.insertAdjacentHTML(
      "afterend",
      "<details><summary>Change stock minimum</summary>" +
        field(
          "minimum",
          "Minimum in " + x.unit,
          "number",
          x.par_level,
          'min="0" step="any" required',
        ) +
        '<button class="pri" id="setMinimum">Update minimum</button></details>',
    );
    d.querySelector("#setMinimum").onclick = async () => {
      const input = d.querySelector("[name=minimum]");
      if (!input.reportValidity()) return;
      try {
        await api("/items/" + id, "PATCH", { par_level: +input.value });
        d.close();
        render();
      } catch (e) {
        alert(e.message);
      }
    };
  }
  packControls(d, id, x);
}
views.forecast = async () => {
  const target = $("#v");
  const [items, u] = await Promise.all([api("/items"), api("/utilities")]);
  if (!target.isConnected) return;
  function show(days) {
    const due = sortedStock(
      items.filter(
        (i) => i.qty === 0 || (i.days_left != null && i.days_left <= days),
      ),
    );
    const utilities = ["electricity", "water"]
      .map((k) => {
        const x = u[k],
          scale = k === "water" ? 1000 : 1,
          unit = k === "water" ? " L" : " kWh";
        if (x.daily == null)
          return jump(
            "openMeter('" + k + "')",
            utilityNames[k],
            "Add comparable readings",
          );
        const use = x.daily * days;
        return panel(
          utilityNames[k],
          line("Expected", num(use * scale) + unit) +
            line("Daily average", num(x.daily * scale) + unit) +
            (x.remaining != null
              ? line("Remaining", num(x.remaining * scale) + unit) +
                line(
                  "Projected shortfall",
                  num(Math.max(0, use - x.remaining) * scale) + unit,
                )
              : "") +
            (x.cover != null
              ? message("About " + x.cover + " days left")
              : "") +
            jump(
              "openMeter('" + k + "')",
              "View readings",
              "Check recent usage",
            ),
        );
      })
      .join("");
    target.innerHTML =
      '<div class="chips">' +
      [7, 14, 30]
        .map(
          (n) =>
            '<button data-days="' +
            n +
            '" class="' +
            (days === n ? "pri" : "") +
            '">' +
            n +
            " days</button>",
        )
        .join("") +
      "</div>" +
      panel(
        "Stock",
        message(count(due.length, "item") + " at risk in " + days + " days") +
          due
            .map((i) =>
              way(
                "stock",
                i.name,
                coverText(i) + " · " + num(i.qty) + " " + i.unit + " left",
              ),
            )
            .join("") +
          message(
            "A missing date means there is too little recorded use to predict when an item will run out.",
          ) +
          uncertainStock(items) + btn("stock", "See all stock"),
      ) +
      utilities +
      '<details class="event"><summary>How we estimated this</summary>' +
      message(
        "Recent logged use per day × " +
          days +
          " days. Stock uses up to 14 days of logs. Utilities use comparable meter readings. Future deliveries, guests and expiry can change these estimates.",
      ) +
      btn("analysis", "Accuracy & simulations") +
      "</details>";
    target
      .querySelectorAll("[data-days]")
      .forEach((b) => (b.onclick = () => show(+b.dataset.days)));
  }
  show(7);
};
const receiveOrders = views.orders;
views.orders = async () => {
  if (!owner()) return receiveOrders();
  const v = $("#v");
  const [ds, items, { saved, past }, calling] = await Promise.all([
    api("/drafts"),
    api("/items"),
    api("/shopping"),
    plus("status").catch(() => ({})),
  ]);
  if (!v.isConnected) return;
  window.DR = Object.fromEntries(ds.map((d) => [d.id, d]));
  const draft = ds.find((d) => d.kind === "order" && d.status === "draft");
  const show = (which) => {
    const filtered = ds.filter((d) => d.status === which);
    v.innerHTML =
      '<div class="chips">' +
      Object.entries({ draft: "Drafts", approved: "Active", past: "Past" })
        .map(
          ([k, t]) =>
            `<button data-status="${k}" class="${k === which ? "pri" : ""}">${t}</button>`,
        )
        .join("") +
      "</div>" +
      (which === "draft"
        ? '<div class="btns"><button class="pri" id="editList">' +
          (draft ? "Edit list & choose shop" : "+ Start a shopping list") +
          "</button>" +
          (draft?.source === "user"
            ? message("Your edited list is kept when stock changes.")
            : '<button id="suggestOrder">Suggest from stock</button>') +
          "</div>"
        : "") +
      (which === "past"
        ? past
            .map((d) =>
              block("Order #" + d.id, "<pre>" + esc(d.text) + "</pre>"),
            )
            .join("") || message("No received orders yet.")
        : filtered
            .map((d) => {
              if (d.kind !== "order") return card(d);
              const info = d.payload;
              return (
                (which === "draft"
                  ? '<details class="event"><summary>Why these items?</summary>' +
                    info.lines
                      .map((l) => {
                        const i = items.find((x) => x.id === l.item_id);
                        return line(
                          l.name,
                          (l.reason || l.source || "Planned") +
                            (i
                              ? " · " +
                                num(i.qty) +
                                " " +
                                i.unit +
                                " left · minimum " +
                                num(i.par_level)
                              : ""),
                        );
                      })
                      .join("") +
                    "</details>"
                  : "") +
                (info.fare != null
                  ? message(
                      "Rider quote " +
                        money(info.fare) +
                        " · " +
                        (info.method === "mpesa"
                          ? "M-Pesa before departure"
                          : "Cash at delivery") +
                        " · separate from goods",
                    )
                  : "") +
                card(d, !!calling.dispatch)
              );
            })
            .join("") || message("No orders here yet.")) +
      message(
        "Pay the supermarket directly. Delivery is paid separately. No payments are collected here.",
      ) +
      (!S.demo && !S.code && !calling.dispatch ? message("Automatic calls unavailable. Choose self-shopping to approve the list, then phone a saved rider yourself. Manual calls do not update trip status.") : "") +
      btn("route", "Plan stops") +
      (allowed().includes("bodas") ? btn("bodas", "Saved riders") : "");
    v.querySelectorAll("[data-status]").forEach(
      (b) => (b.onclick = () => show(b.dataset.status)),
    );
    if ($("#editList"))
      $("#editList").onclick = () => editBasket(draft, items, saved);
    if ($("#suggestOrder"))
      $("#suggestOrder").onclick = async (e) => {
        e.target.disabled = true;
        try {
          const d = await api("/drafts/refresh", "POST");
          if (d) render();
          else alert("Nothing needs restocking at current levels.");
        } catch (err) {
          alert(err.message);
        } finally {
          e.target.disabled = false;
        }
      };
  };
  show(
    ds.some((d) => d.status === "draft")
      ? "draft"
      : ds.length
        ? "approved"
        : "draft",
  );
};
function editBasket(d, items, saved) {
  const p = d?.payload || {};
  const dlg = sheetDialog(
    "Review shopping list",
    `<form><label>Supermarket<input name="shop" list="shops" maxlength="70" value="${esc(p.shop ?? saved["pick:shop"])}" placeholder="Choose or type a shop"></label><datalist id="shops"><option>Naivas</option><option>Quickmart</option><option>FoodPlus</option></datalist>
<datalist id="catalog">${items.map((i) => option(i.name, i.name + " · " + i.unit)).join("")}</datalist><div id="basketRows"></div><button type="button" id="addRow">+ Add any item</button>
<p>New items are added to Stock with a zero balance. Confirm prices and replacements with the shop.</p>
<label><input type="checkbox" name="remember"> Save this shop and these brand choices</label>
<details><summary>Boda stops & payment plan</summary>
<label>Stops in order<textarea name="stops" maxlength="200" placeholder="School · collect uniform">${esc(p.stops)}</textarea></label>
${field("fare", "Agreed ride fee (KSh)", "number", p.fare ?? "", 'min="0" step="0.01"')}
<label>Pay the rider<select name="method"><option value="cash">Cash on delivery</option><option value="mpesa">M-Pesa before departure</option></select></label>
${message("Pay for goods directly at checkout. This plan does not send money or contact a rider.")}</details>
<p class="bad" role="alert"></p><button class="pri" type="submit">Save for review</button></form>`,
  );
  const form = dlg.querySelector("form");
  form.elements.method.value = p.method || "cash";
  function add(l = {}) {
    const row = document.createElement("div");
    row.className = "basketLine";
    row.innerHTML =
      field(
        "product",
        "Item",
        "text",
        l.name || "",
        'required maxlength="100" list="catalog"',
      ) +
      '<div class="pair">' +
      field(
        "amount",
        "Quantity",
        "number",
        l.qty ?? 1,
        'required min=".0001" step=".0001"',
      ) +
      field(
        "unit",
        "Unit",
        "text",
        l.unit || "pcs",
        'required maxlength="20"',
      ) +
      "</div>" +
      field(
        "brand",
        "Preferred brand",
        "text",
        l.brand ?? saved["pick:" + l.item_id] ?? "",
        'maxlength="70"',
      ) +
      '<button type="button" class="link">Remove</button>';
    row.querySelector("button").onclick = () => row.remove();
    row.querySelector("[name=product]").onchange = (e) => {
      const i = items.find(
        (x) => x.name.toLowerCase() === e.target.value.trim().toLowerCase(),
      );
      row.querySelector("[name=unit]").value = i?.unit || "pcs";
      row.querySelector("[name=brand]").value = saved["pick:" + i?.id] || "";
    };
    dlg.querySelector("#basketRows").append(row);
  }
  for (const l of p.lines || [{}]) add(l);
  dlg.querySelector("#addRow").onclick = () => add();
  form.onsubmit = async (e) => {
    e.preventDefault();
    const b = form.querySelector("[type=submit]");
    b.disabled = true;
    try {
      const data = new FormData(form);
      const lines = [...form.querySelectorAll(".basketLine")].map((row) => {
        const value = (k) => row.querySelector("[name=" + k + "]").value.trim();
        return {
          name: value("product"),
          unit: value("unit"),
          qty: +value("amount"),
          brand: value("brand"),
        };
      });
      if (!lines.length) throw Error("Add at least one item.");
      await api("/shopping", "POST", {
        draft_id: d?.id,
        original: d?.payload,
        lines,
        shop: data.get("shop"),
        stops: data.get("stops"),
        fare: data.get("fare") ? +data.get("fare") : null,
        method: data.get("method"),
        remember: data.has("remember"),
      });
      dlg.close();
      render();
    } catch (err) {
      form.querySelector("[role=alert]").textContent = err.message;
    } finally {
      b.disabled = false;
    }
  };
}
async function packControls(d, id, x) {
  const panel = d.querySelector("#packState");
  const url = "/tools/packs/" + id;
  try {
    const p = await api(url);
    if (!d.open) return;
    panel.innerHTML =
      "<h3>Package check</h3>" +
      message(
        "Track one open pack at a time. Log usage separately to update stock.",
      ) +
      (p.last_days != null ? line("Last pack", p.last_days + " days") : "") +
      (p.opened
        ? line("Opened " + displayDay(p.opened), p.size + " " + x.unit) +
          '<button data-event="checked">Still using</button> <button data-event="finished">Finished</button>'
        : field(
            "packSize",
            "Size in " + x.unit,
            "number",
            "",
            'min="0.0001" step="any" required',
          ) + '<button data-event="opened">Mark opened</button>');
    const key = nonce();
    panel.querySelectorAll("button").forEach(
      (btn) =>
        (btn.onclick = async () => {
          const size = panel.querySelector("input");
          if (size && !size.reportValidity()) return;
          btn.disabled = true;
          try {
            await api(url, "POST", {
              action: btn.dataset.event,
              key,
              size: size ? +size.value : null,
            });
            panel.innerHTML = message("Recorded. Stock quantity unchanged.");
          } catch (err) {
            btn.disabled = false;
            alert(err.message);
          }
        }),
    );
  } catch (e) {
    panel.textContent = e.message;
  }
}
const priorInbox = views.inbox;
views.inbox = async () => {
  await priorInbox();
  if (!owner()) return;
  const v = $("#v"),
    p = await snapshot();
  if (v.isConnected)
    v.insertAdjacentHTML(
      "afterbegin",
      panel(
        "Household alerts",
        p.list.join("") || message("No active alerts."),
      ),
    );
};
const priorAutomation = views.automate;
views.automate = async () => {
  await priorAutomation();
  if (owner())
    $("#v").insertAdjacentHTML(
      "afterbegin",
      way(
        "policy",
        "Rules & approvals",
        "Review spending limits and household rules",
      ) + way("stock", "Stock thresholds", "Set the minimum for each item"),
    );
};

function nextIdea() {
  const el = $(".ideas");
  const next = el.scrollLeft + el.clientWidth;
  el.scrollTo({
    left: next >= el.scrollWidth - 2 ? 0 : next,
    behavior: "smooth",
  });
}


async function reviewExit(button) {
  if (S.demo) return logout();
  button.disabled = true;
  try {
    await restoreOffline();
    if (!button.isConnected) return;
    if (!pendingRecords.size) return logout();
    const dialog = sheetDialog("Unsent records",
      message(count(pendingRecords.size, "record") + " still on this device. Signing out deletes unsent work.") +
      '<button class="pri">Review unsent work</button><button>Delete unsent work and sign out</button>');
    dialog.querySelector(".pri").onclick = () => {
      dialog.close();
      $("#pending").scrollIntoView({block:"center"});
    };
    dialog.querySelector("button:last-child:not([aria-label])").onclick = () => {
      if (confirm("Permanently discard unsent records and sign out?")) {
        dialog.close();
        logout();
      }
    };
  } catch {
    alert("Could not check unsent work. Check device storage and try again.");
  } finally { button.disabled = false; }
}

function stockReview(items) {
  const focus = sortedStock(items.filter(i => i.low || (i.days_left != null && i.days_left <= 3)));
  if (!focus.length) return "";
  return '<details class="event"><summary>Daily check-in · ' + focus.length + ' to check</summary>' +
    message("Check only what looks low. Skip anything you haven’t checked. Opening this list changes nothing.") +
    focus.map(i => jump("itemDetails(" + i.id + ")", i.name,
      num(i.qty) + " " + i.unit + " left · " + (i.low ? "At or below minimum" : coverText(i)))).join("") +
    "</details>";
}

function uncertainStock(items) {
  const missing = items.filter(i => i.days_left == null && i.qty > 0);
  if (!missing.length) return "";
  return '<details class="event"><summary>Too little history · ' + missing.length + '</summary>' +
    missing.map(i => jump("logItem(" + i.id + ")", i.name,
      num(i.qty) + " " + i.unit + " left · Log actual use")).join("") +
    "</details>";
}
