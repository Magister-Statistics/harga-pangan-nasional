import { useCallback, useEffect, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "./api";

const rupiah = (n) =>
  new Intl.NumberFormat("id-ID", { style: "currency", currency: "IDR", maximumFractionDigits: 0 }).format(n);
const rb = (v) => `${Math.round(v / 1000)}rb`;
const n1 = (v, d = 1) => (v == null ? "–" : v.toFixed(d));

const COLORS = { naive: "#94a3b8", snaive: "#a78bfa", arimax: "#f59e0b", lightgbm: "#10b981" };

export default function Forecast({ meta, commodity, setCommodity, province }) {
  const [testWeeks, setTestWeeks] = useState(52);
  const [refit, setRefit] = useState(13);
  const [res, setRes] = useState(null);
  const [runs, setRuns] = useState([]);
  const [err, setErr] = useState(null);
  const [show, setShow] = useState({ naive: true, snaive: false, arimax: true, lightgbm: true });
  const [resModel, setResModel] = useState("arimax");

  const loadResults = useCallback(
    () => api.forecastResults(commodity, province).then(setRes).catch((e) => setErr(e.message)),
    [commodity, province]
  );
  useEffect(() => { setRes(null); loadResults(); }, [loadResults]);

  const running = runs[0]?.status === "running";

  // polling status job selama ada yang berjalan
  useEffect(() => {
    let alive = true;
    const tick = () => api.forecastRuns().then((r) => {
      if (!alive) return;
      const was = runs[0]?.status === "running";
      setRuns(r);
      if (was && r[0]?.status !== "running") loadResults();
    }).catch(() => {});
    tick();
    const id = setInterval(tick, running ? 2000 : 15000);
    return () => { alive = false; clearInterval(id); };
  }, [running, loadResults]); // eslint-disable-line react-hooks/exhaustive-deps

  const start = (which) => {
    setErr(null);
    api.forecastRun(which, province, testWeeks, refit)
      .then(() => api.forecastRuns().then(setRuns))
      .catch((e) => setErr(e.message));
  };

  const resid = res?.has_data
    ? res.rows.map((r) => ({ date: r.date, err: r[resModel] != null ? ((r.actual - r[resModel]) / r.actual) * 100 : null }))
    : [];
  const label = (k) => res?.models.find((m) => m.key === k)?.label ?? k;

  return (
    <>
      <section className="panel">
        <div className="panel-head">
          <h2>Model dasar & backtest — {province}</h2>
          <div className="controls">
            <label>Komoditas
              <select value={commodity} onChange={(e) => setCommodity(e.target.value)}>
                {meta?.commodities.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
              </select>
            </label>
            <label>Jendela uji
              <select value={testWeeks} onChange={(e) => setTestWeeks(Number(e.target.value))}>
                {[26, 52, 78, 104].map((k) => <option key={k} value={k}>{k} minggu</option>)}
              </select>
            </label>
            <label>Latih ulang tiap
              <select value={refit} onChange={(e) => setRefit(Number(e.target.value))}>
                {[4, 13, 26].map((k) => <option key={k} value={k}>{k} minggu</option>)}
              </select>
            </label>
          </div>
        </div>
        <p className="muted small">
          Prediksi satu-langkah (1 minggu ke depan), rolling-origin dengan jendela ekspansif: tiap prediksi hanya
          memakai data sebelum tanggal target. Data harian diagregasi ke rata-rata mingguan.
        </p>
        <div className="actions">
          <button className="btn" disabled={running} onClick={() => start(commodity)}>Jalankan backtest (komoditas ini)</button>
          <button className="btn ghost" disabled={running} onClick={() => start("all")}>Jalankan semua komoditas</button>
          {running && <span className="muted">Berjalan… {runs[0].message}</span>}
          {!running && runs[0] && (
            <span className={runs[0].status === "error" ? "caveat" : "muted"}>
              Job terakhir #{runs[0].id}: {runs[0].status} — {runs[0].message}
            </span>
          )}
        </div>
        {err && <div className="notice err">{err}</div>}
      </section>

      {res && !res.has_data && (
        <section className="panel"><p className="muted">
          Belum ada hasil backtest untuk {commodity} di {province}. Klik “Jalankan backtest”.
        </p></section>
      )}

      {res?.has_data && (
        <>
          <section className="panel">
            <div className="panel-head">
              <h2>Prediksi vs aktual (uji {res.n_test} minggu)</h2>
              <div className="seg">
                {res.models.map((m) => (
                  <button key={m.key} className={show[m.key] ? "on" : ""}
                    onClick={() => setShow((s) => ({ ...s, [m.key]: !s[m.key] }))}>{m.key}</button>
                ))}
              </div>
            </div>
            <ResponsiveContainer width="100%" height={340}>
              <LineChart data={res.rows} margin={{ top: 8, right: 16, bottom: 0, left: 8 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--grid)" />
                <XAxis dataKey="date" tickFormatter={(d) => d.slice(0, 7)} minTickGap={40} stroke="var(--muted)" />
                <YAxis domain={["auto", "auto"]} tickFormatter={rb} stroke="var(--muted)" width={52} />
                <Tooltip formatter={(v) => rupiah(v)} />
                <Legend />
                <Line dataKey="actual" name="Aktual" stroke="var(--text)" dot={false} strokeWidth={2.2} />
                {res.models.map((m) => show[m.key] && (
                  <Line key={m.key} dataKey={m.key} name={m.key} stroke={COLORS[m.key]} dot={false} strokeWidth={1.5} />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </section>

          <section className="panel">
            <h2>Akurasi titik</h2>
            <div className="table-wrap">
              <table>
                <thead><tr>
                  <th>Model</th><th>MAE</th><th>RMSE</th><th>MAPE %</th><th>MASE</th><th>DM vs naive</th><th>p-value</th>
                </tr></thead>
                <tbody>
                  {res.metrics.map((m) => (
                    <tr key={m.model} className={m.model === res.best_rmse ? "best" : ""}>
                      <td>{m.label}{m.model === res.best_rmse && " ★"}</td>
                      <td>{rupiah(m.mae)}</td><td>{rupiah(m.rmse)}</td><td>{n1(m.mape, 2)}</td><td>{n1(m.mase, 2)}</td>
                      <td>{m.model === "naive" ? "baseline" : n1(m.dm_stat, 2)}</td>
                      <td>{m.model === "naive" ? "–" : m.dm_p == null ? "–" : (
                        <span className={m.dm_p < 0.05 ? (m.dm_stat > 0 ? "down" : "up") : "muted"}>
                          {m.dm_p.toFixed(3)}{m.dm_p < 0.05 && (m.dm_stat > 0 ? " (lebih baik)" : " (lebih buruk)")}
                        </span>
                      )}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="muted small">
              ★ = RMSE terkecil. MASE &lt; 1 berarti lebih baik daripada naive in-sample. Uji Diebold-Mariano
              (loss kuadrat, koreksi HLN) menguji apakah selisih akurasi terhadap naive signifikan; bintang tanpa
              p &lt; 0,05 hanya selisih yang bisa jadi kebetulan. Pada data mingguan yang persisten, naive sering
              sangat sulit dikalahkan — itu temuan yang wajar, bukan bug.
            </p>
          </section>

          {res.next?.preds && (
            <section className="panel">
              <h2>Prediksi minggu depan ({res.next.date})</h2>
              <div className="kv">
                {res.models.map((m) => (
                  <div key={m.key}><span>{label(m.key)}</span><b>{rupiah(res.next.preds[m.key])}</b></div>
                ))}
              </div>
              <p className="muted small">Titik prediksi saja. Interval dengan jaminan cakupan ditambahkan di Fase 4.</p>
            </section>
          )}

          <section className="panel">
            <div className="panel-head">
              <h2>Galat relatif (aktual − prediksi, % dari aktual)</h2>
              <label>Model
                <select value={resModel} onChange={(e) => setResModel(e.target.value)}>
                  {res.models.map((m) => <option key={m.key} value={m.key}>{m.key}</option>)}
                </select>
              </label>
            </div>
            <p className="muted small">
              Galat yang melebar saat periode tertentu (mis. menjelang Lebaran) adalah gejala heteroskedastisitas —
              kalibrasi conformal dengan satu kuantil global akan salah di periode itu.
            </p>
            <ResponsiveContainer width="100%" height={240}>
              <LineChart data={resid} margin={{ top: 8, right: 16, bottom: 0, left: 8 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--grid)" />
                <XAxis dataKey="date" tickFormatter={(d) => d.slice(0, 7)} minTickGap={40} stroke="var(--muted)" />
                <YAxis tickFormatter={(v) => `${v.toFixed(0)}%`} stroke="var(--muted)" width={46} />
                <Tooltip formatter={(v) => `${v.toFixed(2)}%`} />
                <ReferenceLine y={0} stroke="var(--muted)" />
                <Line dataKey="err" name="galat %" stroke={COLORS[resModel]} dot={false} strokeWidth={1.5} />
              </LineChart>
            </ResponsiveContainer>
            <p className="muted small">
              Parameter: jendela uji {res.params?.test_weeks} minggu, latih ulang tiap {res.params?.refit_every} minggu · sumber: {res.source}
            </p>
          </section>
        </>
      )}
    </>
  );
}