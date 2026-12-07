import { useEffect, useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { api } from "./api";

const rupiah = (n) =>
  new Intl.NumberFormat("id-ID", { style: "currency", currency: "IDR", maximumFractionDigits: 0 }).format(n);
const rb = (v) => `${Math.round(v / 1000)}rb`;

function Box({ title, note, children, h = 220 }) {
  return (
    <div className="mini">
      <h3>{title}</h3>
      {note && <p className="muted small">{note}</p>}
      <ResponsiveContainer width="100%" height={h}>{children}</ResponsiveContainer>
    </div>
  );
}

function Acf({ title, note, data, bound }) {
  return (
    <Box title={title} note={note} h={190}>
      <BarChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="var(--grid)" />
        <XAxis dataKey="lag" stroke="var(--muted)" />
        <YAxis stroke="var(--muted)" width={40} domain={[-1, 1]} />
        <Tooltip />
        <ReferenceLine y={bound} stroke="var(--up)" strokeDasharray="4 3" />
        <ReferenceLine y={-bound} stroke="var(--up)" strokeDasharray="4 3" />
        <ReferenceLine y={0} stroke="var(--muted)" />
        <Bar dataKey="v" name="korelasi" fill="var(--c2)" />
      </BarChart>
    </Box>
  );
}

export default function Eda({ meta, commodity, setCommodity, province }) {
  const [freq, setFreq] = useState("W");
  const [bk, setBk] = useState(4);
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let alive = true;
    setLoading(true); setErr(null);
    api.eda(commodity, province, freq, bk)
      .then((r) => alive && setD(r))
      .catch((e) => alive && (setErr(e.message), setD(null)))
      .finally(() => alive && setLoading(false));
    return () => { alive = false; };
  }, [commodity, province, freq, bk]);

  const unit = freq === "W" ? "minggu" : "hari";
  const hits = d ? d.flags.filter((f) => f.hit).length : 0;

  return (
    <>
      <section className="panel">
        <div className="panel-head">
          <h2>EDA & diagnosis asumsi — {province}</h2>
          <div className="controls">
            <label>Komoditas
              <select value={commodity} onChange={(e) => setCommodity(e.target.value)}>
                {meta?.commodities.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
              </select>
            </label>
            <label>Frekuensi
              <select value={freq} onChange={(e) => setFreq(e.target.value)}>
                <option value="W">Mingguan</option><option value="D">Harian</option>
              </select>
            </label>
            <label>Change point
              <select value={bk} onChange={(e) => setBk(Number(e.target.value))}>
                {[0, 2, 4, 6, 8].map((k) => <option key={k} value={k}>{k}</option>)}
              </select>
            </label>
          </div>
        </div>
        {loading && <p className="muted">Menghitung…</p>}
        {err && <div className="notice err">{err}</div>}
        {d && (
          <p className="muted">
            {d.n} titik {d.freq === "W" ? "mingguan" : "harian"} · {d.start} s.d. {d.end} · sumber: {d.source}
            {!d.stl_ok && " · data belum cukup panjang untuk dekomposisi STL"}
          </p>
        )}
      </section>

      {d && (
        <>
          <section className="panel">
            <h2>Kesimpulan awal: apakah exchangeability terpenuhi?</h2>
            <p className={hits >= 2 ? "verdict bad" : hits === 1 ? "verdict warn" : "verdict ok"}>
              {hits} dari {d.flags.length} indikator pelanggaran terdeteksi
              {hits >= 2 && " — jaminan cakupan conformal standar patut diragukan untuk seri ini."}
            </p>
            <ul className="flags">
              {d.flags.map((f) => (
                <li key={f.key} className={f.hit ? "hit" : ""}>{f.hit ? "✗" : "✓"} {f.label}</li>
              ))}
            </ul>
            <p className="muted small">
              Ini diagnosis awal berbasis uji klasik pada α=5%, bukan bukti akhir. Bukti utamanya nanti: cakupan
              empiris conformal yang melenceng dari target di Fase 4.
            </p>
          </section>

          <section className="panel">
            <h2>Harga, tren, dan pergeseran level</h2>
            <p className="muted small">
              Garis putus-putus vertikal = change point (pergeseran rata-rata, binary segmentation pada seri tanpa
              musiman). Jumlahnya dipilih manual — ini alat eksplorasi, bukan uji formal.
            </p>
            <ResponsiveContainer width="100%" height={320}>
              <LineChart data={d.series} margin={{ top: 8, right: 16, bottom: 0, left: 8 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--grid)" />
                <XAxis dataKey="date" tickFormatter={(x) => x.slice(0, 7)} minTickGap={40} stroke="var(--muted)" />
                <YAxis domain={["auto", "auto"]} tickFormatter={rb} stroke="var(--muted)" width={52} />
                <Tooltip formatter={(v) => rupiah(v)} />
                <Legend />
                <Line dataKey="price" name="Harga" stroke="var(--c1)" dot={false} strokeWidth={1.3} />
                {d.stl_ok && <Line dataKey="trend" name="Tren (STL)" stroke="var(--c2)" dot={false} strokeWidth={2} />}
                {d.changepoints.map((c) => (
                  <ReferenceLine key={c.date} x={c.date} stroke="var(--up)" strokeDasharray="5 4" />
                ))}
              </LineChart>
            </ResponsiveContainer>
            {d.changepoints.length > 0 && (
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Tanggal</th><th>Level sebelum</th><th>Level sesudah</th><th>Pergeseran</th></tr></thead>
                  <tbody>
                    {d.changepoints.map((c) => (
                      <tr key={c.date}>
                        <td>{c.date}</td><td>{rupiah(c.mean_before)}</td><td>{rupiah(c.mean_after)}</td>
                        <td className={c.shift_pct > 0 ? "up" : "down"}>{c.shift_pct > 0 ? "+" : ""}{c.shift_pct}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {d.stl_ok && (
            <section className="panel">
              <h2>Dekomposisi STL (pada log harga)</h2>
              <div className="grid3">
                <Box title="Tren" note="level harga setelah musiman dibuang"><LineChart data={d.series}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--grid)" />
                  <XAxis dataKey="date" tickFormatter={(x) => x.slice(0, 4)} minTickGap={50} stroke="var(--muted)" />
                  <YAxis domain={["auto", "auto"]} tickFormatter={rb} width={46} stroke="var(--muted)" />
                  <Tooltip formatter={(v) => rupiah(v)} />
                  <Line dataKey="trend" stroke="var(--c2)" dot={false} strokeWidth={2} />
                </LineChart></Box>
                <Box title="Musiman (%)" note={`pola berulang tiap ${d.period} ${unit}`}><LineChart data={d.series}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--grid)" />
                  <XAxis dataKey="date" tickFormatter={(x) => x.slice(0, 4)} minTickGap={50} stroke="var(--muted)" />
                  <YAxis width={46} stroke="var(--muted)" />
                  <Tooltip formatter={(v) => `${v}%`} />
                  <Line dataKey="seasonal" stroke="var(--c2)" dot={false} />
                </LineChart></Box>
                <Box title="Sisaan (%)" note="yang tak dijelaskan tren & musiman"><LineChart data={d.series}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--grid)" />
                  <XAxis dataKey="date" tickFormatter={(x) => x.slice(0, 4)} minTickGap={50} stroke="var(--muted)" />
                  <YAxis width={46} stroke="var(--muted)" />
                  <Tooltip formatter={(v) => `${v}%`} />
                  <Line dataKey="resid" stroke="var(--c1)" dot={false} strokeWidth={1} />
                </LineChart></Box>
              </div>
            </section>
          )}

          <section className="panel">
            <h2>Stabilitas rata-rata & volatilitas (rolling)</h2>
            <p className="muted small">Jika exchangeability terpenuhi, kedua garis relatif datar. Lonjakan = rezim berubah.</p>
            <div className="grid2">
              <Box title="Rata-rata bergulir" h={200}><LineChart data={d.rolling}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--grid)" />
                <XAxis dataKey="date" tickFormatter={(x) => x.slice(0, 7)} minTickGap={50} stroke="var(--muted)" />
                <YAxis domain={["auto", "auto"]} tickFormatter={rb} width={46} stroke="var(--muted)" />
                <Tooltip formatter={(v) => rupiah(v)} />
                <Line dataKey="mean" stroke="var(--c2)" dot={false} strokeWidth={2} />
              </LineChart></Box>
              <Box title="Volatilitas bergulir (SD return, %)" h={200}><LineChart data={d.rolling}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--grid)" />
                <XAxis dataKey="date" tickFormatter={(x) => x.slice(0, 7)} minTickGap={50} stroke="var(--muted)" />
                <YAxis width={46} stroke="var(--muted)" />
                <Tooltip formatter={(v) => `${v}%`} />
                <Line dataKey="vol" stroke="var(--up)" dot={false} strokeWidth={2} />
              </LineChart></Box>
            </div>
          </section>

          <section className="panel">
            <h2>Autokorelasi return (lag dalam {unit})</h2>
            <p className="muted small">Batang melewati garis putus-putus (±1,96/√n) = signifikan secara individual.</p>
            <div className="grid3">
              <Acf title="ACF return" note="ketergantungan linear" data={d.acf.acf} bound={d.acf.bound} />
              <Acf title="PACF return" note="ketergantungan langsung" data={d.acf.pacf} bound={d.acf.bound} />
              <Acf title="ACF return²" note="volatilitas mengumpul" data={d.acf.acf_sq} bound={d.acf.bound} />
            </div>
          </section>

          <section className="panel">
            <h2>Distribusi return</h2>
            <p className="muted small">
              SD {d.summary.ret_sd_pct}% · skewness {d.summary.skew} · excess kurtosis {d.summary.kurtosis_excess}
              {d.summary.kurtosis_excess > 1 && " (ekor tebal)"}
            </p>
            <Box title="Histogram return (%)" h={220}>
              <BarChart data={d.hist}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--grid)" />
                <XAxis dataKey="x" stroke="var(--muted)" />
                <YAxis width={40} stroke="var(--muted)" />
                <Tooltip />
                <Bar dataKey="count" name="frekuensi" fill="var(--c2)" />
              </BarChart>
            </Box>
          </section>

          <section className="panel">
            <h2>Hasil uji statistik (α = 5%)</h2>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Uji</th><th>H₀</th><th>Statistik</th><th>p-value</th><th>Keputusan</th></tr></thead>
                <tbody>
                  {d.tests.map((t) => (
                    <tr key={t.name}>
                      <td>{t.name}</td><td className="muted">{t.h0}</td><td>{t.stat}</td><td>{t.p}</td>
                      <td><span className={`badge ${t.reject ? "error" : "ok"}`}>{t.reject ? "H₀ ditolak" : "H₀ tak ditolak"}</span>{" "}
                        <span className="muted">{t.reading}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </>
  );
}