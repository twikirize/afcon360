import { describe, expect, it } from "@jest/globals";
import {
  distanceSquared,
  formatTripAmount,
  formatTripDateTime,
  normalizePlaceSearchQuery,
  validCoordinate,
  validGeocodeCandidate,
  validLocalSchedule,
  validRoadRouteGeometry
} from "../../src/components/ride/utils";

describe("place search normalization and validation", () => {
  it("normalizes whitespace and case", () => {
    expect(normalizePlaceSearchQuery("  Kampala   City   Centre ")).toBe(
      "kampala city centre"
    );
  });

  it("accepts finite geocode coordinates within geographic bounds", () => {
    expect(validGeocodeCandidate({
      label: "Kampala",
      provider: "test-provider",
      latitude: 0.3476,
      longitude: 32.5825
    })).toBe(true);
    expect(validGeocodeCandidate({
      label: "Invalid",
      provider: "test-provider",
      latitude: 91,
      longitude: 32
    })).toBe(false);
    expect(validGeocodeCandidate(null)).toBe(false);
  });

  it("validates coordinates without accepting NaN or out-of-range values", () => {
    expect(validCoordinate({ latitude: 0, longitude: 180 })).toBe(true);
    expect(validCoordinate({ latitude: -91, longitude: 0 })).toBe(false);
    expect(validCoordinate({ latitude: Number.NaN, longitude: 0 })).toBe(false);
  });

  it("validates complete route geometry and rejects malformed points", () => {
    expect(validRoadRouteGeometry([
      { latitude: 0.3, longitude: 32.5 },
      { latitude: 0.4, longitude: 32.6 }
    ])).toBe(true);
    expect(validRoadRouteGeometry([{ latitude: 0.3, longitude: 32.5 }])).toBe(false);
    expect(validRoadRouteGeometry([
      { latitude: 0.3, longitude: 32.5 },
      { latitude: 90.1, longitude: 32.6 }
    ])).toBe(false);
  });

  it("calculates a finite coordinate distance", () => {
    expect(distanceSquared(
      { latitude: 0.3, longitude: 32.5 },
      0.4,
      32.6
    )).toBeGreaterThan(0);
  });
});

describe("ride record formatting and schedule validation", () => {
  it("formats invalid or valid trip amounts consistently", () => {
    expect(formatTripAmount("1250")).toBe("1250.00");
    expect(formatTripAmount("not-a-number")).toBe("0.00");
  });

  it("formats stored trip timestamps without changing their wall-clock value", () => {
    expect(formatTripDateTime("2026-12-31T18:05:00")).toBe("31 Dec 2026, 18:05");
    expect(formatTripDateTime(null)).toBe("—");
    expect(formatTripDateTime("not-a-date")).toBe("not-a-date");
  });

  it("rejects impossible local schedules", () => {
    expect(validLocalSchedule("2027-01-01T10:30")).toBe(true);
    expect(validLocalSchedule("2027-02-29T10:30")).toBe(false);
    expect(validLocalSchedule("2027-13-01T10:30")).toBe(false);
    expect(validLocalSchedule("2027-01-01 10:30")).toBe(false);
  });
});
