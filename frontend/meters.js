let service = "electricity",
  meterType = "balance",
  meterSource = "manual";
const utilityNames = { electricity: "Electricity", water: "Water" };
const eventNames = {
  balance: "Units remaining",
  reading: "Cumulative meter",
  load: "Units loaded",
  payment: "Payment only",
  reset: "Start new meter",
};
const num = (x) =>
  Number(x).toLocaleString("en-KE", { maximumFractionDigits: 4 });
function localMinute() {
  return new Date(Date.now() + 10800000).toISOString().slice(0, 16);
}
function openMeter(k) {
  service = k;
  meterType = k === "water" ? "reading" : "balance";
  go("meters");
}
function meterKind(k) {
  meterType = k;
  render();
}
function series(values, unit) {
  if (!values.length)
    return message("A chart will appear after the next reading.");
  const max = Math.max(0.001, ...values.map((x) => x[1]));
  return (
    '<div class="bars">' +
    values
      .map(
        ([date, v]) =>
          `<button title="${esc(date)} · ${num(v)} ${esc(unit)}" aria-label="${esc(date)} · ${num(v)} ${esc(unit)}" onclick="this.parentElement.nextElementSibling.textContent=this.title"><i style="height:${Math.max(2, (100 * v) / max)}%"></i></button>`,
      )
      .join("") +
    '</div><small class="barlabel">' +
    esc(values[0][0] + " — " + values.at(-1)[0]) +
    " · Select a bar</small>"
  );
}
function utilitySummary(d) {
  const u = d.unit,
    water = d.service === "water";
  return `<div class="meter-summary ${d.service}"><div class="between"><b>${utilityNames[d.service]}</b><small>${d.last ? esc(d.last.at.replace("T", " · ")) : "No reading yet"}</small></div>
 <div class="reading">${d.daily == null ? "—" : num(d.daily * (water ? 1000 : 1))} <small>${water ? "litres" : "kWh"} / day</small></div>
 ${d.last ? message(eventNames[d.last.kind] + " · " + num(d.last.units) + " " + u) : message("Enter your first meter reading to start.")}
 ${d.cover != null ? "<b>About " + d.cover + " days left</b> · estimated" : d.daily == null ? message("Two comparable readings at least a day apart are needed.") : message("30-day estimate · " + num(d.projected) + " " + u)}
 ${d.alerts.length ? '<p class="bad">' + esc(d.alerts.at(-1)) + "</p>" : ""}
 </div>`;
}
function extractReceipt(text, water) {
  // Parse locally. Never include the raw message in an API request or persistent state.
  const clean = text.replace(/(\d),(?=\d{3}(?:\D|$))/g, "$1");
  const amount =
    clean.match(
      /(?:amount\s*(?:paid)?|amt|total\s*paid|paid)\s*[:=.-]?\s*(?:kshs?\.?|kes)?\s*(\d+(?:\.\d{1,2})?)\b/i,
    ) || clean.match(/(?:kshs?\.?|kes)\s*[:=]?\s*(\d+(?:\.\d{1,2})?)\b/i);
  const units =
    clean.match(
      /(?:units?(?:\s+(?:purchased|bought|loaded))?|kwh|m³|m3|reading|balance\s+units)\s*[:=]\s*(\d+(?:\.\d+)?)/i,
    ) ||
    clean.match(
      /(\d+(?:\.\d+)?)\s*(?:kwh|units?\b|m³|m3\b|litres?\b)(?!\s*[:=])/i,
    );
  const ref =
    clean.match(/\b([a-z0-9]{10})\s+confirmed\b/i) ||
    clean.match(
      /\b(?:receipt|ref|transaction)(?:\s+(?:number|no|code|id))?\.?\s*[:#]\s*([A-Za-z0-9]{5,16})\b/i,
    );
  return {
    amount: amount && Number(amount[1]) <= 1e8 ? amount[1] : null,
    units:
      units && units[1].length <= 12
        ? Number(units[1]) / (water && /litres?/i.test(units[0]) ? 1000 : 1)
        : null,
    reference: ref?.[1],
  };
}
function fillMeter(text, source) {
  const d = extractReceipt(text, service === "water");
  const f = $("#meterInput form");
  let fields = 0;
  for (const [key, val] of Object.entries(d)) {
    if (f.elements[key]) {
      f.elements[key].value = val ?? "";
      if (val != null) fields++;
    }
  }
  if (f.elements.bill) f.elements.bill.value = "none";
  meterSource = source;
  $("#meterTip").textContent = fields
    ? "Check all suggested fields, date and entry type. Clear anything that does not match your receipt."
    : "No matching fields. Choose the correct entry type or enter values manually.";
  $("#reviewMeter").innerHTML = "";
}
async function readMeterImage(input) {
  const tip = $("#meterTip");
  try {
    if (!input.files[0]) return;
    tip.textContent = "Reading the image…";
    const img = await createImageBitmap(input.files[0]),
      scale = Math.min(1, 1800 / Math.max(img.width, img.height)),
      c = document.createElement("canvas");
    c.width = img.width * scale;
    c.height = img.height * scale;
    c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
    img.close();
    const d = await api("/tools/scan", "POST", {
      image: c.toDataURL("image/jpeg", 0.8),
    });
    fillMeter(d.text, "photo");
  } catch (e) {
    tip.textContent = e.message;
  } finally {
    input.value = "";
  }
}
function meterInputs(r) {
  const water = service === "water",
    pay = ["payment", "load"].includes(meterType),
    u = water ? "m³" : "kWh";
  const units =
    meterType === "reading"
      ? "Meter total"
      : meterType === "balance"
        ? "Units left on meter"
        : "Units actually credited";
  const examples = {
    load: "Amount: KES 1,000.00\nUnits: 35.6",
    payment: "DEMO123456 Confirmed. Ksh2,350.00 paid to Water",
    reading: "Reading: 163.89 " + u,
    balance: "Units: 17.6",
  };
  return `<div id="meterInput"><h3>Add an entry</h3>${tabs(eventNames, meterType, "meterKind")}
 ${message({ reading: "Enter the running total displayed on the meter. Do not enter the amount used this month.", balance: "Enter the balance displayed after loading any tokens. Only use this for prepaid meters.", load: "Record units when credited. If you recorded payment earlier, leave cost blank. The reading before and after a load must have different times.", payment: "Use this for money already paid. It will not change measured consumption.", reset: "Starts a fresh baseline after a meter replacement. Your previous history and payments are retained." }[meterType])}
 ${meterType === "reset" ? "" : `<details class="paste"><summary>Paste a message or read a receipt</summary>${message("Remove personal details. Pasted messages are parsed on this device and cleared. Never enter a PIN.")}<textarea id="meterText" rows="3" placeholder="${esc(examples[meterType])}"></textarea><button onclick="fillMeter($('#meterText').value,'message');$('#meterText').value=''">Extract details</button>${S.demo ? `<button onclick="fillMeter(this.dataset.sample,'message')" data-sample="${esc(examples[meterType])}">Use sample</button>` : '<label>Receipt photo · sent to House OS for text recognition, not saved<input type="file" accept="image/*" onchange="readMeterImage(this)"></label>'}<small id="meterTip"></small></details>`}
 ${dataForm(
   "previewMeter",
   field(
     "at",
     "When · Nairobi time",
     "datetime-local",
     localMinute(),
     'required max="' + localMinute() + '"',
   ) +
     (["payment", "reset"].includes(meterType)
       ? ""
       : field(
           "units",
           units + " (" + u + ")",
           "number",
           "",
           'required min="0" step=".0001"',
         ) +
         (water
           ? message("1 m³ = 1,000 litres. Enter 0.5 for 500 litres.")
           : "")) +
     (pay
       ? field(
           "amount",
           meterType === "load"
             ? "KES paid · blank if already recorded"
             : "KES paid",
           "number",
           "",
           'min=".01" step=".01" ' +
             (meterType === "payment" ? "required" : ""),
         ) +
         field(
           "reference",
           "Payment reference · optional, never a token",
           "text",
           "",
           'maxlength="16" pattern="[A-Za-z0-9]{5,16}" autocomplete="off"',
         ) +
         selectField(
           "bill",
           "Apply to scheduled bill",
           option("none", "Standalone · no bill update") +
             r.bills
               .map((x) =>
                 option(
                   x.id + "|" + x.next_due,
                   x.name + " · " + money(x.amount) + " · " + x.next_due,
                 ),
               )
               .join(""),
         ) +
         message(
           "Link a bill to mark it paid here. Do not record the same payment again in Bills or M-Pesa.",
         )
       : ""),
   "Review entry",
 )}<div id="reviewMeter"></div></div>`;
}
async function previewMeter(d, f) {
  const [id, due] = (d.bill || "none").split("|");
  const amount = d.amount ? Number(d.amount) : null;
  const body = {
    service,
    kind: meterType,
    at: d.at,
    units: d.units !== undefined ? +d.units : null,
    amount,
    source: meterSource,
    key: f.dataset.key,
    reference: d.reference || "",
    bill_id: id === "none" ? null : +id,
    due: due || null,
  };
  const target = $("#reviewMeter");
  target.innerHTML = block(
    utilityNames[service] + " · " + eventNames[meterType],
    line("Nairobi", d.at.replace("T", " ")) +
      (d.units !== undefined
        ? line(
            "Quantity",
            num(d.units) + (service === "water" ? " m³" : " kWh"),
          )
        : "") +
      (amount ? line("Record payment", money(amount)) : "") +
      (body.bill_id
        ? message(
            "Mark paid · " + f.elements.bill.selectedOptions[0].textContent,
          )
        : "") +
      '<button class="pri" id="saveMeter">Confirm & save</button>',
  );
  $("#saveMeter").onclick = async (e) => {
    e.target.disabled = true;
    try {
      await api("/utilities", "POST", body);
      render();
    } catch (err) {
      target.innerHTML = message(err.message);
    }
  };
  target.scrollIntoView({ block: "nearest" });
}
async function voidMeter(id) {
  if (
    !confirm(
      "Exclude this entry from usage and spending? The audit record remains.",
    )
  )
    return;
  try {
    await api("/utilities/" + id + "/void", "POST");
    render();
  } catch (e) {
    alert(e.message);
  }
}
views.meters = async () => {
  const [data, r] = await Promise.all([api("/utilities"), api("/bills")]),
    d = data[service];
  meterSource = "manual";
  const last = d.intervals.at(-1);
  $("#v").innerHTML =
    tabs(utilityNames, service, "openMeter") +
    utilitySummary(d) +
    '<div class="btns"><button class="pri" onclick="document.getElementById(&quot;meterInput&quot;).scrollIntoView()">＋ Add entry</button>' +
    btn("bills", "Bills") +
    btn("finance", "Spending") +
    "</div>" +
    block(
      "Usage history",
      series(
        d.intervals
          .slice(-30)
          .map((x) => [
            x.start.slice(0, 10) + " to " + x.end.slice(0, 10),
            x.rate,
          ]),
        d.unit + "/day",
      ) +
        line("Paid this month", money(d.paid)) +
        line("Units loaded this month", num(d.loaded) + " " + d.unit) +
        (d.per_person != null
          ? line(
              "Daily use per resident",
              num(d.per_person) + (service === "water" ? " L" : " kWh"),
            )
          : "") +
        (d.projected != null
          ? line(
              "Next 30 days at current rate",
              num(d.projected) + " " + d.unit,
            )
          : "") +
        "<details><summary>How is this calculated?</summary>" +
        message(
          "Meter total usage = later reading − earlier reading. Prepaid usage = earlier balance + units loaded − later balance. Record all loads between readings. Payments alone do not show usage.",
        ) +
        (last
          ? message(
              "Latest interval · " +
                num(last.used) +
                " " +
                d.unit +
                " over " +
                num(last.days) +
                " days. The daily average uses " +
                d.span +
                " observed days across intervals ending in the last 30 days. Switching reading types starts a new baseline.",
            )
          : "") +
        message(
          "A higher reading can have several causes. Verify the meter before acting.",
        ) +
        "</details>",
    ) +
    meterInputs(r) +
    block(
      "Activity",
      d.history
        .map(
          (x) =>
            `<details class="event"><summary>${esc(x.at.replace("T", " "))} · ${eventNames[x.kind]} ${x.units != null ? num(x.units) + " " + d.unit : ""} ${x.amount ? money(x.amount) : ""}</summary>${message(x.source)}${x.linked ? "Recorded against a bill" : `<button onclick="voidMeter(${x.id})">Void incorrect entry</button>`}</details>`,
        )
        .join("") || empty,
    ) +
    '<button onclick="openWork(&quot;utilities&quot;)">Appliance power calculator & manual estimates</button>';
  $("#meterInput form").oninput = () => ($("#reviewMeter").innerHTML = "");
};
