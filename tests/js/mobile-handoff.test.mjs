import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { runInNewContext } from "node:vm";

const source = await readFile(
  new URL("../../static/js/mobile-handoff.js", import.meta.url),
  "utf8",
);

const ORIGIN = "https://www.pamoja.space";
const HANDOFF_CODE = "A".repeat(48);

async function runBrowserHandoff(nextPath) {
  let redirectedTo = null;
  let rewrittenTo = null;
  let request = null;
  const status = { textContent: "" };

  const context = {
    document: {
      getElementById: id => (id === "handoff-status" ? status : null),
      querySelector: selector => (
        selector === 'meta[name="csrf-token"]'
          ? { getAttribute: () => "csrf-test-token" }
          : null
      ),
    },
    window: {
      location: {
        hash: "#handoff=" + HANDOFF_CODE,
        pathname: "/auth/mobile-handoff",
        origin: ORIGIN,
        replace: path => { redirectedTo = path; },
      },
      history: {
        state: null,
        replaceState: (_state, _title, path) => { rewrittenTo = path; },
      },
    },
    fetch: (url, options) => {
      request = { url, options };
      return Promise.resolve({
        ok: true,
        json: () => Promise.resolve({
          success: true,
          data: { next_path: nextPath },
        }),
      });
    },
    URL,
    URLSearchParams,
    Promise,
    JSON,
  };

  runInNewContext(source, context);
  await new Promise(resolve => setImmediate(resolve));
  return { redirectedTo, rewrittenTo, request, status: status.textContent };
}

test("preserves an approved in-page password anchor after browser exchange", async () => {
  const result = await runBrowserHandoff("/account/settings#password");

  assert.equal(result.redirectedTo, "/account/settings#password");
  assert.equal(result.rewrittenTo, "/auth/mobile-handoff");
  assert.equal(result.request.url, "/auth/mobile-handoff/exchange");
  assert.equal(result.request.options.method, "POST");
  assert.equal(result.request.options.credentials, "same-origin");
  assert.equal(
    JSON.parse(result.request.options.body).handoff_code,
    HANDOFF_CODE,
  );
  assert.equal(result.status, "");
});

test("rejects external, ambiguous and unsafe destinations", async t => {
  const unsafeDestinations = [
    "https://attacker.example/account",
    "//attacker.example/account",
    "/account/settings?next=/admin",
    "/account/%2e%2e/admin",
    "/account/../admin",
    "/account/settings#password/other",
    "/account/settings#",
  ];

  for (const destination of unsafeDestinations) {
    await t.test(destination, async () => {
      const result = await runBrowserHandoff(destination);
      assert.equal(result.redirectedTo, null);
      assert.match(result.status, /invalid destination/i);
    });
  }
});
