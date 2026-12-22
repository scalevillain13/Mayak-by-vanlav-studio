const $ = (id) => document.getElementById(id),
  esc = (v) =>
    String(v ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
const icon = (s) => '<i data-lucide="' + s + '"></i>',
  fmt = (n) => n.toLocaleString("ru"),
  icons = () => lucide.createIcons();
const names = ["Поиск лидов", "Сохранённые", "В работе", "Клиенты", "Архив"],
  states = ["Новый", "Сохранён", "В работе", "Клиент", "Архив"],
  symbols = [
    "search",
    "bookmark",
    "briefcase-business",
    "handshake",
    "archive",
  ],
  maps = ["Не проверено", "Есть карточка", "Не найдено"];
const modes = {
  "": ["Все", "layers"],
  none: ["Сайт не указан", "globe"],
  bad: ["Замечания", "triangle-alert"],
  crm: ["CRM", "users"],
  ai: ["ИИ-ассистент", "bot"],
  auto: ["Автоматизация", "zap"],
  maps: ["Карты", "map-pin-off"],
  fresh: ["Не проверены", "scan-line"],
  error: ["Ошибки", "circle-help"],
  hot: ["70+", "flame"],
  review: ["Оценка ИИ", "sparkles"],
};
let meta,
  cloud = false,
  checking = false;
let mode = "",
  tab = 0,
  page = 1,
  rows = [],
  seq = 0,
  timer,
  typing,
  current,
  params = {};
const options = (ls, sel) =>
  ls
    .map(
      (x) =>
        "<option " + (x === sel ? "selected" : "") + ">" + esc(x) + "</option>",
    )
    .join("");
async function api(url, data) {
  const r = await fetch(
    "/" + url,
    data
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Mayak": "1" },
          body: JSON.stringify(data),
        }
      : {},
  );
  if (!r.ok)
    throw Error(
      (await r.json().catch(() => ({}))).error || "Ошибка " + r.status,
    );
  return r.json();
}
function locationName(r) {
  return (r.city && r.approx ? "~ " : "") + (r.city || "Город не указан");
}
const link = (s) => (/^https?:\/\//i.test(s) ? s : "https://" + s);
function badge(r) {
  let [t, c] = r.busy
    ? ["Проверяем…", ""]
    : !r.site
      ? ["Не указан", "orange"]
      : r.bad
        ? ["Есть замечания", "red"]
        : r.result.error
          ? ["Нет данных", ""]
          : r.stamp
            ? ["Без замечаний", "green"]
            : ["Не проверен", ""];
  return '<span class="tag ' + c + '">' + t + "</span>";
}
function draw(r, i) {
  let tel = r.phone.split(";")[0];
  return (
    '<div class="row" onclick="detail(' +
    i +
    ')" tabindex="0" onkeydown="if(event.key===\'Enter\' && event.target===this)detail(' +
    i +
    ')"><div><b>' +
    scoreTag(r) +
    esc(r.name) +
    "</b><small>" +
    esc(r.niche) +
    (r.status !== "Новый" ? " · " + r.status : "") +
    "</small></div><div>" +
    esc(locationName(r)) +
    "<small>" +
    esc(r.address || (r.region !== r.city ? r.region : "") || "—") +
    "</small></div><div>" +
    badge(r) +
    "<small>" +
    esc(r.site.replace(/^https?:\/\//, "").split("/")[0] || r.social || "") +
    "</small></div><div>" +
    (tel
      ? '<a onclick="event.stopPropagation()" href="tel:' +
        tel.replace(/[^+0-9]/g, "") +
        '">' +
        esc(tel) +
        "</a>"
      : esc(r.email || r.social || "—")) +
    "<small>" +
    esc(tel ? r.email : "") +
    '</small></div><button title="' +
    (r.status === "Новый"
      ? "Сохранить"
      : r.status === "Сохранён"
        ? "Убрать из сохранённых"
        : "Открыть") +
    '" class="star ' +
    (r.status === "Сохранён" ? "on" : "") +
    '" onclick="event.stopPropagation();mark(' +
    i +
    ')">' +
    icon(
      ["Новый", "Сохранён"].includes(r.status) ? "bookmark" : "chevron-right",
    ) +
    "</button></div>"
  );
}
function criteria() {
  const city = $("city").value.trim(),
    match = meta.cities.find((c) => norm(c) === norm(city));
  params = {
    ...(params.day ? { day: params.day } : {}),
    niche: $("niche").value,
    city: match || city,
    contact: $("contact").checked ? "1" : "",
    text: $("query").value.trim(),
  };
}
async function load(p = 1) {
  if (view) return openPanel(view);
  const id = ++seq;
  clearTimeout(timer);
  let q = new URLSearchParams({
    ...params,
    page: p,
    status: tab ? states[tab] : "",
    filter: mode,
  });
  $("export").href = "/export?" + q;
  $("rows").style.opacity = 0.5;
  try {
    const data = await api("search?" + q);
    if (id !== seq) return;
    page = data.page;
    rows = data.rows;
    $("nav").innerHTML = names
      .map(
        (n, i) =>
          (i === 1 ? "<p>Мои лиды</p>" : "") +
          '<button class="' +
          (tab === i ? "active" : "") +
          '" onclick="switchTab(' +
          i +
          ')">' +
          icon(symbols[i]) +
          n +
          (i ? "<span>" + (data.counts[states[i]] || 0) + "</span>" : "") +
          "</button>",
      )
      .join("");
    $("title").textContent = $("section").textContent = params.day
      ? "Подборка"
      : names[tab];
    $("chips").innerHTML = Object.entries(modes)
      .map(
        ([k, [name, s]]) =>
          '<button class="' +
          (k === mode ? "active" : "") +
          '" onclick="mode=\'' +
          k +
          "';load()\">" +
          icon(s) +
          name +
          "</button>",
      )
      .join("");
    const tips = {
      none: "Ссылка отсутствует в OpenStreetMap. Проверьте поисковик и карты перед обращением.",
      maps: "Здесь появятся лиды, у которых вы отметили «Не найдено» в Яндексе или 2ГИС.",
      bad: "Замечания по HTML главной страницы. Дата в копирайте сама по себе не доказывает, что сайт устарел.",
      crm: "На странице есть форма или онлайн-запись. Уточните, как обрабатывают заявки.",
      ai: "На сайте есть раздел вопросов и ответов. Уточните, сколько времени уходит на повторяющиеся вопросы.",
      auto: "Есть признаки записи или корзины. Уточните, как обрабатывают заказы и напоминания.",
      fresh:
        "Кнопка проверки обработает до 20 сайтов на этой странице. Результаты появятся в фильтрах.",
      error: "Страницу не удалось прочитать. Откройте её вручную.",
    };
    $("tip").textContent = [params.day, tips[mode]].filter(Boolean).join(" · ");
    $("count").textContent = fmt(data.count);
    $("rows").innerHTML = rows.length
      ? '<div class="row th"><div>Компания</div><div>Город</div><div>Сайт</div><div>Контакты</div></div>' +
        rows.map(draw).join("")
      : '<p style="padding:24px;text-align:center">Здесь пока нет компаний. Проверьте город и фильтры.</p>';
    $("batch").disabled =
      checking || data.jobs > 0 || (!rows.length && mode === "fresh");
    $("batch").innerHTML =
      icon("scan-line") +
      (data.jobs
        ? "Проверяем · " + data.jobs
        : rows.some((r) => r.site)
          ? "Проверить сайты"
          : "К непроверенным сайтам");
    $("batch").title = "Проверить сайты на этой странице";
    $("pages").innerHTML =
      '<button onclick="turn(-1)" ' +
      (page === 1 ? "disabled" : "") +
      ">" +
      icon("arrow-left") +
      "</button>" +
      page +
      " из " +
      Math.max(1, Math.ceil(data.count / 20)) +
      '<button onclick="turn(1)" ' +
      (page * 20 >= data.count ? "disabled" : "") +
      ">" +
      icon("arrow-right") +
      "</button>";
    icons();
    if (data.jobs) timer = setTimeout(() => load(page), 1700);
    if (current && $("card").open) {
      let r = rows.find((x) => x.id === current.id);
      if (r) {
        current = r;
        $("analysis").innerHTML = report(r);
      }
    }
  } catch (e) {
    $("rows").textContent =
      "Не удалось загрузить базу. Проверьте, запущен ли Маяк.";
    console.error(e);
  } finally {
    if (seq === id) $("rows").style.opacity = 1;
  }
}
function turn(n) {
  load(page + n);
  $("chips").scrollIntoView();
}
function switchTab(i, day) {
  showFinder();
  params = day ? { day } : {};
  tab = i;
  mode = "";
  document.body.classList.remove("hide");
  $("niche").value = "";
  $("city").value = $("query").value = "";
  $("contact").checked = false;
  criteria();
  load();
  window.scrollTo(0, 0);
}
document.addEventListener("click", (e) => {
  if (matchMedia("(max-width:920px)").matches && e.target === document.body)
    document.body.classList.remove("hide");
});
async function mark(i) {
  let r = rows[i];
  if (!states.slice(0, 2).includes(r.status)) return detail(i);
  await api("save", {
    id: r.id,
    status: r.status === "Новый" ? "Сохранён" : "Новый",
  });
  load(page);
}
async function batch(ids = rows.filter((r) => r.site).map((r) => r.id)) {
  if (!ids.length) {
    mode = "fresh";
    return load();
  }
  if (checking) return;
  checking = true;
  try {
    for (let i = 0; i < ids.length; i += cloud ? 4 : 20) {
      $("batch").disabled = true;
      $("batch").textContent = "Проверяем сайты… " + i + " / " + ids.length;
      await api("audit", { ids: ids.slice(i, i + (cloud ? 4 : 20)) });
    }
  } catch (e) {
    alert("Проверка прервалась. Попробуйте ещё раз.");
  } finally {
    checking = false;
    load(page);
  }
}
function report(r) {
  let t = r.result;
  const tip = (a, b) =>
    '<div class="hint"><b>' + a + "</b><br>" + esc(b) + "</div>";
  if (!r.site)
    return tip(
      "Сайт не указан в базе",
      "Проверьте карты, соцсети и поиск. Если отдельного сайта действительно нет, предложите страницу с услугами, ценами и заявкой.",
    );
  if (r.busy) return "Проверяем главную страницу…";
  return (
    badge(r) +
    " " +
    esc(r.stamp || "") +
    '<p><button class="btn" onclick="batch([current.id])">' +
    (r.stamp ? "Повторить проверку" : "Проверить сайт") +
    "</button></p>" +
    (t.error ? tip("Проверьте вручную", t.error) : "") +
    (r.bad
      ? tip(
          "Обновление сайта",
          t.flags.join(". ") + ". Проверьте на телефоне перед обращением.",
        )
      : "") +
    (r.crm
      ? tip(
          "CRM",
          (t.book
            ? "Есть запись или бронирование. "
            : "Найдена форма, уточните её назначение. ") +
            "Спросите, где фиксируют обращения и как контролируют повторный контакт.",
        )
      : "") +
    (r.ai
      ? tip(
          "ИИ-ассистент",
          "На странице есть раздел вопросов. Узнайте, как часто менеджеры отвечают на эти вопросы вручную.",
        )
      : "") +
    (r.autom
      ? tip(
          "Автоматизация",
          t.book
            ? "Есть онлайн-запись. Как отправляют напоминания и подтверждают визит?"
            : "Есть признаки корзины. Как переносят заказы в учётную систему?",
        )
      : "") +
    (t.flags && !r.bad && !r.crm && !r.ai && !r.autom
      ? "Явных признаков не найдено. Проверьте дизайн и путь клиента вручную."
      : "")
  );
}
function detail(i) {
  let r = (current = rows[i]),
    q = encodeURIComponent([r.city, r.name, r.address].join(" "));
  const ext = (url, text) =>
    '<a target="_blank" rel="noopener noreferrer" href="' +
    esc(url) +
    '">' +
    esc(text) +
    " ↗</a>";
  $("card").innerHTML =
    '<button class="close" onclick="card.close()">✕</button><h2>' +
    esc(r.name) +
    "</h2><p>" +
    esc([r.niche, locationName(r), r.address].filter(Boolean).join(" · ")) +
    "<br>" +
    ext(
      "https://www.openstreetmap.org/" +
        (r.id.startsWith("n") ? "node" : "way") +
        "/" +
        r.id.slice(1),
      "Источник и точка на карте",
    ) +
    "</p><p>" +
    [
      esc(r.phone),
      esc(r.email),
      esc(r.social),
      r.site ? ext(link(r.site), r.site) : "",
      ext("https://yandex.ru/search/?text=" + q, "Найти сайт"),
    ]
      .filter(Boolean)
      .join("<br>") +
    '</p><h3>Что предложить</h3><div id="analysis">' +
    report(r) +
    "</div><h3>Проверка на картах вручную</h3><label>" +
    ext("https://yandex.ru/maps/?text=" + q, "Яндекс") +
    '<select id="ya">' +
    options(maps, r.ya) +
    "</select></label><label>" +
    ext("https://2gis.ru/search/" + q, "2ГИС") +
    '<select id="gis">' +
    options(maps, r.gis) +
    '</select></label><h3>Статус лида</h3><select id="status">' +
    options(states, r.status) +
    '</select><h3>Заметка</h3><textarea rows="3" maxlength="1600" id="note">' +
    esc(r.note) +
    '</textarea><button class="primary" onclick="save()">Сохранить изменения</button>';
  extraCard(r);
  $("card").showModal();
  $("card").scrollTop = 0;
}
async function save() {
  if (
    $("status").value === "Новый" &&
    ($("reminder").value || Number($("amount").value) || $("contactLog").value)
  )
    $("status").value = "Сохранён";
  await api("save", {
    id: current.id,
    ...Object.fromEntries(
      ["ya", "gis", "status", "note", "amount", "reminder", "contactLog"].map(
        (k) => [k, $(k).value],
      ),
    ),
  });
  $("card").close();
  load(page);
  notify("Изменения сохранены");
}
$("filters").onsubmit = (e) => {
  e.preventDefault();
  if (!validateCity()) return;
  criteria();
  load();
};
$("contact").onchange = () => {
  criteria();
  load();
};
$("query").oninput = () => {
  clearTimeout(typing);
  typing = setTimeout(() => {
    criteria();
    load();
  }, 300);
};
async function start() {
  icons();
  let m = await api("meta");
  meta = m;
  cloud = m.cloud;
  $("volume").textContent = fmt(m.total) + " компаний в базе";
  $("sources").textContent = m.sources
    .map((x) => x.source + " · импорт " + x.stamp)
    .join(", ");
  $("niche").innerHTML =
    '<option value="">Все ниши</option>' + options(m.groups, "Стоматологии");
  initV2();
  criteria();
  load();
}
window.addEventListener("DOMContentLoaded", () =>
  start().catch(() => {
    $("volume").textContent = "Ошибка подключения";
    $("tip").textContent =
      "Проверьте подключение к базе и импорт каталога по инструкции в README.";
  }),
);
