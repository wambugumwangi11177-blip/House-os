let aiExamples = {};
let cookbook = [],
  pantry = [],
  requestedDish = 0,
  modeDish = "book",
  canGenerate = false,
  ideaCards = [];
function showDish(id) {
  requestedDish = id;
  go("recipes");
}
function kitchenTab(k) {
  modeDish = k;
  const editable = ["owner", "chef", "helper", "manager"].includes(S.role);
  const styles = {
    book: "Our recipes",
    Practical: "Practical",
    Creative: "Creative",
  };
  if (!editable) {
    delete styles.Practical;
    delete styles.Creative;
  }
  if (editable) styles.write = "＋ Write recipe";
  $("#v").innerHTML =
    tabs(styles, k, "kitchenTab") + '<div id="kitchen"></div>';
  const el = $("#kitchen");
  if (k === "write") return recipeEditor({});
  if (k === "book") {
    el.innerHTML =
      searchField +
      '<div class="dishgrid">' +
      (cookbook
        .map((x) => {
          const gaps = x.ingredients.filter((i) => {
            const it = pantry.find((z) => z.name.toLowerCase() === i.item);
            return (
              !it || it.qty < i.qty || (it.expiry_date && it.expiry_date < td())
            );
          });
          return `<button class="dish searchable" onclick="dishPage(${x.id})"><span class="cap">${esc(x.author || "Household")} · ${x.servings} servings ${x.minutes ? "· " + x.minutes + " min" : ""}</span><h2>${esc(x.name)}</h2><small>${esc(x.cue || x.ingredients.map((i) => i.item).join(" · ") || x.extras)}</small><span class="tag">${!x.ingredients.length ? "Notebook only" : gaps.length ? gaps.length + " to check" : "Tracked items available"} →</span></button>`;
        })
        .join("") ||
        message(
          "No family recipes yet. Start with your own method or explore kitchen ideas.",
        )) +
      "</div>";
    return;
  }
  const creative = k === "Creative";
  ideaCards = localIdeas(creative);
  el.innerHTML =
    message(
      (creative
        ? "Try a different texture or a new combination."
        : "Simple dishes with short ingredient lists.") +
        " Local suggestions are ranked by ingredients in your kitchen. Review extras and dietary needs.",
    ) +
    '<div id="deviceRecipe"></div>' +
    (aiExamples[k]
      ? block(
          "AI example · " + aiExamples[k].name,
          message(
            aiExamples[k].model +
              " · Generated from fictional ingredients. " +
              aiExamples[k].cue,
          ) +
            '<button onclick="recipeEditor(aiExamples[modeDish])">Review AI recipe</button>',
        )
      : "") +
    (canGenerate
      ? block(
          "Ask Steward",
          message(
            "Send your request and available kitchen stock to OpenRouter (DeepSeek or Qwen) for a draft. Your saved methods stay private.",
          ) +
            dataForm(
              "askKitchen",
              field(
                "request",
                "What would you like to make?",
                "text",
                "",
                'maxlength=300 placeholder="e.g. Soft ugali for four"',
              ) +
                '<label><input type="checkbox" name="personalize"> Include saved food preferences, recipe ratings and frequently cooked dishes</label>',
              "Generate AI draft",
            ),
        )
      : "") +
    ideaCards
      .map((r, i) =>
        block(
          r.name,
          line("Tracked ingredients available", r.hits + " / " + r.total) +
            message(r.cue) +
            `<button onclick="recipeEditor(ideaCards[${i}])">Review suggestion</button>`,
        ),
      )
      .join("");
  const target = $("#deviceRecipe");
  if (window.LanguageModel?.availability)
    LanguageModel.availability()
      .then((state) => {
        if (state === "available" && target.isConnected)
          target.innerHTML = block(
            "On-device recipe ideas",
            message(
              "Uses kitchen stock on this device. Check the recipe and link quantities yourself.",
            ) +
              dataForm(
                "deviceKitchen",
                field(
                  "request",
                  "What should we cook?",
                  "text",
                  "",
                  'maxlength=300 placeholder="Try a softer ugali"',
                ),
                "Draft with device AI",
              ),
          );
      })
      .catch(() => {});
}
function localIdeas(creative) {
  const ideas = creative
    ? [
        [
          "Pan-crisp ugali squares",
          25,
          {
            "maize flour": [0.35, "kg"],
            "cooking oil": [0.02, "L"],
            tomatoes: [0.2, "kg"],
          },
          "800 ml water, chopped coriander",
          "Cook a firm ugali, folding in flour gradually.\nSpread in a shallow dish and let it firm up.\nCut into squares and sear in a lightly oiled pan.\nServe with warm chopped tomatoes and coriander.",
          "Crisp edges and a tender centre.",
        ],
        [
          "Sukuma rice with tomato relish",
          30,
          {
            rice: [0.35, "kg"],
            "sukuma wiki": [0.25, "kg"],
            tomatoes: [0.25, "kg"],
            "cooking oil": [0.02, "L"],
          },
          "Water, onion and lemon",
          "Cook rice in water.\nSoften onion in oil and toss in shredded greens.\nFold the greens into the rice.\nCook diced tomatoes separately and finish with lemon.",
          "Keep the greens bright and spoon the relish on top.",
        ],
        [
          "Savoury pancake wraps",
          25,
          {
            flour: [0.2, "kg"],
            milk: [0.35, "L"],
            eggs: [2, "pcs"],
            "sukuma wiki": [0.25, "kg"],
          },
          "Oil, garlic and salt",
          "Whisk the flour, milk and eggs together.\nCook thin pancakes on both sides until set.\nSauté the greens with garlic and roll into the pancakes.",
          "Thin pancakes with a soft centre.",
        ],
      ]
    : [
        [
          "Everyday ugali",
          20,
          { "maize flour": [0.45, "kg"] },
          "1 L water, adjusted to your preferred texture",
          "Bring water to a boil.\nStir in the flour gradually with a mwiko.\nFold over low heat until evenly cooked and smooth.",
          "Make it firmer with a little more flour, or softer with hot water.",
        ],
        [
          "Tomato eggs",
          12,
          {
            eggs: [4, "pcs"],
            tomatoes: [0.2, "kg"],
            "cooking oil": [0.015, "L"],
          },
          "Salt and onion",
          "Soften chopped onion in oil.\nAdd diced tomatoes and simmer until thick.\nStir in beaten eggs and cook until set.",
          "Reduce the tomatoes first so the eggs stay fluffy.",
        ],
        [
          "One-pot tomato rice",
          30,
          {
            rice: [0.32, "kg"],
            tomatoes: [0.2, "kg"],
            "cooking oil": [0.02, "L"],
          },
          "Water and salt",
          "Soften chopped tomatoes in oil.\nStir in washed rice and add water for your rice variety.\nSimmer covered until tender and rest before serving.",
          "Fluff with a fork to separate the grains.",
        ],
      ];
  return ideas
    .map(([name, minutes, parts, extras, steps, cue]) => {
      const ingredients = [];
      let hits = 0;
      for (const [item, [qty, unit]] of Object.entries(parts)) {
        const it = pantry.find(
          (x) =>
            x.name.toLowerCase() === item &&
            x.unit.toLowerCase() === unit.toLowerCase(),
        );
        if (it) {
          ingredients.push({ item, qty });
          if (it.qty >= qty && (!it.expiry_date || it.expiry_date >= td()))
            hits++;
        } else extras += `\n${item} · ${qty} ${unit} (untracked)`;
      }
      return {
        name,
        minutes,
        extras,
        steps,
        cue,
        servings: 4,
        ingredients,
        hits,
        total: Object.keys(parts).length,
        origin: modeDish,
      };
    })
    .sort((a, b) => b.hits / b.total - a.hits / a.total);
}
async function askKitchen(d, f) {
  const r = await api("/recipes/idea", "POST", {
    style: modeDish,
    request: d.request,
    personalize: !!d.personalize,
  });
  if (f.isConnected && r) recipeEditor(r);
}
async function setTaste(id, choice) {
  try {
    const result = await plus("taste/" + id + "/" + choice, {});
    const r = cookbook.find((x) => x.id === id);
    if (r) {
      r.taste = result.choice;
      const note = $("#tasteLabel");
      if (note) note.textContent = tasteLabel(r);
    }
  } catch (e) {
    alert(e.message);
  }
}
const tasteLabel = (r) =>
  ({
    avoid: "Excluded from automatic meal suggestions",
    favorite: "Favourite · preferred in meal suggestions",
    neutral: "No preference",
  })[r.taste] || "No preference";
function dishPage(id) {
  const r = cookbook.find((x) => x.id === id);
  if (!r) return;
  $("#kitchen").innerHTML =
    `<button class="link" onclick="kitchenTab('book')">← All recipes</button><div class="dishintro"><span class="cap">${esc(r.author || "Household")} · ${esc(r.origin)} ${r.minutes ? " · " + r.minutes + " min" : ""}</span><h2>${esc(r.name)}</h2>${message(r.cue)}${r.parent ? `<button onclick="dishPage(${r.parent})">See original</button>` : ""} ${S.role !== "keeper" ? `<button onclick="adaptDish(${id})">Save my variation</button>` : ""}</div>
 ${owner() ? `<div class="btns tabs"><button onclick="setTaste(${id},'favorite')">☆ Favourite</button><button onclick="setTaste(${id},'avoid')">Skip in plans</button><button onclick="setTaste(${id},'neutral')">Reset</button></div><p role="status" id="tasteLabel">${tasteLabel(r)}</p>` : ""}
 <div class="panels"><section class="panel"><h2>Ingredients</h2>${message(r.measured?"Measured household batch · "+r.servings+" servings":"Saved recipe · "+r.servings+" servings")}${field("portions", "Servings", "number", r.servings, 'min="1" max="500"')}<div id="amounts"></div>${r.extras ? block("Also needed · original " + r.servings + " servings", '<div class="methodtext">' + esc(r.extras) + "</div>" + message("Adjust these by hand. Only linked ingredients are deducted.")) : ""}</section>
 <section class="panel"><h2>Our method</h2>${
   r.steps
     ? r.steps
         .split("\n")
         .filter(Boolean)
         .map(
           (step, i) =>
             `<label class="instruction"><input type="checkbox"><span>${i + 1}. ${esc(step)}</span></label>`,
         )
         .join("")
     : message("Save a variation to add your own steps.")
 }</section></div>
 ${r.ingredients.length ? '<div class="card"><button id="previewDish" class="pri">Preview stock use</button><div id="preview"></div></div>' : message("Notebook only · link kitchen ingredients in a variation to deduct stock.")}`;
  const input = $("[name=portions]");
  input.oninput = () => {
    if ($("#preview")) $("#preview").innerHTML = "";
    $("#amounts").innerHTML = (Number(input.value)!==r.servings?message("Scaled estimate · adjust just this meal"):message("Use your usual amounts or adjust for this meal.")) + r.ingredients
      .map((i) => {
        const it = pantry.find((x) => x.name.toLowerCase() === i.item),
          q = +((i.qty * input.value) / r.servings).toFixed(4);
        return `<label>${esc(i.item)} · ${esc(it?.unit || "")}<input type="number" class="mealAmount" min="0.0001" step="0.0001" required value="${q}" oninput="document.querySelector('#preview').replaceChildren()"></label>`;
      })
      .join("");
  };
  input.oninput();
  const key = nonce();
  if ($("#previewDish"))
    $("#previewDish").onclick = async () => {
      try {
        if (!input.value || !input.reportValidity()) return;
        const fields = [...document.querySelectorAll(".mealAmount")]
        if (!fields.every(el=>el.reportValidity())) return
        const amounts=Object.fromEntries(fields.map((el,n)=>[r.ingredients[n].item,+el.value]))
        await cookPreview(
          { recipe_id: id, servings: +input.value, yield_percent: 100, amounts },
          { dataset: { key } },
        );
      } catch (e) {
        alert(e.message);
      }
    };
  window.scrollTo(0, 0);
}
function adaptDish(id) {
  const r = cookbook.find((x) => x.id === id);
  recipeEditor({
    ...r,
    parent: id,
    name: r.name.slice(0, 90) + " · my way",
    origin: "Household",
  });
}
function addIngredient(item = "", qty = "") {
  if (!pantry.length) return;
  const row = document.createElement("div");
  row.className = "part";
  row.innerHTML =
    selectField(
      "item",
      "Kitchen stock",
      pantry
        .map((x) => option(x.name.toLowerCase(), x.name + " · " + x.unit))
        .join(""),
    ) +
    field("qty", "Amount", "number", qty, 'required min=".0001" step=".0001"') +
    '<button type="button" aria-label="Remove ingredient" onclick="this.parentElement.remove()">×</button>';
  if (item) {
    const sel = row.querySelector("select");
    sel.value = item;
    if (!sel.value) {
      row.remove();
      return;
    }
  }
  $("#parts").append(row);
}
function recipeEditor(r) {
  const area = (key, label, placeholder, max) =>
    `<label>${label}<textarea name="${key}" rows="${key === "steps" ? 6 : 3}" maxlength="${max}" placeholder="${placeholder}" ${key === "steps" ? "required" : ""}>${esc(r[key] || "")}</textarea></label>`;
  $("#kitchen").innerHTML =
    `<h2>${r.name ? "Make it yours" : "Our family recipe"}</h2>` +
    (r.model ? message("AI draft · " + r.model) : "") +
    message(
      "Saving a new recipe leaves the original unchanged. Check suggestions and allergens before cooking.",
    ) +
    dataForm(
      "saveDish",
      field(
        "name",
        "Recipe name",
        "text",
        r.name || "",
        'required maxlength="100" placeholder="Our Sunday ugali"',
      ) +
        '<div class="pair">' +
        field(
          "servings",
          "Servings",
          "number",
          r.servings || 4,
          'min="1" max="50" required',
        ) +
        field(
          "minutes",
          "Minutes",
          "number",
          r.minutes || 0,
          'min="0" max="1440"',
        ) +
        "</div>" +
        '<section class="measureGuide"><b>Measure my usual batch</b><p>Zero the empty bowl, then weigh each raw ingredient. Enter the amount for the whole batch in the stock unit. For example, 500 g is 0.5 kg.</p><label><input type="checkbox" name="measured"> I measured these amounts</label><small>Saving leaves stock unchanged.</small></section><div id="parts"></div>' +
        (pantry.length
          ? '<button type="button" onclick="addIngredient()">＋ Link kitchen stock</button>'
          : message(
              "Add ingredients below. Link them to stock once you have a pantry.",
            )) +
        area(
          "extras",
          "Other ingredients & measures",
          "Water, a pinch of salt, two of our blue cups…",
          1000,
        ) +
        area(
          "steps",
          "How we cook it · one step per line",
          "Start with our heavy sufuria…",
          5000,
        ) +
        area(
          "cue",
          "Texture, family preferences & allergy notes",
          "Soft enough to pinch, firm enough to hold…",
          500,
        ) +
        field("origin", "", "hidden", r.origin || "Household", "") +
        field("parent", "", "hidden", r.parent || "", ""),
      "Save to our kitchen",
    );
  for (const i of r.ingredients || []) addIngredient(i.item, i.qty);
  window.scrollTo(0, 0);
}
async function saveDish({ item, qty, parent, ...d }, f) {
  const ingredients = [...f.querySelectorAll(".part")].map((el) => ({
    item: el.querySelector("select").value,
    qty: +el.querySelector("input").value,
  }));
  const x = await api("/recipes/notebook", "POST", {
    ...d,
    measured: d.measured === "on",
    minutes: +d.minutes,
    parent: +parent || null,
    ingredients,
    key: f.dataset.key,
  });
  showDish(x.id);
}
views.recipes = async () => {
  const id = renderId;
  const [rs, items, status, examples] = await Promise.all([
    api("/recipes"),
    api("/items"),
    owner() ? plus("status") : {},
    owner() && S.demo ? api("/recipes/examples") : {},
  ]);
  if (renderId !== id) return;
  aiExamples = examples;
  cookbook = rs;
  pantry = items.filter((x) => x.category === "food");
  canGenerate = status.cloud;
  kitchenTab("book");
  if (requestedDish) {
    dishPage(requestedDish);
    requestedDish = 0;
  }
};

async function deviceKitchen(d, f) {
  const style = modeDish,
    stock = pantry
      .filter((x) => x.qty > 0 && (!x.expiry_date || x.expiry_date >= td()))
      .slice(0, 60)
      .map((x) => [x.name, x.qty, x.unit]);
  let model;
  try {
    model = await LanguageModel.create();
    const raw = await model.prompt(
      "Draft one " +
        style +
        " recipe for four. " +
        (style === "Practical"
          ? "Keep the method simple."
          : "Use a new texture or technique.") +
        " Use available ingredients where possible. Return only JSON with string keys name, extras (all ingredients and quantities), steps (one string, separate steps with newlines), cue (texture tips). Never promise allergen safety. Kitchen data: " +
        JSON.stringify(stock) +
        " Request: " +
        d.request,
    );
    if (!f.isConnected) return;
    const r = JSON.parse(raw.slice(raw.indexOf("{"), raw.lastIndexOf("}") + 1));
    if (
      !["name", "extras", "steps"].every(
        (k) => typeof r[k] === "string" && r[k].trim(),
      )
    )
      throw Error();
    recipeEditor({
      name: r.name,
      extras: r.extras,
      steps: r.steps,
      cue: String(r.cue || ""),
      servings: 4,
      origin: "AI draft",
    });
  } catch {
    throw Error(
      "The device could not draft that recipe. Try a local suggestion.",
    );
  } finally {
    model?.destroy();
  }
}
