(() => {
  const config = window.APP_CONFIG || {};
  const statusEl = document.querySelector(".status");
  const noticeEl = document.querySelector(".notice");
  const tbody = document.querySelector("#live-funds-body");
  const searchEl = document.querySelector("#scheme-search");
  const countEl = document.querySelector("#scheme-count");
  const asofEl = document.querySelector("#nav-asof");
  const pageEl = document.querySelector("#scheme-page");
  const pageSize = 50;
  let rows = [];
  let filtered = [];
  let page = 0;

  function setStatus(ok, message) {
    if (statusEl) {
      statusEl.textContent = message;
      statusEl.style.color = ok ? "#6ee7c2" : "#f4c779";
      statusEl.style.borderColor = ok ? "#28594d" : "#5a482b";
    }
  }

  function apiHeaders() {
    return {
      apikey: config.supabasePublishableKey,
      Authorization: "Bearer " + config.supabasePublishableKey,
      Accept: "application/json"
    };
  }

  async function getJson(path) {
    const response = await fetch(config.supabaseUrl.replace(/\/$/, "") + "/rest/v1/" + path, {
      headers: apiHeaders()
    });
    if (!response.ok) {
      const detail = await response.text();
      throw new Error("Supabase returned " + response.status + ": " + detail.slice(0, 240));
    }
    return response.json();
  }

  async function getAll(path) {
    const all = [];
    for (let start = 0; ; start += 1000) {
      const response = await fetch(config.supabaseUrl.replace(/\/$/, "") + "/rest/v1/" + path, {
        headers: { ...apiHeaders(), Range: start + "-" + (start + 999) }
      });
      if (!response.ok) {
        const detail = await response.text();
        throw new Error("Supabase returned " + response.status + ": " + detail.slice(0, 240));
      }
      const batch = await response.json();
      all.push(...batch);
      if (batch.length < 1000) break;
    }
    return all;
  }

  function cell(value) {
    const td = document.createElement("td");
    td.textContent = value == null || value === "" ? "—" : String(value);
    return td;
  }

  function render() {
    if (!tbody) return;
    tbody.replaceChildren();
    const start = page * pageSize;
    const visible = filtered.slice(start, start + pageSize);
    if (!visible.length) {
      const tr = document.createElement("tr");
      const td = cell("No schemes match your search.");
      td.colSpan = 5;
      td.className = "empty";
      tr.appendChild(td);
      tbody.appendChild(tr);
    } else {
      for (const item of visible) {
        const tr = document.createElement("tr");
        tr.append(
          cell(item.scheme_name),
          cell(item.plan),
          cell(item.option),
          cell(Number(item.nav).toFixed(4)),
          cell(item.nav_date)
        );
        tbody.appendChild(tr);
      }
    }
    if (countEl) countEl.textContent = filtered.length.toLocaleString("en-IN") + " schemes";
    if (pageEl) pageEl.textContent = "Page " + (page + 1) + " of " + Math.max(1, Math.ceil(filtered.length / pageSize));
    const prev = document.querySelector("#scheme-prev");
    const next = document.querySelector("#scheme-next");
    if (prev) prev.disabled = page === 0;
    if (next) next.disabled = start + pageSize >= filtered.length;
  }

  function applySearch() {
    const q = (searchEl?.value || "").trim().toLowerCase();
    filtered = !q ? rows : rows.filter(x =>
      [x.scheme_name, x.scheme_code, x.plan, x.option].some(v => String(v || "").toLowerCase().includes(q))
    );
    page = 0;
    render();
  }

  async function start() {
    if (!config.supabaseUrl || !config.supabasePublishableKey) {
      setStatus(false, "Supabase setup needed");
      if (noticeEl) noticeEl.textContent = "The NAV importer is running successfully. To show live figures here, the public Supabase project URL and publishable key must be added to frontend/config.js.";
      return;
    }
    try {
      setStatus(false, "Connecting to live data…");
      const latest = await getJson("scheme_nav_history?select=nav_date&order=nav_date.desc&limit=1");
      if (!latest.length) throw new Error("No NAV records were returned by Supabase.");
      const latestDate = latest[0].nav_date;
      const [funds, navs] = await Promise.all([
        getAll("funds?select=scheme_code,scheme_name&order=scheme_code.asc"),
        getAll("scheme_nav_history?select=scheme_code,nav_date,nav,plan,option&nav_date=eq." + latestDate + "&order=scheme_code.asc")
      ]);
      const names = new Map(funds.map(f => [f.scheme_code, f.scheme_name]));
      rows = navs.map(n => ({
        ...n,
        scheme_name: names.get(n.scheme_code) || n.scheme_code
      })).sort((a, b) => a.scheme_name.localeCompare(b.scheme_name));
      filtered = rows;
      if (asofEl) asofEl.textContent = "Latest NAV date: " + latestDate;
      const big = document.querySelector("#live-scheme-total");
      if (big) big.textContent = rows.length.toLocaleString("en-IN");
      const metric = document.querySelector("#live-scheme-metric");
      if (metric) metric.textContent = rows.length.toLocaleString("en-IN");
      if (noticeEl) noticeEl.textContent = "Live data connected: " + rows.length.toLocaleString("en-IN") + " scheme NAV records for " + latestDate + ". NAV is updated as AMFI publishes it; portfolio holdings and institutional flows are separate data feeds and are not live yet.";
      setStatus(true, "Live NAV connected");
      render();
    } catch (error) {
      console.error(error);
      setStatus(false, "Data connection issue");
      if (noticeEl) noticeEl.textContent = "The data importer has succeeded, but the website could not read the public NAV data. Check the Supabase URL, publishable key and public read policies. Details: " + error.message;
      if (tbody) {
        tbody.replaceChildren();
        const tr = document.createElement("tr");
        const td = cell("Live data could not be loaded. " + error.message);
        td.colSpan = 5;
        td.className = "empty";
        tr.appendChild(td);
        tbody.appendChild(tr);
      }
    }
  }

  searchEl?.addEventListener("input", applySearch);
  document.querySelector("#scheme-prev")?.addEventListener("click", () => { page = Math.max(0, page - 1); render(); });
  document.querySelector("#scheme-next")?.addEventListener("click", () => { page += 1; render(); });
  start();
})();
