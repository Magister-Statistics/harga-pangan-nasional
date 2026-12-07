async function req(method, path, params = {}) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v != null && v !== ""));
  const res = await fetch(`/api${path}${qs.toString() ? "?" + qs : ""}`, { method });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try { detail = (await res.json()).detail ?? detail; } catch { /* abaikan */ }
    throw new Error(detail);
  }
  return res.json();
}
const get = (path, params) => req("GET", path, params);
const post = (path, params) => req("POST", path, params);

export const api = {
  meta: () => get("/meta"),
  latest: (province) => get("/latest", { province }),
  prices: (commodity, province) => get("/prices", { commodity, province }),
  status: () => get("/ingest/status"),
  sources: () => get("/sources"),
  eda: (commodity, province, freq, n_bkps) => get("/eda", { commodity, province, freq, n_bkps }),
  conformal: (commodity, province, model, alpha, n_cal, window, gamma) =>
    get("/conformal", { commodity, province, model, alpha, n_cal, window, gamma }),
  forecastRun: (commodity, province, test_weeks, refit_every) =>
    post("/forecast/run", { commodity, province, test_weeks, refit_every }),
  forecastRuns: () => get("/forecast/runs"),
  forecastResults: (commodity, province) => get("/forecast/results", { commodity, province }),
};