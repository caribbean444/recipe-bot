const tg = window.Telegram?.WebApp;
tg?.ready();
tg?.expand();
const $ = (q) => document.querySelector(q),
  view = $("#view"),
  modal = $("dialog");
const icon = (n) =>
  `<svg aria-hidden="true"><use href="/static/icons.svg#${n}"/></svg>`;
const esc = (v) =>
  String(v ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
let state,
  tab = 0,
  filter = "",
  q = "",
  recipe,
  step = -1,
  timer,
  seq = 0;
function note(msg) {
  $("#toast").textContent = msg;
  clearTimeout(timer);
  timer = setTimeout(() => ($("#toast").textContent = ""), 3500);
}
async function api(path, method = "GET", body) {
  const res = await fetch("/api/" + path, {
    method,
    headers: {
      "Content-Type": "application/json",
      Authorization: "tma " + (tg?.initData || ""),
    },
    body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok)
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : "Проверьте длину полей и заполните все строки",
    );
  return data;
}
const btn = (a, t, c = "") =>
  `<button type="button" class="${c}" data-act="${a}">${t}</button>`;
const round = (a, i, label, c = "") =>
  `<button type="button" aria-label="${label}" class="round ${c}" data-act="${a}">${icon(i)}</button>`;
const photo = (r) =>
  r.tile != null
    ? `<div class="tile" style="background-position:${(r.tile % 2) * 100}% ${Math.floor(r.tile / 2) * 50}%"></div>`
    : r.photos?.cover
      ? `<img class="tile" src="data:image/jpeg;base64,${r.photos.cover}">`
      : `<div class="blank">${icon("utensils")}</div>`;
const star = (r) =>
  round(
    "star:" + r.id,
    "heart",
    r.favorite ? "Убрать из избранного" : "В избранное",
    r.favorite ? "liked" : "",
  );
const time = (r) => (r.minutes ? icon("clock") + r.minutes + " мин" : "");
const names = ["Книга", "Избранное", "Покупки"];
function render() {
  ++seq;
  recipe = null;
  step = -1;
  tg?.BackButton.hide();
  $("header").innerHTML =
    `<strong>${icon("chef-hat")}На вкус</strong>${state.demo ? '<span class="demo">Демо</span>' : ""}${btn("add", icon("plus") + "Рецепт", "primary")}`;
  $("nav").innerHTML = names
    .map((n, i) =>
      btn(
        "tab:" + i,
        icon(["book-open", "heart", "shopping-basket"][i]) +
          n +
          (i === 2 ? " · " + state.items.filter((x) => !x.done).length : ""),
        tab === i ? "active" : "",
      ),
    )
    .join("");
  if (tab === 2) return shopping();
  const rows = state.recipes.filter((r) => !tab || r.favorite);
  const all = [...new Set(rows.map((r) => r.collection))].sort();
  if (!all.includes(filter)) filter = "";
  view.innerHTML = `<h1>${tab ? "Избранное" : "Мои рецепты"} <sup>${rows.length}</sup></h1>
 <div class="search">${icon("search")}<input type="search" placeholder="Поиск по названию" value="${esc(q)}"></div>
 <div class="chips">${["", ...all].map((s, i) => btn("filter:" + i, esc(s || "Все"), filter === s ? "chosen" : "")).join("")}</div><div id="grid"></div>`;
  $(".chips").onclick = (e) => {
    let b = e.target.closest("button");
    if (!b) return;
    filter = ["", ...all][+b.dataset.act.split(":")[1]];
    $(".chosen").classList.remove("chosen");
    b.classList.add("chosen");
    cards();
  };
  $(".search input").oninput = (e) => {
    q = e.target.value;
    cards();
  };
  cards();
}
function cards() {
  const rows = state.recipes.filter(
    (r) =>
      (!tab || r.favorite) &&
      (!filter || r.collection === filter) &&
      r.title.toLowerCase().includes(q.trim().toLowerCase()),
  );
  $("#grid").innerHTML =
    rows
      .map(
        (r) =>
          `<article><button data-act="open:${r.id}" class="entry"><div class="pic">${photo(r)}</div><section><small>${esc(r.collection)}</small><h3>${esc(r.title)}</h3><span class="meta">${time(r)} ${icon("users")} ${r.portions}</span></section></button>${star(r)}</article>`,
      )
      .join("") ||
    '<p class="empty">Здесь пока пусто. Попробуйте другую коллекцию или добавьте рецепт.</p>';
}
function shopping() {
  view.innerHTML = `<h1>Покупки</h1><form id="newItem"><input maxlength="500" required placeholder="Добавить продукт"><button class="primary" aria-label="Добавить">${icon("plus")}</button></form>
 ${state.items.map((i) => `<div class="line">${btn("tick:" + i.id, icon(i.done ? "check" : "shopping-basket") + esc(i.label), i.done ? "checked" : "")}${round("remove:" + i.id, "x", "Удалить")}</div>`).join("") || '<p class="empty">Добавьте ингредиенты из рецепта или запишите продукты здесь.</p>'}
 ${state.items.some((i) => i.done) ? btn("clear", "Очистить купленное", "light") : ""}`;
  $("#newItem").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api("shopping", "POST", [$("#newItem input").value]);
      await reload();
    } catch (err) {
      note(err.message);
    }
  };
}
async function reload() {
  state = await api("book");
  render();
}
async function openRecipe(id) {
  const request = ++seq,
    r = await api("recipes/" + id);
  if (request !== seq) return;
  recipe = r;
  step = -1;
  tg?.BackButton.show();
  $("header").innerHTML =
    btn("back", icon("arrow-left") + "Назад") +
    round("edit", "pencil", "Редактировать") +
    star(r);
  view.innerHTML = `<div class="detail"><div><div class="pic">${photo(r)}</div><small>${esc(r.collection)}</small><h1>${esc(r.title)}</h1><div class="meta">${time(r)} ${icon("users")}Порций · ${r.portions}</div>
 ${r.source ? `<a href="${esc(r.source)}" target="_blank" rel="noopener noreferrer">Открыть источник ↗</a>` : ""}</div><div><h2>Ингредиенты</h2>
 ${r.ingredients.map((s, i) => `<label class="line"><input type="checkbox" checked value="${i}">${esc(s)}</label>`).join("")}
 ${btn("buy", icon("shopping-basket") + "В покупки", "light wide")}</div></div>
 <h2>Приготовление</h2>${btn("cook", icon("play") + "Готовить по шагам", "primary wide")}
 ${r.steps.map((s, i) => `<div class="step"><b>${i + 1}</b><div>${esc(s)}${stepImage(i)}</div></div>`).join("")}
 ${btn("delete", "Удалить рецепт", "danger")}`;
  window.scrollTo(0, 0);
}
function stepImage(i) {
  const photo = recipe.photos[i];
  return photo
    ? `<img src="data:image/jpeg;base64,${photo}" alt="Шаг ${i + 1}">`
    : "";
}
function cook(i) {
  step = i;
  const n = recipe.steps.length;
  $("header").innerHTML = btn("back", icon("arrow-left") + "К рецепту");
  view.innerHTML = `<section class="cook"><small>${esc(recipe.title)}</small><h1>Шаг ${i + 1} из ${n}</h1><progress value="${i + 1}" max="${n}"></progress>${stepImage(i)}<p>${esc(recipe.steps[i])}</p><div class="actions">${i ? round("prev", "arrow-left", "Назад") : ""}${btn(i + 1 === n ? "back" : "next", i + 1 === n ? "Готово" : "Дальше " + icon("arrow-right"), "primary")}</div></section>`;
  window.scrollTo(0, 0);
}
function editor(r) {
  const field = (k, title, v, max, number = false) =>
    `<label>${title}<input required name="${k}" value="${esc(v)}" ${number ? `type="number" min="${k === "minutes" ? 0 : 1}" max="${max}"` : `maxlength="${max}"`}></label>`;
  modal.innerHTML = `<form id="edit"><div class="actions"><h2>${r ? "Изменить рецепт" : "Новый рецепт"}</h2>${round("close", "x", "Закрыть")}</div>
 ${
   r
     ? ""
     : `<div class="actions">${btn("link", "По ссылке", "chosen")}${btn("manual", "Вручную")}</div>
 <section id="link"><label>Ссылка на страницу блюда<input name="url" type="url" required placeholder="https://…" maxlength="2048"></label><p>Поддерживаются RussianFood, сайты из recipe-scrapers и страницы с разметкой Recipe. Сохраним доступные фото и источник.</p></section>`
 }
 <section id="manual" ${r ? "" : "hidden"}><fieldset ${r ? "" : "disabled"}>
 ${field("title", "Название", r?.title, 150)}${field("collection", "Коллекция", r?.collection || "Мои блюда", 50)}
 <div class="actions">${field("minutes", "Минут", r?.minutes ?? 30, 10080, true)}${field("portions", "Порций", r?.portions || 2, 99, true)}</div>
 <label>Ингредиенты · по одному на строку<textarea name="ingredients" required rows="4" placeholder="200 г творога&#10;1 яйцо">${esc(r?.ingredients.join("\n"))}</textarea></label>
 <label>Шаги · каждый с новой строки<textarea name="steps" required rows="5">${esc(r?.steps.join("\n"))}</textarea></label></fieldset></section>
 <p role="alert"></p><button class="primary wide">Сохранить</button></form>`;
  modal.showModal();
  const f = $("#edit");
  f.onsubmit = async (e) => {
    e.preventDefault();
    const d = Object.fromEntries(new FormData(f)),
      submit =
        f.querySelector("button[type=submit]") || f.querySelector(".wide");
    submit.disabled = true;
    submit.textContent = "Сохраняем…";
    const error = f.querySelector("[role=alert]");
    try {
      let id;
      if (d.url) id = await api("import", "POST", { url: d.url });
      else {
        for (const k of ["ingredients", "steps"])
          d[k] = d[k]
            .split("\n")
            .map((x) => x.trim())
            .filter(Boolean);
        id = await api(r ? "recipes/" + r.id : "recipes", r ? "PUT" : "POST", {
          ...d,
          source: r?.source,
        });
      }
      modal.close();
      q = filter = "";
      tab = 0;
      await reload();
      await openRecipe(id);
    } catch (err) {
      error.textContent = err.message;
    } finally {
      submit.disabled = false;
      submit.textContent = "Сохранить";
    }
  };
}
async function action(key) {
  const [a, id] = key.split(":");
  if (a === "tab") {
    tab = +id;
    q = filter = "";
    render();
    window.scrollTo(0, 0);
  }
  if (a === "open") await openRecipe(id);
  if (a === "back") {
    if (step >= 0) await openRecipe(recipe.id);
    else render();
  }
  if (a === "star") {
    await api("recipes/" + id + "/favorite", "POST");
    if (recipe) await openRecipe(id);
    else await reload();
  }
  if (a === "delete" && confirm("Удалить этот рецепт?")) {
    await api("recipes/" + recipe.id, "DELETE");
    await reload();
  }
  if (a === "add" || a === "edit") editor(a === "edit" ? recipe : null);
  if (a === "close") modal.close();
  if (a === "manual" || a === "link") {
    const manual = a === "manual";
    $("#link").hidden = manual;
    $("#link input").disabled = manual;
    $("#manual").hidden = !manual;
    $("fieldset").disabled = !manual;
    modal.querySelector(".chosen").classList.remove("chosen");
    modal.querySelector("[data-act=" + a + "]").classList.add("chosen");
  }
  if (a === "cook" || a === "next" || a === "prev")
    cook(a === "cook" ? 0 : step + (a === "next" ? 1 : -1));
  if (a === "buy") {
    const labels = [...view.querySelectorAll("input:checked")].map(
      (el) => recipe.ingredients[+el.value],
    );
    if (!labels.length) return note("Выберите продукты");
    await api("shopping", "POST", labels);
    state.items = (await api("book")).items;
    note("Список покупок обновлён");
    $("nav button:last-child").innerHTML =
      icon("shopping-basket") +
      "Покупки · " +
      state.items.filter((i) => !i.done).length;
  }
  if (["tick", "remove", "clear"].includes(a)) {
    await api(
      "shopping" + (id ? "/" + id : ""),
      a === "tick" ? "POST" : "DELETE",
    );
    await reload();
  }
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-act]");
  if (b) action(b.dataset.act).catch((err) => note(err.message));
});
tg?.BackButton.onClick(() => {
  if (modal.open) modal.close();
  else action("back").catch((e) => note(e.message));
});
reload().catch((err) => (view.textContent = err.message));
