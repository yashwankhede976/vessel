import { describe, it, expect, vi, beforeEach } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import { renderWithRouter, paginated } from "../../test/utils";
import HomePage from "../HomePage";
import { api } from "../../api";
import { BRAND_NAME } from "../../brand";

vi.mock("../../api", async () => {
  const actual = await vi.importActual<typeof import("../../api")>("../../api");
  return {
    ...actual,
    api: {
      ports: { list: vi.fn() },
      vessels: { list: vi.fn() },
      routes: { list: vi.fn() },
      alerts: { list: vi.fn() },
    },
  };
});

const m = api as unknown as Record<"ports" | "vessels" | "routes" | "alerts", { list: ReturnType<typeof vi.fn> }>;

const withCount = (count: number, items: unknown[] = []) => {
  const p = paginated(items as never[]);
  return { ...p, pagination: { ...p.pagination!, count } };
};

const lane = (id: number, origin: string, dest: string, nm: string | null) => ({
  id, origin_name: origin, destination_name: dest, distance_nm: nm,
});

// Wait until the mocked API calls have resolved and rendered (avoids act() warnings).
const settled = () => screen.findByText("14");

describe("HomePage", () => {
  beforeEach(() => {
    m.ports.list.mockResolvedValue(withCount(7));
    m.vessels.list.mockResolvedValue(withCount(14));
    m.routes.list.mockResolvedValue(
      withCount(2, [lane(1, "Australia", "Paradip", "6500.00"), lane(2, "Indonesia", "Paradip", null)]),
    );
    m.alerts.list.mockResolvedValue(withCount(3));
  });

  it("introduces the product by its new name with clear calls to action", async () => {
    renderWithRouter(<HomePage />);
    await settled();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/Charter with confidence/i);
    expect(screen.getAllByText(new RegExp(BRAND_NAME)).length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: "Run a decision" })).toHaveAttribute("href", "/decision");
    expect(screen.getByRole("link", { name: "Open dashboard" })).toHaveAttribute("href", "/dashboard");
  });

  it("shows platform counts read from the API, not fixed numbers", async () => {
    renderWithRouter(<HomePage />);
    const stats = screen.getByRole("region", { name: /Platform at a glance/i });
    await waitFor(() => expect(within(stats).getByText("14")).toBeInTheDocument());
    expect(within(stats).getByText("7")).toBeInTheDocument();
    expect(within(stats).getByText("3")).toBeInTheDocument();
    expect(within(stats).getByText("Vessels in catalogue")).toBeInTheDocument();
  });

  it("shows an em dash, never a made-up count, when a call fails", async () => {
    m.vessels.list.mockRejectedValue(new Error("down"));
    m.alerts.list.mockRejectedValue(new Error("down"));
    renderWithRouter(<HomePage />);
    const stats = screen.getByRole("region", { name: /Platform at a glance/i });
    await waitFor(() => expect(within(stats).getAllByText("—").length).toBe(2));
    expect(within(stats).getByText("7")).toBeInTheDocument(); // the working calls still show
  });

  it("lists trade lanes from the API with distance only when known", async () => {
    renderWithRouter(<HomePage />);
    expect(await screen.findByText("Australia")).toBeInTheDocument();
    expect(screen.getByText(/6,500 nm/)).toBeInTheDocument();
    expect(screen.getByText("Indonesia")).toBeInTheDocument();
    expect(screen.queryByText(/null/)).not.toBeInTheDocument();
  });

  it("says so when no lanes are loaded instead of inventing any", async () => {
    m.routes.list.mockResolvedValue(withCount(0, []));
    renderWithRouter(<HomePage />);
    expect(await screen.findByText(/No trade lanes are loaded yet/i)).toBeInTheDocument();
  });

  it("links every capability card to a real route", async () => {
    renderWithRouter(<HomePage />);
    await settled();
    const section = screen.getByRole("heading", { name: "What you can do" }).closest("section")!;
    const hrefs = within(section).getAllByRole("link").map((a) => a.getAttribute("href"));
    expect(hrefs).toEqual(
      expect.arrayContaining(["/decision", "/forecasts", "/chartering", "/optimizer", "/scenarios", "/risk", "/ports", "/chatbot"]),
    );
    expect(hrefs.length).toBe(8);
  });

  it("documents all four data labels", async () => {
    renderWithRouter(<HomePage />);
    await settled();
    const section = screen.getByRole("heading", { name: "Honest by design" }).closest("section")!;
    for (const kind of ["REAL", "FORECAST", "ESTIMATED", "SYNTHETIC"]) {
      expect(within(section).getByText(kind)).toBeInTheDocument();
    }
  });

  it("offers example questions that open the assistant", async () => {
    renderWithRouter(<HomePage />);
    await settled();
    const q = screen.getByRole("link", { name: /fix Australia to Paradip now or wait/i });
    expect(q).toHaveAttribute("href", "/chatbot");
  });

  it("does not repeat itself in the hero copy", async () => {
    renderWithRouter(<HomePage />);
    await settled();
    const lead = screen.getByText(/turns freight data into explainable chartering decisions/i);
    expect((lead.textContent!.match(/East Coast/g) ?? []).length).toBe(1);
  });
});
