import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Idle() {
  const [rows, setRows] = useState([]);
  const load = async () => setRows(await api.idle());
  useEffect(() => { load().catch(console.error); }, []);
  return (
    <div className="page">
      <h1>空闲旁读</h1>
      <p className="lead">
        逐池列出当下可被未绑定客户端 Offer 的主机号。它和到期镰落点闸同源：立刻可发的回收号立刻进这里；
        宽限阴魂号在宽限截止前不会出现。旁读只如实反映闸的结果，不能代替闸本身。
      </p>
      <div className="panel">
        <div className="row"><button className="secondary" onClick={load}>刷新</button></div>
        {rows.map((p) => (
          <div key={p.池ID} className="seam-block" style={{ marginBottom: 12 }}>
            <div className="seam-title">{p.池名}（{p.网段}.0）· 可发 {p.可发数} 个</div>
            <div className="seam-chips" style={{ marginBottom: 8 }}>
              {p.可发IP.length === 0 ? <span className="seam-empty">无空闲</span> :
                p.可发IP.map((ip) => <span key={ip} className="chip">{ip}</span>)}
            </div>
            {p.阴魂IP.length > 0 && (
              <>
                <div className="l" style={{ marginBottom: 6 }}>阴魂占位（宽限中，不在可发列）</div>
                <div className="seam-chips">
                  {p.阴魂IP.map((g) => (
                    <span key={g.ip} className="state-tag 阴魂">{g.ip} · 至 {g.grace_until}</span>
                  ))}
                </div>
              </>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
