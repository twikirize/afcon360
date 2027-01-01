import { describe, expect, it } from "@jest/globals";
import React from "react";
import { Text } from "react-native";
import { renderRouter, screen, testRouter } from "expo-router/testing-library";

describe("Expo Router navigation contract", () => {
  it("renders an initial route, pushes a route, and returns with back", async () => {
    await renderRouter({
      index: () => <Text>Home test route</Text>,
      wallet: () => <Text>Wallet test route</Text>
    });

    expect(await screen.findByText("Home test route")).toBeTruthy();
    expect(screen).toHavePathname("/");

    await testRouter.push("/wallet");

    expect(await screen.findByText("Wallet test route")).toBeTruthy();
    expect(screen).toHavePathname("/wallet");

    await testRouter.back();

    expect(await screen.findByText("Home test route")).toBeTruthy();
    expect(screen).toHavePathname("/");
  });
});
