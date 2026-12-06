import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Occupancy() {
  const [rows, setRows] = useState([]);
  const load = async () => setRows(await api.occupancy());
  useEffect(() => { load().catch(console.error); }, []);
  return (
    <div className="page">
      <h1>占用映</h1>
      <p className="lead">实测占用。「占用」是绑定在身；「阴魂」是宽限回收后的占位，宽限截止前他端拿不到，到期自动离场。授占合缝用它和授址簿绑定集合对照。</p>
      <div className="panel">
        <table>
          <thead><tr><th>IP</th><th>租约</th><th>MAC</th><th>态</th><th>宽限截止</th><th>时间</th></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.id} className={r.state === "阴魂" ? "ghost-row" : ""}>
              <td>{r.ip}</td><td>{r.lease_id}</td><td>{r.client_mac}</td>
              <td><span className={`state-tag ${r.state}`}>{r.state}</span></td>
              <td>{r.grace_until || "—"}</td><td>{r.at}</td>
            </tr>
          ))}</tbody>
        </table>
        <div className="row" style={{ marginTop: 12 }}>
          <button className="secondary" onClick={load}>连刷一帧（阴魂不应自蒸发）</button>
        </div>
      </div>
    </div>
  );
}
