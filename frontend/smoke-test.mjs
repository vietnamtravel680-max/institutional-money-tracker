import { chromium } from "playwright";

const url = process.env.DASHBOARD_URL || "https://institutional-money-tracker.pages.dev/";
const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
const pageErrors = [];
const consoleErrors = [];
page.on("pageerror", error => pageErrors.push(error.message));
page.on("console", message => {
  if (message.type() === "error") consoleErrors.push(message.text());
});
page.on("response", response => {
  if (response.status() >= 500 && response.url().includes("/rest/v1/")) {
    consoleErrors.push("Supabase HTTP " + response.status() + " " + response.url());
  }
});

try {
  await page.goto(url + (url.includes("?") ? "&" : "?") + "cacheBust=" + Date.now(), { waitUntil: "domcontentloaded", timeout: 60000 });
  await page.waitForFunction(() => {
    const top = document.querySelector("#ranked-fund-metric")?.textContent?.trim();
    const schemes = document.querySelector("#live-scheme-total")?.textContent?.trim();
    return top && top !== "—" && schemes && schemes !== "—";
  }, undefined, { timeout: 120000 });

  // Give the holdings and flows panels time to finish their independent requests.
  await page.waitForTimeout(5000);
  const metrics = await page.evaluate(() => {
    const read = selector => document.querySelector(selector)?.textContent?.trim() || null;
    return {
      liveSchemes: read("#live-scheme-total"),
      aumSchemes: read("#aum-scheme-metric"),
      aumHistoryRows: document.querySelectorAll("#aum-history-body tr").length,
      eligibleFunds: read("#ranked-fund-metric"),
      top100Holdings: read("#holdings-fund-metric"),
      holdingsLabel: read("#holdings-fund-label"),
      holdingsCoverageText: read("#holdings-desc"),
      navAsOf: read("#nav-asof"),
      rankingAsOf: read("#ranking-asof"),
      holdingsAsOf: read("#holdings-asof"),
      changesAsOf: read("#changes-asof"),
      flowDate: read("#flow-date-metric"),
      flowAsOf: read("#flow-asof"),
      holdingsRows: document.querySelectorAll("#holdings-body tr").length,
      changesRows: document.querySelectorAll("#changes-body tr").length,
      flowRows: document.querySelectorAll("#flow-body tr").length,
      flowChartElements: document.querySelectorAll("#flows-chart polyline").length,
      ownershipAsOf: read("#ownership-asof"),
      ownershipRows: document.querySelectorAll("#ownership-body tr").length,
      ownershipChangeRows: document.querySelectorAll("#ownership-change-body tr").length,
      notice: read(".notice"),
      status: read(".status")
    };
  });
  // Includes the quarterly ownership panel after its NSE importer has populated the database.
  console.log("LIVE_DASHBOARD_SMOKE_TEST_VERSION", "2026-12-26-3");
  console.log("DASHBOARD_METRICS", JSON.stringify(metrics));
  console.log("PAGE_ERRORS", JSON.stringify(pageErrors));
  console.log("CONSOLE_ERRORS", JSON.stringify(consoleErrors));

  if (pageErrors.length) throw new Error("Dashboard JavaScript runtime errors detected.");
  if (consoleErrors.some(x => /Supabase HTTP 5|57014|statement timeout|Failed to fetch/i.test(x))) {
    throw new Error("Dashboard data API errors or statement timeouts detected.");
  }
  if (Number(metrics.eligibleFunds) < 100) throw new Error("Ranking universe did not load.");
  if (Number(String(metrics.liveSchemes).replace(/,/g, "")) < 5000 || !String(metrics.navAsOf || "").includes("per-scheme latest dates shown")) throw new Error("Recent per-scheme NAV directory has not deployed or appears incomplete.");
  if (metrics.status && /error|failed|timeout/i.test(metrics.status)) throw new Error("Dashboard status indicates a failure.");
} finally {
  await browser.close();
}
