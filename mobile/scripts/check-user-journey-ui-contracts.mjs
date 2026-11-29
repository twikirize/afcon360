import fs from "node:fs";
import path from "node:path";

const root = path.resolve(import.meta.dirname, "..");
const contractPath = path.join(root, "scripts/user-ride-screen-contract.json");
const journeyPath = path.join(root, "scripts/verify-user-authenticated-journey.py");
const contract = JSON.parse(fs.readFileSync(contractPath, "utf8"));
const journey = fs.readFileSync(journeyPath, "utf8");
const journeyTestsPath = path.join(root, "scripts/test-user-authenticated-journey.py");
const workflowPath = path.resolve(root, "../.github/workflows/mobile-workspace.yml");
const journeyTests = fs.readFileSync(journeyTestsPath, "utf8");
const workflow = fs.readFileSync(workflowPath, "utf8");

if (!Array.isArray(contract.requiredVisibleText) || contract.requiredVisibleText.length < 10) {
  throw new Error("Rider UI contract must include the visible booking controls, not an empty or partial list.");
}

const missing = [];
for (const item of contract.requiredVisibleText) {
  if (
    !item ||
    typeof item.text !== "string" ||
    typeof item.source !== "string" ||
    typeof item.sourceMarker !== "string"
  ) {
    missing.push("Malformed rider UI contract entry.");
    continue;
  }

  const sourcePath = path.join(root, "apps/user", item.source.replace(/^apps\/user\//, ""));
  if (!fs.existsSync(sourcePath)) {
    missing.push(item.text + ": source file is missing: " + item.source);
    continue;
  }
  const source = fs.readFileSync(sourcePath, "utf8");
  if (!source.includes(item.sourceMarker)) {
    missing.push(
      item.text + ": source marker no longer exists in " + item.source +
      " (expected " + JSON.stringify(item.sourceMarker) + ")"
    );
  }
}

if (
  !journey.includes('with_name("user-ride-screen-contract.json")') ||
  !journey.includes('ride_contract.get("requiredVisibleText", [])') ||
  !journey.includes("wait_for_text(\n        *required_ride_text,")
) {
  missing.push("Android authenticated journey is not consuming the shared rider UI contract.");
}

if (
  !journey.includes("def scroll_input_container_into_view(") ||
  !journey.includes('node.attrib.get("scrollable", "").lower() == "true"') ||
  !journey.includes('"shell", "input", "swipe"') ||
  !journey.includes("if not candidates:") ||
  !journey.includes("scroll_input_container_into_view(label, root)")
) {
  missing.push(
    "Android journey must scroll the rider search panel and refresh the UI hierarchy when a later input is clipped."
  );
}

if (
  !journeyTests.includes("test_scroll_targets_inner_search_panel_not_outer_page") ||
  !journeyTests.includes("test_missing_destination_is_revealed_before_it_is_tapped") ||
  !workflow.includes("python -m py_compile scripts/verify-user-authenticated-journey.py") ||
  !workflow.includes("python scripts/test-user-authenticated-journey.py")
) {
  missing.push(
    "The Android field-scroll recovery must have a Python unit test and run before emulator execution."
  );
}

for (const legacy of contract.removedLegacyText ?? []) {
  if (journey.includes(legacy)) {
    missing.push("Android journey still expects removed legacy text: " + legacy);
  }
}

if (missing.length) {
  console.error("Android rider UI contract FAILED:");
  for (const item of missing) console.error(" - " + item);
  process.exit(1);
}

console.log(
  "Android rider UI contract passed: " +
  contract.requiredVisibleText.length +
  " visible labels match the current native screen and are consumed by the emulator journey."
);
