import { Link } from "react-router-dom";
import { api, useApi } from "../api";
import { DataLabel } from "../components/domain";
import type { DataKind } from "../components/domain";
import { BRAND_NAME } from "../brand";
import { formatNumber } from "../lib/format";
import "./HomePage.css";

/**
 * Home: what the platform is, what it can do, and how much it can be trusted.
 *
 * Nothing here is a marketing number. The platform counts and trade lanes are
 * read from the API (shown as "—" if a call fails), and the data-honesty section
 * documents the REAL / FORECAST / ESTIMATED / SYNTHETIC labels used app-wide.
 */

const CAPABILITY_CHIPS = [
  "Freight forecasting",
  "Vessel matching",
  "Berth compatibility",
  "Risk scoring",
  "Fix / wait timing",
  "Scenario planning",
  "AI assistant",
];

interface Feature {
  to: string;
  icon: string;
  title: string;
  text: string;
}

const FEATURES: Feature[] = [
  { to: "/decision", icon: "◆", title: "Decision engine",
    text: "One requirement in, one explainable recommendation out: vessel, contract, timing, cost and risk." },
  { to: "/forecasts", icon: "◪", title: "Freight forecast",
    text: "Lane forecasts with confidence bands, shown against observed rates and clearly labelled." },
  { to: "/chartering", icon: "✦", title: "Chartering desk",
    text: "Rank open vessels by suitability and compare spot, short, medium and multi-voyage cover." },
  { to: "/optimizer", icon: "◈", title: "Multi-voyage optimizer",
    text: "Split a large programme across origins and vessel types at the lowest delivered cost." },
  { to: "/scenarios", icon: "⑃", title: "Scenario planning",
    text: "Test a freight move, congestion spike or tonnage squeeze without touching stored data." },
  { to: "/risk", icon: "⚠", title: "Risk scoring",
    text: "Freight, port, weather, ETA and demurrage risk blended into one score. Unknowns stay unknown." },
  { to: "/ports", icon: "⚑", title: "Ports and berths",
    text: "East Coast India ports with documented limits and a live congestion read." },
  { to: "/chatbot", icon: "☉", title: "Grounded assistant",
    text: "Ask in plain language. Answers come from the platform's own engines, never from guesses." },
];

const STEPS = [
  { n: "01", title: "Collect", text: "Ports, vessels, routes and observed freight are stored with their provenance." },
  { n: "02", title: "Forecast", text: "Models produce lane forecasts with a confidence band for each horizon." },
  { n: "03", title: "Compose", text: "Domain engines combine compatibility, ETA, cost, risk and market pressure." },
  { n: "04", title: "Explain", text: "Every answer lists its reasons, factors, model versions and data freshness." },
];

const LABELS: { kind: DataKind; text: string }[] = [
  { kind: "REAL", text: "Observed or published by a provider and stored as received." },
  { kind: "FORECAST", text: "A model's prediction for a future period, with a confidence band." },
  { kind: "ESTIMATED", text: "Derived or heuristic where no direct measurement exists." },
  { kind: "SYNTHETIC", text: "Generated for demos. Never to be read as market data." },
];

const QUESTIONS = [
  "Should I fix Australia to Paradip now or wait?",
  "Which vessel fits a 75,000 t coal cargo into Paradip?",
  "What is the congestion risk at Visakhapatnam?",
];

/** Compact number or an em dash when the value is unavailable. */
const count = (n: number | undefined | null) => (n == null ? "—" : formatNumber(n, 0));

export default function HomePage() {
  const ports = useApi((s) => api.ports.list({ coast: "east_coast_india", page_size: 1 }, s), []);
  const vessels = useApi((s) => api.vessels.list({ page_size: 1 }, s), []);
  const routes = useApi((s) => api.routes.list({ page_size: 50 }, s), []);
  const alerts = useApi((s) => api.alerts.list({ status: "new", page_size: 1 }, s), []);

  const lanes = routes.data?.items ?? [];

  const stats = [
    { label: "East Coast ports", value: count(ports.data?.pagination?.count), loading: ports.loading },
    { label: "Vessels in catalogue", value: count(vessels.data?.pagination?.count), loading: vessels.loading },
    { label: "Trade lanes", value: count(routes.data?.pagination?.count), loading: routes.loading },
    { label: "Open alerts", value: count(alerts.data?.pagination?.count), loading: alerts.loading },
  ];

  return (
    <div className="home">
      {/* HERO */}
      <section className="home-hero" aria-labelledby="home-title">
        <div className="home-hero__copy">
          <span className="home-pill">Freight and chartering intelligence</span>
          <h1 id="home-title" className="home-hero__title">
            Charter with confidence,
            <span className="home-hero__accent"> not guesswork.</span>
          </h1>
          <p className="home-hero__lead">
            {BRAND_NAME} turns freight data into explainable chartering decisions: which vessel to
            take, which contract to choose, and whether to fix now or wait. Built for bulk cargo
            moving into India's East Coast ports.
          </p>
          <div className="home-hero__actions">
            <Link className="btn btn--primary" to="/decision">Run a decision</Link>
            <Link className="btn" to="/dashboard">Open dashboard</Link>
          </div>
          <ul className="home-chips" aria-label="Capabilities">
            {CAPABILITY_CHIPS.map((c) => <li key={c}>{c}</li>)}
          </ul>
        </div>

        <aside className="home-ask" aria-label="Ask the assistant">
          <header className="home-ask__head">
            <span className="home-ask__avatar" aria-hidden="true">V</span>
            <div>
              <strong>Ask the assistant</strong>
              <span className="home-ask__sub">Answers come from the platform's own data</span>
            </div>
          </header>
          <p className="home-ask__label">Try asking</p>
          <ul className="home-ask__list">
            {QUESTIONS.map((q) => (
              <li key={q}>
                <Link to="/chatbot" state={{ prompt: q }}>{q}</Link>
              </li>
            ))}
          </ul>
          <Link className="btn btn--primary home-ask__cta" to="/chatbot">Open the assistant</Link>
        </aside>
      </section>

      {/* LIVE PLATFORM STATS */}
      <section className="home-stats" aria-label="Platform at a glance">
        {stats.map((s) => (
          <div className="home-stat" key={s.label}>
            <span className="home-stat__value">{s.loading ? "…" : s.value}</span>
            <span className="home-stat__label">{s.label}</span>
          </div>
        ))}
        <p className="home-stats__note">Counts of what is loaded in this deployment.</p>
      </section>

      {/* CAPABILITIES */}
      <section className="home-section" aria-labelledby="home-features">
        <h2 id="home-features">What you can do</h2>
        <p className="home-section__lead">Everything runs on the same engines, so the answers agree.</p>
        <div className="home-grid">
          {FEATURES.map((f) => (
            <Link key={f.to} to={f.to} className="home-card">
              <span className="home-card__icon" aria-hidden="true">{f.icon}</span>
              <h3>{f.title}</h3>
              <p>{f.text}</p>
              <span className="home-card__more">Open →</span>
            </Link>
          ))}
        </div>
      </section>

      {/* HOW IT WORKS */}
      <section className="home-section" aria-labelledby="home-how">
        <h2 id="home-how">How it works</h2>
        <ol className="home-steps">
          {STEPS.map((s) => (
            <li key={s.n} className="home-step">
              <span className="home-step__n">{s.n}</span>
              <h3>{s.title}</h3>
              <p>{s.text}</p>
            </li>
          ))}
        </ol>
      </section>

      {/* TRADE LANES (from the API) */}
      <section className="home-section" aria-labelledby="home-lanes">
        <h2 id="home-lanes">Trade lanes into the East Coast</h2>
        {lanes.length > 0 ? (
          <ul className="home-lanes">
            {lanes.map((r) => (
              <li key={r.id}>
                <strong>{r.origin_name}</strong> → {r.destination_name}
                {r.distance_nm ? <span> · {formatNumber(r.distance_nm, 0)} nm</span> : null}
              </li>
            ))}
          </ul>
        ) : (
          <p className="home-empty">
            {routes.loading ? "Loading lanes…" : "No trade lanes are loaded yet."}
          </p>
        )}
      </section>

      {/* DATA HONESTY */}
      <section className="home-section home-trust" aria-labelledby="home-trust">
        <h2 id="home-trust">Honest by design</h2>
        <p className="home-section__lead">
          Every value is labelled by what it is. When data is missing the platform says so and leaves
          it out, rather than inventing a number.
        </p>
        <ul className="home-labels">
          {LABELS.map((l) => (
            <li key={l.kind}>
              <DataLabel kind={l.kind} />
              <span>{l.text}</span>
            </li>
          ))}
        </ul>
      </section>

      {/* CLOSING CTA */}
      <section className="home-cta">
        <div>
          <h2>Ready to make the next fixture?</h2>
          <p>Start with one requirement and get the full, explained recommendation.</p>
        </div>
        <Link className="btn btn--primary" to="/decision">Get a recommendation</Link>
      </section>

      <footer className="home-footer">
        <strong>{BRAND_NAME}</strong>
        <span>East Coast India · Dry bulk</span>
      </footer>
    </div>
  );
}
