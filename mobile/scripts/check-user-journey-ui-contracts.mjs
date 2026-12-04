import fs from "node:fs";
import path from "node:path";

const root = path.resolve(import.meta.dirname, "..");
const contractPath = path.join(root, "scripts/user-ride-screen-contract.json");
const journeyPath = path.join(root, "scripts/verify-user-authenticated-journey.py");
const contract = JSON.parse(fs.readFileSync(contractPath, "utf8"));
// Normalize line endings: the multi-line literals below are written with LF,
// and a Windows checkout hands this script CRLF.
const journey = fs.readFileSync(journeyPath, "utf8").replace(/\r\n/g, "\n");
const journeyTestsPath = path.join(root, "scripts/test-user-authenticated-journey.py");
const workflowPath = path.resolve(root, "../.github/workflows/mobile-workspace.yml");
const journeyTests = fs.readFileSync(journeyTestsPath, "utf8");
const workflow = fs.readFileSync(workflowPath, "utf8");

if (!Array.isArray(contract.requiredVisibleText) || contract.requiredVisibleText.length < 10) {
  throw new Error("Rider UI contract must include the visible booking controls, not an empty or partial list.");
}

// Every label belongs to the stage that actually renders it. The emulator
// journey asserts only the resting "where" group, because the search-mode
// header, the Later pop-up and the choose stage each replace that card.
const RIDE_STAGES = new Set(["where", "search", "later", "choose"]);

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
  if (!RIDE_STAGES.has(item.stage)) {
    missing.push(
      item.text + ": stage must be one of " + [...RIDE_STAGES].join(", ") + " (found " + JSON.stringify(item.stage) + ")"
    );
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

const restingLabels = contract.requiredVisibleText.filter(item => item && item.stage === "where");
if (restingLabels.length < 5) {
  missing.push(
    "The resting rider card must keep at least five asserted labels; found " + restingLabels.length + "."
  );
}

if (
  !journey.includes('with_name("user-ride-screen-contract.json")') ||
  !journey.includes('ride_contract.get("requiredVisibleText", [])') ||
  !journey.includes('item.get("stage", "where") == "where"') ||
  !journey.includes("wait_for_text(\n        *required_ride_text,")
) {
  missing.push(
    "Android authenticated journey is not consuming the shared rider UI contract's resting stage."
  );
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
  !journey.includes("def page_scroll_band(") ||
  !journey.includes("def swipe_page_body(") ||
  !journey.includes("str(end_y), duration") ||
  journey.includes("start_y = int(height * 0.82)") ||
  !journeyTests.includes("test_android_17_band_is_measured_from_the_body")
) {
  missing.push(
    "Android journey reveal gestures must be measured from the live scrollable body; a fixed display fraction starts below it on tall-inset screens."
  );
}

if (
  !journey.includes('wait_for_text_scrolling_to_top(\n            "Make more of the journey.",\n            timeout=20,')
) {
  missing.push(
    "Explore normalization must assert only the page header; the Stays card is below the fold at page top on shorter viewports."
  );
}

if (
  !journeyTests.includes("test_scroll_targets_inner_search_panel_not_outer_page") ||
  !journeyTests.includes("test_clipped_destination_is_revealed_before_it_is_tapped") ||
  !workflow.includes("python -m py_compile scripts/verify-user-authenticated-journey.py") ||
  !workflow.includes("python scripts/test-user-authenticated-journey.py")
) {
  missing.push(
    "The Android field-scroll recovery must have a Python unit test and run before emulator execution."
  );
}

// The sheet may surrender its trip row while a field owns the keyboard, but it may
// never be hidden. Android can dismiss the keyboard without blurring the input, and
// a hidden sheet then left the rider with no primary action at all (android-8 CI).
const rideWhere = fs.readFileSync(
  path.join(root, "apps/user/src/components/ride/RideWhere.tsx"),
  "utf8"
);
if (
  !rideWhere.includes("style={[styles.sheet, { height: sheetHeight }]}") ||
  !rideWhere.includes("searchMode && styles.tripControlsHidden")
) {
  missing.push(
    "RideWhere must keep its action bar mounted while typing; hiding the whole sheet strands a rider whose keyboard disappeared without releasing focus."
  );
}

// Focus is not the same thing as a visible keyboard. Older Android releases can
// retain TextInput focus after the IME has gone away; treating focus alone as
// search mode hides the trip row and makes the resting Rider contract unreachable.
if (
  !rideWhere.includes("const [keyboardHeight, setKeyboardHeight] = useState(0);") ||
  !rideWhere.includes("const searchMode = activeField !== null && keyboardHeight > 0;") ||
  rideWhere.includes("const searchMode = activeField !== null;")
) {
  missing.push(
    "RideWhere search mode must track the visible software keyboard, not retained TextInput focus; the Now/Later row must remain available when the keyboard is hidden."
  );
}

// The suggestion row is only allowed to exist because its content is real. It
// must be built from the rider's own places plus the server's account/area
// aggregation, and it must disappear when neither has anything to say: an empty
// answer is honest, a seeded shortlist is the fake chip row this contract
// already bans by name in removedLegacyText.
const rideScreen = fs.readFileSync(
  path.join(root, "apps/user/src/components/ride/RideScreen.tsx"),
  "utf8"
);
if (
  !rideScreen.includes("loadDestinationSuggestions(") ||
  !rideScreen.includes("mergeDestinationSuggestions(") ||
  !rideWhere.includes("destinationSuggestions.length > 0")
) {
  missing.push(
    "The rider destination row must merge server suggestions over this device's places and hide itself when there is nothing real to show."
  );
}

// A suggestion is a remembered name and coordinate, not a verified place. The
// tap must re-resolve it through the same transport geocode a typed query uses,
// so a booking never commits to a coordinate that has moved or left coverage.
if (
  !rideWhere.includes("resolveSuggestion(") ||
  !rideWhere.includes("onPress={() => handleSuggestedDestination(item)}")
) {
  missing.push(
    "Tapping a suggested destination must re-resolve it through provider evidence before selecting it."
  );
}

// The emulator must exercise the actual recent-destination chip, not merely
// type a GEO query and select an ordinary provider result. The chip must then
// resolve to a fresh provider-backed Place before it is accepted.
if (
  !journey.includes("def tap_suggestion_chip(") ||
  !journey.includes("Use suggested destination AFCON360 E2E Destination, Kampala, Uganda") ||
  !journey.includes("Destination: verified search result") ||
  !journey.includes("native_destination_suggestion_resolved")
) {
  missing.push(
    "The Android journey must tap a real recent-destination chip and prove it re-resolves through the transport GEO provider."
  );
}

const e2eBackend = fs.readFileSync(
  path.join(root, "scripts/mobile-user-e2e-backend.py"),
  "utf8"
);
if (
  !e2eBackend.includes('query_key = "".join(character for character in query if character.isalnum())') ||
  !e2eBackend.includes('"afcon360e2edestination" in query_key')
) {
  missing.push(
    "The GEO fixture must resolve both a typed synthetic token and the full place label returned by a recent-destination chip."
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
  " visible labels across " +
  RIDE_STAGES.size +
  " stages match the current native screens; the resting stage (" +
  restingLabels.length +
  ") is consumed by the emulator journey."
);
