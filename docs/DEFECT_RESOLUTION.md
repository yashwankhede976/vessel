# Defect resolution log

Result of a code/API audit (static analysis, dependency audit, ~700 live API probes, a seeded run of the
decision engine) and the changes that followed. Each fix is its own commit with tests. **Resolved** means
fixed and covered by a regression test; **Mitigated** means risk reduced but not removed; **Open** needs a
decision or an action outside the code.

Suite status after the changes: backend **654** tests, frontend **40**, ML **43**. `pip-audit` reports no
known advisories for the pinned runtime packages. Backend line coverage (excluding tests, migrations and management commands) rose from 92% to 95%.

## Resolved

| # | Defect | Fix | Commit |
|---|---|---|---|
| D3 | `POST /decision/` returned 500 for `freight_change_pct` of -200 or 1e308 | Bounded to [-90, 500]; engine input errors become 400 | `59a5e33` |
| D4 | 400-digit numbers became `inf` and produced an HTML 500 page | Finite/bounded fields on 12 serializers; renderer fallback | `6bb2598` |
| D5 | Rotating `X-Forwarded-For` bypassed the chat throttle | `NUM_PROXIES` from `TRUSTED_PROXY_COUNT` (default 0) | `6f5ea73` |
| D6 | Client-chosen conversation ids could collide with / reset others | Only UUID ids accepted (POST and DELETE) | `68d8272` |
| D7 | Chat memory was unbounded and per-worker | Cache-backed store with TTL, trimming and shared `CACHE_URL` | `68d8272` |
| D8 | `MULTI_VOYAGE` won 450/450 inputs | Strategy rate responds to the expected market move; assumption is reported | `79ce140` |
| D9 | Invented volatility 0.5 and confidences 0.75/0.70 | Derived from the stored forecast band / rows, else unknown | `8d47e37` |
| D10 | "Confidence" was vessel suitability (100% with no forecast) | The forecast's own confidence, else `null` | `8d47e37` |
| D11 | "Total landed cost" was freight only, silently | `total_landed_cost_basis` lists included / not-provided components | `8d47e37` |
| D12 | Different lanes gave identical output | `data_quality` flags planning defaults / lane-specificity | `8d47e37` |
| D13 | 1 t and 10^10 t ranked the same vessel | Vessels that cannot lift the parcel (95% of DWT) are excluded | `5acb943` |
| D14 | Django 5.0.6 (27 advisories), DRF 3.15.1 (6) | Django 5.2.20, DRF 3.18.3 and compatible packages | `2dc8837` |
| D16 | `currency` was a label (INR/EUR returned USD numbers) | USD-only where data is USD; ISO-shaped code elsewhere | `fe55f84` |
| D17 | A zero rate was silently replaced by the default 22 | Only a missing rate defaults; non-positive is rejected | `59a5e33` |
| D18 | Forecast-band *upper bound* used as the 14-day forecast | Stored rows are matched to 7/14/30-day horizons | `8d47e37` |
| D19 | Urgent deadline ignored when no forecast existed | `FIX_NOW` within 7 days regardless | `2eba42a` |
| D20 | Past / 100-year / inverted dates accepted | Shared laycan validation | `fe55f84` |
| D21 | "Narnia → Atlantis" returned a successful decision | Unknown origin/destination is a 400 listing valid names | `7db5378` |
| D22 | Unbounded free text and cargo size | 120-char names, 10,000,000 t cap | `fe55f84` |
| D23 | `_compat_limit()` stub made dimension factors dead code | Real port/berth limits via `resolve_limits()` | `5acb943` |
| D24 | No clickjacking/CSRF middleware | Added; JSON API unaffected | `bc160f7` |
| D25 | Compose defaulted to a public secret key | Empty default; entrypoint generates an ephemeral key | `bc160f7` |
| D27 | Nothing scheduled ingestion; alerts never raised | `run_scheduler`, `evaluate_alerts`, opt-in compose service | `8a4e7eb` |
| D30 | Empty routers answered `200 {}` | `501` in the error envelope | `e85a1ed` |
| D31 | HTML 404/500 pages | JSON handlers | `e85a1ed` |
| D32 | 39 lint findings, incl. a swallowed registry conflict | Fixed | `06238ac` |
| D33 | Low-coverage modules | `raw_store`, validators, dedup, normalizers, env guard tested | `d496b46` |
| D34 | Stale README claims | Updated | this change |
| D36 | OpenAPI warnings | Fixed; `--fail-on-warn` test | `022eb16` |
| — | Nested serializer errors (e.g. `scenario`) were rendered as raw Python `ErrorDetail(...)` text with no field | Flattened with dotted paths (`scenario.freight_change_pct`) and real codes | this change |
| D37 | Frontend sent invented numbers to the engines (found during the work) | Dashboard and Chartering use the decision endpoint only | `e646831`, `f473a10` |
| — | Frontend default dates became invalid once past dates were rejected | Derived from today | `be3f5fd` |

## Mitigated

| # | Status |
|---|---|
| D2 | The API remains **public**. Compute endpoints now share a 120/min limit and chat 30/min. Authentication needs a product decision (who the users are, how they sign in); none was added. |
| D15 | Real forecasts still need the ML pipeline and a dataset, neither of which is in git. Decisions now say when they use a planning default, and `seed_demo_forecasts --synthetic` provides **labelled synthetic** demo data. |
| D26 | Dependencies now install on 3.12 and 3.14 (psycopg bumped); the ML layer still needs 3.13. Documented in the READMEs. |
| D28 | Berths with unpublished dimensions are still skipped on purpose (unknown stays unknown); nothing was fabricated. Sourcing real berth data is a data task. |
| D29 | Non-root backend, loopback-only Postgres and nginx headers added. **The Docker images could not be built here (no daemon)**, so these edits are unverified at build time. |
| D35 | Partly a mis-diagnosis: the documented per-module runners worked (43 tests). Added `requirements-dev.txt` so `pytest` works too. |

## Open (needs action from the owner)

1. **Rotate the credentials that were in `.env.example`** (AISStream and an LLM key). They were removed from the
   file, but they remain in git history on the public remote. Rotation is the fix; purging history would
   require a force-push and was not done.
2. Decide on authentication/authorization for the API (D2).
3. Build the Docker images once (`docker compose build`) to confirm the hardening edits.
4. Provide real freight data and berth dimensions if the demo must show non-synthetic forecasts.
5. Optional: `SECURE_HSTS_PRELOAD` is intentionally not set (a long-term commitment).
