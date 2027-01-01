import { describe, expect, it } from "@jest/globals";
import {
  feedTypeIcon,
  feedTypeLabel,
  imageUri,
  safeSameOriginUrl
} from "../../src/utils/feedUtils";

describe("feed URL safety", () => {
  const origin = "https://www.pamoja.space";

  it("resolves relative paths on the configured API origin", () => {
    expect(safeSameOriginUrl("/uploads/feed/1.jpg", origin)).toBe(
      "https://www.pamoja.space/uploads/feed/1.jpg"
    );
  });

  it("rejects cross-origin and non-web schemes", () => {
    expect(safeSameOriginUrl("https://attacker.example/steal", origin)).toBeNull();
    expect(safeSameOriginUrl("javascript:alert(1)", origin)).toBeNull();
  });

  it("allows public HTTPS images", () => {
    expect(imageUri("/uploads/feed/1.jpg", origin)).toBe(
      "https://www.pamoja.space/uploads/feed/1.jpg"
    );
  });

  it("allows HTTP only for same-origin private preview hosts", () => {
    expect(imageUri("/uploads/feed/1.jpg", "http://localhost:5000")).toBe(
      "http://localhost:5000/uploads/feed/1.jpg"
    );
    expect(imageUri("http://example.com/image.jpg", origin)).toBeNull();
  });

  it("rejects missing or invalid URL inputs", () => {
    expect(imageUri(null, origin)).toBeNull();
    expect(safeSameOriginUrl("/path", "not a URL")).toBeNull();
  });
});

describe("feed presentation labels", () => {
  it.each([
    ["event", "EVENT"],
    ["property", "STAY"],
    ["transport", "MOBILITY"],
    ["ad", "SPONSORED"],
    ["system_update", "UPDATE"],
    ["post", "COMMUNITY"],
    ["unknown", "PAMOJA"]
  ])("maps %s to %s", (type, label) => {
    expect(feedTypeLabel(type)).toBe(label);
  });

  it("uses stable icon values for known feed types", () => {
    expect(feedTypeIcon("event")).toBe("🏟️");
    expect(feedTypeIcon("property")).toBe("🏨");
    expect(feedTypeIcon("transport")).toBe("🚘");
    expect(feedTypeIcon("unknown")).toBe("🌍");
  });
});
