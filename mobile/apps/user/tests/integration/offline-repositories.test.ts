import { beforeEach, describe, expect, it, jest } from "@jest/globals";
import {
  eventClient,
  getSelectedApiBaseUrl
} from "../../src/services/api";
import {
  getOfflineAccountScope,
  readOfflineCache,
  writeOfflineCache
} from "../../src/offline/storage";
import { userOfflineRepository } from "../../src/offline/repositories";
import type { NativeEventRegistrationList } from "@afcon360/mobile-core";

jest.mock("../../src/services/api", () => ({
  accommodationClient: { listProperties: jest.fn() },
  authClient: { request: jest.fn() },
  eventClient: {
    listEvents: jest.fn(),
    listRegistrations: jest.fn()
  },
  getSelectedApiBaseUrl: jest.fn()
}));

jest.mock("../../src/offline/storage", () => ({
  getOfflineAccountScope: jest.fn(),
  readOfflineCache: jest.fn(),
  writeOfflineCache: jest.fn()
}));

const registrations = {
  items: [{
    registration_reference: "reg_123",
    ticket_number: "TICKET-123",
    qr_code: "private-ticket-access-payload",
    event: {
      public_id: "event_123",
      name: "Pamoja Test Event",
      city: "Kampala",
      country: "Uganda",
      start_date: null,
      end_date: null
    },
    ticket_type: "General",
    attendee_name: "Test Attendee",
    status: "confirmed",
    payment_status: "paid",
    amount: "50000",
    currency: "UGX",
    created_at: null
  }],
  limit: 50,
  offset: 0,
  has_more: false
} as unknown as NativeEventRegistrationList;

describe("User offline repository privacy and resilience", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    jest.mocked(getSelectedApiBaseUrl).mockResolvedValue("https://api.pamoja.test");
    jest.mocked(getOfflineAccountScope).mockResolvedValue("https://api.pamoja.test::usr_test_123");
    jest.mocked(readOfflineCache).mockResolvedValue(null);
    jest.mocked(writeOfflineCache).mockResolvedValue(undefined);
  });

  it("does not persist ticket QR access payloads in the offline registration summary", async () => {
    jest.mocked(eventClient.listRegistrations).mockResolvedValue(registrations);

    const result = await userOfflineRepository.refreshEventRegistrations("usr_test_123");

    expect(result.items[0]).toHaveProperty("qr_code", "private-ticket-access-payload");
    expect(writeOfflineCache).toHaveBeenCalledTimes(1);
    const [, cacheKey, cachedValue, ttl] = jest.mocked(writeOfflineCache).mock.calls[0] as [
      string,
      string,
      NativeEventRegistrationList,
      number
    ];
    expect(cacheKey).toBe("events.registrations.summary.v1");
    expect(cachedValue.items[0]).not.toHaveProperty("qr_code");
    expect(cachedValue.items[0].registration_reference).toBe("reg_123");
    expect(ttl).toBe(5 * 60 * 1000);
  });

  it("keeps a successful discover read successful when the best-effort cache write fails", async () => {
    const response = { items: [], limit: 6, offset: 0, has_more: false };
    jest.mocked(eventClient.listEvents).mockResolvedValue(response);
    jest.mocked(writeOfflineCache).mockRejectedValue(new Error("SQLCipher database unavailable"));

    await expect(userOfflineRepository.refreshDiscoverEvents("usr_test_123")).resolves.toBe(response);
    expect(writeOfflineCache).toHaveBeenCalledTimes(1);
  });

  it("deduplicates a wishlist item by property ID before persisting the updated list", async () => {
    const existing = {
      items: [{
        propertyId: "property_123",
        propertyTitle: "Old title",
        propertyCity: "Kampala",
        propertyCountry: "Uganda",
        propertyImage: null,
        propertyStartingPrice: "100000",
        propertyCurrency: "UGX",
        addedAt: 100
      }],
      updatedAt: 100
    };
    jest.mocked(readOfflineCache).mockResolvedValue({
      value: existing,
      storedAt: 100,
      expiresAt: 9999999999999,
      isFresh: true
    });

    const updated = await userOfflineRepository.addToWishlist("usr_test_123", {
      ...existing.items[0],
      propertyTitle: "Updated title"
    });

    expect(updated.items).toHaveLength(1);
    expect(updated.items[0].propertyTitle).toBe("Updated title");
    expect(writeOfflineCache).toHaveBeenCalledTimes(1);
  });
});
