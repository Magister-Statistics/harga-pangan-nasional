import { useEffect, useMemo, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "./api";
import Eda from "./Eda.jsx";
import Forecast from "./Forecast.jsx";
import Sources from "./Sources.jsx";
import Conformal from "./Conformal.jsx";

const RANGES = [
  { label: "30 hari", days: 30 },
  { label: "90 hari", days: 90 },
  { label: "1 tahun", days: 365 },
  { label: "Semua", days: null },
];

const rupiah = (n) =>
  new Intl.NumberFormat("id-ID", { style: "currency", currency: "IDR", maximumFractionDigits: 0 }).format(n);

const tgl = (iso) => new Date(iso).toLocaleDateString("id-ID", { day: "2-digit", month: "short", year: "numeric" });

function movingAvg(rows, k = 7) {
  return rows.map((r, i) => {
    const w = rows.slice(Math.max(0, i - k + 1), i + 1);
    return { ...r, ma7: w.reduce((s, x) => s + x.price, 0) / w.length };
  });
}

function Change({ value }) {
  if (value == null) return <span className="muted">–</span>;
  const cls = value > 0 ? "up" : value < 0 ? "down" : "muted";
  return <span className={cls}>{value > 0 ? "▲" : value < 0 ? "▼" : "•"} {Math.abs(value).toFixed(2)}%</span>;
}

export default function App() {
  const [meta, setMeta] = useState(null);
  const [province, setProvince] = useState("Nasional");
  const [commodity, setCommodity] = useState("beras_medium");
  const [range, setRange] = useState(RANGES[2]);
  const [latest, setLatest] = useState(null);
  const [series, setSeries] = useState([]);
  const [status, setStatus] = useState(null);
  const [error, setError] = useState(null);
  const [tab, setTab] = useState("harga");

  useEffect(() => { api.meta().then(setMeta).catch((e) => setError(e.message)); }, []);

  // data terbaru: segarkan tiap 60 detik
  useEffect(() => {
    let alive = true;
    const load = () =>
      Promise.all([api.latest(province), api.status()])
        .then(([l, s]) => { if (alive) { setLatest(l); setStatus(s); setError(null); } })
        .catch((e) => alive && setError(e.message));
    load();
    const id = setInterval(load, 60000);
    return () => { alive = false; clearInterval(id); };
  }, [province]);

  useEffect(() => {
    api.prices(commodity, province).then((r) => setSeries(r.data)).catch((e) => setError(e.message));
  }, [commodity, province, latest?.as_of]);

  const chartData = useMemo(() => {
    const rows = range.days ? series.slice(-range.days) : series;
    return movingAvg(series).slice(series.length - rows.length);
  }, [series, range]);

  const current = meta?.commodities.find((c) => c.key === commodity);
  const empty = latest && latest.items.length === 0;

  return (
    <div className="page">
      <header>
        <div>
          <h1>Pantau Harga Pangan</h1>
          <p className="muted">
            Harga harian komoditas pangan strategis
            {meta && <> · sumber: <span className={`badge ${meta.source}`}>{meta.source}</span></>}
            {latest?.as_of && <> · data s.d. {tgl(latest.as_of)}</>}
          </p>
        </div>
        <label>
          Wilayah
          <select value={province} onChange={(e) => setProvince(e.target.value)}>
            {(meta?.provinces ?? ["Nasional"]).map((p) => <option key={p}>{p}</option>)}
          </select>
        </label>
      </header>
      
      <nav className="tabs">
        <button className={tab === "harga" ? "on" : ""} onClick={() => setTab("harga")}>Harga</button>
        <button className={tab === "eda" ? "on" : ""} onClick={() => setTab("eda")}>Analisis (EDA)</button>
        <button className={tab === "forecast" ? "on" : ""} onClick={() => setTab("forecast")}>Prediksi</button>
        <button className={tab === "conformal" ? "on" : ""} onClick={() => setTab("conformal")}>Conformal</button>
      </nav>

      {meta?.source === "synthetic" && (
        <div className="notice">
          Data saat ini <b>simulasi</b> (deterministik, untuk pengembangan). Jangan dikutip sebagai harga pasar nyata.
        </div>
      )}
      {error && <div className="notice err">Gagal memuat data: {error}</div>}
      {empty && <div className="notice">Data belum tersedia. Backfill awal mungkin masih berjalan — coba muat ulang sebentar lagi.</div>}

      {tab === "eda" && (
        <Eda meta={meta} commodity={commodity} setCommodity={setCommodity} province={province} />
      )}

      {tab === "conformal" && (
              <Conformal meta={meta} commodity={commodity} setCommodity={setCommodity} province={province} />
            )}

      {tab === "forecast" && (
              <Forecast meta={meta} commodity={commodity} setCommodity={setCommodity} province={province} />
            )}

      {tab === "harga" && (
        <>

      <section className="cards">
        {latest?.items.map((it) => (
          <button
            key={it.commodity}
            className={`card ${it.commodity === commodity ? "active" : ""}`}
            onClick={() => setCommodity(it.commodity)}
          >
            <span className="label">{it.label}</span>
            <span className="price">{rupiah(it.price)}<small>/{it.unit}</small></span>
            <span className="deltas">
              <span>1h <Change value={it.change_1d_pct} /></span>
              <span>7h <Change value={it.change_7d_pct} /></span>
            </span>
          </button>
        ))}
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>{current?.label ?? "…"} — {province}</h2>
          <div className="seg">
            {RANGES.map((r) => (
              <button key={r.label} className={r === range ? "on" : ""} onClick={() => setRange(r)}>{r.label}</button>
            ))}
          </div>
        </div>
        <p className="src-note">Sumber: {meta ? meta.source_label : "…"}</p>
        <div className="chart">
          <ResponsiveContainer width="100%" height={340}>
            <LineChart data={chartData} margin={{ top: 8, right: 16, bottom: 0, left: 8 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--grid)" />
              <XAxis dataKey="date" tickFormatter={(d) => d.slice(5)} minTickGap={32} stroke="var(--muted)" />
              <YAxis domain={["auto", "auto"]} tickFormatter={(v) => `${Math.round(v / 1000)}rb`} stroke="var(--muted)" width={52} />
              <Tooltip formatter={(v) => rupiah(v)} labelFormatter={tgl} />
              <Legend />
              <Line type="monotone" dataKey="price" name="Harga harian" stroke="var(--c1)" dot={false} strokeWidth={1.5} />
              <Line type="monotone" dataKey="ma7" name="Rata-rata 7 hari" stroke="var(--c2)" dot={false} strokeWidth={2} />
            </LineChart>
          </ResponsiveContainer>
        
        </div>
      </section>

      <section className="panel">
        <h2>Status ingest</h2>
        
        {status && (
          <>
            <p className="muted">
              {status.rows.toLocaleString("id-ID")} baris · {status.first_date ?? "–"} s.d. {status.last_date ?? "–"}
            </p>
            <div className="table-wrap">
              <table>
                <thead><tr><th>#</th><th>Sumber</th><th>Status</th><th>Diambil</th><th>Disimpan</th><th>Dibuang</th><th>Mulai</th><th>Pesan</th></tr></thead>
                <tbody>
                  {status.runs.map((r) => (
                    <tr key={r.id}>
                      <td>{r.id}</td><td>{r.source}</td>
                      <td><span className={`badge ${r.status}`}>{r.status}</span></td>
                      <td>{r.n_fetched}</td><td>{r.n_saved}</td><td>{r.n_dropped}</td>
                      <td>{new Date(r.started_at).toLocaleString("id-ID")}</td>
                      <td className="muted">{r.message ?? ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
      <Sources />
            </>
          )}
    </div>
  );
}
