const quickPages = {
  inbox: ["Inbox", "clipboard-check", "Decisions & follow-ups"],
  work: ["Household book", "book-open", "Staff, assets, expenses & more"],
  team: ["Team", "shield-check", "Named accounts & responsibilities"],
  steward: ["Steward", "sparkles", "Forecasts, reviews & activity"],
  planner: ["Scenarios", "calendar-days", "Travel, guests & operating modes"],
  capture: ["Quick entry", "package", "Receipts, barcodes & meal usage"],
  policy: ["Rules", "settings", "Budgets & automation"],
  admin: ["Platform", "house", "Household & service totals"],
};
quickPages.inbox[1] = "list-checks";
Object.assign(pages, quickPages);
let section = "directory",
  reportTab = "overview",
  period = 30,
  captureTab = "receipt";
const canStock = () =>
  ["owner", "helper", "keeper", "manager", "chef"].includes(S.role);
const nonce = () => crypto.randomUUID();
const block = (t, s) =>
  `<section class="card"><h3>${esc(t)}</h3>${s}</section>`;
const line = (t, v) =>
  `<div class="between data"><span>${esc(t)}</span><b>${esc(v)}</b></div>`;
const option = (v, t) => `<option value="${esc(v)}">${esc(t)}</option>`;
const field = (name, label, type = "text", value = "", attrs = "required") =>
  `<label>${esc(label)}<input name="${name}" type="${type}" value="${esc(value)}" ${attrs}></label>`;
const selectField = (name, label, ops) =>
  `<label>${esc(label)}<select required name="${name}">${ops}</select></label>`;
const tabs = (opts, active, fn) =>
  `<div class="btns tabs">${Object.entries(opts)
    .map(
      ([k, v]) =>
        `<button class="${k === active ? "pri" : ""}" onclick="${fn}('${k}')">${esc(v)}</button>`,
    )
    .join("")}</div>`;
const people = (w) =>
  w.people.map((p) => option(p.id, p.name + " · " + p.role)).join("");
const empty = '<p class="muted">No records yet.</p>';
const message = (s) => `<p class="muted">${esc(s)}</p>`;
const openWork = (k) => {
  section = k;
  go("work");
};
const openReport = (k) => {
  reportTab = k;
  go("steward");
};
const openCapture = (k) => {
  captureTab = k;
  go("capture");
};
const dataForm = (fn, content, title) =>
  `<form onsubmit="event.preventDefault();runForm(this,${fn})" data-key="${nonce()}">${content}<p role="alert" class="bad"></p><button class="pri" type="submit">${esc(title)}</button></form>`;
async function runForm(f, fn) {
  const b = f.querySelector("[type=submit]");
  b.disabled = true;
  try {
    await fn(Object.fromEntries(new FormData(f)), f);
  } catch (e) {
    f.querySelector("[role=alert]").textContent = e.message;
  } finally {
    b.disabled = false;
  }
}
function entryCard(e, w) {
  const [label, , , fields] = w.modules[e.kind];
  return `<article class="card searchable"><div class="between"><small>${esc(label)}</small><span class="tag">${e.state}</span></div><h3>${esc(e.title)}</h3>
 <small>${esc(e.actor)}${e.assigned ? " → " + esc(e.assigned) : ""} · ${esc(e.due || e.created.slice(0, 10))}</small>
 ${Object.entries(fields)
   .filter(([k]) => k !== "staff" && e.data[k] != null)
   .map(([k, l]) => line(l.split("|")[0], e.data[k]))
   .join("")}
 ${Object.entries(e.values)
   .map(([k, v]) => line(k, v))
   .join("")}
 ${message(e.data.note || "")}
 ${(e.data.checklist || []).map((t) => message(t)).join("")}${(e.data.lines || []).map((l) => line(l.name, l.qty + " " + l.unit)).join("")}
 ${e.data.encrypted ? '<label>Document passphrase<input id="unlock' + e.id + '" type="password" autocomplete="off"></label>' : ""}
 ${e.data.attachment ? `<button onclick="getFile(${e.id})">Download attachment</button>` : ""}
 <div class="btns">${e.actions.map((a) => `<button onclick="decideEntry(${e.id},'${a}',this)" class="${["approve", "acknowledge", "complete"].includes(a) ? "pri" : ""}">${a[0].toUpperCase() + a.slice(1)}</button>`).join("")}</div></article>`;
}
async function getFile(id) {
  const r = await fetch("/api/work/file/" + id, {
    headers: { Authorization: "Bearer " + S.token },
  });
  if (!r.ok) return alert("File unavailable");
  let blob = await r.blob();
  if (blob.type === vaultType) {
    try {
      blob = await unlockFile(blob, id);
    } catch (e) {
      return alert("Could not unlock. Check the document passphrase.");
    }
  }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "record-" + id + "." + blob.type.split("/")[1];
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}
async function decideEntry(id, a, b) {
  if (
    ["archive", "approve", "reject"].includes(a) &&
    !confirm(a[0].toUpperCase() + a.slice(1) + " “" + b.closest("article").querySelector("h3").textContent + "”? " + (a === "archive" ? "This will remove it from active records." : "This does not send a payment."))
  )
    return;
  b.disabled = true;
  try {
    await api("/work/entry/" + id + "/" + a, "POST");
    render();
  } catch (e) {
    alert(e.message);
  } finally {
    b.disabled = false;
  }
}
function recordForm(k, w) {
  const [label, title, due, fields, flow, can] = w.modules[k];
  if (!can) return "";
  const form = Object.entries(fields)
    .map(([key, s]) => {
      const [name, t] = s.split("|");
      if (k === "counts" && key === "expected") return "";
      if (t === "person") return selectField(key, name, people(w));
      if (t?.includes(","))
        return selectField(
          key,
          name,
          t
            .split(",")
            .map((x) => option(x, x))
            .join(""),
        );
      if (t === "time" || t === "date") return field(key, name, t);
      if (t)
        return field(
          key,
          name,
          "number",
          "",
          'required min="0" step="' +
            (t === "integer" ? 1 : t === "money" ? 0.01 : "any") +
            '"',
        );
      return field(key, name);
    })
    .join("");
  const file =
    !S.demo && ["claims", "documents", "incidents"].includes(k)
      ? field(
          "file",
          "Optional attachment · PDF, JPG or PNG up to 2 MB",
          "file",
          "",
          'accept="application/pdf,image/jpeg,image/png"',
        )
      : "";
  const vault =
    k === "documents" && !S.demo
      ? field(
          "vault",
          "Optional file passphrase · 12+ characters",
          "password",
          "",
          "minlength=12 autocomplete=new-password",
        ) +
        message(
          "With a passphrase, only the file is encrypted on this device. Metadata stays readable. Losing the passphrase makes recovery impossible.",
        )
      : "";
  return `<details class="card"><summary>Add record</summary>${dataForm("submitRecord", field("title", title) + field("due", due, "date", td()) + form + '<label>Notes<textarea name="note" maxlength="1200"></textarea></label>' + file + vault, flow === "approve" ? "Submit for approval" : "Save record")}</details>`;
}
function readFile(file) {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(r.result);
    r.onerror = () => reject(Error("Cannot open file"));
    r.readAsDataURL(file);
  });
}
async function submitRecord({ title, due, file, vault, ...data }, f) {
  if (file?.size > 2000000) throw Error("File exceeds 2 MB");
  if (vault && !file?.size) throw Error("Choose a document to encrypt");
  const body = {
    kind: section,
    key: f.dataset.key,
    title,
    due,
    data,
    file: file?.size
      ? vault
        ? await lockFile(file, vault)
        : await readFile(file)
      : null,
  };
  if (
    !navigator.onLine &&
    !S.demo &&
    !body.file &&
    ["tasks", "messages", "handover", "incidents"].includes(section)
  ) {
    await saveOffline(body);
    f.reset();
    f.dataset.key = nonce();
    renderPending();
    return;
  }
  await api("/work", "POST", body);
  render();
}
function filterBook(s) {
  document
    .querySelectorAll(".searchable")
    .forEach(
      (x) =>
        (x.hidden = !x.textContent.toLowerCase().includes(s.toLowerCase())),
    );
}
const searchField =
  '<input type="search" placeholder="Search these records" aria-label="Search records" oninput="filterBook(this.value)">';
const sections = {
  "People & schedules": [
    "tasks",
    "shifts",
    "handover",
    "leave",
    "calendar",
    "guests",
    "messages",
    "requests",
  ],
  "Money & shopping": [
    "claims",
    "advances",
    "payroll",
    "subscriptions",
    "limits",
    "vendors",
    "prices",
    "counts",
  ],
  "Property & services": [
    "properties",
    "assets",
    "maintenance",
    "utilities",
    "vehicles",
    "incidents",
    "contacts",
    "documents",
  ],
  "Household knowledge": ["nutrition", "memory", "manual", "plans"],
};
function workMenu(w) {
  return Object.entries(sections)
    .map(([group, keys]) => {
      const list = keys.filter((k) => w.modules[k]);
      if (!list.length) return "";
      return (
        "<h3>" +
        group +
        '</h3><div class="workgrid">' +
        list
          .map(
            (k) =>
              `<button class="between searchable" onclick="openWork('${k}')">${esc(w.modules[k][0])}<span class="tag">${w.entries.filter((e) => e.kind === k).length}</span></button>`,
          )
          .join("") +
        "</div>"
      );
    })
    .join("");
}
views.work = async () => {
  const w = await api("/work");
  if (!w.modules[section]) {
    $("#v").innerHTML =
      searchField +
      workMenu(w) +
      "<h3>All records</h3>" +
      w.entries.map((e) => entryCard(e, w)).join("");
  } else {
    const rows = w.entries.filter((e) => e.kind === section);
    $("#v").innerHTML =
      `<button class="link" onclick="openWork('directory')">← All categories</button><h2>${esc(w.modules[section][0])}</h2>` +
      recordForm(section, w) +
      searchField +
      (rows.map((e) => entryCard(e, w)).join("") || empty);
  }
};
// Visible records include outgoing notes and other people's assignments.
// The dashboard and inbox must agree on what needs this person's action.
function inboxItems(w, orders) {
  const shopping = orders.filter((d) => owner()
    ? d.status === "draft"
    : d.kind === "order" && d.status === "approved");
  const work = w.entries.filter((e) => {
    if (e.state === "pending") return owner() && e.actions.includes("approve");
    if (e.state !== "open" || !e.actions.length) return false;
    return !e.assigned || e.assigned === w.me;
  });
  return { shopping, work };
}
views.inbox = async () => {
  const [w, orders] = await Promise.all([
    api("/work"), canStock() ? api("/drafts") : [],
  ]);
  const { shopping, work } = inboxItems(w, orders);
  const pending = !owner() ? w.entries.filter((e) =>
    e.state === "pending" && e.actor === w.me) : [];
  $("#v").innerHTML =
    (shopping.length ? task("orders",
      owner() ? "Review drafts" : "Receive delivery",
      count(shopping.length, owner() ? "draft" : "approved order"), "gold") : "") +
    (owner() ? message("Approvals record decisions. Payments are handled separately.") : "") +
    work.map((e) => entryCard(e, w)).join("") +
    (!work.length && !shopping.length ? message("No action needed.") : "") +
    (pending.length ? block("Sent for review", pending.map((e) => entryCard(e, w)).join("")) : "") +
    btn("work", "Open household book");
};
views.team = async () => {
  const w = await api("/work");
  if (S.demo) {
    $("#v").innerHTML =
      message("Sample team · sign-in settings are disabled.") +
      w.people.map((x) => line(x.name, x.role)).join("");
    return;
  }
  $("#v").innerHTML =
    message(
      "Use a unique sign-in name and PIN per person. Team members select Team on the sign-in page.",
    ) +
    w.people
      .map(
        (x) =>
          `<div class="between data"><b>${esc(x.name)}</b><small>${esc(x.role)}</small>${w.roles.includes(x.role) ? `<button onclick="revoke(${x.id},this)">Disable</button>` : ""}</div>`,
      )
      .join("") +
    "<h3>Add a team member</h3>" +
    message(
      "Managers coordinate shifts and tasks. Chefs, managers and keepers can log stock. Other roles see assigned work and permitted household records only.",
    ) +
    dataForm(
      "memberAdd",
      field("name", "Sign-in name") +
        selectField("role", "Role", w.roles.map((x) => option(x, x)).join("")) +
        field(
          "pin",
          "Separate PIN",
          "password",
          "",
          'required inputmode="numeric" pattern="[0-9]{6,12}" autocomplete="new-password"',
        ),
      "Create account",
    );
};
async function memberAdd(d) {
  await api("/work/member", "POST", d);
  render();
}
async function revoke(id,button) {
  const person = button.closest(".data");
  if (confirm("Disable " + person.querySelector("b").textContent + " (" + person.querySelector("small").textContent + ")? They will be signed out and lose access."))
    try {
      await api("/work/member/" + id + "/disable", "POST");
      render();
    } catch (e) {
      alert(e.message);
    }
}
views.policy = async () => {
  const b = await api("/tools/policy");
  $("#v").innerHTML =
    message(
      "Observe leaves shopping manual. Recommend sends a morning reminder. Prepare also drafts a shopping list. Spending always requires approval.",
    ) +
    dataForm(
      "policySave",
      selectField(
        "autonomy",
        "Morning routine",
        ["Observe", "Recommend", "Prepare"].map((x) => option(x, x)).join(""),
      ) +
        field(
          "limit",
          "Maximum estimated order in KES · 0 for no limit",
          "number",
          b.limit,
          'required min="0" step="0.01"',
        ) +
        ["budget_guard", "require_prices"]
          .map(
            (k, i) =>
              `<label><input type="checkbox" name="${k}" ${b[k] ? "checked" : ""}> ${i ? "Require a reference price for every item" : "Reserve pending orders against the weekly budget"}</label>`,
          )
          .join("") +
        message(
          "Any active spending limit also requires prices. Actual checkout amounts may differ.",
        ),
      "Save rules",
    ) +
    '<button onclick="openCapture(&quot;reference&quot;)">Update reference prices</button>';
  $("[name=autonomy]").value = b.autonomy;
};
async function policySave(d) {
  await api("/tools/policy", "PUT", {
    ...d,
    budget_guard: !!d.budget_guard,
    require_prices: !!d.require_prices,
  });
  go("home");
}
views.admin = async () => {
  const d = await api("/work/admin");
  $("#v").innerHTML =
    message(
      "Hosting account only. Other homes’ private records are excluded.",
    ) +
    line("Registered homes", d.households) +
    line("Created in 30 days", d.last30) +
    line("Unused invitations", d.open_invites) +
    line("Latest backup", d.backup) +
    line("Morning run", d.morning) +
    line("Evening run", d.evening) +
    btn("access", "Invite a household");
};
const reportPages = {
  overview: "Briefing",
  finance: "Finance",
  forecast: "Forecasts",
  agenda: "Calendar",
  rooms: "Rooms",
  prices: "Vendors",
  timeline: "Timeline",
};
views.steward = async () => {
  const d = await api("/tools/report?days=" + period);
  const html = {
    overview: () =>
      line("Operating mode", d.mode) +
      line("Recorded spending", money(d.total)) +
      (d.agents
        .map(
          ([title, detail, k]) =>
            `<button class="task" onclick="${reportPages[k] ? "openReport" : pages[k] ? "go" : "openWork"}('${k}')">${badge("steward")}<span>${esc(title)}<small>${esc(detail)}</small></span>${icon("chevron-right")}</button>`,
        )
        .join("") || message("No exceptions detected from current records.")) +
      btn("planner", "Simulate a change") +
      btn("ask", "Ask House OS"),
    finance: () =>
      line("Recorded spending", money(d.total)) +
      line("Unpriced restocks", d.missing) +
      line("Waste at recent prices", money(d.waste)) +
      message(
        "Includes priced restocks, utility payments, paid bills and approved expense claims. Do not claim a purchase already logged elsewhere.",
      ) +
      Object.entries(d.paid)
        .map(
          ([k, v]) =>
            line(k, money(v)) +
            `<progress max="${Math.max(1, d.total)}" value="${v}"></progress>`,
        )
        .join("") +
      block(
        "Current monthly targets",
        Object.entries(d.limits)
          .map(([k, v]) => line(k, money(v)))
          .join("") || message("Add monthly budgets in the household book."),
      ) +
      block(
        "Run rate",
        line("30-day projection", money(d.monthly)) +
          line("12 × 30 days", money(d.annual)) +
          (d.per_person != null
            ? line("Per resident this period", money(d.per_person))
            : "") +
          message(
            "Straight-line estimates from the selected period. Recurring amounts below are shown separately.",
          ),
      ) +
      Object.entries(d.estimates)
        .map(([k, v]) => line(k, money(v)))
        .join("") +
      block(
        "Daily expenses",
        d.trend.map(([k, v]) => line(k, money(v))).join("") || empty,
      ),
    forecast: () =>
      message(
        "Based on 14 days of usage and the current household mode. Targets cover 14 days plus your minimum stock, before pending deliveries.",
      ) +
      d.forecast
        .map((x) =>
          block(
            x.name,
            line("Per day", x.rate + " " + x.unit) +
              line("Days left", x.cover ?? "No usage") +
              line("Reorder point", x.point + " " + x.unit) +
              line("Target shortfall", x.need + " " + x.unit),
          ),
        )
        .join("") +
      block(
        "Tracked ingredient cost per serving",
        d.recipes
          .map(([n, c, m]) =>
            line(n, money(c) + (m ? " · " + m + " missing prices" : "")),
          )
          .join("") || empty,
      ),
    agenda: () =>
      message(
        "Open dates through the next 14 days. Bills and daily chores also appear on Home.",
      ) +
      (d.events
        .map(
          ([day, n, k]) =>
            `<button class="task" onclick="openWork('${k}')">${esc(day)} · ${esc(n)}</button>`,
        )
        .join("") || empty),
    rooms: () =>
      message("Group assets and stock by giving them the same room name.") +
      (Object.entries(d.rooms)
        .map(([k, v]) => block(k, v.map(esc).join(" · ")))
        .join("") || empty),
    prices: () =>
      message(
        "Prices per usable unit include delivery on one pack and expected waste. Confirm availability before ordering.",
      ) +
      (Object.entries(d.quotes)
        .map(([k, v]) =>
          block(
            k,
            v
              .map((x) => line(x.vendor + " · " + x.date, money(x.cost)))
              .join(""),
          ),
        )
        .join("") || empty),
    timeline: () =>
      searchField +
      (d.timeline
        .map(
          ([ts, who, action, title]) =>
            `<div class="searchable">${line(action + " · " + title, who)}<small>${esc(new Date(ts).toLocaleString())}</small></div>`,
        )
        .join("") || empty),
  };
  $("#v").innerHTML =
    tabs(reportPages, reportTab, "openReport") +
    selectField(
      "window",
      "Reporting period",
      [7, 30, 90, 365].map((x) => option(x, x + " days")).join(""),
    ) +
    html[reportTab]();
  $("[name=window]").value = period;
  $("[name=window]").onchange = (e) => {
    period = +e.target.value;
    render();
  };
};
views.planner = async () => {
  const [w, recipes] = await Promise.all([api("/work"), api("/recipes")]);
  const modes = w.modules.plans[3].mode.split("|")[1].split(",");
  $("#v").innerHTML =
    message(
      "Compare a meal or a whole stay. A proposal goes to your inbox before creating checklist tasks or adding shopping lines.",
    ) +
    dataForm(
      "simulate",
      selectField("mode", "Mode", modes.map((m) => option(m, m)).join("")) +
        field("start", "Start", "date", td()) +
        field("days", "Number of days", "number", 1) +
        field("people", "People present", "number", 4) +
        field("ceiling", "Shopping ceiling in KES", "number", 5000) +
        selectField(
          "recipe",
          "Demand model",
          option("0", "Whole stay · usage history") +
            recipes
              .filter((x) => x.ingredients.length)
              .map((x) => option(x.id, "One meal · " + x.name))
              .join(""),
        ) +
        field("note", "Special instructions", "text", "", 'maxlength="300"'),
      "Preview plan",
    ) +
    '<div id="scenario"></div>';
  if (window.guestCount) {
    $("[name=mode]").value = "Guests";
    $("[name=people]").value = window.guestCount;
    window.guestCount = null;
  }
  $("form").oninput = () => ($("#scenario").innerHTML = "");
};
async function simulate(d, f) {
  const body = { ...d, recipe: +d.recipe || null, key: f.dataset.key };
  const p = await api("/tools/scenario", "POST", body);
  $("#scenario").innerHTML = block(
    p.basis,
    p.tasks.map(message).join("") +
      p.bills.map((v) => line("Bill due", v)).join("") +
      p.coverage
        .map((x) =>
          line(
            x.name + " · " + x.required + " " + x.unit + " needed",
            x.usable +
              " usable · " +
              (x.shortage ? "short " + x.shortage : "covered"),
          ),
        )
        .join("") +
      line("Estimated purchases", money(p.total)) +
      message(
        p.unknown
          ? p.unknown + " unknown prices"
          : p.within
            ? "Within ceiling for known needs. Untracked items are excluded."
            : "Above spending ceiling.",
      ) +
      '<button id="sendPlan">Send to inbox</button>',
  );
  $("#sendPlan").onclick = async () => {
    try {
      await api("/tools/scenario", "POST", { ...body, commit: true });
      go("inbox");
    } catch (e) {
      alert(e.message);
    }
  };
}
function commandPanel() {
  return (
    '<details class="card"><summary>Voice, text or barcode</summary>' +
    message(
      "Enter one quantity in the stock unit, e.g. “milk 2”. Review before choosing an action. Speech may be processed by your browser provider.",
    ) +
    '<input id="phrase" placeholder="Milk 2"><div class="btns"><button onclick="matchItem()">Find item</button><button onclick="listenForItem(\'en-KE\')">Speak</button><button onclick="listenForItem(\'sw-KE\')">Kiswahili</button></div><input id="barcode" inputmode="numeric" placeholder="Barcode"><button onclick="matchItem(true)">Look up barcode</button>' +
    (window.BarcodeDetector
      ? '<label>Scan a code<input type="file" accept="image/*" capture="environment" onchange="scanCode(this)"></label>'
      : "") +
    '<p id="match"></p></details>'
  );
}
async function scanCode(f) {
  try {
    const img = await createImageBitmap(f.files[0]);
    const [code] = await new BarcodeDetector().detect(img);
    img.close();
    if (!code) throw Error("No barcode found");
    $("#barcode").value = code.rawValue;
    await matchItem(true);
  } catch (e) {
    $("#match").textContent = e.message;
  }
}
function listenForItem(lang) {
  const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Speech) return alert("Speech unavailable here. Type the command.");
  const r = new Speech();
  r.lang = lang;
  r.onresult = (e) => {
    if ($("#phrase")) {
      $("#phrase").value = e.results[0][0].transcript;
      matchItem();
    }
  };
  r.onerror = () => alert("Could not hear that. Try typing.");
  r.start();
}
async function matchItem(bar = false) {
  try {
    const code = $("#barcode").value.trim();
    if (bar && !/^\d{1,18}$/.test(code)) throw Error("Enter a numeric barcode");
    const d = bar
      ? await api("/tools/barcode/" + code)
      : await api("/tools/interpret", "POST", { phrase: $("#phrase").value });
    if (!d.item) throw Error("Unlinked code. Link it in Quick entry.");
    $("#li").value = d.item;
    $("#lq").value = d.quantity || "";
    $("#match").textContent =
      "Review " +
      $("#li").selectedOptions[0].textContent +
      " and quantity below.";
  } catch (e) {
    if ($("#match")) $("#match").textContent = e.message;
  }
}
let choices = "";
function addLine() {
  $("#rows").insertAdjacentHTML(
    "beforeend",
    "<fieldset>" +
      selectField("item", "Stock", choices) +
      field("qty", "Quantity", "number", "", 'required min=".001" step="any"') +
      field(
        "price",
        "KES per unit",
        "number",
        "",
        'required min=".01" step=".01"',
      ) +
      field("expiry", "Expiry", "date", "", "") +
      '<button type="button" onclick="this.parentNode.remove()">Remove</button></fieldset>',
  );
}
async function scanReceipt(f) {
  const out = $("#ocr");
  try {
    out.textContent = "Reading…";
    if (f.files[0].size > 2000000) throw Error("Use an image under 2 MB");
    const d = await api("/tools/scan", "POST", {
      image: await readFile(f.files[0]),
    });
    out.textContent = d.text || "No text found. Enter manually.";
  } catch (e) {
    out.textContent = e.message;
  }
}
views.capture = async () => {
  const [items, recipes] = await Promise.all([api("/items"), api("/recipes")]);
  choices = items.map((i) => option(i.id, i.name + " · " + i.unit)).join("");
  const panel = tabs(
    { receipt: "Receipt", reference: "Stock details", cook: "Cook" },
    captureTab,
    "openCapture",
  );
  const forms = {
    receipt: () =>
      message(
        "For new purchases only. Receiving an order also adds stock. Check all lines against the receipt.",
      ) +
      (S.demo
        ? ""
        : '<label>Read printed text from a receipt<input type="file" accept="image/png,image/jpeg" onchange="scanReceipt(this)"></label><pre id="ocr"></pre>') +
      dataForm(
        "saveReceipt",
        field("vendor", "Supplier") +
          field("ref", "Receipt number") +
          field(
            "total",
            "Receipt total in KES",
            "number",
            "",
            'required step=".01"',
          ) +
          '<div id="rows"></div><button type="button" onclick="addLine()">Add item</button>',
        "Verify total & restock",
      ),
    reference: () =>
      message("Leave fields blank to keep current values.") +
      dataForm(
        "saveRef",
        selectField("id", "Stock", choices) +
          field(
            "price",
            "Price per unit in KES",
            "number",
            "",
            'min=".01" step=".01"',
          ) +
          field("room", "Room", "text", "", 'maxlength="50"') +
          field(
            "barcode",
            "Link barcode",
            "text",
            "",
            'inputmode="numeric" pattern="[0-9]{1,18}"',
          ),
        "Save details",
      ),
    cook: () =>
      recipes.some((x) => x.ingredients.length)
        ? dataForm(
            "cookPreview",
            selectField(
              "recipe_id",
              "Recipe",
              recipes
                .filter((x) => x.ingredients.length)
                .map((r) => option(r.id, r.name))
                .join(""),
            ) +
              field("servings", "Servings", "number", 4) +
              field(
                "yield_percent",
                "Usable yield %",
                "number",
                100,
                'required min="1" max="100" step="any"',
              ),
            "Preview deductions",
          ) + '<div id="preview"></div>'
        : btn("recipes", "Add a recipe"),
  };
  $("#v").innerHTML =
    panel +
    (items.length ? forms[captureTab]() : btn("stock", "Add stock first"));
  if ($("#rows")) addLine();
  if ($("#preview")) $("form").oninput = () => ($("#preview").innerHTML = "");
};
async function saveRef({ id, price, ...d }) {
  await api("/tools/reference/" + id, "PUT", { ...d, price: price || null });
  go("stock");
}
async function saveReceipt({ vendor, ref, total }, f) {
  const lines = [...f.querySelectorAll("fieldset")].map((row) => ({
    item_id: +row.querySelector("select").value,
    qty: +row.querySelector("[name=qty]").value,
    price: +row.querySelector("[name=price]").value,
    expiry: row.querySelector("[name=expiry]").value || null,
  }));
  if (!lines.length) throw Error("Add a line");
  await api("/tools/receipt", "POST", {
    vendor,
    ref,
    total,
    lines,
    key: f.dataset.key,
  });
  go("stock");
}
async function cookPreview(d, f) {
  const body = { ...d, key: f.dataset.key },
    p = await api("/tools/cook", "POST", body);
  $("#preview").innerHTML =
    p.needs
      .map((x) =>
        line(x.item, x.need + " " + x.unit + " · " + x.have + " available"),
      )
      .join("") +
    (p.missing.length
      ? message("Insufficient stock")
      : '<button id="deduct">Confirm cooked · update stock</button>');
  if ($("#deduct"))
    $("#deduct").onclick = async () => {
      try {
        await api("/tools/cook", "POST", { ...body, confirm: true });
        go("stock");
      } catch (e) {
        alert(e.message);
      }
    };
}
let sample;
async function startDemo() {
  S.demo = true;
  S.token = null;
  S.code = "";
  S.role = null;
  $("#app").innerHTML = "<main><p>Opening Acacia House…</p></main>";
  try {
    const reply = await fetch("/api/demo", {
      method: "POST",
      cache: "no-store",
    });
    if (!reply.ok) throw Error();
    sample = await reply.json();
    switchDemo("owner");
  } catch (e) {
    $("#app").innerHTML =
      '<main>Sample unavailable. <a href="/?demo=1">Retry</a> · <a href="/">Sign in</a></main>';
  }
}
function switchDemo(k) {
  const u = sample[k];
  requestedDish = 0;
  stockFocus = "All";
  window.guestCount = null;
  cookbook = [];
  loggingId = 0;
  Object.assign(S, {
    token: u.token,
    code: u.household,
    role: u.role,
    label: u.label,
  });
  window.DR = {};
  window.SG = [];
  section = "directory";
  reportTab = "overview";
  captureTab = "receipt";
  go("home");
}
function demoRibbon() {
  if (!S.demo) return "";
  return `<section class="ribbon"><b>Demo</b><select aria-label="Demo role" onchange="switchDemo(this.value)">${Object.entries(
    sample,
  )
    .map(
      ([k, u]) =>
        `<option value="${k}" ${u.role === S.role ? "selected" : ""}>${esc(u.role)}</option>`,
    )
    .join(
      "",
    )}</select><button onclick="switchDemo('${owner() ? "helper" : "owner"}')">Switch to ${owner() ? "helper" : "owner"}</button><a href="/">Exit demo</a><small>Fictional home · Use sample details only · Refresh to reset</small></section>`;
}
const pendingRecords = new Map();
function renderPending() {
  const area = $("#pending");
  if (!area) return;
  area.innerHTML = pendingRecords.size
    ? block(
        "Waiting to send",
        message(
          "Encrypted on this device for this session, up to seven days. Send before signing out.",
        ) +
          [...pendingRecords.values()]
            .map(
              (r) =>
                line(r.kind, r.title) +
                `<button onclick="syncEntry('${r.key}',this)">Send</button><button onclick="if(confirm(&quot;Delete this unsent record?&quot;)){discardOffline('${r.key}');renderPending()}">Discard</button>`,
            )
            .join(""),
      )
    : "";
}
async function syncEntry(key, b) {
  b.disabled = true;
  try {
    await api("/work", "POST", pendingRecords.get(key));
    discardOffline(key);
    render();
  } catch (e) {
    alert(e.message);
    b.disabled = false;
  }
}
