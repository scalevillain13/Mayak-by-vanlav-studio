let view = "",
  toastTimer,
  shots = [],
  cursor = 0;
const norm = (s) => s.trim().toLowerCase().replaceAll("ё", "е");
const money = (n) => fmt(Number(n)) + " ₽";
const scoreTag = (r) =>
  '<span class="score ' +
  (r.score >= 70 ? "priority" : "") +
  '" title="' +
  (r.model_score != null ? "Оценка ИИ" : "Приоритет по правилам") +
  '">' +
  r.score +
  "</span>";
function notify(message) {
  $("toast").textContent = message;
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").hidden = true), 4000);
}
window.addEventListener("unhandledrejection", (e) => {
  if ($("card").open) {
    $("feedback").textContent = e.reason.message;
    $("feedback").scrollIntoView();
  } else notify(e.reason.message);
});
function validateCity() {
  const v = norm($("city").value);
  const found = meta.cities.find((c) => norm(c) === v);
  if (!v || found) {
    $("city").value = found || "";
    closeCities();
    return true;
  }
  $("city").focus();
  notify("Выберите город из справочника");
  return false;
}
function closeCities() {
  $("cities").hidden = true;
  $("city").setAttribute("aria-expanded", "false");
}
function pickCity(c) {
  $("city").value = c;
  closeCities();
  criteria();
  load();
}
function renderCities(all = false) {
  const v = all ? "" : norm($("city").value);
  const list = meta.cities
    .filter((c) => norm(c).includes(v))
    .sort(
      (a, b) => Number(norm(b).startsWith(v)) - Number(norm(a).startsWith(v)),
    );
  if (!v) {
    const first = [
      "Москва",
      "Санкт-Петербург",
      "Казань",
      "Екатеринбург",
      "Новосибирск",
      "Краснодар",
      "Нижний Новгород",
      "Самара",
      "Ростов-на-Дону",
      "Уфа",
    ];
    list.sort(
      (a, b) =>
        (first.includes(a) ? first.indexOf(a) : 100) -
        (first.includes(b) ? first.indexOf(b) : 100),
    );
  }
  const box = $("cities");
  box.hidden = false;
  $("city").setAttribute("aria-expanded", "true");
  box.innerHTML =
    (!v
      ? '<button role="option" type="button" data-city="">Все города РФ</button>'
      : "") +
    list
      .map(
        (c) =>
          '<button type="button" role="option" data-city="' +
          esc(c) +
          '">' +
          esc(c) +
          "</button>",
      )
      .join("") +
    (list.length ? "" : "<p>Город не найден</p>");
  cursor = -1;
  box.scrollTop = 0;
}
function initV2() {
  $("more").innerHTML =
    "<p>Студия</p>" +
    Object.entries(panels)
      .map(
        ([k, [t, i]]) =>
          '<button data-panel="' +
          k +
          '" onclick="openPanel(\'' +
          k +
          "')\">" +
          icon(i) +
          t +
          "</button>",
      )
      .join("");
  const input = $("city");
  input.onfocus = () => {
    input.select();
    renderCities(true);
  };
  input.onclick = () => {
    if ($("cities").hidden) renderCities(true);
  };
  input.oninput = () => renderCities();
  input.onkeydown = (e) => {
    if (e.key === "Escape") {
      closeCities();
      return;
    }
    if (!["ArrowDown", "ArrowUp", "Enter"].includes(e.key)) return;
    if ($("cities").hidden && e.key !== "Enter") renderCities(true);
    const opts = $("cities").querySelectorAll("button");
    if (!opts.length || $("cities").hidden) return;
    if (e.key === "Enter") {
      if (cursor >= 0 || norm(input.value)) {
        e.preventDefault();
        pickCity(opts[Math.max(0, cursor)].dataset.city);
      }
      return;
    }
    e.preventDefault();
    opts[cursor]?.classList.remove("selected");
    cursor = Math.min(
      opts.length - 1,
      Math.max(0, cursor + (e.key === "ArrowDown" ? 1 : -1)),
    );
    opts[cursor].classList.add("selected");
    opts[cursor].scrollIntoView({ block: "nearest" });
  };
  $("clearCity").onclick = (e) => {
    e.preventDefault();
    pickCity("");
  };
  $("cities").onclick = (e) => {
    const b = e.target.closest("button");
    if (b) pickCity(b.dataset.city);
  };
  document.addEventListener("pointerdown", (e) => {
    if (!e.target.closest(".citybox")) closeCities();
  });
  document.addEventListener("focusin", (e) => {
    if (!e.target.closest(".citybox")) closeCities();
  });
}
const panels = {
  board: ["Воронка", "columns-3"],
  stats: ["Аналитика", "chart-no-axes-column"],
  daily: ["Подборки", "calendar-days"],
};
function showFinder() {
  view = "";
  $("panel").hidden = true;
  $("finder").hidden = false;
  $("export").hidden = false;
  document
    .querySelectorAll("#more button")
    .forEach((b) => b.classList.remove("active"));
}
async function openPanel(k) {
  const id = ++seq;
  clearTimeout(timer);
  clearTimeout(typing);
  view = k;
  document.body.classList.remove("hide");
  $("finder").hidden = true;
  $("export").hidden = true;
  $("panel").hidden = false;
  $("section").textContent = panels[k][0];
  document
    .querySelectorAll("aside button")
    .forEach((b) => b.classList.toggle("active", b.dataset.panel === k));
  const data = await api(k === "daily" ? "daily" : "board");
  if (id !== seq) return;
  $("panel").innerHTML =
    '<div class="line"><h1>' +
    panels[k][0] +
    '</h1><button class="btn" onclick="switchTab(0)">' +
    icon("search") +
    ' Найти лиды</button></div><div id="content"></div>';
  if (k === "daily") dailyPanel(data);
  else {
    rows = data.rows;
    meta.today = data.today;
    const won = rows.filter((r) => r.status === "Клиент"),
      active = rows.filter((r) => r.status !== "Клиент");
    const sum = (rs) => rs.reduce((n, r) => n + Number(r.amount), 0);
    const due = active.filter((r) => r.reminder && r.reminder <= meta.today);
    const metrics = [
      ["Активные сделки", active.length],
      ["Потенциал", money(sum(active))],
      ["Выручка по завершённым", money(sum(won))],
      [
        "Доля завершённых",
        rows.length ? Math.round((won.length * 100) / rows.length) + "%" : "—",
      ],
    ];
    $("content").innerHTML =
      '<div class="metrics">' +
      metrics
        .map(([t, v]) => "<div>" + esc(t) + "<b>" + v + "</b></div>")
        .join("") +
      "</div>" +
      (due.length
        ? '<div class="hint">Пора связаться ' +
          due
            .map(
              (r) =>
                '<button class="btn" onclick="detail(' +
                rows.indexOf(r) +
                ')">' +
                esc(r.name) +
                " · " +
                r.reminder +
                "</button>",
            )
            .join("") +
          "</div>"
        : "");
    if (k === "board") {
      $("content").innerHTML +=
        '<p>Добавьте компанию закладкой в поиске. Перетащите карточку или выберите этап внутри неё.</p><div class="board">' +
        data.stages
          .map((s, i) => {
            const deals = rows.filter((r) => r.status === s);
            return (
              '<div class="lane" data-index="' +
              i +
              '"><b>' +
              data.labels[i] +
              " · " +
              deals.length +
              "</b><small>" +
              money(sum(deals)) +
              "</small>" +
              deals
                .map(
                  (r) =>
                    '<button class="deal" draggable="true" data-id="' +
                    esc(r.id) +
                    '" onclick="detail(' +
                    rows.indexOf(r) +
                    ')"><b>' +
                    scoreTag(r) +
                    esc(r.name) +
                    "</b><small>" +
                    esc(r.city) +
                    " · " +
                    esc(r.niche) +
                    "</small><strong>" +
                    money(r.amount) +
                    "</strong>" +
                    (r.reminder
                      ? "<small>" + esc(r.reminder) + "</small>"
                      : "") +
                    "</button>",
                )
                .join("") +
              "</div>"
            );
          })
          .join("") +
        "</div>";
      document
        .querySelectorAll(".deal")
        .forEach(
          (el) =>
            (el.ondragstart = (e) =>
              e.dataTransfer.setData("text/plain", el.dataset.id)),
        );
      document.querySelectorAll(".lane").forEach((el) => {
        el.ondragover = (e) => {
          e.preventDefault();
          el.classList.add("over");
        };
        el.ondragleave = () => el.classList.remove("over");
        el.ondrop = async (e) => {
          e.preventDefault();
          const id = e.dataTransfer.getData("text/plain");
          if (rows.some((r) => r.id === id)) {
            await api("save", { id, status: data.stages[el.dataset.index] });
            openPanel(k);
          }
        };
      });
    } else {
      const group = (keys, key, title) =>
        '<div class="group"><h2>' +
        title +
        "</h2>" +
        keys
          .map((s, i) => {
            let a = rows.filter((r) => r[key] === s);
            return (
              '<div class="bar"><span>' +
              esc(key === "status" ? data.labels[i] : s) +
              '</span><div><i style="width:' +
              (100 * a.length) / Math.max(1, rows.length) +
              '%"></i></div><b>' +
              a.length +
              "</b><span>" +
              money(sum(a)) +
              "</span></div>"
            );
          })
          .join("") +
        "</div>";
      $("content").innerHTML +=
        group(data.stages, "status", "Сделки по этапам") +
        group(
          [...new Set(rows.map((r) => r.niche))],
          "niche",
          "Сделки по нишам",
        ) +
        "<p>Доля завершённых учитывает все карточки в воронке, кроме архива. В выручку входит указанная сумма завершённых сделок.</p>";
    }
  }
  icons();
}
function dailyPanel(d) {
  const c = d.config;
  const select = (k, list, all) =>
    '<select id="daily' +
    k +
    '"><option value="">' +
    all +
    "</option>" +
    options(list, c[k]) +
    "</select>";
  const flags = {
    ai: "RuBERT",
    visual: "Браузер",
    ya: "Яндекс",
    gis: "2ГИС",
    cron: "Расписание",
  };
  $("content").innerHTML =
    '<div class="group"><h2>Ежедневный поиск</h2><p>Новые для вас компании с контактами из текущей базы. Уже выбранные карточки повторно не попадут в подборку.</p><div class="config">' +
    select("niche", meta.groups, "Все ниши") +
    select("city", meta.cities, "Все города") +
    '<select id="dailyfilter">' +
    Object.entries(modes)
      .filter(([k]) => k !== "maps")
      .map(
        ([k, [t]]) =>
          '<option value="' +
          k +
          '" ' +
          (k === c.filter ? "selected" : "") +
          ">" +
          t +
          "</option>",
      )
      .join("") +
    '</select><label>Лимит <input id="dailylimit" type="number" min="1" max="100" value="' +
    c.limit +
    '"></label></div><div class="buttons"><label><input id="enabled" type="checkbox" ' +
    (c.enabled ? "checked" : "") +
    ">Ежедневно с 09:00 МСК</label></div><p>" +
    (cloud
      ? "Для автозапуска на Vercel нужен CRON_SECRET."
      : "Автопоиск работает, пока запущен сервер на Mac.") +
    ' Ручная подборка занимает сегодняшний выпуск.</p><div class="buttons"><button class="primary" onclick="configure(false)">Сохранить</button><button class="btn" onclick="configure(true)">Собрать сегодня</button></div></div><div class="group"><h2>Сервисы</h2><p>Доступность по настройкам сервера. Для подключения см. README.</p><div class="buttons">' +
    Object.entries(flags)
      .map(
        ([k, v]) =>
          '<span class="tag ' +
          (meta.connected[k] ? "green" : "") +
          '">' +
          v +
          " · " +
          (meta.connected[k] ? "настроено" : "не подключено") +
          "</span>",
      )
      .join("") +
    "</div></div>" +
    d.reports
      .map(
        (r) =>
          '<div class="group"><h2>' +
          esc(r.day) +
          '</h2><p class="pre">' +
          esc(r.summary) +
          '</p><button class="btn" onclick="showDay(\'' +
          r.day +
          "')\">Открыть подборку</button></div>",
      )
      .join("");
}
async function configure(run) {
  let data = { enabled: $("enabled").checked };
  for (let k of ["city", "niche", "limit", "filter"])
    data[k] = $("daily" + k).value;
  await api("daily", data);
  if (run) {
    const res = await api("collect", {});
    notify(res.message.split("\n")[0]);
  } else notify("Настройки сохранены");
  openPanel("daily");
}
function showDay(day) {
  switchTab(0, day);
}
function servicesFor(r) {
  let a = [];
  if (!r.site || r.bad) a.push(["Сайт", 20990]);
  if (r.crm) a.push(["CRM", 8800]);
  if (r.ai) a.push(["ИИ-ассистент", 0]);
  if (r.autom) a.push(["Автоматизация", 5800]);
  return a;
}
function proposal(r) {
  let intro = "Здравствуйте! Я из студии Vanlav. ";
  let detail = !r.site
    ? "Подскажите, есть ли у «" +
      r.name +
      "» свой сайт? Если пока нет, можем сделать страницу с услугами и удобной формой обращения."
    : r.bad
      ? "Проверил сайт «" +
        r.name +
        "». " +
        (r.result.flags.includes("Страница открылась по HTTP")
          ? "Страница открылась по HTTP. Можем проверить переход на HTTPS и настроить перенаправление."
          : r.result.flags.includes("Телефон без ссылки для звонка")
            ? "В коде страницы не нашёл ссылки для звонка. Можем проверить, удобно ли посетителям звонить с телефона."
            : "Предлагаю проверить на смартфоне, как посетитель находит услуги и оставляет заявку.")
      : r.autom
        ? "Как в «" +
          r.name +
          "» подтверждают " +
          (r.result.book ? "записи" : "заказы") +
          "? Можем автоматизировать подтверждения и напоминания."
        : r.ai
          ? "Как часто сотрудники «" +
            r.name +
            "» отвечают на одни и те же вопросы? Можем подготовить ИИ-ассистента по вашим материалам."
          : r.crm
            ? "Как в «" +
              r.name +
              "» отслеживают обращения с сайта? Можем подключить передачу заявок в CRM."
            : "Хотел узнать, как «" +
              r.name +
              "» принимает заявки онлайн. Можем посмотреть путь клиента от первого визита до обращения.";
  return (
    intro + detail + (detail.includes("?") ? "" : " Прислать короткий план?")
  );
}
function extraCard(r) {
  shots = [];
  const review = JSON.parse(r.summary || "{}");
  const offers = servicesFor(r),
    price = offers.reduce((n, a) => n + a[1], 0);
  $("analysis").insertAdjacentHTML(
    "beforebegin",
    '<div id="feedback"></div><div class="hint" id="rank">' +
      rankText(r) +
      "</div>",
  );
  $("analysis").insertAdjacentHTML(
    "afterend",
    '<div class="buttons">' +
      (r.site
        ? '<button class="btn" onclick="inspectLead(\'visual\')">Снимки сайта</button>'
        : "") +
      '<button class="btn" onclick="inspectLead(\'ai\')">ИИ-оценка</button>' +
      (r.site
        ? '<button class="btn" onclick="inspectLead(\'vision\')">ИИ-аудит дизайна</button>'
        : "") +
      '</div><small>RuBERT подбирает тему по тексту сайта. Аудит дополнительно проверяет вёрстку в двух размерах окна. Первый запуск может занять до минуты.</small><div id="pictures"></div><div id="advice" class="pre">' +
      esc(review.summary) +
      "</div><h3>Предложение Vanlav</h3>" +
      (offers.length
        ? '<div class="hint">' +
          offers
            .map(([t, v]) => t + " · " + (v ? money(v) : "по запросу"))
            .join("<br>") +
          (price ? "<br><b>Ориентир от " + money(price) + "</b>" : "") +
          "</div>"
        : "") +
      '<textarea id="pitch" rows="6"></textarea><div class="buttons"><button class="btn" onclick="copyPitch(this)">Копировать</button><button class="btn" onclick="printReport()">Отчёт PDF</button></div>',
  );
  $("pitch").value = review.pitch || proposal(r);
  for (let k of ["ya", "gis"]) {
    if (!meta.connected[k]) {
      $(k).parentElement.insertAdjacentHTML(
        "afterend",
        '<small>Поиск по ссылке доступен без ключа. <a target="_blank" rel="noopener noreferrer" href="' +
          (k === "ya"
            ? "https://developer.tech.yandex.ru/"
            : "https://docs.2gis.com/platform-manager/demo-key") +
          '">Получить ключ API ↗</a></small>',
      );
      continue;
    }
    $(k).parentElement.insertAdjacentHTML(
      "afterend",
      '<button class="apiMap" onclick="inspectLead(\'' +
        k +
        "')\">Поиск через API " +
        (k === "ya" ? "Яндекса" : "2ГИС") +
        ' ↗</button><div id="matches' +
        k +
        '"></div>',
    );
  }
  $("status").innerHTML = options(["Новый", ...meta.stages, "Архив"], r.status);
  $("status").insertAdjacentHTML(
    "afterend",
    '<div class="fields"><div>Сумма, ₽<input type="number" min="0" max="10000000000" id="amount" value="' +
      r.amount +
      '"></div><div>Напомнить<input type="date" id="reminder" value="' +
      esc(r.reminder) +
      '"></div></div>' +
      (price
        ? '<button class="apiMap" onclick="$(\'amount\').value=' +
          price +
          '">Взять сумму предложения</button>'
        : "") +
      "<small>Выберите «Сохранён» для добавления в воронку, «Клиент» для завершения.</small>",
  );
  $("note").insertAdjacentHTML(
    "afterend",
    '<h3>Записать контакт</h3><textarea placeholder="Звонок, ответ клиента, следующий шаг" id="contactLog" rows="2" maxlength="1000"></textarea>',
  );
  $("card").insertAdjacentHTML(
    "beforeend",
    '<h3>История · МСК</h3><div id="events">Загрузка…</div>',
  );
  api("history/" + encodeURIComponent(r.id)).then((d) => {
    if (current.id === r.id)
      $("events").innerHTML =
        d.events
          .map(
            (e) =>
              '<div class="hint pre"><small>' +
              esc(e.stamp.slice(0, 16).replace("T", " ")) +
              "</small>" +
              esc(e.body) +
              "</div>",
          )
          .join("") || "Пока нет записей";
  });
}
function rankText(r) {
  return (
    "<b>Приоритет " +
    r.score +
    "/100 · " +
    (r.model_score != null ? "ИИ" : "по правилам") +
    "</b><small>" +
    (r.model_score != null
      ? "Оценка от " + esc(r.reviewed)
      : [
          r.phone
            ? "Телефон +20"
            : r.email
              ? "Почта +15"
              : r.social
                ? "Соцсеть +10"
                : "",
          !r.site
            ? "Сайт не указан +30"
            : r.bad >= 2
              ? "Замечания +40"
              : r.bad
                ? "Замечание +25"
                : "",
          r.crm ? "CRM +10" : "",
          r.ai ? "Вопросы +10" : "",
          r.autom ? "Автоматизация +10" : "",
          [r.ya, r.gis].includes("Не найдено") ? "Карты +10" : "",
        ]
          .filter(Boolean)
          .join(" · ") || "Недостаточно данных") +
    "</small>"
  );
}
async function copyPitch(el) {
  await navigator.clipboard.writeText($("pitch").value);
  el.textContent = "Скопировано";
}
function observations(s) {
  return [
    s.width + " px",
    s.seconds + " с на проверку",
    s.length < 100 ? "Мало текста, проверьте загрузку" : "",
    s.overflow ? "Есть горизонтальная прокрутка" : "",
    s.broken ? "Не загрузилось при проверке — " + s.broken : "",
    s.cta ? "Виден призыв к действию" : "Проверьте видимость кнопки заявки",
  ]
    .filter(Boolean)
    .join(" · ");
}
async function inspectLead(kind) {
  const r = current,
    box = ["ya", "gis"].includes(kind) ? $("matches" + kind) : $("feedback");
  let k = kind === "vision" || kind === "ai" ? "ai" : kind;
  if (!meta.connected[k]) {
    box.textContent =
      "Не подключено. Добавьте " +
      {
        ya: "YANDEX_MAPS_KEY",
        gis: "DGIS_KEY",
      }[k] +
      " на сервере.";
    box.scrollIntoView({ block: "center" });
    return;
  }
  box.textContent = "Проверяем…";
  box.scrollIntoView({ block: "center" });
  const controls = [
    ...$("card").querySelectorAll('button[onclick^="inspectLead"]'),
  ];
  controls.forEach((b) => (b.disabled = true));
  try {
    const out = await api("inspect", { id: r.id, kind });
    if (current.id !== r.id || !box.isConnected) return;
    box.textContent = "";
    if (out.matches) {
      box.innerHTML =
        out.matches
          .map(
            (m) =>
              '<div class="hint">' +
              esc(m.name) +
              "<br>" +
              esc(m.address) +
              "</div>",
          )
          .join("") || "Совпадений нет. Проверьте вручную.";
      return;
    }
    if (out.shots.length) {
      shots = out.shots;
      $("pictures").innerHTML =
        shots
          .map(
            (s) =>
              '<img alt="Снимок сайта" src="' +
              s.image +
              '"><p>' +
              esc(observations(s)) +
              "</p>",
          )
          .join("") +
        "<small>Время включает перехват ресурсов и не измеряет скорость сайта для клиента.</small>";
      $("pictures").scrollIntoView();
    }
    if (out.summary) {
      current.model_score = current.score = out.score;
      current.summary = JSON.stringify({
        summary: out.summary,
        pitch: out.pitch,
      });
      current.reviewed = meta.today;
      $("rank").innerHTML = rankText(current);
      $("advice").textContent = out.summary;
      $("pitch").value = out.pitch;
      $("advice").scrollIntoView({ block: "center" });
      if (!view) load(page);
    }
  } catch (e) {
    box.textContent = e.message;
    box.scrollIntoView({ block: "center" });
  } finally {
    controls.forEach((b) => (b.disabled = false));
  }
}
async function printReport() {
  const r = current;
  $("paper").innerHTML =
    '<div class="letter"><img src="/static/logo.svg" width="44"><b>Vanlav</b><span>Аудит · ' +
    esc(meta.today) +
    "</span></div><h1>" +
    esc(r.name) +
    "</h1><p>" +
    esc([r.city, r.niche, r.site].filter(Boolean).join(" · ")) +
    '</p><h2>Что стоит проверить</h2><p class="pre">' +
    esc(
      !r.site
        ? "В справочнике нет ссылки на сайт. Уточните адрес страницы."
        : r.result.flags?.join("\n") ||
            r.result.error ||
            "Проверьте путь от входа на сайт до обращения.",
    ) +
    '</p><p class="pre">' +
    esc($("advice").textContent) +
    '</p><h2>Предложение студии</h2><p class="pre">' +
    esc($("pitch").value) +
    "</p>" +
    servicesFor(r)
      .map(
        ([s, p]) =>
          '<div class="cost">' +
          s +
          "<b>" +
          (p ? "от " + money(p) : "по запросу") +
          "</b></div>",
      )
      .join("") +
    "<small>Предварительный обзор. Наблюдения требуют проверки на реальных устройствах. Итоговую стоимость согласуем после уточнения задачи.</small>" +
    (shots.length
      ? '<div class="samples"><h2>Первый экран</h2>' +
        shots
          .map(
            (s) =>
              '<figure><img src="' +
              s.image +
              '"><figcaption>' +
              esc(observations(s)) +
              "</figcaption></figure>",
          )
          .join("") +
        "<small>Время проверки включает промежуточную загрузку ресурсов.</small></div>"
      : "");
  await Promise.all(
    [...$("paper").querySelectorAll("img")].map((img) => img.decode()),
  );
  window.print();
}
