(() => {
  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => [...document.querySelectorAll(sel)];

  const state = {
    view: "growth",
    sort: "player_name",
    dir: "asc",
    selectedId: null,
    charts: {},
    pollTimer: null,
  };

  function isoDaysAgo(n) {
    const d = new Date();
    d.setDate(d.getDate() - n);
    return d.toISOString().slice(0, 10);
  }

  function today() {
    return new Date().toISOString().slice(0, 10);
  }

  async function api(path, opts = {}) {
    const res = await fetch(path, {
      credentials: "include",
      headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
      ...opts,
    });
    if (res.status === 401) {
      showLogin(true);
      throw new Error("unauthorized");
    }
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.error || res.statusText);
    }
    return res.json();
  }

  function showLogin(show) {
    $("#login-gate").classList.toggle("hidden", !show);
    $("#app").classList.toggle("hidden", show);
  }

  function params() {
    const p = new URLSearchParams();
    const q = $("#q").value.trim();
    const cls = $("#class").value;
    const from = $("#from").value;
    const to = $("#to").value;
    if (q) p.set("q", q);
    if (cls) p.set("class", cls);
    if (from) p.set("from", from);
    if (to) p.set("to", to);
    return p;
  }

  function setStatus(msg) {
    $("#status").textContent = msg || "";
  }

  function destroyCharts() {
    Object.values(state.charts).forEach((c) => c.destroy());
    state.charts = {};
  }

  function lineChart(canvasId, labels, data, color, assessmentDates = []) {
    const ctx = $(canvasId);
    if (!ctx) return;
    if (state.charts[canvasId]) state.charts[canvasId].destroy();

    const markers = assessmentDates.map((d) => {
      const i = labels.indexOf(d);
      return i >= 0 ? { x: i, y: data[i] } : null;
    }).filter(Boolean);

    state.charts[canvasId] = new Chart(ctx, {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            data,
            borderColor: color,
            backgroundColor: color + "33",
            tension: 0.25,
            pointRadius: 2,
            fill: false,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          annotation: undefined,
        },
        scales: {
          x: { ticks: { maxTicksLimit: 6, font: { size: 10 } } },
          y: { ticks: { font: { size: 10 } } },
        },
      },
    });
    void markers;
  }

  async function loadClasses() {
    const data = await api("/api/coach/classes");
    const sel = $("#class");
    (data.classes || []).forEach((c) => {
      const opt = document.createElement("option");
      opt.value = c;
      opt.textContent = c;
      sel.appendChild(opt);
    });
  }

  async function loadPlayers() {
    const data = await api(`/api/coach/players?${params()}`);
    const list = $("#player-list");
    list.innerHTML = "";
    (data.players || []).forEach((p) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.dataset.id = p.id;
      if (String(p.id) === String(state.selectedId)) btn.classList.add("active");
      btn.innerHTML = `<strong>${p.player_name}</strong>
        <span class="meta">${p.class || "—"} · ${p.swing_count} swings · last ${p.last_swing || "—"}</span>`;
      btn.addEventListener("click", () => {
        state.selectedId = p.id;
        $$("#player-list button").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        loadTrends(p.id, p.player_name);
      });
      list.appendChild(btn);
    });
    if (!state.selectedId && data.players?.length) {
      state.selectedId = data.players[0].id;
      list.querySelector("button")?.classList.add("active");
      loadTrends(data.players[0].id, data.players[0].player_name);
    }
  }

  async function loadTrends(id, fallbackName) {
    setStatus("Loading trends…");
    const data = await api(`/api/coach/players/${encodeURIComponent(id)}/trends?${params()}`);
    const name = data.player?.player_name || fallbackName;
    $("#selected-player").textContent = `${name}${data.player?.class ? ` · ${data.player.class}` : ""}`;

    const blast = data.blast || [];
    const labels = blast.map((r) => r.date);
    const assessDates = (data.assessments || []).map((a) => a.date);

    lineChart("#chart-bat", labels, blast.map((r) => r.bat_speed_mph), "#1e3a8a", assessDates);
    lineChart("#chart-aa", labels, blast.map((r) => r.attack_angle_deg), "#10b981", assessDates);
    lineChart("#chart-rot", labels, blast.map((r) => r.rotational_acceleration_g), "#f59e0b", assessDates);
    lineChart("#chart-plane", labels, blast.map((r) => r.on_plane_efficiency_pct), "#fcba39", assessDates);

    const ht = data.hittrax || [];
    lineChart(
      "#chart-ev",
      ht.map((r) => r.date),
      ht.map((r) => r.exit_velo_mph),
      "#cf222e"
    );

    const cmj = data.vald?.cmj || [];
    lineChart(
      "#chart-cmj",
      cmj.map((r) => r.date),
      cmj.map((r) => r.jump_height_flight_time),
      "#1e3a8a"
    );
    const imtp = data.vald?.imtp || [];
    lineChart(
      "#chart-imtp",
      imtp.map((r) => r.date),
      imtp.map((r) => r.peak_vertical_force___bm),
      "#10b981"
    );

    const ul = $("#assessment-list");
    ul.innerHTML = "";
    if (!(data.assessments || []).length) {
      ul.innerHTML = "<li class='muted'>No HEAT assessments in range</li>";
    } else {
      data.assessments.forEach((a) => {
        const li = document.createElement("li");
        li.textContent = `${a.date} · ${a.assessment_type || "visit"}${a.trainer_name ? ` · ${a.trainer_name}` : ""}`;
        ul.appendChild(li);
      });
    }
    setStatus(`Updated ${new Date().toLocaleTimeString()}`);
  }

  function deltaCell(v) {
    if (v == null || Number.isNaN(v)) return "—";
    const cls = v > 0 ? "delta-up" : v < 0 ? "delta-down" : "";
    const sign = v > 0 ? "+" : "";
    return `<span class="${cls}">${sign}${v}</span>`;
  }

  async function loadTable() {
    setStatus("Loading table…");
    const p = params();
    p.set("sort", state.sort);
    p.set("dir", state.dir);
    const data = await api(`/api/coach/table?${p}`);
    const tbody = $("#roster-table tbody");
    tbody.innerHTML = "";
    (data.rows || []).forEach((r) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${r.player_name || ""}</td>
        <td>${r.class || "—"}</td>
        <td>${r.bat_speed_mph ?? "—"}</td>
        <td>${deltaCell(r.delta_bat_speed_mph)}</td>
        <td>${r.exit_velo_mph ?? "—"}</td>
        <td>${deltaCell(r.delta_exit_velo_mph)}</td>
        <td>${r.peak_hand_speed_mph ?? "—"}</td>
        <td>${r.rotational_acceleration_g ?? "—"}</td>
        <td>${r.swing_count ?? 0}</td>
        <td>${r.last_swing || "—"}</td>
        <td>${r.last_assessment || "—"}</td>
      `;
      tr.style.cursor = "pointer";
      tr.addEventListener("click", () => {
        state.selectedId = r.id || r.player_name;
        switchView("growth");
        loadPlayers().then(() => loadTrends(state.selectedId, r.player_name));
      });
      tbody.appendChild(tr);
    });
    setStatus(`${data.rows?.length || 0} players · ${new Date().toLocaleTimeString()}`);
  }

  async function loadFlags() {
    setStatus("Loading flags…");
    const data = await api("/api/coach/flags");
    const box = $("#flags-list");
    box.innerHTML = "";
    if (!(data.flags || []).length) {
      box.innerHTML = "<p class='muted'>No development flags right now.</p>";
      return;
    }
    data.flags.forEach((f) => {
      const div = document.createElement("div");
      div.className = `flag ${f.severity || "low"}`;
      div.innerHTML = `
        <div class="type">${f.flag_type} · ${f.severity}</div>
        <div class="title">${f.player_name}${f.class ? ` · ${f.class}` : ""}</div>
        <div>${f.message}</div>
      `;
      div.style.cursor = "pointer";
      div.addEventListener("click", () => {
        state.selectedId = f.player_id || f.player_name;
        switchView("growth");
        loadPlayers().then(() => loadTrends(state.selectedId, f.player_name));
      });
      box.appendChild(div);
    });
    setStatus(`${data.flags.length} flags · ${new Date().toLocaleTimeString()}`);
  }

  function switchView(view) {
    state.view = view;
    $$(".tab").forEach((t) => t.classList.toggle("active", t.dataset.view === view));
    $("#view-growth").classList.toggle("hidden", view !== "growth");
    $("#view-table").classList.toggle("hidden", view !== "table");
    $("#view-flags").classList.toggle("hidden", view !== "flags");
    refresh();
  }

  async function refresh() {
    try {
      if (state.view === "growth") await loadPlayers();
      else if (state.view === "table") await loadTable();
      else if (state.view === "flags") await loadFlags();
    } catch (e) {
      if (e.message !== "unauthorized") setStatus(`Error: ${e.message}`);
    }
  }

  async function boot() {
    $("#from").value = isoDaysAgo(90);
    $("#to").value = today();

    $("#login-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      $("#login-error").textContent = "";
      try {
        await api("/api/coach/login", {
          method: "POST",
          body: JSON.stringify({ password: $("#password").value }),
        });
        showLogin(false);
        await afterAuth();
      } catch (err) {
        $("#login-error").textContent = "Invalid password";
      }
    });

    $("#logout").addEventListener("click", async () => {
      await api("/api/coach/logout", { method: "POST" });
      showLogin(true);
    });

    $$(".tab").forEach((t) =>
      t.addEventListener("click", () => switchView(t.dataset.view))
    );
    $("#apply").addEventListener("click", refresh);
    $$("#roster-table th[data-sort]").forEach((th) => {
      th.addEventListener("click", () => {
        const s = th.dataset.sort;
        if (state.sort === s) state.dir = state.dir === "asc" ? "desc" : "asc";
        else {
          state.sort = s;
          state.dir = s.startsWith("delta_") || s.includes("speed") || s.includes("velo")
            ? "desc"
            : "asc";
        }
        loadTable();
      });
    });

    const me = await api("/api/coach/me");
    if (me.auth_required && !me.authenticated) {
      showLogin(true);
      return;
    }
    showLogin(false);
    await afterAuth();
  }

  async function afterAuth() {
    await loadClasses();
    await refresh();
    if (state.pollTimer) clearInterval(state.pollTimer);
    state.pollTimer = setInterval(refresh, 60000);
  }

  boot().catch((e) => {
    console.error(e);
    setStatus(`Boot error: ${e.message}`);
  });
})();
