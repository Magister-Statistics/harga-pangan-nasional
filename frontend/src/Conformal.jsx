import { useEffect, useMemo, useState } from "react";
import {
  Area, CartesianGrid, ComposedChart, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { api } from "./api";

const rupiah = (n) =>
  new Intl.NumberFormat("id-ID", { style: "currency", currency: "IDR", maximumFractionDigits: 0 }).format(n);
const rb = (v) => `${Math.round(v / 1000)}rb`;
const pct = (v, d = 1) => (v == null ? "–" : `${(v * 100).toFixed(d)}%`);
const pv = (v) => (v == null ? "–" : v < 0.001 ? "<0,001" : v.toFixed(3));

const MC = { split: "#ef4444", rolling: "#f59e0b", aci: "#2563eb", cqr: "#10b981" };
const MODELS = ["naive", "snaive", "arimax", "lightgbm"];

export default function Conformal({ meta, commodity, setCommodity, province }) {
  const [model, setModel] = useState("arimax");
  const [alpha, setAlpha] = useState(0.1);
  const [nCal, setNCal] = useState(26);
  const [win, setWin] = useState(52);
  const [gamma, setGamma] = useState(0.02);
  const [method, setMethod] = useState("split");
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);

  useEffect(() => {
    let alive = true;
    setErr(null);
    api.conformal(commodity, province, model, alpha, nCal, win, gamma)
      .then((r) => alive && setD(r))
      .catch((e) => alive && (setErr(e.message), setD(null)));
    return () => { alive = false; };
  }, [commodity, province, model, alpha, nCal, win, gamma]);

  const target = 1 - alpha;
  const chart = useMemo(() => {
    if (!d?.has_data) return { rows: [], lo: 0, hi: 1 };
    const rows = d.rows.map((r) => ({ ...r, band: [r[`${method}_lo`], r[`${method}_hi`]] }));
    const vals = rows.flatMap((r) => [r.actual, r[`${method}_lo`], r[`${method}_hi`]]).filter((v) => v != null);
    return { rows, lo: Math.min(...vals) * 0.98, hi: Math.max(...vals) * 1.02 };
  }, [d, method]);

  const sel = (key) => d?.grid.find((g) => g.model === model && g.method === key);

  return (
    <>
      <section className="panel">
        <div className="panel-head">
          <h2>Conformal prediction — {province}</h2>
          <div className="controls">
            <label>Komoditas
              <select value={commodity} onChange={(e) => setCommodity(e.target.value)}>
                {meta?.commodities.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
              </select>
            </label>
            <label>Model dasar
              <select value={model} onChange={(e) => setModel(e.target.value)}>
                {MODELS.map((m) => <option key={m}>{m}</option>)}
              </select>
            </label>
            <label>Target cakupan
              <select value={alpha} onChange={(e) => setAlpha(Number(e.target.value))}>
                {[0.05, 0.1, 0.2].map((a) => <option key={a} value={a}>{((1 - a) * 100).toFixed(0)}%</option>)}
              </select>
            </label>
            <label>Kalibrasi awal
              <select value={nCal} onChange={(e) => setNCal(Number(e.target.value))}>
                {[26, 39, 52].map((k) => <option key={k} value={k}>{k} mgg</option>)}
              </select>
            </label>
            <label>Jendela geser
              <select value={win} onChange={(e) => setWin(Number(e.target.value))}>
                {[26, 52, 78].map((k) => <option key={k} value={k}>{k} mgg</option>)}
              </select>
            </label>
            <label>γ (ACI)
              <select value={gamma} onChange={(e) => setGamma(Number(e.target.value))}>
                {[0.005, 0.01, 0.02, 0.05].map((k) => <option key={k} value={k}>{k}</option>)}
              </select>
            </label>
          </div>
        </div>
        <p className="muted small">
          Interval dihitung dari sisaan prediksi satu-langkah hasil backtest (tab Prediksi), di skala log
          sehingga bersifat multiplikatif. Kalibrasi awal = jumlah minggu pertama yang dipakai sebagai himpunan
          kalibrasi; sisa minggu dipakai untuk menguji cakupan.
        </p>
        {err && <div className="notice err">{err}</div>}
        {d && !d.has_data && <p className="muted">Belum ada hasil backtest. Jalankan dulu di tab Prediksi (disarankan jendela uji 104 minggu).</p>}
        {d?.has_data && !d.params.has_cqr && (
          <p className="caveat">CQR belum tersedia: jalankan ulang backtest di tab Prediksi (hasil lama belum memuat kuantil LightGBM).</p>
        )}
      </section>

      {d?.has_data && (
        <>
          <section className="panel">
            <h2>Seberapa jauh cakupan melenceng dari target {pct(target, 0)}?</h2>
            <p className="muted small">
              Model dasar: <b>{model}</b> · {d.params.n_eval} minggu uji (sejak {d.params.eval_start}) ·
              {" "}{d.params.n_leb} minggu di periode Lebaran
            </p>
            <div className="kv">
              {d.methods.map((m) => {
                const g = m.key === "cqr" ? d.grid.find((x) => x.method === "cqr") : sel(m.key);
                if (!g) return null;
                const bad = g.kupiec_p < 0.05;
                return (
                  <div key={m.key} style={{ borderColor: bad ? "var(--up)" : undefined }}>
                    <span>{m.label}</span>
                    <b className={bad ? "up" : "down"}>{pct(g.picp)}</b>
                    <span>{g.misses} luput dari {g.n} · Kupiec p={pv(g.kupiec_p)}</span>
                  </div>
                );
              })}
            </div>
            <p className="muted small">
              Merah = uji Kupiec menolak H₀ bahwa cakupan sebenarnya sama dengan target (α=5%). Jumlah minggu uji
              kecil, jadi kuasa uji terbatas: “tidak ditolak” bukan bukti cakupan benar. Arah penyimpangan bisa
              ke atas (terlalu lebar/boros) maupun ke bawah (terlalu sempit/berbahaya); keduanya melanggar jaminan.
            </p>
          </section>

          <section className="panel">
            <h2>Perbandingan lengkap: model dasar × metode</h2>
            <div className="table-wrap">
              <table>
                <thead><tr>
                  <th>Model</th><th>Metode</th><th>PICP</th><th>Lebar rel.</th><th>MPIW</th><th>Winkler</th>
                  <th>Kupiec p</th><th>Christoffersen CC p</th><th>Cakupan Lebaran</th><th>Cakupan normal</th>
                </tr></thead>
                <tbody>
                  {d.grid.map((g) => (
                    <tr key={`${g.model}-${g.method}`} className={g.model === model || g.method === "cqr" ? "" : "dim"}>
                      <td>{g.model_label}</td><td>{g.method_label}</td>
                      <td className={g.kupiec_p < 0.05 ? "up" : ""}><b>{pct(g.picp)}</b></td>
                      <td>{g.rel_width.toFixed(1)}%</td><td>{rupiah(g.mpiw)}</td><td>{rupiah(g.winkler)}</td>
                      <td>{pv(g.kupiec_p)}</td><td>{pv(g.cc_p)}</td>
                      <td>{pct(g.cov_leb, 0)}</td><td>{pct(g.cov_norm, 0)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="muted small">
              PICP = cakupan empiris. Lebar rel. = lebar interval rata-rata sebagai % harga. Winkler = lebar +
              penalti 2/α atas setiap luputan (lebih kecil lebih baik, menggabungkan cakupan dan efisiensi).
              Cakupan Lebaran dihitung hanya bila ≥ 4 minggu jatuh di periode itu. CQR memakai kuantil LightGBM
              sebagai basis, apa pun model dasar yang dipilih.
            </p>
          </section>

          <section className="panel">
            <div className="panel-head">
              <h2>Interval prediksi vs aktual</h2>
              <div className="seg">
                {d.methods.map((m) => (
                  <button key={m.key} className={method === m.key ? "on" : ""} onClick={() => setMethod(m.key)}>{m.key}</button>
                ))}
              </div>
            </div>
            <p className="muted small">Titik merah = harga aktual di luar interval.</p>
            <ResponsiveContainer width="100%" height={340}>
              <ComposedChart data={chart.rows} margin={{ top: 8, right: 16, bottom: 0, left: 8 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--grid)" />
                <XAxis dataKey="date" tickFormatter={(x) => x.slice(0, 7)} minTickGap={40} stroke="var(--muted)" />
                <YAxis domain={[chart.lo, chart.hi]} tickFormatter={rb} stroke="var(--muted)" width={52} />
                <Tooltip formatter={(v) => (Array.isArray(v) ? `${rupiah(v[0])} – ${rupiah(v[1])}` : rupiah(v))} />
                <Legend />
                <Area dataKey="band" name={`Interval ${pct(target, 0)}`} stroke="none" fill={MC[method]} fillOpacity={0.22} />
                <Line dataKey="point" name="Prediksi titik" stroke={MC[method]} dot={false} strokeWidth={1.2} strokeDasharray="4 3" />
                <Line dataKey="actual" name="Aktual" stroke="var(--text)" strokeWidth={2}
                  dot={({ cx, cy, payload, index }) => payload[`${method}_miss`]
                    ? <circle key={index} cx={cx} cy={cy} r={4.5} fill="#dc2626" stroke="#fff" strokeWidth={1} />
                    : <g key={index} />} />
              </ComposedChart>
            </ResponsiveContainer>
          </section>

          <section className="panel">
            <h2>Cakupan berjalan (13 minggu terakhir)</h2>
            <p className="muted small">
              Garis mendatar putus-putus = target. Cakupan yang turun-naik jauh dari target pada metode statis
              adalah tanda pergeseran distribusi; metode adaptif seharusnya mendekati target dalam jangka panjang.
            </p>
            <ResponsiveContainer width="100%" height={260}>
              <LineChart data={d.rolling} margin={{ top: 8, right: 16, bottom: 0, left: 8 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--grid)" />
                <XAxis dataKey="date" tickFormatter={(x) => x.slice(0, 7)} minTickGap={40} stroke="var(--muted)" />
                <YAxis domain={[0.4, 1]} tickFormatter={(v) => `${Math.round(v * 100)}%`} stroke="var(--muted)" width={46} />
                <Tooltip formatter={(v) => pct(v)} />
                <Legend />
                <ReferenceLine y={target} stroke="var(--muted)" strokeDasharray="6 4" />
                {d.methods.map((m) => (
                  <Line key={m.key} dataKey={m.key} name={m.key} stroke={MC[m.key]} dot={false} strokeWidth={1.8} connectNulls />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </section>

          <section className="panel">
            <h2>Penyesuaian level α pada ACI</h2>
            <p className="muted small">
              α_t turun setelah luputan (interval melebar) dan naik saat terus tercakup (menyempit). Target α = {alpha}.
              Nilai α_t untuk minggu depan: {d.params.alpha_next}.
            </p>
            <ResponsiveContainer width="100%" height={200}>
              <LineChart data={d.rows} margin={{ top: 8, right: 16, bottom: 0, left: 8 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--grid)" />
                <XAxis dataKey="date" tickFormatter={(x) => x.slice(0, 7)} minTickGap={40} stroke="var(--muted)" />
                <YAxis stroke="var(--muted)" width={46} domain={["auto", "auto"]} />
                <Tooltip />
                <ReferenceLine y={alpha} stroke="var(--muted)" strokeDasharray="6 4" />
                <Line dataKey="alpha_t" name="α_t" stroke={MC.aci} dot={false} strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </section>

          {d.next?.date && (
            <section className="panel">
              <h2>Interval minggu depan ({d.next.date})</h2>
              <p className="muted small">Prediksi titik {model}: {rupiah(d.next.point)}</p>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Metode</th><th>Batas bawah</th><th>Batas atas</th><th>Lebar</th></tr></thead>
                  <tbody>
                    {d.methods.filter((m) => d.next.intervals[m.key]).map((m) => {
                      const [lo, hi] = d.next.intervals[m.key];
                      return <tr key={m.key}><td>{m.label}</td><td>{rupiah(lo)}</td><td>{rupiah(hi)}</td>
                        <td>{rupiah(hi - lo)} ({(((hi - lo) / d.next.point) * 100).toFixed(1)}%)</td></tr>;
                    })}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <section className="panel">
            <h2>Cara membaca & batasan</h2>
            <ul className="steps">
              <li>Split conformal menjamin cakupan ≥ target <b>hanya bila</b> sisaan kalibrasi dan uji exchangeable. Data harga umumnya tidak; selisih PICP dari target mengukur seberapa fatal pelanggaran itu.</li>
              <li>Penyimpangan bisa ke dua arah: terlalu sempit jika periode uji lebih bergejolak daripada kalibrasi, terlalu lebar jika sebaliknya.</li>
              <li>Metode “jendela geser” dan ACI bukan EnbPI penuh (tidak ada ensemble bootstrap). Kuantil dibatasi di skor maksimum bila k &gt; n.</li>
              <li>Dengan ~80 minggu uji, setiap persentase cakupan punya ketidakpastian besar (± beberapa poin). Gunakan jendela uji lebih panjang dan banyak komoditas sebelum menarik kesimpulan.</li>
            </ul>
          </section>
        </>
      )}
    </>
  );
}