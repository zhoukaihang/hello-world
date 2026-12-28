// Store a per-browser preference. The desktop binding is present only in the
// Cadence window, where the browser can also filter cross-origin frame traffic.
const setting = "cadence.filterAds";
export const filtering = () => localStorage.getItem(setting) !== "off";
export const macFilter = window.webkit?.messageHandlers?.cadenceFilter;

export async function setupFilter(showDialog) {
  const button = document.getElementById("blockerHelp");
  const desktop = typeof window.cadenceAdFilter === "function";
  let count = 0;

  async function sync() {
    const enabled = filtering();
    if (macFilter) macFilter.postMessage(enabled);
    else if (desktop) count = await window.cadenceAdFilter(enabled);
    button.dataset.enabled = String(enabled);
    button.title = enabled ? "Ad filtering on" : "Ad filtering off";
    const check = document.getElementById("filterToggle");
    if (check) {
      check.checked = enabled;
      document.getElementById("filterStatus").textContent = !enabled
        ? "Filtering is off."
        : desktop || macFilter
          ? "Filtering Cadence and embedded players."
          : "Filtering Cadence requests only.";
      if (desktop)
        document.getElementById("filterCount").textContent =
          count +
          " ad request" +
          (count === 1 ? "" : "s") +
          " blocked in this window.";
    }
  }

  async function applyPreference() {
    if (macFilter) return sync();
    const enabled = filtering();
    // The service worker cannot read localStorage. Keep its opt-out in Cache
    // Storage, separate from the offline song cache and versioned app shell.
    const settings = await caches.open("cadence-settings");
    const key = new URL("./filter-disabled", location.href);
    if (enabled) await settings.delete(key);
    else await settings.put(key, new Response("off"));
    await sync();
  }
  await applyPreference();
  button.hidden = false;
  button.onclick = () => {
    showDialog("Cadence Ad Blocker");
    const dialog = document.querySelector("dialog");
    dialog.append(
      document.getElementById("blockerInfo").content.cloneNode(true),
    );
    document.getElementById("browserFilterHelp").hidden = desktop || !!macFilter;
    document.getElementById("filterToggle").onchange = (event) => {
      localStorage.setItem(setting, event.target.checked ? "on" : "off");
      applyPreference();
    };
    sync();
  };
  window.addEventListener("storage", (event) => {
    if (event.key === setting || event.key === null) sync();
  });
}
