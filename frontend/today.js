Object.assign(pages, {
  meters: [
    "Water & electricity",
    "receipt-text",
    "Readings, tokens, bills & usage",
  ],
  forecast: ["Forecasts", "sparkles", "Stock, utility use & spending outlook"],
  finance: ["Money", "wallet", "Recorded costs and upcoming bills"],
  quick: ["Quick log", "plus", "Choose what to record"],
});
pages.home[0] = "Today";
pages.work[0] = "Household book";
pages.recipes[0] = "Family recipes";
const groups = {
  Workspace: ["home", "inbox", "quick", "forecast", "steward", "ask"],
  Household: [
    "meters",
    "stock",
    "orders",
    "meals",
    "recipes",
    "chores",
    "finance",
    "bills",
    "work",
    "team",
    "automate",
    "appliances",
  ],
  Planning: [
    "planner",
    "budget",
    "mpesa",
    "log",
    "shelf",
    "capture",
    "risk",
    "route",
    "history",
    "bodas",
  ],
  Account: ["alerts", "policy", "settings", "access", "admin"],
};
function toolLabel(k) {
  if (!owner()) {
    const staff = {
      orders: ["Receive delivery", "Check quantities against approved orders"],
      automate: ["Attendance", "Clock in or out and check your hours"],
      inbox: ["Inbox", "My assignments and submissions"],
      work: ["Household book", "Shared records and my work"],
      meals: ["Meals", "Meals for the household"],
    };
    if (staff[k]) return staff[k];
  }
  return [pages[k][0], pages[k][2]];
}
function sidebar(tab) {
  const permitted = allowed();
  return Object.entries(groups)
    .map(([title, ks]) => {
      const list = ks.filter((k) => permitted.includes(k));
      return list.length
        ? '<span class="cap">' +
            title +
            "</span>" +
            list
              .map((k) =>
                btn(k, icon(pages[k][1]) + toolLabel(k)[0], tab === k ? "on" : ""),
              )
              .join("")
        : "";
    })
    .join("");
}
function dock(tab) {
  const keys = owner()
    ? ["home", "inbox", "quick", "forecast", "all"]
    : S.role === "chef"
      ? ["home", "meals", "quick", "recipes", "all"]
      : canStock()
        ? ["home", "stock", "quick", "inbox", "all"]
        : ["home", "work", "inbox", "all"];
  return keys
    .map((k) =>
      btn(
        k,
        icon(k === "all" ? "menu" : pages[k][1]) +
          ({
            home: "Today",
            inbox: "Inbox",
            quick: "Log",
            forecast: "Outlook",
            all: "More",
            work: "Book",
            recipes: "Recipes",
          }[k] || pages[k]?.[0]),
        (k === tab ? "on " : "") + (k === "quick" ? "adddock" : ""),
      ),
    )
    .join("");
}
function allTools() {
  return (
    '<div class="between"><h1>All tools</h1><button onclick="themeToggle()">Change theme</button></div>' +
    searchField +
    Object.entries(groups)
      .map(([title, ks]) => {
        const list = ks.filter((k) => allowed().includes(k) && k !== "home");
        return list.length
          ? '<section class="toolgroup"><h3>' +
              title +
              '</h3><div class="workgrid">' +
              list
                .map((k) =>
                  btn(
                    k,
                    badge(k) +
                      "<span>" +
                      toolLabel(k)[0] +
                      "<small>" +
                      toolLabel(k)[1] +
                      "</small></span>",
                    "searchable toolbutton",
                  ),
                )
                .join("") +
              "</div></section>"
          : "";
      })
      .join("") +
    '<div id="indexBook"></div>'
  );
}
function themeToggle() {
  const dark = !document.documentElement.classList.contains("night");
  applyHouseTheme(dark);
  localStorage.setItem("houseTheme", dark ? "night" : "light");
}
const jump = (fn, title, desc, klass = "") =>
  `<button class="jump ${klass}" onclick="${fn}"><span>${esc(title)}<small>${esc(desc)}</small></span>${icon("chevron-right")}</button>`;
const toRecord = (k, title, desc) => jump("openWork('" + k + "')", title, desc);
const way = (k, title, desc) => jump("go('" + k + "')", title, desc);
const panel = (t, content, action = "") =>
  `<section class="panel"><div class="between"><h2>${esc(t)}</h2>${action}</div>${content}</section>`;
const displayDay = (s) =>
  s
    ? new Date(s.slice(0, 10) + "T12:00:00").toLocaleDateString("en-GB", {
        weekday: "short",
        day: "numeric",
        month: "short",
      })
    : "";
function stockGroup(x) {
  return x.category === "food"
    ? "Kitchen"
    : ["soap", "supplies"].includes(x.category)
      ? "Cleaning"
      : "Other";
}
function coverText(x) {
  return x.qty <= 0
    ? "Out of stock"
    : x.days_left == null
      ? "No use history"
      : x.days_left < 1 && x.burn_per_day > 0
        ? "About " +
          Math.max(1, Math.round((24 * x.qty) / x.burn_per_day)) +
          " h left"
        : num(x.days_left) + " days left";
}
const sortedStock = (items) =>
  items.slice().sort((a, b) => (a.days_left ?? 1e6) - (b.days_left ?? 1e6));
const sectionNow = {
  Kitchen: "Kitchen",
  Cleaning: "Washing & cleaning",
  Other: "Other stock",
};
let stockFocus = "All";
function filterStock(k) {
  stockFocus = k;
  go("stock");
}
function groupedStock(items) {
  const modes = {category:"Category",room:"Room",level:"Stock level",custom:"My groups"};
  const mode = stockFocus === "All" ? stockPref("layout") || "category" : "category";
  const groups = new Map();
  for (const i of items) {
    const k = stockGroup(i);
    if (stockFocus !== "All" && k !== stockFocus) continue;
    const title = mode === "room" ? i.location || "No room" :
      mode === "level" ? (i.qty <= 0 ? "Out of stock" : i.low ? "Low" : "Above minimum") :
      mode === "custom" ? stockPref("item-" + i.id) || "Ungrouped" : sectionNow[k];
    if (!groups.has(title)) groups.set(title, []);
    groups.get(title).push(i);
  }
  return (
    '<label class="stockLayout">Group by<select onchange="stockPref(&quot;layout&quot;,this.value);filterStock(&quot;All&quot;)">' +
    Object.entries(modes).map(([v,t])=>`<option value="${v}" ${mode===v?"selected":""}>${t}</option>`).join("") + '</select></label>' +
    (mode === "category" ? tabs({All:"All", ...sectionNow},stockFocus,"filterStock") : "") +
    (mode === "custom" ? message("Open an item to set its group on this device.") : "") +
    searchField +
    [...groups].map(([title,entries]) => {
        const rows = sortedStock(entries);
        return (
          "<h3>" +
          esc(title) +
          " · " +
          rows.length +
          "</h3>" +
          (rows
            .map(
              (
                i,
              ) => `<div class="inventory searchable"><div><button class="itemLink" onclick="${owner() ? "stockPage" : "itemDetails"}(${i.id})">${esc(i.name)} ›</button><small>${esc(i.location || i.category)} · minimum ${i.par_level} ${esc(i.unit)}</small></div><div><b>${num(i.qty)} ${esc(i.unit)}</b><small class="${i.low ? "bad" : ""}">${i.low ? "Low · " : ""}${coverText(i)}</small></div>
 <button onclick="logItem(${i.id})">Log</button>${i.batches.length ? "<small>" + i.batches.map((x) => num(x.qty) + " expires " + esc(x.expiry_date)).join(" · ") + "</small>" : ""}</div>`,
            )
            .join("") || empty)
        );
      })
      .join("")
  );
}
let loggingId = 0;
function logItem(id) {
  loggingId = id;
  go("log");
}
views.quick = async () => {
  $("#v").innerHTML =
    (owner()
      ? panel(
          "Household",
          jump(
            "openMeter('electricity')",
            "Electricity",
            "Paste a token message or enter meter units",
          ) +
            jump(
              "openMeter('water')",
              "Water",
              "Log a meter reading or record a payment",
            ) +
            way(
              "mpesa",
              "Match a receipt",
              "Apply an existing payment to a bill",
            ),
        )
      : "") +
    panel(
      "Supplies & meals",
      way(
        "log",
        "Used, restocked or wasted",
        "Kitchen, soap and cleaning supplies",
      ) +
        way(
          "recipes",
          "Cook from a family recipe",
          "Scale portions and confirm stock use",
        ) +
        (owner()
          ? way(
              "capture",
              "Shopping receipt",
              "Read the image and verify totals",
            ) + way("shelf", "Count shelf items", "Photo or barcode")
          : ""),
    ) +
    (owner()
      ? panel("Manage the household",
          way("inbox", "Review requests", "Decide on spending and claims") +
          toRecord("tasks", "Assign work", "Choose a person and due date") +
          way("automate", "Team attendance", "Review hours and routines"))
      : panel("My shift",
          way("orders", "Receive delivery", "Check approved orders on arrival") +
          toRecord("handover", "Leave a handover", "Pass on a note") +
          toRecord("incidents", "Report an issue", "Include a photo or note") +
          toRecord("claims", "Record an expense", "Submit a claim with its receipt") +
          way("automate", "Attendance", "Clock in or out")));
};
function staffStart(w, pack, ms, attendance) {
  const { work: a, shopping } = inboxItems(w, pack?.orders || []);
  const shift = a.find((x) => x.kind === "shifts" && x.due === td());
  const meal = ms.find((x) => x.meal === "dinner") || ms[0];
  const cooking = S.role === "chef" && meal;
  const current = attendance.find((x) => x.me && !x.end);
  const title =
    {
      helper: "My shift",
      chef: "My kitchen",
      manager: "Team overview",
      driver: "My trips",
      family: "Family today",
      gardener: "Garden tasks",
      keeper: "Stores & deliveries",
      nanny: "Care schedule",
      contractor: "Service visits",
      guest: "Your stay",
    }[S.role] || "My day";
  const hero = `<div class="hero"><span class="cap">${esc(w.me)} · ${esc(S.role)}</span><h1>${title}</h1><p>${cooking ? esc(meal.name) + " · " + meal.servings + " servings" : shift ? esc(shift.title) + " · " + esc(shift.data.start) + " – " + esc(shift.data.end) : count(a.length, "assignment")}</p>${cooking ? `<button class="pri" onclick="showDish(${meal.recipe_id})">Prepare dinner →</button>` : S.role === "guest" ? '<button onclick="openWork(&quot;requests&quot;)">Send a request</button>' : `<button class="pri" onclick="clockAction('${current ? "out" : "in"}',this)">Clock ${current ? "out" : "in"}</button>`}</div>`;
  const links = Object.keys(w.modules)
    .filter((k) => !["tasks", "shifts"].includes(k))
    .map(
      (k) =>
        `<button onclick="openWork('${k}')">${esc(w.modules[k][0])}</button>`,
    )
    .join("");
  return (
    hero +
    '<div class="metrics staff">' +
    metric("inbox", "Inbox", a.length + shopping.length, "Needs your action", "gold") +
    (pack && shopping.length
      ? metric(
          "orders",
          "Receive delivery",
          shopping.length,
          "Approved orders",
          "blue",
        )
      : metric(
          "work",
          "Household book",
          w.entries.length,
          "Available to you",
          "blue",
        )) +
    "</div>" +
    '<div class="panels">' +
    panel(
      "My work",
      a
        .slice(0, 5)
        .map((e) => entryCard(e, w))
        .join("") || message("No outstanding assignments."),
      btn("inbox", "View all", "link"),
    ) +
    "<div>" +
    (pack
      ? panel(
          "Daily chores",
          pack.chores
            .map((c) => way("chores", c.name, c.done ? "Done" : "To do"))
            .join("") || empty,
        ) +
        panel(
          "Supplies",
          way(
            "stock",
            pack.d.low.length + " below minimum",
            pack.d.low.map((x) => x.name).join(", "),
          ) + way("meals", "Meals", ms.map((x) => x.name).join(" · ")),
        )
      : "") +
    panel("My tools", '<div class="tabs">' + links + "</div>") +
    "</div></div>"
  );
}
let boardKey = "",
  cardsNow = {};
function boardPrefs() {
  const keys = Object.keys(cardsNow);
  try {
    const pref = JSON.parse(localStorage.getItem(boardKey)) || {};
    return {
      list: [...new Set([...(pref.list || []), ...keys])].filter((k) =>
        keys.includes(k),
      ),
      hidden: pref.hidden || [],
    };
  } catch {
    return { list: keys, hidden: [] };
  }
}
function arrange(k, action) {
  const p = boardPrefs(),
    n = p.list.indexOf(k);
  if (action === "pin") {
    p.list.splice(n, 1);
    p.list.unshift(k);
  }
  if (action === "hide")
    p.hidden = p.hidden.includes(k)
      ? p.hidden.filter((x) => x !== k)
      : [...p.hidden, k];
  if (action === "reset") localStorage.removeItem(boardKey);
  else localStorage.setItem(boardKey, JSON.stringify(p));
  drawBoard();
}
function drawBoard() {
  const p = boardPrefs();
  $("#custom").innerHTML =
    p.list
      .map(
        (k) =>
          `<div class="between data"><b>${cardsNow[k][0]}</b><div><button class="link" onclick="arrange('${k}','pin')">Move first</button> <button onclick="arrange('${k}','hide')">${p.hidden.includes(k) ? "Show" : "Hide"}</button></div></div>`,
      )
      .join("") +
    '<button class="link" onclick="arrange(null,&quot;reset&quot;)">Restore default</button>';
  $("#dashboard").innerHTML = p.list
    .filter((k) => !p.hidden.includes(k))
    .map((k) => panel(...cardsNow[k]))
    .join("");
}
function guestPlan(people) {
  window.guestCount = people;
  go("planner");
}
views.home = async () => {
  const id = renderId;
  const [w, p, ms, items, utils, report, attendance, brief] = await Promise.all(
    [
      api("/work"),
      canStock() ? snapshot() : null,
      canStock() ? api("/meals?start=" + td() + "&days=1") : [],
      owner() ? api("/items") : [],
      owner() ? api("/utilities") : null,
      owner() ? api("/tools/report?days=30") : null,
      !owner() && S.role !== "guest" ? plus("hours") : [],
      owner() ? plus("briefing") : null,
    ],
  );
  if (id !== renderId) return;
  if (!owner()) {
    $("#v").innerHTML = staffStart(w, p, ms, attendance);
    return;
  }
  const { d, orders, chores } = p,
    b = d.budget,
    { shopping: drafts, work: pending } = inboxItems(w, orders),
    decisionCount = drafts.length + pending.length;
  const meal = ms.find((m) => m.meal === "dinner"),
    guest = w.entries.find((e) => e.kind === "guests" && e.data.until >= td()),
    stock = sortedStock(items),
    low = stock.filter((i) => i.low);
  const urgent = utils.electricity.cover != null && utils.electricity.cover < 1;
  const draft = drafts.find((x) => x.kind === "order"),
    first = stock.find((x) => x.days_left != null && x.days_left <= 2);
  const bill = d.bills_due.find((x) => x.overdue);
  const action = bill
    ? [
        "bills",
        bill.name + " is overdue · " + money(bill.amount),
        "Review bills",
      ]
    : urgent
      ? [
          "meters",
          "Electricity may run out today. Check the balance.",
          "Check electricity",
        ]
      : first
        ? [
            draft ? "orders" : "forecast",
            first.name + " · " + coverText(first),
            draft
              ? "Review " + money(draft.est_total) + " order"
              : "Check forecast",
          ]
        : decisionCount
          ? ["inbox", decisionCount + " decisions are waiting.", "Open inbox"]
          : !items.length
            ? [
                "stock",
                "Start with kitchen and washing supplies.",
                "Add first item",
              ]
            : [
                "forecast",
                "See what the next seven days may bring.",
                "Open forecasts",
              ];
  const greeting =
    +localMinute().slice(11, 13) < 12
      ? "Good morning"
      : +localMinute().slice(11, 13) < 17
        ? "Good afternoon"
        : "Good evening";
  const head = `<div class="hero"><span class="cap">${esc(S.label)} · ${esc(report.mode)}</span><h1>${greeting}${w.me === "Owner" ? "" : ", " + esc(w.me)}.</h1><p>${esc(action[1])}${guest ? " · " + guest.data.people + " guests, " + displayDay(guest.due) : ""}</p>${btn(action[0], esc(action[2]) + " →", "pri")}</div>
 <div class="metrics">${metric("inbox", "My inbox", decisionCount, "Needs your action", "gold")}${metric("stock", "Low stock", low.length + " / " + items.length, "Kitchen & cleaning", "")}${metric("chores", "Team chores", d.chores.done + " / " + d.chores.due, "Completed today", "blue")}${metric("bills", "Bills due", d.bills_due.length, money(d.bills_due.reduce((s, x) => s + x.amount, 0)) + " · next 7 days", "rose")}</div>`;
  const utilityCard = (k) =>
    `<button class="resource" onclick="openMeter('${k}')">${utilitySummary(utils[k])}</button>`;
  const budgetLeft =
    b.remaining == null
      ? "Set a weekly budget"
      : money(b.remaining) + " available";
  const notes = report.agents
    .slice(0, 4)
    .map(([t, desc, k]) =>
      jump(
        reportPages[k]
          ? "openReport('" + k + "')"
          : pages[k]
            ? "go('" + k + "')"
            : "openWork('" + k + "')",
        t,
        desc,
      ),
    )
    .join("");
  const groupBlock = (k) => {
    const rows = stock.filter((i) => stockGroup(i) === k);
    return [
      sectionNow[k],
      (rows
        .slice(0, 3)
        .map((i) =>
          jump(
            "logItem(" + i.id + ")",
            i.name + " · " + num(i.qty) + " " + i.unit,
            coverText(i) +
              (i.expiry_date ? " · expires " + displayDay(i.expiry_date) : ""),
          ),
        )
        .join("") || message("No tracked supplies yet.")) +
        `<button class="link" onclick="filterStock('${k}')">View ${rows.length} items →</button>`,
    ];
  };
  const people = w.entries.filter(
    (e) => e.kind === "tasks" && e.state === "open",
  );
  const deliveries = orders.filter((o) => o.status === "approved" && o.kind === "order");
  const suggestions = brief.notes
    .map(([title, reason, page]) =>
      page === "recipes" && brief.dish
        ? jump("showDish(" + brief.dish + ")", title, reason)
        : way(page, title, reason),
    )
    .join("");
  cardsNow = {
    guidance: [
      "Today's recommendations",
      suggestions ||
        message(
          "Add stock, readings or bills to get household recommendations.",
        ),
      btn("ask", "Ask Steward", "link"),
    ],
    decisions: [
      "Waiting for you",
      drafts
        .map((x) =>
          way(
            "orders",
            x.kind === "order"
              ? "Shopping · " + money(x.est_total)
              : "Recipe proposal",
            x.kind === "order"
              ? x.payload.lines.map((i) => i.name).join(", ")
              : x.payload.name,
          ),
        )
        .join("") +
        pending
          .map((e) =>
            toRecord(
              e.kind,
              e.title,
              e.actor +
                " · " +
                (e.data.amount != null
                  ? money(e.data.amount)
                  : displayDay(e.due)),
            ),
          )
          .join("") || message("Everything reviewed."),
      btn("inbox", "Inbox", "link"),
    ],
    money: [
      "Weekly stock budget",
      `<div class="bigvalue">${budgetLeft}</div>${b.weekly_budget ? `<progress max="${b.weekly_budget}" value="${Math.min(b.spent_7d, b.weekly_budget)}"></progress>` : ""}${line("Spent in 7 days", money(b.spent_7d))}${line("Shopping draft", money(b.open_order_estimate))}${b.remaining != null ? line("After this draft", b.unpriced_lines ? "Incomplete prices" : money(b.remaining - b.open_order_estimate)) : ""}${way("finance", "Last 30 days · " + money(report.total), "See household costs and trends")}`,
      btn("budget", "Budget", "link"),
    ],
    kitchen: groupBlock("Kitchen"),
    cleaning: groupBlock("Cleaning"),
    plan: [
      "Meals & guests",
      (meal
        ? jump(
            "showDish(" + meal.recipe_id + ")",
            meal.name,
            "Dinner · " + meal.servings + " servings",
          )
        : way("meals", "Plan dinner", "Choose meals for the week")) +
        (guest
          ? jump(
              "guestPlan(" +
                Math.min(500, (b.household_size || 1) + guest.data.people) +
                ")",
              guest.title,
              displayDay(guest.due) + " · preview a guest plan",
            )
          : toRecord("guests", "Guest visits", "Add upcoming visitors")) +
        way(
          "recipes",
          "Our family recipes",
          "Methods, variations and new ideas",
        ),
    ],
    next: [
      "Coming up",
      d.bills_due
        .map((x) =>
          way(
            "bills",
            x.name + " · " + money(x.amount),
            displayDay(x.next_due),
          ),
        )
        .join("") +
        report.events
          .filter((x) => !["tasks", "shifts"].includes(x[2]))
          .slice(0, 3)
          .map(([day, title, k]) => toRecord(k, title, displayDay(day)))
          .join("") || empty,
      `<button class="link" onclick="openReport('agenda')">Calendar</button>`,
    ],
    team: [
      "People & work",
      (deliveries.length ? way("orders", "Awaiting delivery",
        count(deliveries.length, "approved order") + " · awaiting receipt") : "") +
      way(
        "automate",
        "Attendance & routines",
        people.length + " open assignments",
      ) +
        people
          .slice(0, 3)
          .map((e) =>
            toRecord(
              "tasks",
              e.title,
              (e.assigned || "Unassigned") + " · " + displayDay(e.due),
            ),
          )
          .join("") +
        toRecord("handover", "Handovers", "Acknowledge outstanding notes"),
      btn("team", "Team", "link"),
    ],
    home: [
      "Property & vehicles",
      jump(
        "openReport('rooms')",
        "Room inventory",
        Object.keys(report.rooms).length + " locations",
      ) +
        way(
          "appliances",
          "Appliances",
          d.appliance_alerts.length + " reminders",
        ) +
        toRecord(
          "vehicles",
          "Vehicle log",
          "Distance, fuel and service dates",
        ) +
        toRecord("contacts", "Emergency contacts", "Household directory"),
    ],
    steward: [
      "Steward briefing",
      notes || message("More insights will appear as you log activity."),
      btn("ask", "Ask", "link"),
    ],
    activity: [
      "Recent activity",
      report.timeline
        .slice(0, 4)
        .map(([ts, who, a, t]) => line((t || a) + " · " + who, localTime(ts)))
        .join("") || empty,
      `<button class="link" onclick="openReport('timeline')">History</button>`,
    ],
  };
  boardKey = "layout-v2-" + (S.demo ? "sample" : S.code || "original");
  $("#v").innerHTML =
    head +
    '<div class="between section"><h2>Water & electricity</h2>' +
    btn("meters", "＋ Record", "link") +
    '</div><div class="resources">' +
    utilityCard("electricity") +
    utilityCard("water") +
    '</div><div class="shortcut">' +
    btn("forecast", "Forecasts") +
    btn("quick", "＋ Quick log") +
    btn("ask", "Ask Steward") +
    btn("all", "All tools") +
    '</div><details class="customize"><summary>Customize dashboard</summary><div id="custom"></div></details><div class="dashboard" id="dashboard"></div>';
  drawBoard();
};

function financeDays(d) {
  period = +d;
  go("finance");
}
views.finance = async () => {
  const [r, d] = await Promise.all([
    api("/tools/report?days=" + period),
    api("/dashboard"),
  ]);
  const last = Date.parse(td());
  const totals = new Map(r.trend);
  const timeline = Array.from({ length: period }, (_, i) => {
    const k = new Date(last - (period - i - 1) * 86400000)
      .toISOString()
      .slice(0, 10);
    return [k, totals.get(k) || 0];
  });
  const bars =
    period <= 30
      ? timeline
      : timeline.reduce((out, [day, v], i) => {
          if (i % Math.ceil(period / 15) === 0) out.push(["From " + day, 0]);
          out.at(-1)[1] += v;
          return out;
        }, []);
  $("#v").innerHTML =
    tabs(
      { 7: "7 days", 30: "30 days", 90: "90 days", 365: "Year" },
      String(period),
      "financeDays",
    ) +
    '<div class="bigvalue">' +
    money(r.total) +
    "</div>" +
    message(
      "Recorded costs · " +
        r.trend.length +
        " dates with entries. Missing days count as zero." +
        (r.missing ? " " + r.missing + " restocks missing prices." : ""),
    ) +
    series(bars, "KES") +
    '<details class="event"><summary>Spending by day · ' + period + ' days</summary>' +
    message("Days without a record count as zero in the chart.") +
    timeline.slice().reverse().map(([day,value]) => line(displayDay(day), totals.has(day) ? money(value) : "No entry")).join("") +
    "</details>" +
    '<div class="dashboard">' +
    block(
      "Where it went",
      Object.entries(r.paid)
        .sort((a, b) => b[1] - a[1])
        .map(
          ([k, v]) =>
            line(k, money(v)) +
            `<progress aria-label="${esc(k)}" max="${r.total || 1}" value="${v}"></progress>`,
        )
        .join("") || empty,
    ) +
    block(
      "Due within 7 days or overdue",
      d.bills_due
        .map((x) =>
          way(
            "bills",
            x.name + " · " + money(x.amount),
            displayDay(x.next_due),
          ),
        )
        .join("") +
        way("meters", "Water & electricity", "Enter a payment or reading") +
        way("mpesa", "Match a payment", "Review an M-PESA receipt"),
    ) +
    "</div>" +
    block(
      "At this pace",
      line("30 days", money(r.monthly)) +
        line("12 × 30 days", money(r.annual)) +
        (r.per_person != null
          ? line("Per resident this period", money(r.per_person))
          : "") +
        message(
          "Straight-line projections assume consistent logging and spending. Short periods can miss recurring costs.",
        ) +
        btn("budget", "Stock budget") +
        ' <button onclick="openReport(&quot;finance&quot;)">Detailed report</button>',
    );
};
let horizon = 7,
  accuracyRows = [],
  selectedSeries = "electricity";
async function chooseHorizon(days) {
  const target = $("#accuracy");
  const period = Number(days);
  horizon = period;
  target.innerHTML = message("Comparing earlier forecasts…");
  try {
    const d = await plus("accuracy/" + period);
    if (!target.isConnected || horizon !== period) return;
    accuracyRows = d.items;
    if (!accuracyRows.some((x) => x.key === selectedSeries))
      selectedSeries = accuracyRows[0].key;
    target.innerHTML =
      tabs(
        { 7: "7 days", 30: "30 days", 90: "90 days" },
        String(period),
        "chooseHorizon",
      ) +
      (d.demo
        ? message(
            "Demo · Fictional history. Live scores are only collected in private homes.",
          )
        : "") +
      selectField(
        "measure",
        "Track consumption",
        accuracyRows
          .map((x) => option(x.key, x.name + " · " + x.unit))
          .join(""),
      ) +
      '<div id="scorecard"></div>';
    const selector = target.querySelector("select");
    selector.value = selectedSeries;
    selector.onchange = () => {
      selectedSeries = selector.value;
      showAccuracy();
    };
    showAccuracy();
  } catch (e) {
    if (target.isConnected && horizon === period)
      target.innerHTML =
        message(e.message) +
        '<button onclick="chooseHorizon(horizon)">Retry</button>';
  }
}
function showAccuracy() {
  const x = accuracyRows.find((v) => v.key === selectedSeries),
    p = x.estimate;
  const amount = (n) => num(n) + " " + x.unit;
  const details = (s, title, emptyText) => {
    if (!s) return "<h3>" + title + "</h3>" + message(emptyText);
    return (
      "<h3>" +
      title +
      " · " +
      s.n +
      " " +
      (s.n === 1 ? "period" : "periods") +
      "</h3>" +
      line("Average miss", amount(s.mae)) +
      line(
        "Total absolute error",
        s.error == null ? "No measured use" : s.error + "%",
      ) +
      line(
        "4-week baseline error",
        s.baseline == null ? "—" : s.baseline + "%",
      ) +
      line(
        "Average bias",
        s.bias === 0
          ? "Balanced"
          : amount(Math.abs(s.bias)) + (s.bias > 0 ? " high" : " low"),
      ) +
      (s.n < 5 ? message("Early result · fewer than five comparisons.") : "") +
      '<details class="event"><summary>Predicted vs recorded</summary>' +
      s.recent
        .map((r) =>
          line(
            "To " + displayDay(r.end),
            amount(r.predicted) + " vs " + amount(r.actual),
          ),
        )
        .join("") +
      "</details>"
    );
  };
  $("#scorecard").innerHTML =
    (p
      ? '<div class="bigvalue">' +
        esc(amount(p.predicted)) +
        "</div>" +
        message("Next " + horizon + " days · " + p.method + " · projected use")
      : message(
          x.meter
            ? "Add comparable meter readings covering 28 days, with one in the last week."
            : "Start with 28 days of history, four logged use days in the last eight weeks and one in the last two weeks.",
        )) +
    message(
      x.days +
        " days of history · " +
        x.logged +
        (x.meter ? " meter intervals" : " days with use logged"),
    ) +
    (S.demo
      ? ""
      : details(
          x.live,
          "Issued in advance",
          x.pending
            ? "First check due " +
                displayDay(x.pending) +
                ". Keep logging use and meter readings."
            : "Waiting for a complete period with a saved prediction and comparable records.",
        )) +
    (p
      ? details(
          p.replay,
          "Historical replay",
          "Need at least " +
            (28 + horizon) +
            " days for a full test, including four weeks to learn from.",
        )
      : "") +
    '<details class="event"><summary>How to read these results</summary>' +
    message(
      "Lower error is better. Total absolute error divides all absolute misses by total recorded use. Each replay predicts a separate period using earlier data only. The baseline extends the preceding four-week rate.",
    ) +
    message(
      "After three comparisons, a shorter, longer or typical weekly rate can replace the baseline if it reduced past misses by more than 5%. The score covers decisions made at each point in time.",
    ) +
    message(
      x.meter
        ? "Only comparable meter intervals are used. Log readings at a similar time each day. Payments alone cannot establish usage."
        : "Unlogged days count as zero. Missed entries and stockouts can make future needs look too low. Quantities exclude waste, future guests and deliveries.",
    ) +
    message(
      "Private homes save a forecast daily for the period starting tomorrow. Scores use non-overlapping windows. Historical replays can change with corrections.",
    ) +
    "</details>";
}

views.forecast = async () => {
  const view = renderId;
  const [r, u, risk, brief] = await Promise.all([
    api("/tools/report?days=30"),
    api("/utilities"),
    plus("risk"),
    plus("briefing"),
  ]);
  if (view !== renderId) return;
  $("#v").innerHTML =
    block("Forecast accuracy", '<div id="accuracy"></div>') +
    message("Seven-day outlook · " + r.mode + " mode") +
    block(
      "Your weekly patterns",
      message(
        "Next 7 days using averages for each weekday across 3–8 weeks. Missing logs count as zero. Deliveries, guest changes and expiry are excluded.",
      ) +
        (brief.patterns
          .map(
            (x) =>
              `<details class="event"><summary>${esc(x.name)} · ${num(x.expected)} ${esc(x.unit)} expected${x.unusual ? " · Check change" : ""}${x.runout ? " · Short by " + displayDay(x.runout) : ""}${x.peak ? " · Peak " + esc(x.peak) : ""}</summary>${line("On hand", num(x.qty) + " " + x.unit)}${line("Shortfall", num(x.short) + " " + x.unit)}${line("Last week", num(x.last) + " " + x.unit)}${line("Typical week · median", num(x.typical) + " " + x.unit)}${message(x.weeks + " weeks of history. " + (x.unusual ? "Change exceeds 35% and the usual spread. Check missed logs before acting." : ""))}</details>`,
          )
          .join("") ||
          message(
            "Log use on four days across at least three weeks to learn a pattern.",
          )),
    ) +
    '<div class="resources">' +
    ["electricity", "water"]
      .map((k) =>
        jump(
          "openMeter('" + k + "')",
          utilityNames[k],
          u[k].daily == null
            ? "Add comparable readings"
            : num(7 * u[k].daily) +
                " " +
                u[k].unit +
                " expected" +
                (u[k].cover != null ? " · " + u[k].cover + " days left" : ""),
        ),
      )
      .join("") +
    "</div>" +
    block(
      "Stock at risk",
      message(
        "Share of 400 simulated weeks where demand exceeds stock, using up to 28 days of logged use. Excludes deliveries and expiry.",
      ) +
        (risk
          .slice(0, 6)
          .map(
            (x) =>
              line(x.name + " · " + x.qty + " " + x.unit, x.risk + "%") +
              `<progress aria-label="${esc(x.name)}" max="100" value="${x.risk}"></progress>`,
          )
          .join("") || message("Log use on at least three days over a week.")) +
        btn("risk", "See all simulations"),
    ) +
    block(
      "Restock plan",
      message(
        "14 days of projected use plus your minimum stock, before pending deliveries.",
      ) +
        r.forecast
          .filter((x) => x.need > 0)
          .map((x) =>
            way(
              "stock",
              x.name + " · short " + num(x.need) + " " + x.unit,
              x.cover == null ? "Below minimum" : x.cover + " days left",
            ),
          )
          .join("") +
        btn("orders", "Review orders") +
        " " +
        btn("planner", "Plan for guests"),
    ) +
    way(
      "finance",
      "Next 30 days · " + money(r.monthly),
      "If spending matches the past 30 days",
    ) +
    '<button onclick="openReport(&quot;forecast&quot;)">All stock & cost per serving</button>';
  await chooseHorizon(horizon);
};
