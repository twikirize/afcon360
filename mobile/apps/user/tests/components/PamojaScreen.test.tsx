import { describe, expect, it, jest } from "@jest/globals";
import React from "react";
import { fireEvent, render, screen } from "@testing-library/react-native";
import {
  PamojaActionButton,
  PamojaEmptyState,
  PamojaPageHeader,
  PamojaStatusPill
} from "../../src/components/PamojaScreen";

describe("Pamoja shared screen components", () => {
  it("renders an accessible page heading and description", async () => {
    await render(
      <PamojaPageHeader
        eyebrow="Your account"
        title="Welcome to Pamoja"
        description="One place for the services you need."
      />
    );

    expect(screen.getByRole("header", { name: "Welcome to Pamoja" })).toBeTruthy();
    expect(screen.getByText("One place for the services you need.")).toBeTruthy();
  });

  it("dispatches a button press exactly through its supplied handler", async () => {
    const onPress = jest.fn();
    await render(<PamojaActionButton label="Continue" onPress={onPress} />);

    await fireEvent.press(screen.getByRole("button", { name: "Continue" }));

    expect(onPress).toHaveBeenCalledTimes(1);
  });

  it("keeps disabled actions inaccessible to press events", async () => {
    const onPress = jest.fn();
    await render(<PamojaActionButton label="Pay now" onPress={onPress} disabled />);

    const button = screen.getByRole("button", { name: "Pay now" });
    expect(button.props.accessibilityState).toEqual({ disabled: true });
    await fireEvent.press(button);
    expect(onPress).not.toHaveBeenCalled();
  });

  it("renders status and empty states with their supplied copy", async () => {
    await render(
      <>
        <PamojaStatusPill tone="gold">Payment pending</PamojaStatusPill>
        <PamojaEmptyState
          title="No bookings yet"
          description="Your confirmed bookings will appear here."
        />
      </>
    );

    expect(screen.getByText("Payment pending")).toBeTruthy();
    expect(screen.getByText("No bookings yet")).toBeTruthy();
    expect(screen.getByText("Your confirmed bookings will appear here.")).toBeTruthy();
  });
});
