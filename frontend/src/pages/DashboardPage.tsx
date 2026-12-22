import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import PageHeader from "../components/layout/PageHeader";
import { Card, ChartContainer } from "../components/ui";
import {
  DataFreshnessStrip,
  DataLabel,
  DecisionCard,
  LineChart,
  StatTile,
} from "../components/domain";
import type { ChartSeries, ConfidenceBand, DataKind, DecisionFactor } from "../components/domain";
import { Modal } from "../components/ui";
import EastCoastMap from "./ports/EastCoastMap";
import { api, useApi, ApiError } from "../api";
import type {
  DecisionResult,
  FreightForecastResponse,
  Paginated,
  DecisionAlert,
  Port,
  Vessel,
} from "../api";
import { defaultLaycan } from "../lib/dates";
import { formatCurrency, formatNumber, humanize } from "../lib/format";
import "./DashboardPage.css";

/**
 * Executive Dashboard — answers "what is happening / what will happen / what
 * should I do" by composing the live decision engines: market pressure, freight
 * forecast, fix/wait timing, contract strategy, and open alerts. Each panel
 * degrades independently; nothing here is illustrative — it is backend output,
 * labelled by nature (FORECAST / ESTIMATED).
 */
const LANE = { origin: "Australia", destination: "Paradip" };

interface DashState {
  forecast: FreightForecastResponse | null;
  alerts: Paginated<DecisionAlert> | null;
  decision: DecisionResult | null;
  loading: boolean;
  error: ApiError | null;
}

/**
 * Representative lane parameters for the composed decision read. Dates are
 * derived from today because the backend rejects a laycan that has closed.
 */
const decisionInput = () => ({
  commodity: "coal",
  // 75,000 t: a parcel a single seeded Panamax/Kamsarmax can lift. A larger one
  // (e.g. 100,000 t) correctly yields no single-vessel candidate.
  cargo_quantity: "75000",
  origin: LANE.origin,
  destination: LANE.destination,
  ...defaultLaycan(),
});

export default function DashboardPage() {
  const [s, setS] = useState<DashState>({
    forecast: null, alerts: null, decision: null, loading: true, error: null,
  });
  const [mapVessel, setMapVessel] = useState<Vessel | null>(null);

  // Map data (East Coast ports + vessel positions) — independent, resilient.
  const portsState = useApi(
    (signal) => api.ports.list({ coast: "east_coast_india", page_size: 50 }, signal),
    [],
  );
  const vesselsState = useApi((signal) => api.vessels.list({ page_size: 200 }, signal), []);
  // Voyage routes into East Coast India (origin -> destination lines).
  const routesState = useApi((signal) => api.routes.list({ page_size: 50 }, signal), []);
  const mapPorts: Port[] = portsState.data?.items ?? [];
  const mapVessels: Vessel[] = vesselsState.data?.items ?? [];
  const mapRoutes = routesState.data?.items ?? [];

  useEffect(() => {
    let active = true;
    (async () => {
      // Each call is independent and resilient — a scaffold/empty endpoint must
      // not blank the whole dashboard.
      // `safe` also guards against a missing endpoint stub (defensive: never
      // throw synchronously before the catch attaches).
      const safe = <T,>(fn: () => Promise<T>): Promise<T | null> => {
        try { return fn().catch(() => null); } catch { return Promise.resolve(null); }
      };
      // Market pressure, timing and contract strategy all come from the decision
      // endpoint, which computes them from stored data. Nothing is hard-coded here.
      const [forecast, alerts, decision] = await Promise.all([
        safe(() => api.analytics.freightForecast({ origin: LANE.origin, destination: LANE.destination })),
        safe(() => api.alerts.list({ status: "new", page_size: 5 })),
        safe(() => api.decision.evaluate(decisionInput())),
      ]);
      if (active) {
        setS({ forecast, alerts, decision, loading: false, error: null });
      }
    })();
    return () => { active = false; };
  }, []);

  // Build forecast chart series from the composed forecast response.
  let series: ChartSeries[] = [];
  let band: ConfidenceBand | undefined;
  let xLabels: string[] = [];
  if (s.forecast && s.forecast.forecast.length > 0) {
    const pts = s.forecast.forecast;
    const base = new Date(pts[0].target_date).getTime();
    const di = (iso: string) => Math.round((new Date(iso).getTime() - base) / 86_400_000);
    series = [{
      name: "Forecast", color: "#0e7c86", dashed: true,
      points: pts.map((p) => ({ x: di(p.target_date), y: Number(p.predicted_rate_per_tonne) })),
    }];
    if (pts.some((p) => p.lower_bound && p.upper_bound)) {
      band = {
        lower: pts.map((p) => ({ x: di(p.target_date), y: Number(p.lower_bound ?? p.predicted_rate_per_tonne) })),
        upper: pts.map((p) => ({ x: di(p.target_date), y: Number(p.upper_bound ?? p.predicted_rate_per_tonne) })),
      };
    }
    xLabels = pts.map((p) => { const d = new Date(p.target_date); return `${d.getMonth() + 1}/${d.getDate()}`; });
  }

  const history = s.forecast?.historical ?? [];
  const currentRate = history.length > 0 ? history[history.length - 1].rate_per_tonne : undefined;
  const alertCount = s.alerts?.pagination?.count ?? s.alerts?.items.length ?? 0;

  // Everything below is read from the composed decision (real backend output).
  const d = s.decision;
  const recVessel = d?.recommended_vessel ?? null;
  const portRisk = d?.risk ?? null;
  const expectedSavings = d?.expected_savings ?? null;
  const strategy = d?.recommended_contract ?? null;
  const pressure = d?.market ?? null;
  const usesDefaults = d?.data_quality?.uses_planning_defaults ?? false;
  const usesSynthetic = d?.data_quality?.uses_synthetic_data ?? false;
  // Prefer the decision's own current rate (REAL observation or nearest forecast).
  const decisionRate = d?.freight_forecast?.current_rate ?? null;
  const rateSource = d?.freight_forecast?.current_rate_source ?? "";
  const shownRate = decisionRate ?? currentRate;
  // REAL only for a stored market observation; demo rows are SYNTHETIC and an
  // estimate-type observation is ESTIMATED, never REAL.
  const rateKind: DataKind = usesSynthetic
    ? "SYNTHETIC"
    : rateSource.startsWith("FreightObservation")
      ? (rateSource.endsWith(":estimate") ? "ESTIMATED" : "REAL")
      : shownRate ? "FORECAST" : "UNKNOWN";

  const factors: DecisionFactor[] = [];
  if (strategy) factors.push({ label: "Best strategy", value: humanize(strategy.recommended_strategy) });
  if (pressure) factors.push({ label: "Market pressure", value: `${pressure.index.toFixed(0)}/100 (${humanize(pressure.classification)})` });
  if (d?.timing?.expected_move_pct != null) factors.push({ label: "Expected freight move", value: `${(d.timing.expected_move_pct * 100).toFixed(1)}%` });

  return (
    <>
      <PageHeader
        title="Dashboard"
        description="Freight market, vessel availability and the recommended action for East Coast India dry-bulk procurement."
        actions={<Link className="btn btn--primary" to="/chartering">New recommendation</Link>}
      />

      <DataFreshnessStrip />

      {usesSynthetic && (
        <p className="dashboard-notice" role="status">
          Freight figures come from <strong>SYNTHETIC demo data</strong>, not the market. Do not treat
          this recommendation as a market view.
        </p>
      )}

      {usesDefaults && (
        <p className="dashboard-notice" role="status">
          No stored freight observation or forecast exists for this lane, so the figures below use a
          documented planning default and are not lane-specific.
        </p>
      )}

      {/* WHAT SHOULD I DO — the headline decision. Prefer the composed decision
          (full workflow); fall back to the standalone fix/wait engine. */}
      <div className="dashboard-decision">
        <DecisionCard
          decision={d ? humanize(d.timing_decision).toUpperCase() : (s.loading ? "…" : "NO DATA")}
          headline={`${LANE.origin} → ${LANE.destination}`}
          subline={strategy ? humanize(strategy.recommended_strategy) : undefined}
          expectedSaving={expectedSavings ? formatCurrency(expectedSavings.amount, expectedSavings.currency) : undefined}
          risk={d?.risk ? d.risk.risk_level.toUpperCase() : undefined}
          confidence={d?.confidence ?? null}
          reason={d?.timing?.reason}
          factors={factors}
        />
      </div>

      {/* WHAT IS HAPPENING — KPIs */}
      <div className="kpi-grid">
        <StatTile label="Current freight" value={shownRate ? formatCurrency(shownRate) : "—"} note={`${LANE.origin} → ${LANE.destination}`} badge={<DataLabel kind={rateKind} />} />
        <StatTile label="Market pressure" value={pressure ? pressure.index.toFixed(0) : "—"} note={pressure ? humanize(pressure.classification) : "no data"} badge={<DataLabel kind="ESTIMATED" />} />
        <StatTile
          label="Port risk"
          value={portRisk ? portRisk.overall_score.toFixed(0) : "—"}
          note={portRisk ? `${humanize(portRisk.risk_level)} · ${LANE.destination}` : "no data"}
          badge={<DataLabel kind="ESTIMATED" />}
        />
        <StatTile
          label="Vessel recommendation"
          value={recVessel ? recVessel.vessel_name : "—"}
          note={recVessel ? `${humanize(recVessel.vessel_type)} · suit ${recVessel.suitability_score.toFixed(0)}` : "no candidate"}
          badge={recVessel ? <DataLabel kind="ESTIMATED" /> : undefined}
        />
        <StatTile label="Recommended strategy" value={strategy ? humanize(strategy.recommended_strategy) : "—"} note="lowest risk-adjusted cost" />
        <StatTile
          label="Expected savings"
          value={expectedSavings ? formatCurrency(expectedSavings.amount, expectedSavings.currency) : "—"}
          note="vs. worst-case action"
          badge={<DataLabel kind="ESTIMATED" />}
        />
        <StatTile label="Active alerts" value={alertCount} note="new / unresolved" badge={alertCount > 0 ? <DataLabel kind="REAL" /> : undefined} />
      </div>

      {/* WHAT WILL HAPPEN — forecast */}
      <div className="dashboard-grid">
        <ChartContainer
          title={<span className="dash-chart-title">Freight rate forecast <DataLabel kind="FORECAST" /></span>}
          height={320}
          loading={s.loading}
        >
          {series.length > 0 ? (
            <LineChart series={series} band={band} xLabels={xLabels} height={300} yLabel="rate/t" />
          ) : (
            <p className="dashboard-empty">No forecast available yet for this lane. <Link to="/forecasts">Open Freight Forecast →</Link></p>
          )}
        </ChartContainer>

        <Card title="New alerts" subtitle="Most recent unresolved">
          {s.alerts && s.alerts.items.length > 0 ? (
            <ul className="dashboard-alerts">
              {s.alerts.items.map((a) => (
                <li key={a.id}>
                  <span className={`dashboard-alerts__sev dashboard-alerts__sev--${a.severity}`} />
                  <span>{a.message}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="dashboard-empty">No new alerts. <Link to="/alerts">Open Alert Center →</Link></p>
          )}
        </Card>
      </div>

      {/* East Coast India fleet map — ports + live vessel positions */}
      <Card
        title="East Coast India — fleet map"
        subtitle="Ports and latest vessel positions"
        actions={<DataLabel kind="REAL" />}
      >
        <div className="dashboard-map">
          <EastCoastMap
            ports={mapPorts}
            selectedId={null}
            onSelect={() => { /* navigate handled on the Ports page */ }}
            vessels={mapVessels}
            onSelectVessel={setMapVessel}
            routes={mapRoutes}
          />
          <p className="dashboard-map__hint">
            {portsState.loading || vesselsState.loading
              ? "Loading map…"
              : "Click a vessel marker for its position. Full port detail on the Ports page."}{" "}
            <Link to="/ports">Open Ports →</Link>
          </p>
        </div>
      </Card>

      <Modal open={mapVessel !== null} onClose={() => setMapVessel(null)} title={mapVessel?.name ?? "Vessel"}>
        {mapVessel && (
          <dl className="dashboard-vessel">
            <div><dt>Type</dt><dd>{mapVessel.vessel_type_display}</dd></div>
            <div><dt>IMO</dt><dd>{mapVessel.imo}</dd></div>
            <div><dt>DWT (t)</dt><dd>{formatNumber(mapVessel.dwt, 0)}</dd></div>
            <div><dt>Availability</dt><dd>{mapVessel.availability_status_display}</dd></div>
            {mapVessel.latest_position && (
              <div>
                <dt>Position</dt>
                <dd>{formatNumber(mapVessel.latest_position.latitude)}, {formatNumber(mapVessel.latest_position.longitude)}</dd>
              </div>
            )}
          </dl>
        )}
      </Modal>
    </>
  );
}
