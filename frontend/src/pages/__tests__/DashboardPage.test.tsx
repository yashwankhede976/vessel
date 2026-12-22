import { describe, it, expect, vi, beforeEach } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { renderWithRouter, paginated } from "../../test/utils";
import DashboardPage from "../DashboardPage";
import { api } from "../../api";

vi.mock("../../api", async () => {
  const actual = await vi.importActual<typeof import("../../api")>("../../api");
  return {
    ...actual,
    api: {
      ports: { list: vi.fn() },
      vessels: { list: vi.fn() },
      routes: { list: vi.fn() },
      alerts: { list: vi.fn() },
      system: { dataFreshness: vi.fn() },
      decision: { evaluate: vi.fn() },
      analytics: {
        freightForecast: vi.fn(),
        // These used to be called with hard-coded numbers. They must NOT be.
        marketPressure: vi.fn(),
        fixWait: vi.fn(),
        spotVsContract: vi.fn(),
      },
    },
  };
});

const m = api as unknown as {
  ports: { list: ReturnType<typeof vi.fn> };
  vessels: { list: ReturnType<typeof vi.fn> };
  routes: { list: ReturnType<typeof vi.fn> };
  alerts: { list: ReturnType<typeof vi.fn> };
  system: { dataFreshness: ReturnType<typeof vi.fn> };
  decision: { evaluate: ReturnType<typeof vi.fn> };
  analytics: Record<"freightForecast" | "marketPressure" | "fixWait" | "spotVsContract", ReturnType<typeof vi.fn>>;
};

const decision = (over: Record<string, unknown> = {}) => ({
  timing_decision: "WAIT",
  timing: { decision: "WAIT", expected_move_pct: -0.0857, effective_confidence: 0.78, drivers: {}, reason: "Rates expected to fall." },
  confidence: 0.78,
  recommended_contract: {
    recommended_strategy: "MULTI_VOYAGE", expected_cost: "1", expected_savings: "5", risk_score: 20,
    reason: "r", options: [], currency: "USD",
  },
  market: { index: 61, classification: "TIGHT", factors: [] },
  risk: { overall_score: 22, risk_level: "LOW", factors: [], inputs: {}, unknown_factors: [] },
  expected_savings: { amount: "5", currency: "USD" },
  recommended_vessel: null,
  freight_forecast: { current_rate: "22.00", current_rate_source: "FreightObservation:spot", source: "FreightForecast" },
  data_quality: { uses_planning_defaults: false, lane_specific: true },
  ...over,
});

describe("DashboardPage", () => {
  beforeEach(() => {
    Object.values(m.analytics).forEach((f) => f.mockReset());
    m.decision.evaluate.mockReset();
    m.alerts.list.mockResolvedValue(paginated([]));
    m.ports.list.mockResolvedValue(paginated([]));
    m.vessels.list.mockResolvedValue(paginated([]));
    m.routes.list.mockResolvedValue(paginated([]));
    m.system.dataFreshness.mockResolvedValue({ datasets: [] });
    m.analytics.freightForecast.mockResolvedValue({ historical: [], forecast: [] });
  });

  it("builds the headline from the decision endpoint, never from hard-coded engine inputs", async () => {
    m.decision.evaluate.mockResolvedValue(decision());
    renderWithRouter(<DashboardPage />);
    await waitFor(() => expect(screen.getByText("WAIT")).toBeInTheDocument());
    expect(screen.getByText("78%")).toBeInTheDocument(); // the forecast's own confidence
    // Previously invented inputs (rate 22, forecasts 21.5/21, volatility 0.5):
    expect(m.analytics.marketPressure).not.toHaveBeenCalled();
    expect(m.analytics.fixWait).not.toHaveBeenCalled();
    expect(m.analytics.spotVsContract).not.toHaveBeenCalled();
  });

  it("requests a laycan window that starts in the future", async () => {
    m.decision.evaluate.mockResolvedValue(decision());
    renderWithRouter(<DashboardPage />);
    await waitFor(() => expect(m.decision.evaluate).toHaveBeenCalled());
    const body = m.decision.evaluate.mock.calls[0][0];
    const today = new Date().toISOString().slice(0, 10);
    expect(body.laycan_start > today).toBe(true);
    expect(body.laycan_end >= body.laycan_start).toBe(true);
  });

  it("asks about a parcel a single vessel can lift", async () => {
    m.decision.evaluate.mockResolvedValue(decision());
    renderWithRouter(<DashboardPage />);
    await waitFor(() => expect(m.decision.evaluate).toHaveBeenCalled());
    const body = m.decision.evaluate.mock.calls[0][0];
    // The backend excludes vessels whose payload (95% of DWT) is below the
    // parcel; the largest seeded open vessel is ~82,000 DWT.
    expect(Number(body.cargo_quantity)).toBeLessThanOrEqual(77000);
  });

  it("shows no confidence when the decision has none (not a made-up number)", async () => {
    m.decision.evaluate.mockResolvedValue(decision({ confidence: null }));
    renderWithRouter(<DashboardPage />);
    await waitFor(() => expect(screen.getByText("WAIT")).toBeInTheDocument());
    expect(screen.queryByText("78%")).not.toBeInTheDocument();
    expect(screen.queryByText("50%")).not.toBeInTheDocument();
  });

  it("warns when the decision runs on the planning default", async () => {
    m.decision.evaluate.mockResolvedValue(
      decision({ data_quality: { uses_planning_defaults: true, lane_specific: false } }),
    );
    renderWithRouter(<DashboardPage />);
    expect(await screen.findByText(/documented planning default/i)).toBeInTheDocument();
  });

  it("does not warn when the decision is based on stored data", async () => {
    m.decision.evaluate.mockResolvedValue(decision());
    renderWithRouter(<DashboardPage />);
    await waitFor(() => expect(screen.getByText("WAIT")).toBeInTheDocument());
    expect(screen.queryByText(/documented planning default/i)).not.toBeInTheDocument();
  });

  it("shows NO DATA instead of a default recommendation when the decision fails", async () => {
    m.decision.evaluate.mockRejectedValue(new Error("unknown lane"));
    renderWithRouter(<DashboardPage />);
    await waitFor(() => expect(screen.getByText("NO DATA")).toBeInTheDocument());
    expect(screen.queryByText("MONITOR")).not.toBeInTheDocument();
  });

  it("labels demo data as SYNTHETIC and warns it is not a market view", async () => {
    m.decision.evaluate.mockResolvedValue(
      decision({
        data_quality: { uses_planning_defaults: false, uses_synthetic_data: true, lane_specific: true },
        freight_forecast: { current_rate: "18.40", current_rate_source: "FreightObservation:estimate", source: "FreightForecast" },
      }),
    );
    renderWithRouter(<DashboardPage />);
    expect(await screen.findByText(/SYNTHETIC demo data/i)).toBeInTheDocument();
    expect(screen.getAllByText("SYNTHETIC").length).toBeGreaterThan(0);
  });

  it("never labels an estimate-type observation REAL", async () => {
    m.decision.evaluate.mockResolvedValue(
      decision({
        freight_forecast: { current_rate: "18.40", current_rate_source: "FreightObservation:estimate", source: "FreightForecast" },
      }),
    );
    renderWithRouter(<DashboardPage />);
    await waitFor(() => expect(screen.getByText("WAIT")).toBeInTheDocument());
    const tile = screen.getByText("Current freight").closest("div") as HTMLElement;
    expect(tile.textContent).toMatch(/ESTIMATED/);
    expect(tile.textContent).not.toMatch(/REAL/);
  });

  it("labels a stored market observation REAL", async () => {
    m.decision.evaluate.mockResolvedValue(decision());
    renderWithRouter(<DashboardPage />);
    await waitFor(() => expect(screen.getByText("WAIT")).toBeInTheDocument());
    const tile = screen.getByText("Current freight").closest("div") as HTMLElement;
    expect(tile.textContent).toMatch(/REAL/);
  });
});
