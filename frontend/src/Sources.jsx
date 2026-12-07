import { useEffect, useState } from "react";
import { api } from "./api";

const waktu = (iso) => (iso ? new Date(iso).toLocaleString("id-ID") : "–");

export default function Sources() {
  const [d, setD] = useState(null);
  useEffect(() => { api.sources().then(setD).catch(() => setD(null)); }, []);
  if (!d) return null;
  const active = d.sources.find((s) => s.key === d.active);
  const p = d.pipeline;

  return (
    <section className="panel">
      <h2>Sumber data & sistem penarikan</h2>

      <div className="src-active">
        <div>
          <span className={`badge ${active.kind === "simulasi" ? "synthetic" : "ok"}`}>{active.kind}</span>{" "}
          <b>{active.label}</b>
          {active.url && <> · <a href={active.url} target="_blank" rel="noreferrer">{active.url}</a></>}
        </div>
        <p className="muted">{active.method}</p>
        <p className="muted">Cakupan: {active.coverage}</p>
        <p className="caveat">⚠ {active.caveat}</p>
        {d.active === "pihps" && !p.pihps_verified && (
          <p className="caveat">⚠ Adapter PIHPS belum ditandai terverifikasi (PIHPS_VERIFIED=false).</p>
        )}
      </div>

      <div className="kv">
        <div><span>Jadwal</span><b>{p.schedule}</b></div>
        <div><span>Tarikan berikutnya</span><b>{waktu(p.next_run)}</b></div>
        <div><span>Sukses terakhir</span><b>{waktu(p.last_ok)}</b></div>
        <div><span>Backfill awal</span><b>{p.backfill_days} hari</b></div>
        <div><span>Jendela tarik ulang</span><b>{p.daily_pull_days} hari</b></div>
      </div>
      {p.last_error && (
        <p className="caveat">Error terakhir ({waktu(p.last_error.at)}): {p.last_error.message}</p>
      )}

      <h3>Alur penarikan</h3>
      <ol className="steps">{p.steps.map((s, i) => <li key={i}>{s}</li>)}</ol>

      <h3>Sumber yang tersedia</h3>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Sumber</th><th>Jenis</th><th>Status</th><th>Cakupan</th></tr></thead>
          <tbody>
            {d.sources.map((s) => (
              <tr key={s.key}>
                <td>{s.label}</td><td>{s.kind}</td>
                <td>{s.key === d.active ? <span className="badge ok">aktif</span> : <span className="muted">tidak aktif</span>}</td>
                <td className="muted">{s.coverage}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}