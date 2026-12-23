// Browser checks in demo mode. Usage: TM_URL=... TM_EMAIL=... TM_PASSWORD=... node e2e/run.mjs [pages|flows] [width,width]
// Needs Playwright (npm i -D playwright, or a global install) and an account on the server under test.
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");
const URL_ = process.env.TM_URL || "http://localhost:8000", mode = process.argv[2] || "all";
const WIDTHS = (process.argv[3] || "360,390,430,768,1024,1440,1920").split(",").map(Number);
const PAGES = ["/", "/market", "/portfolio", "/holdings", "/positions", "/pnl", "/stock", "/stock/TCS", "/analyst", "/charts/TCS", "/academy", "/academy/hammer", "/technical/TCS", "/fundamental/TCS", "/screener", "/heatmap", "/news", "/opportunities", "/risk", "/paper", "/strategy", "/backtest", "/journal", "/finance", "/wealth", "/dividends", "/ipo", "/funds", "/calendar", "/alerts", "/reports", ...["general", "import", "brokers", "data", "health", "charges", "security", "backup"].map((t) => `/settings?tab=${t}`)];
const b = await chromium.launch(), fails = []; let passed = 0;
const note = (ok, name, why = "") => { ok ? passed++ : fails.push(`${name}: ${why}`); if (!ok || mode !== "pages") console.log(ok ? "ok  " : "FAIL", name, ok ? "" : why); };
const boot = await b.newContext(), lp = await boot.newPage();
await lp.goto(URL_);
await lp.fill('input[type="email"]', process.env.TM_EMAIL); await lp.fill('input[type="password"]', process.env.TM_PASSWORD); await lp.click('button[type="submit"]');
await lp.waitForSelector("nav"); const state = await boot.storageState(); await boot.close();
const open = async (width, theme = "dark") => {
  const c = await b.newContext({ viewport: { width, height: width < 800 ? 844 : 900 }, storageState: state, acceptDownloads: true, hasTouch: width < 800 });
  await c.addInitScript(([t, sp]) => localStorage.getItem("tm-ui") || localStorage.setItem("tm-ui", JSON.stringify({ space: sp, theme: t, side: true })), [process.env.THEME || theme, process.env.SPACE || "demo"]);
  const p = await c.newPage(), errs = []; p.errs = errs;
  p.on("pageerror", (e) => errs.push("exception " + e.message)); p.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errs.push(m.text().slice(0, 200))); p.on("response", (r) => r.status() >= 400 && errs.push(`HTTP ${r.status()} ${r.request().method()} ${r.url().replace(URL_, "")}`));
  return p;
};
const ready = async (p) => { await p.waitForFunction(() => document.querySelector("main h1") && !document.querySelector(".skel"), null, { timeout: 25000 }); await p.waitForTimeout(250); };

async function pages(width) {
  const p = await open(width, width === 1024 ? "light" : "dark");
  for (const u of PAGES) {
    p.errs.length = 0;
    try {
      await p.goto(URL_ + u); await ready(p);
      const r = await p.evaluate(() => { const w = document.documentElement.clientWidth; return { over: document.documentElement.scrollWidth - w, bad: /undefined|NaN|\[object/.test(document.body.innerText), alert: [...document.querySelectorAll("main [role=alert]")].map((x) => x.innerText).join("|"), names: [...document.querySelectorAll("button,a,input,select")].filter((x) => x.offsetParent && !(x.textContent.trim() || x.getAttribute("aria-label") || x.title || x.labels?.length || x.placeholder)).length }; });
      const why = [r.over > 1 && `overflows ${r.over}px`, r.bad && "undefined/NaN on screen", r.alert, r.names && `${r.names} controls without a name`, ...p.errs].filter(Boolean).join("; ");
      note(!why, `${width}px ${u}`, why);
    } catch (e) { note(false, `${width}px ${u}`, e.message.split("\n")[0]); }
  }
  await p.context().close();
}

const F = {
  async "sidebar opens every section"(p) {
    await p.goto(URL_); await ready(p);
    const n = p.locator("aside nav a, nav[aria-label] a"), hrefs = [...new Set(await n.evaluateAll((l) => l.map((a) => a.getAttribute("href"))))];
    if (hrefs.length < 30) throw Error(`only ${hrefs.length} links`);
    for (const h of hrefs.slice(0, 32)) { await p.locator(`nav a[href="${h}"]`).first().click(); await p.waitForFunction((x) => location.pathname === x.split("?")[0], h); }
  },
  async "search, theme, shortcuts, sidebar"(p) {
    await p.goto(URL_); await ready(p);
    await p.keyboard.press("Control+k"); await p.getByRole("combobox").fill("reliance"); await p.getByRole("option").first().click(); await p.waitForURL("**/stock/RELIANCE");
    const t0 = await p.evaluate(() => document.documentElement.className + document.documentElement.dataset.theme);
    await p.getByRole("button", { name: /theme/i }).first().click();
    if (t0 === await p.evaluate(() => document.documentElement.className + document.documentElement.dataset.theme)) throw Error("theme did not change");
    await p.locator("main h1").click(); await p.keyboard.press("g"); await p.keyboard.press("h"); await p.waitForURL("**/holdings");
  },
  async "dashboard widgets drag, hide, save"(p) {
    await p.goto(URL_); await ready(p);
    await p.getByRole("button", { name: "Customize" }).click();
    const w = p.locator(".react-grid-item").nth(1); await w.scrollIntoViewIfNeeded(); const a = await w.boundingBox(), g = await w.locator(".grab").boundingBox();
    await p.mouse.move(g.x + 30, g.y + 6); await p.mouse.down(); await p.mouse.move(g.x - 500, g.y + 20, { steps: 12 }); await p.mouse.up(); await p.waitForTimeout(400);
    const z = await w.boundingBox(); if (Math.abs(z.x - a.x) < 50) throw Error("widget did not move");
    await p.getByRole("button", { name: "Hide Daily P&L" }).click();
    await p.getByRole("button", { name: /Done|Save/ }).first().click(); await p.waitForTimeout(600); await p.reload(); await ready(p);
    if (await p.getByRole("heading", { name: "Daily P&L" }).count()) throw Error("hidden widget came back");
    await p.evaluate(() => fetch("/api/settings/dashboard", { method: "PUT", headers: { "content-type": "application/json", "x-space": "demo", "x-requested-with": "TradeMind" }, body: "{}" }));
  },
  async "candle click explains, drawing, replay, timeframe, compare"(p) {
    await p.goto(URL_ + "/charts/TCS"); await ready(p); await p.waitForTimeout(500);
    const c = p.locator("main canvas").first(), box = await c.boundingBox();
    await p.mouse.click(box.x + box.width * .6, box.y + box.height * .4); await p.getByText("Body % of range").waitFor();
    await p.getByRole("button", { name: /horizontal/i }).first().click(); await p.mouse.click(box.x + box.width * .4, box.y + box.height * .3); await p.waitForTimeout(300);
    const saved = await p.evaluate(() => Object.keys(localStorage).filter((k) => /draw/.test(k)).map((k) => localStorage[k]).join("")); if (saved.length < 10) throw Error("drawing not saved");
    await p.getByRole("button", { name: "W", exact: true }).first().click(); await ready(p);
    await p.getByRole("button", { name: /replay/i }).first().click(); await p.waitForTimeout(500);
    await p.getByRole("button", { name: /four charts/i }).click(); await ready(p); if (await p.locator("main .kc, main canvas").count() < 8) throw Error("four layouts not shown");
  },
  async "intraday without a feed explains itself"(p) { await p.goto(URL_ + "/charts/TCS"); await ready(p); await p.getByRole("button", { name: "5m", exact: true }).click(); await p.locator("main [role=alert]").first().waitFor(); p.errs.length = 0; },
  async "screener runs and sorts"(p) { await p.goto(URL_ + "/screener"); await ready(p); await p.getByRole("button", { name: "Oversold" }).click(); await p.getByRole("button", { name: "Run screen" }).click(); await p.getByText(/stocks match/).waitFor(); await p.getByRole("button", { name: /^RSI/ }).first().click(); },
  async "assistant answers with numbers"(p) { await p.goto(URL_ + "/analyst"); await ready(p); await p.getByPlaceholder(/Ask about/).fill("Mere portfolio mein sabse zyada risk kahan hai?"); await p.keyboard.press("Enter"); await p.waitForFunction(() => /SUNPHARMA|%/.test(document.querySelector("main").innerText.split("Try asking").pop()), null, { timeout: 15000 }); },
  async "position size calculator"(p) { await p.goto(URL_ + "/risk?symbol=TCS&entry=2500&stop=2400&target=2700"); await ready(p); await p.getByText("Loss at stop, with costs").waitFor(); if (!/Quantity/.test(await p.locator("main").innerText())) throw Error("no quantity"); },
  async "trade add, edit, delete"(p) {
    await p.goto(URL_ + "/portfolio"); await ready(p); await p.getByRole("button", { name: "Add trade" }).click(); const d = p.getByRole("dialog");
    await d.getByLabel(/Stock|Symbol/).fill("WIPRO"); await d.getByLabel(/Quantity|Qty/).fill("3"); await d.getByLabel(/Price/).fill("200"); await d.getByLabel(/Strategy/).fill("E2E"); await d.getByRole("button", { name: "Save" }).click(); await d.waitFor({ state: "detached" });
    const row = p.getByRole("row", { name: /E2E/ }); await row.waitFor(); await row.getByRole("button", { name: /Edit/ }).click(); await p.getByRole("dialog").getByLabel(/Quantity|Qty/).fill("4"); await p.getByRole("dialog").getByRole("button", { name: "Save" }).click(); await p.getByRole("dialog").waitFor({ state: "detached" });
    await row.getByRole("button", { name: /Delete|Remove/ }).click(); await p.getByRole("dialog").getByRole("button", { name: /Delete|Remove|Yes/ }).click(); await row.waitFor({ state: "detached" });
  },
  async "tradebook import preview, commit, no duplicates"(p) {
    await p.goto(URL_ + "/settings?tab=import"); await ready(p);
    const f = { name: "t.csv", mimeType: "text/csv", buffer: Buffer.from("symbol,trade type,quantity,price,trade date,trade id\nITC,buy,1,400,2026-12-01,E2E1\nBAD,row,x,1,2026-12-01,2\n") };
    const go = async () => { await p.getByLabel("Choose file").setInputFiles(f); await p.getByRole("button", { name: "Preview" }).click(); await p.getByText(/rows padhi gayi/).waitFor(); };
    await go(); await p.getByRole("button", { name: "Import 1 rows" }).click(); await p.getByText("Import ho gaya.").waitFor();
    await p.reload(); await ready(p); await go(); if (!/0 nayi, 1 pehle/.test(await p.locator("main").innerText())) throw Error("duplicate not recognised");
    await p.evaluate(async () => { const h = { "x-space": "demo", "x-requested-with": "TradeMind" }, r = await (await fetch("/api/trades?symbol=ITC", { headers: h })).json(); for (const t of r.rows.filter((x) => x.source === "import")) await fetch("/api/trades/" + t.id, { method: "DELETE", headers: h }); });
  },
  async "paper account, order, pause, emergency stop, delete"(p) {
    await p.goto(URL_ + "/paper"); await ready(p); await p.getByRole("button", { name: "New paper account" }).click(); const d = p.getByRole("dialog"); await d.getByLabel("Name").fill("E2E account"); await d.getByLabel(/automatically/).uncheck(); await d.getByRole("button", { name: "Create" }).click(); await d.waitFor({ state: "detached" });
    await p.getByRole("heading", { name: "E2E account" }).waitFor(); await p.getByLabel("Stock", { exact: true }).fill("TCS"); await p.keyboard.press("Escape"); await p.getByRole("button", { name: "Place virtual order" }).click(); await p.getByRole("row", { name: /TCS.*pending/ }).waitFor();
    await p.getByRole("button", { name: "Pause" }).click(); await p.getByRole("button", { name: "Resume" }).waitFor(); await p.getByRole("button", { name: "Emergency stop" }).click(); await p.getByRole("button", { name: "Stop now" }).click(); await p.getByText(/New trades are blocked/).waitFor();
    await p.locator("main div", { has: p.getByRole("heading", { name: "E2E account" }) }).last().getByRole("button", { name: /Delete|Remove/ }).click(); await p.getByRole("dialog").getByRole("button", { name: /Delete|Remove|Yes/ }).click(); await p.getByRole("heading", { name: "E2E account" }).waitFor({ state: "detached" });
  },
  async "custom strategy saved and backtested"(p) {
    await p.goto(URL_ + "/strategy"); await ready(p); await p.getByLabel("Name").fill("E2E rules"); await p.getByLabel("Strategy", { exact: true }).selectOption("custom"); await p.getByLabel("Stocks", { exact: true }).selectOption("own"); await p.getByLabel(/NSE symbols/).fill("TCS, INFY, ITC");
    await p.getByRole("button", { name: "Save strategy" }).click(); const row = p.getByRole("row", { name: /E2E rules/ }); await row.waitFor(); await row.getByRole("button", { name: "Backtest" }).click(); await p.waitForURL("**/backtest");
    const t = p.getByRole("row", { name: /E2E rules/ }).first(); await t.waitFor({ timeout: 60000 }); await t.click(); await p.getByText("Unseen data check").waitFor({ timeout: 20000 });
    await t.getByRole("button", { name: /Delete|Remove/ }).click(); await p.getByRole("dialog").getByRole("button", { name: /Delete|Remove|Yes/ }).click(); await p.goto(URL_ + "/strategy"); await row.getByRole("button", { name: /Delete|Remove/ }).click(); await p.getByRole("dialog").getByRole("button", { name: /Delete|Remove|Yes/ }).click(); await row.waitFor({ state: "detached" });
  },
  async "all nine calculators"(p) { await p.goto(URL_ + "/finance"); await ready(p); await p.getByRole("tab", { name: "Calculators" }).click(); for (const n of ["SIP", "Compound interest", "Loan EMI", "Loan prepayment", "Inflation", "Goal planning", "Retirement", "Emergency fund", "Net worth projection"]) { await p.getByRole("tab", { name: n }).click(); await p.waitForTimeout(700); if (!/₹[\d,]{3,}/.test(await p.locator("main").innerText())) throw Error(n); if (await p.locator("main [role=alert]").count()) throw Error(n + " error"); } },
  async "finance entry, goal, asset"(p) { await p.goto(URL_ + "/finance"); await ready(p); await p.getByRole("tab", { name: "Goals" }).click(); await p.getByRole("button", { name: "Add goal" }).click(); const d = p.getByRole("dialog"); await d.getByLabel("Goal").fill("E2E goal"); await d.getByLabel(/Target amount/).fill("100000"); await d.getByLabel("Target date").fill("2030-01-01"); await d.getByRole("button", { name: "Save" }).click(); await d.waitFor({ state: "detached" }); await p.getByRole("heading", { name: "E2E goal" }).waitFor(); await p.locator("section,div.rounded-xl", { hasText: "E2E goal" }).last().getByRole("button", { name: /Delete|Remove/ }).click(); await p.getByRole("dialog").getByRole("button", { name: /Delete|Remove|Yes/ }).click(); await p.getByRole("heading", { name: "E2E goal" }).waitFor({ state: "detached" }); },
  async "journal entry"(p) { await p.goto(URL_ + "/journal"); await ready(p); await p.getByRole("button", { name: "Write entry" }).click(); const d = p.getByRole("dialog"); await d.getByLabel("Title").fill("E2E note"); await d.getByRole("button", { name: "Save" }).click(); await d.waitFor({ state: "detached" }); await p.getByRole("tab", { name: /Notes/ }).click(); await p.getByRole("heading", { name: "E2E note" }).waitFor(); await p.locator("section,div.rounded-xl", { hasText: "E2E note" }).last().getByRole("button", { name: /Delete|Remove/ }).click(); await p.getByRole("dialog").getByRole("button", { name: /Delete|Remove|Yes/ }).click(); await p.getByRole("heading", { name: "E2E note" }).waitFor({ state: "detached" }); },
  async "alert create and check"(p) { await p.goto(URL_ + "/alerts"); await ready(p); await p.getByRole("button", { name: "New alert" }).click(); const d = p.getByRole("dialog"); await d.getByLabel("Stock").fill("TCS"); await d.getByLabel("Value").fill("987654"); await d.getByRole("button", { name: "Save" }).click(); await d.waitFor({ state: "detached" }); const row = p.getByRole("row", { name: /9,87,654/ }); await row.waitFor(); await p.getByRole("button", { name: "Check now" }).click(); await p.waitForTimeout(800); await row.getByRole("button", { name: /Delete|Remove/ }).click(); await p.getByRole("dialog").getByRole("button", { name: /Delete|Remove|Yes/ }).click(); await row.waitFor({ state: "detached" }); },
  async "valuation, sensitivity and candle lesson"(p) { await p.goto(URL_ + "/stock/TCS"); await ready(p); for (const t of ["Real value", "Fundamentals", "Risk", "Peers", "Dividends and events"]) { await p.getByRole("tab", { name: t }).click(); await p.waitForTimeout(400); } await p.goto(URL_ + "/academy/morning_star"); await ready(p); await p.getByRole("button", { name: "Next lesson" }).or(p.getByRole("link", { name: "Next lesson" })).first().click(); await p.waitForFunction(() => !location.pathname.endsWith("morning_star")); },
  async "reports, CSV and encrypted backup download"(p) { await p.goto(URL_ + "/reports"); await ready(p); let w = p.waitForEvent("download"); await p.getByRole("button", { name: "All trades" }).click(); await w; await p.getByRole("button", { name: "Create weekly review" }).click(); await p.waitForTimeout(1500); await p.goto(URL_ + "/settings?tab=backup"); await ready(p); await p.getByLabel("Backup passphrase").first().fill("e2e passphrase"); w = p.waitForEvent("download"); await p.getByRole("button", { name: "Download" }).click(); await w; },
  async "chart table view and full screen"(p) { await p.goto(URL_ + "/pnl"); await ready(p); await p.getByRole("button", { name: /table/i }).first().click(); await p.locator("main table").first().waitFor(); await p.getByRole("button", { name: /full/i }).nth(1).click(); await p.waitForTimeout(300); await p.keyboard.press("Escape"); },
  async "F&O trades: import, manual, P&L, delete"(p) {
    await p.goto(URL_ + "/settings?tab=import"); await ready(p);
    const buffer = Buffer.from("symbol,trade_date,exchange,segment,trade_type,quantity,price,trade_id\nNIFTY26D2225700CE,2026-12-18,NSE,FO,buy,65,120,F1\nNIFTY27JAN26000CE,2026-12-21,NSE,FO,sell,65,150,F2\n");
    await p.getByLabel("Choose file").setInputFiles({ name: "fo.csv", mimeType: "text/csv", buffer }); await p.getByRole("button", { name: "Preview" }).click(); await p.getByText(/2 F&O trades hain/).waitFor();
    await p.getByRole("button", { name: "Import 2 rows" }).click(); await p.getByText("Import ho gaya.").waitFor({ timeout: 40000 }); await p.getByRole("link", { name: "Dekhein" }).click(); await p.waitForURL("**/positions"); await ready(p);
    const row = p.getByRole("row", { name: /NIFTY27JAN26000CE/ }); await row.waitFor(); if (!/Not limited/.test(await row.innerText())) throw Error("short option risk not shown");
    await p.getByRole("button", { name: "Add F&O trade" }).click(); let d = p.getByRole("dialog"); await d.getByLabel("Contract").fill("NIFTY27JAN99999CE"); await d.getByLabel(/Quantity/).fill("65"); await d.getByLabel(/Price/).fill("5"); await d.getByLabel("Date").fill("2026-12-21"); await d.getByRole("button", { name: "Save" }).click(); await d.locator("[role=alert]").waitFor(); p.errs.length = 0; await p.keyboard.press("Escape");
    await p.goto(URL_ + "/pnl"); await ready(p); await p.getByRole("row", { name: /NIFTY26D2225700CE.*expiry/ }).waitFor();
    await p.goto(URL_ + "/positions"); await ready(p); await p.getByRole("button", { name: "All F&O trades" }).click(); d = p.getByRole("dialog").first();
    for (let i = 2; i > 0; i--) { await d.getByRole("button", { name: /Delete|Remove/ }).first().click(); await p.getByRole("dialog").last().getByRole("button", { name: /^(Delete|Remove|Yes)/ }).last().click(); await p.waitForTimeout(700); }
    await d.getByText("No F&O trades").waitFor();
  },
  async "contract note PDF preview"(p) {
    await p.goto(URL_ + "/settings?tab=import"); await ready(p); await p.getByLabel("Choose file").setInputFiles(new URL("contract-note.pdf", import.meta.url).pathname); await p.getByLabel(/PDF password/).waitFor(); await p.getByRole("button", { name: "Preview" }).click();
    await p.getByRole("row", { name: /TCS.*BUY.*10.*101.5/ }).waitFor(); await p.getByRole("row", { name: /INFY.*SELL.*4.*250/ }).waitFor();
  },
  async "IPO documents and quarterly results"(p) {
    await p.goto(URL_ + "/ipo"); await ready(p); const a = p.locator("main").getByRole("link", { name: "Open", exact: true }).first(); await a.waitFor(); if (!/^https:\/\/(nsearchives\.nseindia\.com|www\.sebi\.gov\.in)\//.test(await a.getAttribute("href"))) throw Error("odd link");
    await p.goto(URL_ + "/calendar"); await ready(p); await p.getByRole("heading", { name: "Latest quarterly results" }).waitFor(); if (!/companies so far/.test(await p.locator("main").innerText())) throw Error("no results");
  },
  async "INDmoney card explains itself, notifications box, SENSEX"(p) {
    await p.goto(URL_ + "/settings?tab=brokers"); await ready(p); await p.getByRole("heading", { name: /INDmoney/ }).waitFor(); if (await p.getByRole("link", { name: "Get access token" }).first().getAttribute("href") === null) throw Error("no token link");
    await p.goto(URL_ + "/alerts"); await ready(p); await p.getByText("Browser and phone notifications").waitFor(); if (await p.getByRole("button", { name: "Turn on for this device" }).isDisabled()) throw Error("push button disabled on localhost");
    await p.goto(URL_ + "/market"); await ready(p); await p.getByRole("heading", { name: "SENSEX" }).waitFor();
  },
  async "phone menu"(p) { await p.setViewportSize({ width: 390, height: 844 }); await p.goto(URL_); await ready(p); await p.getByRole("button", { name: /menu/i }).click(); await p.getByRole("link", { name: "Paper Trading" }).click(); await p.waitForURL("**/paper"); },
};
const pool = async (jobs, n) => { const q = [...jobs]; await Promise.all(Array.from({ length: n }, async () => { while (q.length) await q.shift()(); })); };
const only = process.env.ONLY;
const jobs = [];
if (mode !== "flows") jobs.push(...WIDTHS.map((w) => () => pages(w)));
if (mode !== "pages") jobs.push(...Object.entries(F).filter(([n]) => !only || n.includes(only)).map(([n, f]) => async () => { const p = await open(1440); p.setDefaultTimeout(12000); try { await f(p); note(!p.errs.length, n, p.errs.join("; ")); } catch (e) { note(false, n, (e.message + "").split("\n").slice(0, 3).join(" ").slice(0, 300)); } await p.context().close(); }));
await pool(jobs, 4);
await b.close();
console.log(`${passed} passed, ${fails.length} failed`); if (mode === "pages") fails.forEach((f) => console.log("FAIL", f));
process.exit(fails.length ? 1 : 0);
