import React, { useEffect, useState } from "react";
import { api } from "../api";
import { formatResult } from "../format";

export default function Expire() {
  const [rows, setRows] = useState([]);
  const [gate, setGate] = useState(null);
  const [idle, setIdle] = useState([]);
  const [lid, setLid] = useState(1);
  const [landing, setLanding] = useState("立刻可发");
  const [grace, setGrace] = useState(600);
  const [msg, setMsg] = useState("");

  const load = async () => {
    const [ls, g, id] = await Promise.all([api.leases(), api.gate(), api.idle()]);
    setRows(ls);
    setGate(g);
    setLanding(g.landing);
    setGrace(g.grace_sec);
    setIdle(id);
  };

  useEffect(() => { load().catch(console.error); }, []);

  return (
    <div className="page">
      <h1>到期镰</h1>
      <p className="lead">
        回收落点闸决定一笔绑定回收后主机号的去向：<b>立刻可发</b>即删占用、进空闲、他端可 Offer；
        <b>宽限阴魂</b>则在宽限期内以阴魂占位，空闲旁读与他端 Offer 都拿不到，宽限到期自然离场。
      </p>

      <div className="panel">
        <div className="row">
          <label>回收落点闸
            <select value={landing} onChange={(e) => setLanding(e.target.value)}>
              <option value="立刻可发">立刻可发</option>
              <option value="宽限阴魂">宽限阴魂</option>
            </select>
          </label>
          <label>宽限秒（仅宽限阴魂）
            <input type="number" min="1" value={grace} onChange={(e) => setGrace(+e.target.value || 0)} />
          </label>
          <button onClick={async () => {
            setMsg(formatResult(await api.setGate({ 落点: landing, 宽限秒: grace })));
            await load();
          }}>拨闸</button>
          <button className="secondary" onClick={load}>刷新</button>
        </div>
        {gate && (
          <div className="kpi">
            <div className="cell">
              <div className="n">{gate.landing}</div>
              <div className="l">当前档（冷加载仍在）</div>
            </div>
            <div className="cell">
              <div className="n">{gate.grace_sec}</div>
              <div className="l">宽限秒</div>
            </div>
            <div className="cell">
              <div className="n">{gate.updated_at}</div>
              <div className="l">最近拨闸</div>
            </div>
          </div>
        )}
        {msg && <div className="msg">{msg}</div>}
      </div>

      <div className="panel">
        <div className="row">
          <label>租约ID<input type="number" value={lid} onChange={(e) => setLid(+e.target.value || 0)} /></label>
          <button onClick={async () => {
            setMsg(formatResult(await api.reclaim(lid)));
            await load();
          }}>回收（按当前闸档落点）</button>
        </div>
        <table>
          <thead><tr><th>ID</th><th>IP</th><th>态</th><th>到期</th></tr></thead>
          <tbody>{rows.map((r) => <tr key={r.id}><td>{r.id}</td><td>{r.ip}</td><td>{r.state}</td><td>{r.expire_at}</td></tr>)}</tbody>
        </table>
      </div>

      <div className="panel">
        <div className="seam-title">空闲旁读（当下可被未绑定客户端 Offer 的号）</div>
        {idle.map((p) => (
          <div key={p.池ID} style={{ marginBottom: 12 }}>
            <div className="l" style={{ margin: "8px 0 6px" }}>
              {p.池名}（{p.网段}.0）· 可发 {p.可发数} 个
              {p.阴魂IP.length > 0 && <> · 阴魂 {p.阴魂IP.map((x) => `${x.ip}（至${x.grace_until}）`).join(", ")}</>}
            </div>
            <div className="seam-chips">
              {p.可发IP.length === 0 ? <span className="seam-empty">无空闲</span> :
                p.可发IP.map((ip) => <span key={ip} className="chip">{ip}</span>)}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
