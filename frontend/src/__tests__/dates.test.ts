import { describe, expect, it } from "vitest";
import { defaultLaycan, isoDay } from "../lib/dates";

describe("date helpers", () => {
  it("offsets across month and year boundaries", () => {
    const from = new Date(2026, 11, 28); // 28 Dec 2026
    expect(isoDay(0, from)).toBe("2026-12-28");
    expect(isoDay(5, from)).toBe("2027-01-02");
    expect(isoDay(-28, from)).toBe("2026-11-30");
  });

  it("builds a future laycan window that never starts in the past", () => {
    const from = new Date(2026, 11, 8);
    const { laycan_start, laycan_end } = defaultLaycan(from);
    expect(laycan_start).toBe("2026-12-22");
    expect(laycan_end).toBe("2027-01-01");
    expect(laycan_end > laycan_start).toBe(true);
    expect(laycan_start > isoDay(0, from)).toBe(true);
  });
});
