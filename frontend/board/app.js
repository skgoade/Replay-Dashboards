(() => {
  const METRICS = [
    { key: "bat_speed_mph", title: "Top Bat Speed", unit: "mph" },
    { key: "exit_velo_mph", title: "Top Exit Velo", unit: "mph" },
    { key: "most_improved_bat_speed", title: "Most Improved · Bat Speed", unit: "mph Δ" },
    { key: "most_improved_exit_velo", title: "Most Improved · Exit Velo", unit: "mph Δ" },
  ];

  let metricIndex = 0;
  let scrollCloneDone = false;

  const $ = (s) => document.querySelector(s);

  function tickClock() {
    $("#clock").textContent = new Date().toLocaleString();
  }

  async function fetchJson(url) {
    const res = await fetch(url);
    if (!res.ok) throw new Error(res.statusText);
    return res.json();
  }

  function fmt(v, unit) {
    if (v == null) return "—";
    const n = Number(v);
    const shown = Number.isInteger(n) ? String(n) : n.toFixed(1);
    return `${shown}<span class="unit">${unit || ""}</span>`;
  }

  function renderList(rows, unit) {
    const ol = $("#rank-list");
    ol.classList.remove("scrolling");
    ol.style.animationDuration = "";
    ol.innerHTML = "";
    scrollCloneDone = false;

    const makeItem = (r) => {
      const li = document.createElement("li");
      if (r.rank === 1) li.classList.add("top1");
      if (r.rank === 2) li.classList.add("top2");
      if (r.rank === 3) li.classList.add("top3");
      li.innerHTML = `
        <span class="rank">#${r.rank}</span>
        <span class="name">${r.player_name}</span>
        <span class="value">${fmt(r.value, r.unit || unit)}</span>
      `;
      return li;
    };

    (rows || []).forEach((r) => ol.appendChild(makeItem(r)));

    // Auto-scroll when content overflows
    requestAnimationFrame(() => {
      const body = document.querySelector(".board-body");
      if (ol.scrollHeight > body.clientHeight + 20 && rows.length > 6) {
        // Duplicate list for seamless loop
        if (!scrollCloneDone) {
          (rows || []).forEach((r) => ol.appendChild(makeItem(r)));
          scrollCloneDone = true;
        }
        const seconds = Math.max(20, rows.length * 2.5);
        ol.style.animationDuration = `${seconds}s`;
        ol.classList.add("scrolling");
      }
    });
  }

  function updateSpotlight(spot, metricKey) {
    const primary = $("#spot-primary");
    const secondary = $("#spot-secondary");

    let top = null;
    let improved = null;
    if (metricKey.includes("exit_velo") && !metricKey.includes("improved")) {
      top = spot.top_exit_velo;
      improved = spot.most_improved_exit_velo;
      primary.querySelector(".spot-label").textContent = "Top Exit Velo";
    } else if (metricKey === "most_improved_exit_velo") {
      top = spot.most_improved_exit_velo;
      improved = spot.top_exit_velo;
      primary.querySelector(".spot-label").textContent = "Most Improved EV";
      secondary.querySelector(".spot-label").textContent = "Top Exit Velo";
    } else if (metricKey === "most_improved_bat_speed") {
      top = spot.most_improved_bat_speed;
      improved = spot.top_bat_speed;
      primary.querySelector(".spot-label").textContent = "Most Improved Bat";
      secondary.querySelector(".spot-label").textContent = "Top Bat Speed";
    } else {
      top = spot.top_bat_speed;
      improved = spot.most_improved_bat_speed;
      primary.querySelector(".spot-label").textContent = "Top Bat Speed";
      secondary.querySelector(".spot-label").textContent = "Most Improved Bat";
    }

    primary.querySelector(".spot-name").textContent = top?.player_name || "—";
    primary.querySelector(".spot-value").innerHTML = fmt(top?.value, top?.unit);
    secondary.querySelector(".spot-name").textContent = improved?.player_name || "—";
    secondary.querySelector(".spot-value").innerHTML = fmt(improved?.value, improved?.unit);
  }

  async function load() {
    const metric = METRICS[metricIndex];
    $("#metric-title").textContent = metric.title;
    $("#window-label").textContent = "Last 30 days";

    const [board, spot] = await Promise.all([
      fetchJson(`/api/board/leaderboard?metric=${metric.key}&window=30d&limit=25`),
      fetchJson("/api/board/spotlight?window=30d"),
    ]);

    renderList(board.rows || [], metric.unit);
    updateSpotlight(spot, metric.key);
    $("#refresh-note").textContent = `Updated ${new Date().toLocaleTimeString()} · rotates every 20s`;
  }

  async function safeLoad() {
    try {
      await load();
    } catch (e) {
      $("#metric-title").textContent = "Waiting for data…";
      console.error(e);
    }
  }

  tickClock();
  setInterval(tickClock, 1000);
  safeLoad();
  setInterval(safeLoad, 30000);
  setInterval(() => {
    metricIndex = (metricIndex + 1) % METRICS.length;
    safeLoad();
  }, 20000);
})();
