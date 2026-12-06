import React, { useEffect, useState } from "react";
import { api } from "../api";

function ChipList({ title, items, tone }) {
  return (
    <div className={`seam-block ${tone || ""}`}>
      <div className="seam-title">{title}</div>
      {items.length === 0 ? (
        <div className="seam-empty">无</div>
      ) : (
        <div className="seam-chips">
          {items.map((ip) => (
            <span key={ip} className="chip">{ip}</span>
          ))}
        </div>
      )}
    </div>
  );
}

export default function Verify() {
  const [v, setV] = useState(null);
  const load = async () => setV(await api.verify());
  useEffect(() => {
    load().catch(console.error);
  }, []);
  const ok = v?.对齐;
  return (
    <div className="page">
      <h1>授占合缝</h1>
      <p className="lead">
        同窗对齐五处：占用映、空闲旁读、他端 Offer、落点闸档、阴魂标记。绑定集合须与占用映一致；
        阴魂号绝不能混进空闲；立刻可发档下不得残留阴魂。
      </p>
      <div className="panel">
        <div className="row">
          <button className="secondary" onClick={load}>重算合缝</button>
          {v && (
            <span className={`seam-badge ${ok ? "ok" : "bad"}`}>{ok ? "合缝" : "撕裂"}</span>
          )}
        </div>
        {v && (
          <div className="kpi" style={{ marginTop: 12 }}>
            <div className="cell">
              <div className="n">{v.落点闸}</div>
              <div className="l">落点闸档</div>
            </div>
            <div className="cell">
              <div className="n">{v.宽限秒}</div>
              <div className="l">宽限秒</div>
            </div>
            <div className="cell">
              <div className="n">{v.授址绑定数}</div>
              <div className="l">授址绑定</div>
            </div>
            <div className="cell">
              <div className="n">{v.占用数}</div>
              <div className="l">占用映占用</div>
            </div>
            <div className="cell">
              <div className="n">{v.阴魂数}</div>
              <div className="l">阴魂占位</div>
            </div>
            <div className="cell">
              <div className="n">{(v.阴魂混入空闲 || []).length}</div>
              <div className="l">阴魂混入空闲</div>
            </div>
          </div>
        )}
      </div>
      {v && (
        <div className="panel seam-grid">
          <ChipList title="仅在授址簿" items={v.仅授址有 || []} tone="warn" />
          <ChipList title="仅在占用映" items={v.仅占用有 || []} tone="danger" />
          <ChipList title="阴魂号（宽限中，他端拿不到）" items={(v.阴魂 || []).map((g) => `${g.ip}→${g.宽限至}`)} tone="warn" />
          <ChipList title="阴魂混入空闲（应为空）" items={v.阴魂混入空闲 || []} tone="danger" />
          <ChipList title="立刻档历史阴魂残留（切档前授予，到期自走；提示项）" items={v.立刻档阴魂残留 || []} tone="warn" />
        </div>
      )}
    </div>
  );
}
