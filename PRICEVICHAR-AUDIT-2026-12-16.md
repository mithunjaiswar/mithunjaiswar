# PriceVichar — Complete Website Audit & Roadmap

**Audit date:** 16 December 2026
**Site:** https://pricevichar.com
**Code reviewed:** `mithunjaiswar/bestdaam-price`, branch `claude/india-price-comparison-zb7xou` (commit `97fd008`)
**Method:** I read the full source (about 7,400 lines), ran `npm test`, `npm run build` and `npm audit`, checked every public route on production, read the GitHub Actions run history and logs, and ran Playwright tests at mobile, tablet and desktop sizes (including a throttled mobile run). I also checked the public Telegram channels and did a short competitor scan.
**What I did not do:** I made no changes to production and sent no load or attack traffic. I submitted nothing to the Google Apps Script endpoints. I have no access to Vercel analytics, Search Console, the Apps Script sheet, Supabase or the affiliate dashboards. Anything that depends on those is marked **(Unverified)**.

Labels: **[Confirmed]** = reproduced or seen in the code or logs. **[Potential risk]** = a likely problem I could not test.

---

## 1. Executive Summary

The site looks good and is well built in many places: clean design, safe affiliate-link handling, legal pages and structured data. **But its main promise is broken right now:**

1. **The catalog has not refreshed for 57 days.** All 1,405 products have `lastUpdated = 2026-10-20`. The daily refresh workflow has failed every day since 20 October. The homepage still says **"Prices checked daily"**, which is false.
2. **Searching on the homepage downloads about 2.8 MB per keystroke.** Typing "boat earbuds" (12 characters) made 12 server requests and downloaded **33.5 MB**. On mobile data this is slow and costly for users, and every keystroke is also a Vercel function call.
3. **Customer product requests have stopped working**, but users still see a "request sent" message. The request workflow fails on the same runner problem.
4. **Live offers and Telegram have been dead since August.** All 18 EarnKaro offers expired on 28 August. The Telegram channels last posted on 26 and 30 August, and @pricevichar has 4 subscribers. The site still says "Refreshed every 30 minutes".
5. **The "comparison" positioning is weak.** 1,381 of 1,405 products (98.3%) have only one store (Flipkart). Only 24 have an Amazon price.

**CEO view:** PriceVichar cannot beat Smartprix, BuyHatke or PriceHistory on breadth (100+ stores, extensions, apps). Its real advantage is **short videos plus personally curated picks (the Recommendations funnel) plus an honest "is this a good price?" verdict**, in Hinglish. The roadmap below fixes trust first, then fixes performance, then puts growth into that advantage.

**Phase 1 (about 1–2 days of work) removes all 4 critical issues.**

---

## 2. Overall Website Review

| Area | Score /10 | One-line verdict |
|---|---|---|
| Visual design | 7.5 | Modern and clean. Mobile hero takes the whole first screen, and mobile nav hides 6 of 8 links |
| Functionality | 4 | Search works, but data is stale, requests fail silently and the offers rail is empty |
| Performance | 3 | Homepage HTML is 3.26 MB (363 KB gzipped), never cached, and each keystroke downloads 2.8 MB |
| Security | 6.5 | No auth or database, so the attack surface is small. Next.js is unpatched and security headers are missing |
| SEO | 5.5 | Good sitemap, canonical tags and JSON-LD. Prices in the schema are stale and guide content is thin |
| Business/trust | 4 | Freshness and "daily" claims are false, dead channels are promoted, and conversions are not measured |
| Automation health | 2 | 2 of 4 data workflows have failed daily for 57 days, and the health check stays green |

---

## 3. Existing Strengths (keep these)

- **Affiliate-link hygiene:** `rel="nofollow sponsored noopener"` on outbound store links, Amazon tag added centrally (`lib/helpers.js`), and a canonical `dp/ASIN?tag=` builder.
- **Safe `/go` redirect:** only allow-listed merchant hosts are accepted. `/go?url=https://evil.com` redirects to the homepage, and if Cuelinks fails it falls back to the original merchant link.
- **Server-only secrets:** the Cuelinks keys are not `NEXT_PUBLIC_`. The merchant-image proxy only accepts numeric IDs and `*.cuelinks.com` image hosts.
- **XSS-safe JSON-LD:** `safeJsonLd` escapes `<`, and no user HTML is rendered.
- **Honest UI copy where it exists:** the "1 verified price" label, the Amazon search fallback is clearly labelled as not a verified price, and stale products show "Price may be outdated (57 days ago)".
- **Recommendations funnel** (`/recommendations/[ASIN]`): exact YouTube and Instagram links, a clear Amazon CTA, and a visible disclosure. This is the most on-strategy part of the site.
- **Validation before publish:** the catalog validator and build must pass before automation commits.
- **Statically generated product, category and guide pages** (1,405 product pages pre-rendered) with sitemap, robots, breadcrumbs and Product schema.

---

## 4. Critical Loopholes

### PV-01 — Catalog not refreshed for 57 days; daily workflow fails every run **[Confirmed]**
| | |
|---|---|
| Page/Section | Whole site (all prices), `.github/workflows/daily-catalog.yml` |
| Current problem | Last successful run was 20 Oct 2026. Every run since then has failed at "Install catalog dependencies" with: `ERROR: Playwright does not support chromium on ubuntu26.04-x64` |
| Root cause | `runs-on: ubuntu-latest` moved to Ubuntu 26.04, and the Playwright version pinned in `bestdaam-scraper/requirements.txt` cannot install Chromium there |
| Business impact | Users see old prices and click through to a different price on Flipkart, so trust falls. Product JSON-LD tells Google stale prices with `InStock`, which risks rich-result penalties. Price history has a 57-day gap |
| Solution | **Short term:** pin `runs-on: ubuntu-24.04` in `daily-catalog.yml` and `instant-product-requests.yml`, then run the workflow manually. **Long term:** move off storefront scraping (see PV-14) |
| Priority | **Critical** |
| Implementation | 2-line YAML change, then `workflow_dispatch`, then confirm `products.json` has today's date |
| Expected result | Prices are fresh again within one run, and the "checked daily" claim becomes true |

### PV-02 — Every keystroke in search downloads the whole catalog (2.8 MB) **[Confirmed]**
| | |
|---|---|
| Page/Section | Homepage search, `app/components/HomeClient.js` (URL-sync `useEffect`) and `app/page.js` |
| Current problem | Typing 12 characters caused 12 RSC requests of about 2.79 MB each, **33.5 MB in total** (measured with Playwright) |
| Root cause | `app/page.js` reads `searchParams`, which makes the page dynamic, and it passes all 1,405 products (with full price history) as props to a client component. The effect calls `router.replace()` on every query change, so Next.js fetches the page from the server again, catalog included |
| Business impact | Mobile users on 4G get stuck typing and burn data. Each keystroke is a serverless call on Vercel, which costs money |
| Solution | Update the URL with `window.history.replaceState` (debounced about 400 ms) instead of `router.replace`. Separately, stop sending the full catalog to the client (PV-05) |
| Priority | **Critical** |
| Implementation | Change about 10 lines in `HomeClient.js`. Then retest with Playwright that typing makes 0 RSC requests |
| Expected result | Search is instant and makes no network calls; Vercel invocations drop sharply |

### PV-03 — Product requests fail silently; users are told "sent" **[Confirmed — pipeline] / [Unverified — Apps Script side]**
| | |
|---|---|
| Page/Section | Homepage "request this product" flow, `instant-product-requests.yml` |
| Current problem | The request workflow has failed at every run since about 20 Oct (same Playwright and Ubuntu error). The frontend POSTs with `mode: "no-cors"`, so it cannot read the response and always shows success |
| Root cause | Same as PV-01, plus a no-cors design with no feedback loop |
| Business impact | Users who asked for a product never get it, which breaks trust. Requests may be queuing in the sheet (Unverified) |
| Solution | Fix the runner (PV-01). Change the success message to say requests are reviewed, without promising a time. Long term, move requests to `/api/product-request` (server route, real status code, rate limit) |
| Priority | **Critical** |
| Expected result | Requests are actually processed, and the message is honest |

### PV-04 — False freshness claims on the site **[Confirmed]**
| | |
|---|---|
| Page/Section | Hero badge "Prices checked daily", offers rail "Refreshed every 30 minutes", "Get instant alerts on Telegram" |
| Current problem | Prices are 57 days old, all offers expired 28 Aug, and the Telegram channels have been inactive since August (@pricevichar has 4 subscribers) |
| Business impact | Misleading claims on an affiliate site are a trust and compliance risk (Consumer Protection Act / ASCI guidance on misleading claims). Users who spot one false claim stop trusting the prices too |
| Solution | Generate the badge from data, for example "Prices last checked {max lastUpdated}", and hide it when the data is more than 2 days old. Remove the Telegram CTA until the channel is active. Add a freshness assertion to `site-health.yml` that fails when the catalog is more than 3 days old, so we get alerted |
| Priority | **Critical** |
| Expected result | Every claim on the site is true, and stale data triggers an alert instead of a green check |

---

## 5. UI/UX Improvements

| ID | Issue (evidence) | Fix | Priority |
|---|---|---|---|
| UX-01 | **Mobile nav hides 6 of 8 links** (Trending, Deals, Amazon picks, Guides, How it works, Disclosure are `display:none` below 640 px; Playwright confirmed). Mobile users cannot reach Deals or Guides from the header | Add a mobile bottom tab bar (Home · Picks · Deals · Saved) or a hamburger menu. Shorten "Recommended by PriceVichar" to "Our Picks" | High |
| UX-02 | **No product is visible in the first screen on mobile.** The first product card is at y=1660 px and the Recommendations heading at 1423 px, while the screen is about 850 px tall | Reduce hero padding and headline size on mobile, and move the Recommendations slider directly under the search bar | High |
| UX-03 | **Default sort is "Price: Low to High" across all categories**, so the homepage starts with a ₹-cheap pencil lead, then random phones. A first-time visitor sees cheap, unrelated items | Default to a "Popular / Recommended" sort that uses the trending score; keep price sort as an option | Medium |
| UX-04 | 8-item desktop nav is crowded and "Affiliate disclosure" sits in the main nav | Keep 5 nav items; move the disclosure to the footer and to each product page (it is already there) | Low |
| UX-05 | 19 tap targets under 32 px on mobile (WCAG recommends 44 px) | Increase padding on quick-search chips and footer links | Low |
| UX-06 | Product names have duplicated words (20 items, for example "Mivi Mivi Duopods", "Smartwatch Smartwatch") | Add a dedupe step in the exporter and a validator rule | Low |
| UX-07 | `<html lang="en">` while some copy is Hinglish; locale is `en_IN` | Set `lang="en-IN"` | Low |
| UX-08 | ~~Empty "Limited-time offers" tile~~ **Correction:** the tile links to `/deals#limited-time-offers`, which shows 24 live Cuelinks offers, so the tile is valid. Only the EarnKaro rail is empty, and it already hides itself | No change needed | — |

---

## 6. Functionality Issues

| ID | Issue | Evidence | Fix | Priority |
|---|---|---|---|---|
| FN-01 | Daily catalog refresh broken | PV-01 | Pin the runner | Critical |
| FN-02 | Product requests broken | PV-03 | Pin the runner and use honest UI copy | Critical |
| FN-03 | **EarnKaro sync "succeeds" every 30 min but has added nothing since 26 Aug** | `scripts/sync-earnkaro-telegram.py` reads `t.me/s/Bestdaam_india`, whose last post was 26 Aug. All 18 offers expire on 28 Aug | Either restart posting to the channel, or pause the cron (it uses CI minutes, and each commit triggers a Vercel deploy). Switch the source to an EarnKaro/Cuelinks offers API | High |
| FN-04 | Site health check passes while the site is broken | `site-health.yml` only greps for "PriceVichar" and "Today" | Also assert the catalog date is no more than 3 days old, the offer count is above 0, and the latest workflow runs succeeded | High |
| FN-05 | Search, filters, sort, saved products, share buttons, affiliate link builder, `/go` redirect, 404 pages | All tested and working (sort and filter logic reviewed; link builder rejects non-Amazon URLs; 404s return a proper 404) | No change | — |
| FN-06 | `www.pricevichar.com` returns 200 instead of a 301 to the apex domain | Checked with curl | Set a 301 redirect for www in Vercel Domains (canonicals already reduce the SEO impact) | Low |
| FN-07 | Saved products exist only in this browser's localStorage | By design (README) | Later: optional login sync (Phase 3) | Low |

---

## 7. Technical Improvements

| ID | Issue | Why it matters | Fix | Priority |
|---|---|---|---|---|
| TE-01 | **Full catalog (4.3 MB JSON) is sent to the client** on `/` (3.26 MB HTML) and `/saved` (3.21 MB). `/deals/under-500` is 1.7 MB | Slow first load, heavy hydration (TBT 1.2 s on throttled mobile), and high cost | Create a slim client index of about 10 fields per product (id, name, category, price, image, store count), without `priceHistory` or raw URLs. That shrinks the payload about 10×. For `/saved`, fetch only the saved IDs from a small API route or a static JSON file | High |
| TE-02 | **Homepage is fully dynamic** (`cache-control: private, no-store`, always MISS) only because it reads `searchParams` | Every visit renders on the server, so TTFB is high | Make `/` static or ISR and read URL params on the client (`useSearchParams` inside Suspense). Combined with PV-02, this makes the homepage an edge-cached static page | High |
| TE-03 | Vercel function region is `iad1` (US East); the audience is in India | Each dynamic request takes an extra round trip to the US (about 200–250 ms) **[Potential]** | Set the function region to `bom1` (Mumbai) in Vercel settings. Less important once TE-02 is done | Medium |
| TE-04 | Storefront scraping via Playwright in CI | Fragile (this is the cause of PV-01) and against your own ARCHITECTURE.md rule and Flipkart's terms | Move to the EarnKaro/Cuelinks product feeds and, once eligible, the Amazon Creators/PA API (Phase 2–3) | High |
| TE-05 | Automated commits to the production branch every 30 min, each triggering a Vercel build | Wasted build minutes and a noisy git history | Commit offers only when they change (already done), and move offers to a runtime data source such as Supabase or Edge Config so a data change does not need a deploy | Medium |
| TE-06 | Product page uses sync `params.id` (deprecated in Next 15, removed in 16) | Will break on the Next 16 upgrade | Use `const { id } = await params` (already done on the guides page) | Low |
| TE-07 | Two lockfiles (`package-lock.json` and `pnpm-lock.yaml`) plus a broken `pnpm-workspace.yaml` placeholder ("set this to true or false") | Build warning; risk of version drift | Keep npm (CI uses `npm ci`); delete the pnpm files | Low |
| TE-08 | Production branch is `claude/india-price-comparison-zb7xou` with no `main` | Confusing ownership; there is no review gate | Create `main` from the current branch, point Vercel to `main`, and make `claude/*` branches use preview deploys | Medium |
| TE-09 | Duplicated Amazon tag constant (`lib/helpers.js` and `api/amazon-affiliate-link/route.js`), and a duplicated slugify in the product breadcrumb | Small risk of the copies drifting | Single `lib/affiliate.js` constant; reuse `slugify` | Low |
| TE-10 | No unit tests beyond the catalog and search validators | Regressions are not caught | Add a test that fails when the catalog is stale, and a smoke test with Playwright for homepage search (0 RSC requests) | Medium |
| TE-11 | Docs are outdated (README: "1,393 products, 18 Aug"; ROADMAP still says BestDaam.in) | Confusion when handing over | Refresh the docs after Phase 1 | Low |

---

## 8. Security Audit

The attack surface is small: there is no login, no user database and no file upload. SQL injection and file-upload attacks do not apply. **No critical exploitable vulnerability was found.** Findings:

| ID | Finding | Status | Risk | Fix | Priority |
|---|---|---|---|---|---|
| SE-01 | **Next.js 15.5.21 has known advisories** (`npm audit`: 1 critical, 2 high, 1 moderate). Most apply to self-hosting, Windows or `next/image` (this site uses `<img>` and is hosted on Vercel), so real exposure is low **[Potential]**. The Server Actions DoS advisory also does not apply because the site has no `"use server"` code | Confirmed outdated | Medium | Upgrade to `next@15.5.31` (a patch release); also run `npm audit fix` for sharp, semver and source-map-js | High (cheap) |
| SE-02 | **Missing security headers**: no CSP, `X-Frame-Options`/`frame-ancestors`, `Referrer-Policy`, `Permissions-Policy` or `X-Content-Type-Options`. `x-powered-by: Next.js` is exposed | Confirmed | Medium (clickjacking or framing of affiliate pages, referrer leakage) | Add `headers()` in `next.config.mjs`, set `poweredByHeader: false`, and start CSP in report-only mode | High |
| SE-03 | **Public, unauthenticated Apps Script endpoints** for analytics and product requests (URL hard-coded in client JS). Anyone can POST fake events or requests; the only defence is a honeypot `website` field | Design confirmed; abuse untested **[Potential]** | Medium (analytics poisoning, spam in the request queue, Apps Script quota exhaustion) | Proxy through `/api/track` and `/api/product-request` with rate limiting (Vercel KV or Upstash), payload validation and a bot check; keep the Apps Script URL server-side | Medium |
| SE-04 | `/api/amazon-affiliate-link` makes a server-side fetch to a user-supplied amazon.in/amzn.in URL with `redirect: follow` and no rate limit | Host allow-list works (tested) | Low (could be used to make Vercel IPs hit Amazon repeatedly) | Add rate limiting; use `redirect: "manual"` and re-check the host at each hop | Low |
| SE-05 | **Privacy policy does not disclose analytics collection.** Page views, search queries, referrer and UTM data are sent to Google Apps Script, but the policy talks only about store cookies | Confirmed | Medium (India's DPDP Act 2023 requires notice) | Update `/privacy`: what is collected, why, where it is stored, retention period and a contact; review with a lawyer | High |
| SE-06 | CI secrets: `SUPABASE_SERVICE_ROLE_KEY` and the Amazon credentials are exposed to a job that installs third-party pip packages and runs a browser | Design | Low–Medium (supply-chain risk) | Pin actions by SHA, pin pip hashes, and give the scrape step only the secrets it needs | Low |
| SE-07 | XSS/CSRF | No user HTML is rendered, JSON-LD is escaped, and there are no cookie-authenticated state-changing endpoints | Not applicable | — | — |

---

## 9. Performance Improvements

**Measured (Pixel 5 emulation, 1.6 Mbps, 150 ms latency, 4× CPU slowdown):** FCP/LCP 1.9 s, DOMContentLoaded 4.0 s, **Total Blocking Time 1.2 s** (poor; the target is under 200 ms), 363 KB gzipped HTML, CLS ≈ 0.

| Fix | Expected effect | Effort |
|---|---|---|
| PV-02: stop server navigation on each keystroke | −2.8 MB per keystroke; instant search | 1 h |
| TE-01: slim client catalog index | Homepage HTML about 3.3 MB → about 300 KB; TBT roughly halved | 4–6 h |
| TE-02: static homepage | TTFB around 640 ms → under 100 ms from the edge cache | 2–3 h |
| Images: Flipkart images at `612/612` are shown in about 200 px cards | Request the `/image/312/312/` variant from Flipkart's CDN for cards | 1 h |
| 5 large Amazon images are preloaded from the slider on every homepage visit | Preload only the first one | 15 min |
| Measure real users | Add `@vercel/speed-insights` or a web-vitals beacon | 30 min |

---

## 10. SEO Improvements

| ID | Issue | Fix | Priority |
|---|---|---|---|
| SEO-01 | Product JSON-LD shows a 57-day-old price with `availability: InStock` and no `priceValidUntil` | Fix freshness (PV-01). Omit `offers` when data is more than 7 days old; add `priceValidUntil` | High |
| SEO-02 | **Guides are thin**: "Best earbuds under ₹2,000" is just the category filtered and sorted by cheapest, so "best" means "cheapest". There are only 4 guides | Write real guides: 3–5 hand-picked products with reasons, a comparison table and FAQ schema, reusing the research you do for videos. Google's helpful-content signals favour first-hand testing | High |
| SEO-03 | 1,405 near-duplicate product pages, each with one Flipkart price and no unique text | Keep them indexable only if they have history or insight; otherwise add `noindex` to single-observation pages (352 products have only 1 history point). Put crawl budget into recommendations and guides | Medium |
| SEO-04 | Recommendation pages: `twitter:title`/`description` fall back to the generic site title | Set the Twitter metadata per page in `app/recommendations/[id]/page.js` | Low |
| SEO-05 | No Hindi or Hinglish keyword pages, although the brand is Hinglish ("vichar") | Target "best X under ₹Y" and "X vs Y" in Hinglish for long-tail searches where large competitors are weak | Medium |
| SEO-06 | Sitemap gives `lastModified: new Date()` for static pages on every request | Use real dates | Low |
| SEO-07 | Google Search Console status (index coverage, Core Web Vitals) **[Unverified]** | Share access or a screenshot, and I will add those findings | — |

---

## 11. Competitor Comparison

| | Smartprix | BuyHatke | PriceHistory | Desidime-type deal communities | **PriceVichar today** |
|---|---|---|---|---|---|
| Stores covered | 100+ (per its app listing) | Amazon, Flipkart, Myntra, Reliance Digital, 100+ | Amazon, Flipkart, Myntra, 1,000+ (per its listing) | User-posted | Flipkart (+24 Amazon) |
| Price history | Yes | Yes | Yes (core product) | No | Yes, but stale for 57 days |
| Browser extension / app | Yes / Yes | Yes (core) | Yes | App | No |
| Price-drop alerts | Yes | Yes | Yes | Deal alerts | **No** |
| Editorial / curated picks | Tech reviews and specs | Light | AI assistant (per listing) | Community votes | **Yes: video-backed picks (unique)** |
| Language | English | English | English | English | English UI; Hinglish brand and video |

*(Competitor features are taken from their public store listings and press coverage, not tested by me.)*

**Where they are better:** store coverage, fresh data, alerts, extensions.
**Where we can win (not copy):**
1. **Creator-led trust.** A face and voice in Shorts/Reels, plus a dedicated page for each recommended product. The big comparison sites do not do this.
2. **Hinglish "Lena chahiye ya nahi?" verdicts.** Turn `price-insights.js` (Recorded low / Below average / Above average) into a clear Buy / Wait signal on every recommendation page.
3. **Niche curation over breadth.** Everyday useful products under ₹1,000 (lint remover, organiser, body oil and similar) are where impulse affiliate conversions happen, and where tech-specs sites are weak.

---

## 12. New Feature Suggestions (only those with clear value)

| # | Feature | Why / user benefit | Business benefit | Implementation | Priority |
|---|---|---|---|---|---|
| F1 | **Price-drop alerts (WhatsApp/Telegram/email) on saved products and recommendations** | "Tell me when it is cheaper" is the main reason users come back | Retention plus repeat affiliate clicks; builds an owned audience | Store `{productId, targetPrice, channel}` in Supabase; the daily job compares prices and sends via Telegram bot (free) first, WhatsApp Cloud API later | Phase 3, High |
| F2 | **Buy / Wait verdict badge** on recommendation and product pages | A one-glance decision | Higher CTR to Amazon | Reuse `getPriceInsights`; needs fresh data (PV-01) | Phase 2, High |
| F3 | **Conversion analytics dashboard**: clicks by source (IG/YT/organic) to merchant | Not for users | Tells you which videos earn money; today `store_click` goes to a sheet nobody aggregates **[Unverified]** | Add `utm` and a subid per video in affiliate links (Amazon tracking IDs per channel, Cuelinks `subid`); weekly summary from the sheet or Supabase | Phase 2, High |
| F4 | **Link-in-bio page** `/v/{shortcode}` mapped to the recommendation for each video | Viewers land on exactly the right product | Higher conversion from social; per-video attribution | Add a `shortcode` field in `recommendations.json` and a redirect route | Phase 2, Medium |
| F5 | **Recommendation CMS** (JSON → Supabase table or a small admin form) | Not for users | Add a product in 2 minutes without a deploy | Supabase plus a protected admin route (auth required, so this becomes the first real auth surface) | Phase 3, Medium |
| F6 | **Multi-store via affiliate feeds** (EarnKaro/Cuelinks/Admitad product feeds; Amazon API after eligibility) | Real comparison | Makes the "Compare" promise true | Feed ingestion → Supabase → export | Phase 3–4, High |
| F7 | AI "ask PriceVichar" assistant | Only after the data is fresh and broad; otherwise it gives confident wrong answers | — | Phase 4 | Low |

**Not recommended now:** the BestDaam Store, cart and checkout from ROADMAP Stage 6. With 0 measured conversions and stale data, running your own inventory and GST operations would spread the business too thin. Reconsider once affiliate revenue is steady.

---

## 13. Business Growth Opportunities

1. **Amazon Associates eligibility.** PA-API needs 10 qualified sales in 30 days (handoff file). Amazon may also close Associates accounts with no qualifying sales in the first 180 days (verify your account status in Associates Central). Point all video traffic at **one** strong recommendation at a time to reach that threshold quickly.
2. **Video → page funnel as the main channel.** Each video gets a recommendation page, an exact link and a per-video tracking ID. Post 3–5 Shorts or Reels a week in the under-₹1,000 useful-products niche.
3. **Restart or close Telegram.** A dead channel promoted sitewide hurts trust. Either post daily (automate from the fixed catalog: price drops at their recorded low) or remove it.
4. **Email/Telegram list from alerts (F1)**, so you own the audience rather than depending on Instagram's algorithm.
5. **Diversify affiliate income:** EarnKaro already powers Flipkart links; get Cuelinks campaigns approved (code ready, key required) for Myntra, Ajio and Croma.

---

## 14. Final Recommendations (CEO / CTO decision)

1. **This week:** Phase 1. Make every claim on the site true and stop the 33 MB search.
2. **Positioning change:** from "Compare prices across leading Indian stores" (not true at 98% single-store) to **"Honest, video-tested picks + is-this-a-good-price check"**, until feeds make multi-store real. Update the homepage meta description and title to match.
3. **Data strategy:** pin the runner now to restore freshness, and start migrating off Playwright scraping within a month (fragile and against your own policy).
4. **Measure before building:** add F3 before any big new feature.

---

## 15. Complete Implementation Roadmap

### Phase 1 — Critical Fixes (about 1–2 days)
| Task | Priority | Depends on | Effort | Outcome |
|---|---|---|---|---|
| 1.1 Pin `ubuntu-24.04` in daily-catalog and instant-request workflows; run manually | Critical | — | 30 min | Fresh prices; requests processed |
| 1.2 Replace `router.replace` with debounced `history.replaceState` in search | Critical | — | 1–2 h | 0 network calls while typing |
| 1.3 Data-driven freshness badge; hide stale claims, the dead Telegram CTA and the empty offers tile | Critical | 1.1 | 2 h | No false claims |
| 1.4 Honest product-request message | Critical | — | 30 min | Trust |
| 1.5 Health check: fail if the catalog is more than 3 days old or the last workflow failed | High | — | 1 h | Breakage gets noticed within hours, not 57 days |
| 1.6 Upgrade `next` to 15.5.31; `npm audit fix` | High | — | 1 h + build test | Known advisories closed |
| 1.7 Security headers, `poweredByHeader: false` | High | — | 1–2 h | Clickjacking and referrer protection |
| 1.8 Privacy policy: disclose analytics | High | — | 1 h (+ legal review) | DPDP notice |

### Phase 2 — Core Improvements (about 1–2 weeks)
| Task | Priority | Depends on | Effort | Outcome |
|---|---|---|---|---|
| 2.1 Slim client catalog index; `/saved` fetches only the saved IDs | High | 1.2 | 1 day | Homepage about 3.3 MB → about 0.3 MB |
| 2.2 Static or ISR homepage; Vercel region `bom1` | High | 2.1 | 0.5 day | Fast TTFB in India |
| 2.3 Mobile nav (bottom tab bar), smaller hero, recommendations slider above the fold | High | — | 1 day | Mobile discovery |
| 2.4 Default sort "Popular"; smaller image variants; preload only the first image | Medium | — | 0.5 day | Better first impression and LCP |
| 2.5 Buy/Wait verdict on recommendation pages (F2) | High | 1.1 | 0.5 day | CTR |
| 2.6 Per-video tracking IDs and a conversion dashboard (F3); `/v/{code}` links (F4) | High | — | 1–2 days | Know which content earns |
| 2.7 Create a `main` branch and preview deploys; remove pnpm files; await `params`; add tests | Medium | — | 0.5 day | Safer releases |
| 2.8 Pause or replace the EarnKaro 30-min cron | Medium | — | 1 h | Fewer wasted deploys |

### Phase 3 — Business Growth (about 1–2 months)
| Task | Priority | Depends on | Effort | Outcome |
|---|---|---|---|---|
| 3.1 Rewrite the 4 guides plus 6 new hand-curated Hinglish guides | High | — | 2–3 days content | Organic traffic |
| 3.2 Price-drop alerts via Telegram bot, then WhatsApp (F1) | High | 1.1, Supabase | 3–5 days | Retention, owned audience |
| 3.3 Product JSON-LD fixes; `noindex` on thin single-point pages | Medium | 1.1 | 0.5 day | Search quality |
| 3.4 Recommendations CMS with authenticated admin (F5) | Medium | Supabase | 2–3 days | Faster publishing |
| 3.5 Server-side `/api/track` and `/api/product-request` with rate limiting | Medium | — | 1 day | Clean analytics, no spam |
| 3.6 Start the move from Playwright scraping to affiliate feeds | High | Feed approvals | 1–2 weeks | Reliable, compliant data |

### Phase 4 — Future Development (3+ months)
| Task | Priority | Depends on | Outcome |
|---|---|---|---|
| 4.1 Multi-store comparison from feeds and the Amazon API (F6) | High | 3.6, Amazon eligibility | Real comparison |
| 4.2 Supabase as the source of truth; catalog served at runtime, not from a 4 MB JSON in git | High | 3.6 | Scales past 10k products; no deploy per price change |
| 4.3 Optional login (Google) for cross-device saved items and alerts | Medium | 3.2 | Retention |
| 4.4 AI shopping assistant over fresh, multi-store data | Low | 4.1, 4.2 | Differentiation |
| 4.5 Revisit the "own store" idea using conversion data | Low | 12+ months of revenue data | Informed decision |

---

### Sources (competitor scan)
- [Smartprix — About](https://smartprix.com/about/smartprix)
- [Smartprix iOS app](https://apps.apple.com/app/id1142915507)
- [Gizbot — best price comparison websites India](https://www.gizbot.com/internet/features/best-price-comparison-websites-india-048908.html)
- [Programming Insider — Flipkart price history extensions 2026](https://programminginsider.com/10-best-flipkart-price-history-tracker-extensions-in-2026-check-previous-prices-track-discounts-save-money/)
- [AlternativeTo — PriceHistory](https://alternativeto.net/software/pricehistory/about)
- [CB Insights — BuyHatke vs MySmartPrice](https://www.cbinsights.com/compare/buyhatke-vs-mysmartprice-web-technology)
- [Free Press Journal — AI tools for real online deals in India](https://www.freepressjournal.in/amp/tech/flipkart-big-billion-days-amazon-great-indian-festival-ai-tools-for-finding-real-online-deals-in-india)
