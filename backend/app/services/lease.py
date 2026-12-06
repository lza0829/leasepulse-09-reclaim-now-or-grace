from __future__ import annotations
from app.db import db
from app.services.common import add_seconds, ip_from_pool, now, row, rows

GATE_IMMEDIATE = "立刻可发"
GATE_GRACE = "宽限阴魂"
GATE_LANDINGS = (GATE_IMMEDIATE, GATE_GRACE)
OCC_BUSY = "占用"
OCC_GHOST = "阴魂"
OCC_CONFLICT = "冲突"


def log(conn, kind: str, detail: str) -> None:
    conn.execute("INSERT INTO events(kind, detail, at) VALUES (?,?,?)", (kind, detail, now()))


def policy(conn) -> dict:
    return row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())


def get_gate(conn) -> dict:
    g = row(conn.execute("SELECT * FROM reclaim_gate WHERE id=1").fetchone())
    if not g:  # 极端情况下兜底，保证落点闸永远读得到当前档
        conn.execute(
            "INSERT INTO reclaim_gate(id, landing, grace_sec, updated_at) VALUES (1,?,?,?)",
            (GATE_IMMEDIATE, 600, now()),
        )
        g = row(conn.execute("SELECT * FROM reclaim_gate WHERE id=1").fetchone())
    return g


def _prune_ghosts(conn) -> None:
    """宽限到期的阴魂自然离场；未到期的连刷不蒸发。"""
    t = now()
    conn.execute(
        "DELETE FROM occupancy WHERE state=? AND grace_until IS NOT NULL AND grace_until <= ?",
        (OCC_GHOST, t),
    )


def _pool_network(conn, pool_id: int) -> str:
    p = conn.execute("SELECT network FROM pools WHERE id=?", (pool_id,)).fetchone()
    return p["network"] if p else ""


def list_pools() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM pools ORDER BY id").fetchall())


def list_clients() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM clients ORDER BY id").fetchall())


def list_offers() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM offers ORDER BY id DESC").fetchall())


def list_leases() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM leases ORDER BY id DESC").fetchall())


def list_renewals() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM renewals ORDER BY id DESC").fetchall())


def list_naks() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM naks ORDER BY id DESC").fetchall())


def list_half() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM half_nego ORDER BY id DESC").fetchall())


def list_occupancy() -> list[dict]:
    with db() as conn:
        _prune_ghosts(conn)
        return rows(conn.execute("SELECT * FROM occupancy ORDER BY ip").fetchall())


def _idle_pools(conn) -> list[dict]:
    """连接内空闲旁读：逐池给出当下可被未绑定客户端 Offer 的主机号。
    与 _used_hosts 同源，保证空闲旁读与他端 Discover 落点一致。"""
    out = []
    pools = rows(conn.execute("SELECT * FROM pools ORDER BY id").fetchall())
    for p in pools:
        used = _used_hosts(conn, p["id"])
        free_hosts = [h for h in range(p["start_host"], p["end_host"] + 1) if h not in used]
        ghost_ips = [
            r["ip"]
            for r in conn.execute(
                "SELECT ip, grace_until FROM occupancy WHERE state=? AND ip LIKE ? ORDER BY ip",
                (OCC_GHOST, f"{p['network']}.%"),
            ).fetchall()
        ]
        out.append(
            {
                "池ID": p["id"],
                "池名": p["name"],
                "网段": p["network"],
                "可发主机号": free_hosts,
                "可发IP": [ip_from_pool(p["network"], h) for h in free_hosts],
                "阴魂IP": ghost_ips,
                "可发数": len(free_hosts),
            }
        )
    return out


def list_idle() -> list[dict]:
    with db() as conn:
        return _idle_pools(conn)


def list_events() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM events ORDER BY id DESC LIMIT 80").fetchall())


def get_policy() -> dict:
    with db() as conn:
        return policy(conn)


def get_reclaim_gate() -> dict:
    with db() as conn:
        return get_gate(conn)


def set_reclaim_gate(landing: str | None, grace_sec: int | None) -> dict:
    with db() as conn:
        g = get_gate(conn)
        new_landing = landing or g["landing"]
        if new_landing not in GATE_LANDINGS:
            raise ValueError(f"落点闸只认 {GATE_LANDINGS}")
        new_grace = int(grace_sec) if grace_sec is not None else int(g["grace_sec"])
        if new_grace <= 0:
            raise ValueError("宽限秒须为正")
        conn.execute(
            "UPDATE reclaim_gate SET landing=?, grace_sec=?, updated_at=? WHERE id=1",
            (new_landing, new_grace, now()),
        )
        log(conn, "落点闸", f"拨档={new_landing} 宽限={new_grace}秒")
        return get_gate(conn)


def set_policy(fields: dict) -> dict:
    allowed = {"lease_sec", "t1_ratio", "t2_ratio", "early_renew", "sticky_ip", "conflict_probe", "stop_grant"}
    vals = {k: v for k, v in fields.items() if k in allowed}
    if not vals:
        raise ValueError("无有效字段")
    sets = ", ".join(f"{k}=?" for k in vals)
    with db() as conn:
        conn.execute(f"UPDATE policy SET {sets} WHERE id=1", tuple(vals.values()))
        log(conn, "脉钉", str(vals))
        return policy(conn)


def _used_hosts(conn, pool_id: int) -> set[int]:
    _prune_ghosts(conn)
    used = set()
    for r in conn.execute(
        "SELECT ip FROM leases WHERE pool_id=? AND state IN ('绑定','续租中','将到期')",
        (pool_id,),
    ):
        used.add(int(r["ip"].rsplit(".", 1)[-1]))
    for r in conn.execute(
        "SELECT ip FROM offers WHERE pool_id=? AND state='待确认'",
        (pool_id,),
    ):
        used.add(int(r["ip"].rsplit(".", 1)[-1]))
    # 宽限阴魂与冲突占位都不是空闲，他端拿不到
    for r in conn.execute(
        "SELECT ip FROM occupancy WHERE state IN (?, ?) AND ip LIKE ?",
        (OCC_GHOST, OCC_CONFLICT, f"{_pool_network(conn, pool_id)}.%"),
    ):
        used.add(int(r["ip"].rsplit(".", 1)[-1]))
    return used


def _pick_ip(conn, pool: dict, client: dict) -> str | None:
    pol = policy(conn)
    used = _used_hosts(conn, pool["id"])
    if pol.get("sticky_ip") == "是":
        last = row(
            conn.execute(
                "SELECT ip FROM leases WHERE client_id=? AND pool_id=? ORDER BY id DESC LIMIT 1",
                (client["id"], pool["id"]),
            ).fetchone()
        )
        if last:
            host = int(last["ip"].rsplit(".", 1)[-1])
            if host not in used and pool["start_host"] <= host <= pool["end_host"]:
                return last["ip"]
    for host in range(pool["start_host"], pool["end_host"] + 1):
        if host not in used:
            return ip_from_pool(pool["network"], host)
    return None


def discover(client_id: int, xid: str) -> dict:
    with db() as conn:
        pol = policy(conn)
        if pol.get("stop_grant") == "是":
            conn.execute(
                "INSERT INTO naks(client_id, reason, at) VALUES (?,?,?)",
                (client_id, "止授中拒 Discover", now()),
            )
            log(conn, "拒授", f"client={client_id} 止授")
            return {"结果": "拒授", "说明": "止授中"}
        client = row(conn.execute("SELECT * FROM clients WHERE id=?", (client_id,)).fetchone())
        if not client:
            raise ValueError("无此客户端")
        pool_id = client["preferred_pool_id"] or 1
        pool = row(conn.execute("SELECT * FROM pools WHERE id=?", (pool_id,)).fetchone())
        ip = _pick_ip(conn, pool, client)
        if not ip:
            conn.execute(
                "INSERT INTO naks(client_id, reason, at) VALUES (?,?,?)",
                (client_id, "池耗尽", now()),
            )
            log(conn, "拒授", f"池耗尽 client={client_id}")
            return {"结果": "拒授", "说明": "池耗尽"}
        if pol.get("conflict_probe") == "是":
            # demo: host ending with 9 treated as conflict
            if ip.endswith(".9"):
                alt = _pick_ip(conn, pool, client)
                # mark .9 used fictively by inserting a phantom occupancy without lease
                conn.execute(
                    "INSERT OR REPLACE INTO occupancy(ip, lease_id, client_mac, state, at) VALUES (?,?,?,?,?)",
                    (ip, None, "冲突探测", "冲突", now()),
                )
                used = _used_hosts(conn, pool["id"])
                used.add(int(ip.rsplit(".", 1)[-1]))
                ip = None
                for host in range(pool["start_host"], pool["end_host"] + 1):
                    if host not in used:
                        ip = ip_from_pool(pool["network"], host)
                        break
                if not ip:
                    return {"结果": "拒授", "说明": "冲突后无空闲"}
        cur = conn.execute(
            "INSERT INTO offers(client_id, pool_id, ip, xid, state, at) VALUES (?,?,?,?,?,?)",
            (client_id, pool["id"], ip, xid, "待确认", now()),
        )
        oid = cur.lastrowid
        conn.execute(
            "INSERT INTO half_nego(client_id, offer_id, stage, state, at) VALUES (?,?,?,?,?)",
            (client_id, oid, "已Offer待Request", "进行中", now()),
        )
        log(conn, "索址", f"Discover→Offer {ip} xid={xid}")
        return {"结果": "完成", "OfferID": oid, "IP": ip, "XID": xid}


def request_ack(offer_id: int, requested_ip: str | None = None) -> dict:
    with db() as conn:
        pol = policy(conn)
        if pol.get("stop_grant") == "是":
            return {"结果": "拒授", "说明": "止授中"}
        off = row(conn.execute("SELECT * FROM offers WHERE id=?", (offer_id,)).fetchone())
        if not off or off["state"] != "待确认":
            raise ValueError("无有效 Offer")
        req_ip = requested_ip or off["ip"]
        if req_ip != off["ip"]:
            conn.execute(
                "INSERT INTO naks(client_id, reason, at) VALUES (?,?,?)",
                (off["client_id"], f"Request地址{req_ip}与Offer不符", now()),
            )
            conn.execute("UPDATE offers SET state='作废' WHERE id=?", (offer_id,))
            conn.execute(
                "UPDATE half_nego SET state='失败' WHERE offer_id=? AND state='进行中'",
                (offer_id,),
            )
            log(conn, "拒授", f"NAK offer={offer_id}")
            return {"结果": "拒授", "说明": "Request与Offer不符"}
        lease_sec = int(pol["lease_sec"])
        t1 = int(lease_sec * float(pol["t1_ratio"]))
        t2 = int(lease_sec * float(pol["t2_ratio"]))
        t0 = now()
        cur = conn.execute(
            """INSERT INTO leases(client_id, pool_id, ip, state, bound_at, t1_at, t2_at, expire_at, xid)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                off["client_id"],
                off["pool_id"],
                off["ip"],
                "绑定",
                t0,
                add_seconds(t0, t1),
                add_seconds(t0, t2),
                add_seconds(t0, lease_sec),
                off["xid"],
            ),
        )
        lid = cur.lastrowid
        client = row(conn.execute("SELECT * FROM clients WHERE id=?", (off["client_id"],)).fetchone())
        conn.execute(
            "INSERT OR REPLACE INTO occupancy(ip, lease_id, client_mac, state, at) VALUES (?,?,?,?,?)",
            (off["ip"], lid, client["mac"], "占用", t0),
        )
        conn.execute("UPDATE offers SET state='已Ack' WHERE id=?", (offer_id,))
        conn.execute(
            "UPDATE half_nego SET state='完成' WHERE offer_id=? AND state='进行中'",
            (offer_id,),
        )
        log(conn, "授址", f"Ack lease={lid} ip={off['ip']}")
        return {"结果": "完成", "租约ID": lid, "IP": off["ip"]}


def renew(lease_id: int, kind: str = "T1") -> dict:
    with db() as conn:
        pol = policy(conn)
        lease = row(conn.execute("SELECT * FROM leases WHERE id=?", (lease_id,)).fetchone())
        if not lease or lease["state"] in ("已回收",):
            raise ValueError("无有效租约")
        if pol.get("early_renew") == "否" and kind == "提前":
            conn.execute(
                "INSERT INTO renewals(lease_id, kind, result, detail, at) VALUES (?,?,?,?,?)",
                (lease_id, kind, "拒绝", "禁止提前续租", now()),
            )
            log(conn, "续租", f"拒提前 lease={lease_id}")
            return {"结果": "拒绝", "说明": "禁止提前续租"}
        if pol.get("stop_grant") == "是" and lease["state"] == "绑定":
            # stop_grant blocks new grants; renew of bound still allowed unless we say otherwise
            pass
        lease_sec = int(pol["lease_sec"])
        t1 = int(lease_sec * float(pol["t1_ratio"]))
        t2 = int(lease_sec * float(pol["t2_ratio"]))
        t0 = now()
        conn.execute(
            "UPDATE leases SET state='续租中', bound_at=?, t1_at=?, t2_at=?, expire_at=? WHERE id=?",
            (t0, add_seconds(t0, t1), add_seconds(t0, t2), add_seconds(t0, lease_sec), lease_id),
        )
        conn.execute(
            "UPDATE leases SET state='绑定' WHERE id=?",
            (lease_id,),
        )
        conn.execute(
            "INSERT INTO renewals(lease_id, kind, result, detail, at) VALUES (?,?,?,?,?)",
            (lease_id, kind, "成功", f"新到期 {add_seconds(t0, lease_sec)}", t0),
        )
        log(conn, "续租", f"lease={lease_id} kind={kind}")
        return {"结果": "完成", "租约ID": lease_id, "到期": add_seconds(t0, lease_sec)}


def expire_reclaim(lease_id: int) -> dict:
    with db() as conn:
        lease = row(conn.execute("SELECT * FROM leases WHERE id=?", (lease_id,)).fetchone())
        if not lease:
            raise ValueError("无此租约")
        if lease["state"] == "已回收":
            raise ValueError("该租约已回收，同笔回收只许一种落点")
        g = get_gate(conn)
        t0 = now()
        ip = lease["ip"]
        client = row(
            conn.execute("SELECT mac, hostname FROM clients WHERE id=?", (lease["client_id"],)).fetchone()
        )
        mac = client["mac"] if client else None
        conn.execute(
            "UPDATE leases SET state='已回收' WHERE id=?",
            (lease_id,),
        )
        if g["landing"] == GATE_GRACE:
            grace_until = add_seconds(t0, int(g["grace_sec"]))
            # 宽限阴魂：占用侧仍占该号（阴魂标记），空闲与他端 Offer 都拿不到
            conn.execute(
                """INSERT OR REPLACE INTO occupancy(ip, lease_id, client_mac, state, at, grace_until)
                   VALUES (?,?,?,?,?,?)""",
                (ip, lease_id, mac, OCC_GHOST, t0, grace_until),
            )
            log(
                conn,
                "回收",
                f"lease={lease_id} ip={ip} 落点=宽限阴魂 宽限至{grace_until}",
            )
            return {
                "结果": "完成",
                "租约ID": lease_id,
                "IP": ip,
                "落点": GATE_GRACE,
                "阴魂": True,
                "宽限至": grace_until,
            }
        # 立刻可发：占用不得仍占该号，号进空闲，未绑定客户端可 Offer
        conn.execute("DELETE FROM occupancy WHERE lease_id=? OR ip=?", (lease_id, ip))
        log(conn, "回收", f"lease={lease_id} ip={ip} 落点=立刻可发")
        return {
            "结果": "完成",
            "租约ID": lease_id,
            "IP": ip,
            "落点": GATE_IMMEDIATE,
            "阴魂": False,
        }


def abandon_half(half_id: int) -> dict:
    with db() as conn:
        h = row(conn.execute("SELECT * FROM half_nego WHERE id=?", (half_id,)).fetchone())
        if not h or h["state"] != "进行中":
            raise ValueError("无进行中半协商")
        if h["offer_id"]:
            conn.execute("UPDATE offers SET state='作废' WHERE id=?", (h["offer_id"],))
        conn.execute("UPDATE half_nego SET state='已放弃' WHERE id=?", (half_id,))
        log(conn, "半协商", f"放弃 half={half_id}")
        return {"结果": "完成"}


def verify_snapshot() -> dict:
    with db() as conn:
        _prune_ghosts(conn)
        g = get_gate(conn)
        leases = rows(
            conn.execute(
                "SELECT id, ip, state, client_id FROM leases WHERE state IN ('绑定','续租中','将到期')"
            ).fetchall()
        )
        occ = rows(conn.execute("SELECT * FROM occupancy").fetchall())
        occ_ips = {o["ip"] for o in occ if o["state"] == OCC_BUSY}
        ghost_rows = [o for o in occ if o["state"] == OCC_GHOST]
        ghost_ips = sorted(o["ip"] for o in ghost_rows)
        lease_ips = {l["ip"] for l in leases}
        idle = _idle_pools(conn)
        idle_ips = sorted(ip for pool in idle for ip in pool["可发IP"])
        # 硬不变量：授址↔占用集合一致；阴魂号绝不能出现在空闲旁读里
        ghost_in_idle = sorted(set(ghost_ips) & set(idle_ips))
        # 提示项：切到立刻档前已合法授予、尚未到期的历史阴魂（不影响授占合缝本身）
        ghosts_in_immediate = ghost_ips if g["landing"] == GATE_IMMEDIATE else []
        对齐 = lease_ips == occ_ips and not ghost_in_idle
        return {
            "落点闸": g["landing"],
            "宽限秒": g["grace_sec"],
            "授址绑定数": len(leases),
            "占用数": len(occ_ips),
            "阴魂数": len(ghost_ips),
            "阴魂": [
                {"ip": o["ip"], "lease_id": o["lease_id"], "宽限至": o["grace_until"]}
                for o in ghost_rows
            ],
            "空闲IP": idle_ips,
            "仅授址有": sorted(lease_ips - occ_ips),
            "仅占用有": sorted(occ_ips - lease_ips),
            "阴魂混入空闲": ghost_in_idle,
            "立刻档阴魂残留": ghosts_in_immediate,
            "对齐": 对齐,
        }
