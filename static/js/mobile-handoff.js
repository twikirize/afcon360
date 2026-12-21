(() => {
  "use strict";

  const status = document.getElementById("handoff-status");
  const showError = (message) => {
    if (status) status.textContent = message;
  };

  // The one-time capability arrives only in the URL fragment. Fragments are
  // not sent in HTTP requests; remove it (and any other URL data) immediately.
  const fragment = window.location.hash.startsWith("#")
    ? window.location.hash.slice(1)
    : "";
  const params = new URLSearchParams(fragment);
  const handoffCode = params.get("handoff");
  window.history.replaceState(window.history.state, "", window.location.pathname);

  if (!handoffCode || !/^[A-Za-z0-9_-]{40,128}$/.test(handoffCode)) {
    showError("This sign-in link is missing or invalid. Return to the Pamoja app and open the page again.");
    return;
  }

  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute("content");
  if (!csrfToken) {
    showError("Pamoja could not verify this browser request. Return to the app and try again.");
    return;
  }

  fetch("/auth/mobile-handoff/exchange", {
    method: "POST",
    credentials: "same-origin",
    cache: "no-store",
    redirect: "error",
    headers: {
      "Accept": "application/json",
      "Content-Type": "application/json",
      "X-CSRFToken": csrfToken
    },
    body: JSON.stringify({ handoff_code: handoffCode })
  }).then(async (response) => {
    const payload = await response.json().catch(() => null);
    if (!response.ok || !payload || payload.success !== true) {
      const message = payload && typeof payload.message === "string"
        ? payload.message
        : "Pamoja could not complete secure sign-in. Return to the app and try again.";
      throw new Error(message);
    }

    const nextPath = payload.data && payload.data.next_path;
    if (
      typeof nextPath !== "string" ||
      !nextPath.startsWith("/") ||
      nextPath.startsWith("//") ||
      nextPath.includes("\\") ||
      nextPath.includes("%") ||
      nextPath.includes("?") ||
      nextPath.includes("#") ||
      new URL(nextPath, window.location.origin).origin !== window.location.origin
    ) {
      throw new Error("Pamoja returned an invalid destination. Return to the app and try again.");
    }
    window.location.replace(nextPath);
  }).catch((error) => {
    showError(error instanceof Error
      ? error.message
      : "Pamoja could not complete secure sign-in. Return to the app and try again.");
  });
})();
