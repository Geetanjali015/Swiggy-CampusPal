import { describe, expect, it } from "vitest";
import { wsUrl } from "./config";
import { scrubUrl } from "./monitoring";

const q = new URLSearchParams({ token: "t", squad_id: "4" });

describe("wsUrl", () => {
  it("uses the page host when the API is same-origin", () => {
    expect(wsUrl(q, "", { protocol: "https:", host: "campal.example" })).toBe("wss://campal.example/ws?token=t&squad_id=4");
    expect(wsUrl(q, "", { protocol: "http:", host: "localhost:5173" })).toBe("ws://localhost:5173/ws?token=t&squad_id=4");
  });
  it("uses the API host when VITE_API_URL points elsewhere", () => {
    expect(wsUrl(q, "https://api.campal.example", { protocol: "https:", host: "campal.example" })).toBe(
      "wss://api.campal.example/ws?token=t&squad_id=4",
    );
  });
});

describe("scrubUrl", () => {
  it("removes the realtime token from URLs sent to monitoring", () => {
    expect(scrubUrl("wss://api.x/ws?token=abc.def&squad_id=1")).toBe("wss://api.x/ws?token=[redacted]&squad_id=1");
  });
});
