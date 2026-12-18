import { describe, expect, it } from "vitest";
import { countdown, rupees } from "./format";

describe("rupees", () => {
  it("formats integer paise without float drift", () => {
    expect(rupees(12345)).toBe("₹123.45");
    expect(rupees(10000)).toBe("₹100");
    expect(rupees(0, { free: true })).toBe("Free");
    expect(rupees(null)).toBe("—");
  });
});

describe("countdown", () => {
  it("reports a passed deadline as closed", () => {
    const now = Date.parse("2026-01-01T10:00:00Z");
    expect(countdown("2026-01-01T09:59:00Z", now)).toMatchObject({ passed: true, text: "closed" });
    expect(countdown("2026-01-01T10:30:00Z", now).passed).toBe(false);
  });
});
