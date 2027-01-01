import { describe, expect, it, jest } from "@jest/globals";
import {
  MobileAuthClient,
  type MobileIdentity,
  type SecureTokenStore
} from "@afcon360/mobile-core";

function jsonResponse(payload: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: (name: string) => name.toLowerCase() === "content-type" ? "application/json" : null },
    json: async () => payload,
    text: async () => JSON.stringify(payload)
  } as unknown as Response;
}

function createTokenStore() {
  let accessToken: string | null = null;
  let refreshToken: string | null = null;

  const store: SecureTokenStore = {
    getAccessToken: jest.fn(async () => accessToken),
    setAccessToken: jest.fn(async (value: string) => { accessToken = value; }),
    getRefreshToken: jest.fn(async () => refreshToken),
    setRefreshToken: jest.fn(async (value: string) => { refreshToken = value; }),
    getDeviceId: jest.fn(async () => "pamoja-test-device"),
    clearTokens: jest.fn(async () => {
      accessToken = null;
      refreshToken = null;
    })
  };

  return {
    store,
    current: () => ({ accessToken, refreshToken })
  };
}

const verifiedUser: MobileIdentity = {
  public_id: "usr_test_123",
  username: "pamoja-user",
  display_name: "Pamoja User",
  client: "user"
};

const tokenPayload = {
  token_type: "Bearer" as const,
  access_token: "access-token-1",
  expires_in: 900,
  refresh_token: "refresh-token-1",
  refresh_expires_in: 86400
};

function createClient(store: SecureTokenStore): MobileAuthClient {
  return new MobileAuthClient({
    client: "user",
    store,
    baseUrl: "https://api.pamoja.test"
  });
}

describe("MobileAuthClient credential and session safety", () => {
  it("stores both credentials before returning a verified user after sign-in", async () => {
    const { store, current } = createTokenStore();
    const fetchMock = jest.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/mobile/v1/auth/login")) {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        expect(body).toMatchObject({
          identifier: "pamoja-user",
          client: "user",
          device_id: "pamoja-test-device",
          device_name: "AFCON360 User"
        });
        return jsonResponse({ success: true, data: tokenPayload });
      }
      if (url.endsWith("/api/mobile/v1/auth/me")) {
        expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer access-token-1");
        return jsonResponse({ success: true, data: verifiedUser });
      }
      throw new Error("Unexpected API request: " + url);
    });

    const result = await createClient(store).signIn("  pamoja-user  ", "secret");

    expect(result).toEqual({ mfaRequired: false, user: verifiedUser });
    expect(store.setAccessToken).toHaveBeenCalledWith("access-token-1");
    expect(store.setRefreshToken).toHaveBeenCalledWith("refresh-token-1");
    expect(current()).toEqual({
      accessToken: "access-token-1",
      refreshToken: "refresh-token-1"
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("returns an MFA challenge without storing a partial session", async () => {
    const { store, current } = createTokenStore();
    jest.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({
        mfa_required: true,
        challenge_token: "mfa-challenge",
        expires_in: 180,
        mfa_type: "totp"
      })
    );

    const result = await createClient(store).signIn("pamoja-user", "secret");

    expect(result).toEqual({
      mfaRequired: true,
      challengeToken: "mfa-challenge",
      expiresIn: 180,
      mfaType: "totp",
      destinationHint: undefined
    });
    expect(store.setAccessToken).not.toHaveBeenCalled();
    expect(store.setRefreshToken).not.toHaveBeenCalled();
    expect(current()).toEqual({ accessToken: null, refreshToken: null });
  });

  it("rolls back a partially written credential pair when secure storage fails", async () => {
    const { store, current } = createTokenStore();
    jest.spyOn(store, "setRefreshToken").mockRejectedValue(new Error("Keystore unavailable"));
    jest.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse({ success: true, data: tokenPayload }));

    const client = createClient(store);
    await expect(client.signIn("pamoja-user", "secret")).rejects.toMatchObject({
      code: "secure_storage_failed"
    });

    expect(store.clearTokens).toHaveBeenCalledTimes(1);
    expect(current()).toEqual({ accessToken: null, refreshToken: null });
  });

  it("allows safe reads but blocks wallet mutations while offline read-only mode is active", async () => {
    const { store } = createTokenStore();
    const fetchMock = jest.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({ success: true, data: { balance: "100.00" } })
    );
    const client = createClient(store);
    client.setOfflineReadOnly(true);

    await expect(client.request("/api/mobile/v1/wallet/summary")).resolves.toEqual({
      success: true,
      data: { balance: "100.00" }
    });
    await expect(client.request("/api/mobile/v1/wallet/send", {
      method: "POST",
      body: { amount: "10.00" }
    })).rejects.toMatchObject({ code: "offline_read_only" });

    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("preserves refresh credentials and enters offline read-only mode after a temporary refresh outage", async () => {
    const { store, current } = createTokenStore();
    await store.setAccessToken("expired-access");
    await store.setRefreshToken("still-valid-refresh");
    const offlineListener = jest.fn();
    const fetchMock = jest.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse({ message: "Access token expired" }, 401))
      .mockResolvedValueOnce(jsonResponse({ message: "Authentication service unavailable" }, 503));
    const client = createClient(store);
    client.setOfflineStateListener(offlineListener);

    await expect(client.request("/api/mobile/v1/account")).rejects.toMatchObject({
      status: 503,
      code: "api_error"
    });

    expect(current()).toEqual({
      accessToken: "expired-access",
      refreshToken: "still-valid-refresh"
    });
    expect(store.clearTokens).not.toHaveBeenCalled();
    expect(offlineListener).toHaveBeenLastCalledWith(true);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    await expect(client.request("/api/mobile/v1/wallet/send", {
      method: "POST",
      body: { amount: "10.00" }
    })).rejects.toMatchObject({ code: "offline_read_only" });
  });

  it("clears credentials after the server rejects the refresh token", async () => {
    const { store, current } = createTokenStore();
    await store.setAccessToken("expired-access");
    await store.setRefreshToken("revoked-refresh");
    jest.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse({ message: "Access token expired" }, 401))
      .mockResolvedValueOnce(jsonResponse({ message: "Refresh token revoked" }, 401));

    await expect(createClient(store).request("/api/mobile/v1/account")).rejects.toMatchObject({
      status: 401
    });

    expect(store.clearTokens).toHaveBeenCalledTimes(1);
    expect(current()).toEqual({ accessToken: null, refreshToken: null });
  });
});
