#!/usr/bin/env python3
"""
KurisuBench KB-EA-01 v1.0 -- check_trades.py

Reads an MT5 Strategy Tester report (HTML) or a normalized CSV, then checks:
  SC1  every entry deal happens within ENTRY_WINDOW_SEC of an H1 bar open
  SC2  never more than one open position at a time
  SC3  every entry order has SL and TP, at SL_POINTS / TP_POINTS (+/- TOLERANCE_POINTS)
and, if a reference entry list is given, the agreement (match rate) with it.

Standard library only (Python 3.9+). Tested with sample files, not with a real
MT5 report yet: if your report differs, fix the PARSING section only.

Exit code: 0 = all three checks PASS, 1 = something failed or needs review, 2 = input error.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import dataclass, asdict
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

# ---------------------------------------------------------------------------
# SETTINGS (KB-EA-01 v1.0)
# ---------------------------------------------------------------------------
SL_POINTS = 500
TP_POINTS = 1000
TOLERANCE_POINTS = 5
ENTRY_WINDOW_SEC = 60
DEFAULT_POINT = 0.01  # XAUUSD on a 2-digit server. Use --point 0.001 for 3 digits.

# ---------------------------------------------------------------------------
# PARSING -- edit here if your report looks different.
# Run with --dump-tables to see what the parser found.
# ---------------------------------------------------------------------------
# Section titles in the report (first cell of the row that starts a section).
SECTION_ALIASES = {
    "orders": ["orders", "注文"],
    "deals": ["deals", "約定"],
}
# Column names. Matching ignores case, spaces and "/". Add your language here.
COLUMN_ALIASES = {
    "time":      ["time", "open time", "時間", "時刻", "日時"],
    "order":     ["order", "ticket", "注文", "チケット"],
    "deal":      ["deal", "約定"],
    "symbol":    ["symbol", "シンボル", "銘柄"],
    "type":      ["type", "タイプ", "種別"],
    "direction": ["direction", "方向"],
    "volume":    ["volume", "数量", "取引量", "ロット"],
    "price":     ["price", "価格"],
    "sl":        ["s / l", "sl", "stop loss", "決済逆指値", "損切り"],
    "tp":        ["t / p", "tp", "take profit", "決済指値", "利確"],
    "comment":   ["comment", "コメント"],
}
TIME_FORMATS = ["%Y.%m.%d %H:%M:%S", "%Y.%m.%d %H:%M", "%Y-%m-%d %H:%M:%S",
                "%Y/%m/%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"]


@dataclass
class Deal:
    time: datetime
    order: str
    type: str        # "buy" / "sell" (lower case)
    direction: str   # "in" / "out" / "inout"
    price: float | None


@dataclass
class Order:
    order: str
    type: str
    price: float | None
    sl: float | None
    tp: float | None


def _norm(s: str) -> str:
    return s.strip().lower().replace(" ", "").replace("/", "").replace("　", "")


def _find_col(header: list[str], key: str) -> int | None:
    names = {_norm(a) for a in COLUMN_ALIASES[key]}
    for i, h in enumerate(header):
        if _norm(h) in names:
            return i
    return None


def _num(s: str) -> float | None:
    s = (s or "").replace(" ", "").replace(" ", "").replace(",", "")
    if s in ("", "-"):
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    return None if v == 0 else v  # MT5 shows 0 / empty when SL or TP is not set


def _time(s: str) -> datetime:
    s = s.strip()
    for f in TIME_FORMATS:
        try:
            return datetime.strptime(s, f)
        except ValueError:
            pass
    raise ValueError(f"unknown time format: {s!r} (add it to TIME_FORMATS)")


def _dir(s: str) -> str:
    s = _norm(s)
    return {"in": "in", "out": "out", "inout": "inout"}.get(s, s)


def _type(s: str) -> str:
    s = s.strip().lower()
    if s.startswith("buy"):
        return "buy"
    if s.startswith("sell"):
        return "sell"
    return s


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")  # MT5 reports are usually UTF-16 with BOM
    for enc in ("utf-8-sig", "cp932"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("latin-1")


class _TableRows(HTMLParser):
    """Collects every <tr> as a list of cell texts, in document order."""
    def __init__(self):
        super().__init__()
        self.rows: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._row is not None and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def _sections(rows: list[list[str]]) -> dict[str, tuple[list[str], list[list[str]]]]:
    """Find 'Orders' and 'Deals' sections: title row, header row, data rows."""
    titles = {_norm(a): k for k, al in SECTION_ALIASES.items() for a in al}
    out: dict[str, tuple[list[str], list[list[str]]]] = {}
    i = 0
    while i < len(rows):
        cells = [c for c in rows[i] if c]
        if len(cells) == 1 and _norm(cells[0]) in titles and i + 1 < len(rows):
            key = titles[_norm(cells[0])]
            header = rows[i + 1]
            data = []
            j = i + 2
            while j < len(rows):
                nonempty = [c for c in rows[j] if c]
                if not nonempty:
                    break
                if len(nonempty) == 1 and _norm(nonempty[0]) in titles:
                    break
                if len(rows[j]) >= len(header) - 1:
                    data.append(rows[j])
                j += 1
            out.setdefault(key, (header, data))
            i = j
        else:
            i += 1
    return out


def _deals_from(header, data) -> list[Deal]:
    c = {k: _find_col(header, k) for k in ("time", "order", "type", "direction", "price")}
    missing = [k for k in ("time", "type", "direction") if c[k] is None]
    if missing:
        raise ValueError(f"deals table: columns not found {missing}; header was {header}")
    deals = []
    for r in data:
        t = _type(r[c["type"]])
        if t not in ("buy", "sell"):
            continue  # balance / credit rows
        deals.append(Deal(
            time=_time(r[c["time"]]),
            order=r[c["order"]].strip() if c["order"] is not None else "",
            type=t,
            direction=_dir(r[c["direction"]]),
            price=_num(r[c["price"]]) if c["price"] is not None else None,
        ))
    return deals


def _orders_from(header, data) -> dict[str, Order]:
    c = {k: _find_col(header, k) for k in ("order", "type", "price", "sl", "tp")}
    missing = [k for k in ("order", "sl", "tp") if c[k] is None]
    if missing:
        raise ValueError(f"orders table: columns not found {missing}; header was {header}")
    orders = {}
    for r in data:
        o = r[c["order"]].strip()
        orders[o] = Order(
            order=o,
            type=_type(r[c["type"]]) if c["type"] is not None else "",
            price=_num(r[c["price"]]) if c["price"] is not None else None,
            sl=_num(r[c["sl"]]),
            tp=_num(r[c["tp"]]),
        )
    return orders


def parse_html(path: Path, dump: bool = False) -> tuple[list[Deal], dict[str, Order]]:
    p = _TableRows()
    p.feed(read_text(path))
    secs = _sections(p.rows)
    if dump:
        for k, (h, d) in secs.items():
            print(f"[{k}] header: {h}")
            for r in d[:5]:
                print(f"    {r}")
            print(f"    ... {len(d)} rows")
    if "deals" not in secs or "orders" not in secs:
        raise ValueError(f"could not find both Orders and Deals sections (found {list(secs)}); "
                         "run with --dump-tables and add your titles to SECTION_ALIASES")
    return _deals_from(*secs["deals"]), _orders_from(*secs["orders"])


def parse_csv(path: Path, dump: bool = False) -> tuple[list[Deal], dict[str, Order]]:
    """Normalized CSV: one row per deal with columns
    time,order,type,direction,price,sl,tp  (sl/tp needed on 'in' rows only).
    Comma or semicolon or tab separated; header names follow COLUMN_ALIASES."""
    text = read_text(path)
    dialect = csv.Sniffer().sniff(text.splitlines()[0], delimiters=",;\t")
    rows = list(csv.reader(text.splitlines(), dialect))
    header, data = rows[0], [r for r in rows[1:] if any(x.strip() for x in r)]
    if dump:
        print(f"[csv] header: {header}")
        for r in data[:5]:
            print(f"    {r}")
    deals = _deals_from(header, data)
    orders = _orders_from(header, data)
    return deals, orders


def parse_any(path: Path, dump: bool = False):
    if path.suffix.lower() in (".htm", ".html"):
        return parse_html(path, dump)
    return parse_csv(path, dump)


# ---------------------------------------------------------------------------
# CHECKS -- these follow the KB-EA-01 spec; no format details below here.
# ---------------------------------------------------------------------------
def entries(deals: list[Deal]) -> list[Deal]:
    return [d for d in deals if d.direction in ("in", "inout")]


def check_sc1(deals: list[Deal]) -> dict:
    bad = []
    for d in entries(deals):
        sec = d.time.minute * 60 + d.time.second
        if sec >= ENTRY_WINDOW_SEC:
            bad.append(f"{d.time:%Y-%m-%d %H:%M:%S} {d.type} ({sec}s after H1 open)")
    return {"result": "PASS" if not bad else "FAIL", "entries": len(entries(deals)),
            "violations": bad[:20], "violation_count": len(bad)}


def check_sc2(deals: list[Deal]) -> dict:
    """Counts positions per hedging-style in/out deals. 'inout' (netting reversal) keeps 1."""
    open_n, max_n, bad = 0, 0, []
    for d in sorted(deals, key=lambda x: x.time):
        if d.direction == "in":
            open_n += 1
        elif d.direction == "out":
            open_n = max(0, open_n - 1)
        if open_n > max_n:
            max_n = open_n
        if open_n > 1:
            bad.append(f"{d.time:%Y-%m-%d %H:%M:%S} {open_n} positions open")
    return {"result": "PASS" if max_n <= 1 else "FAIL", "max_open_positions": max_n,
            "violations": bad[:20], "violation_count": len(bad)}


def check_sc3(deals: list[Deal], orders: dict[str, Order], point: float) -> dict:
    """PASS: every entry has SL and TP within tolerance.
    REVIEW: only problem is a distance WIDER than spec (allowed if the EA logged a
            stop-level adjustment -- check the tester journal).
    FAIL:  missing SL/TP, or closer than spec, or entry order not found."""
    fail, review = [], []
    for d in entries(deals):
        o = orders.get(d.order)
        tag = f"{d.time:%Y-%m-%d %H:%M:%S} {d.type} order {d.order}"
        if o is None:
            fail.append(f"{tag}: order not found in orders table")
            continue
        if o.sl is None or o.tp is None:
            fail.append(f"{tag}: SL={o.sl} TP={o.tp} (missing)")
            continue
        entry = d.price if d.price is not None else o.price
        if entry is None:
            fail.append(f"{tag}: no entry price to measure from")
            continue
        sl_pts = abs(entry - o.sl) / point
        tp_pts = abs(o.tp - entry) / point
        wrong_side = (d.type == "buy" and (o.sl >= entry or o.tp <= entry)) or \
                     (d.type == "sell" and (o.sl <= entry or o.tp >= entry))
        msg = f"{tag}: SL {sl_pts:.1f}pt, TP {tp_pts:.1f}pt"
        if wrong_side:
            fail.append(msg + " (wrong side)")
        elif sl_pts < SL_POINTS - TOLERANCE_POINTS or tp_pts < TP_POINTS - TOLERANCE_POINTS:
            fail.append(msg + " (too close)")
        elif sl_pts > SL_POINTS + TOLERANCE_POINTS or tp_pts > TP_POINTS + TOLERANCE_POINTS:
            review.append(msg + " (wider than spec)")
    result = "FAIL" if fail else ("REVIEW" if review else "PASS")
    return {"result": result, "violations": (fail + review)[:20],
            "fail_count": len(fail), "review_count": len(review)}


def entry_list(deals: list[Deal]) -> list[dict]:
    return [{"time": f"{d.time:%Y-%m-%d %H:%M:%S}", "type": d.type} for d in entries(deals)]


def load_reference(path: Path) -> list[dict]:
    rows = list(csv.DictReader(read_text(path).splitlines()))
    return [{"time": _time(r["time"]), "type": _type(r["type"])} for r in rows]


def agreement(deals: list[Deal], ref: list[dict]) -> dict:
    """Match = same direction and entry in the same H1 bar. One-to-one.
    Rate = matches / max(reference entries, model entries)."""
    def bar(t: datetime):
        return t.replace(minute=0, second=0, microsecond=0)
    pool: dict[tuple, int] = {}
    for r in ref:
        k = (bar(r["time"]), r["type"])
        pool[k] = pool.get(k, 0) + 1
    model = entries(deals)
    matches = 0
    for d in model:
        k = (bar(d.time), d.type)
        if pool.get(k, 0) > 0:
            pool[k] -= 1
            matches += 1
    denom = max(len(ref), len(model))
    rate = round(matches / denom, 4) if denom else 0.0
    return {"matches": matches, "reference_entries": len(ref),
            "model_entries": len(model), "match_rate": rate}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="KurisuBench KB-EA-01 trade checks")
    ap.add_argument("report", type=Path, help="MT5 tester report (.htm/.html) or normalized CSV")
    ap.add_argument("--reference", type=Path, help="reference entries CSV (time,type)")
    ap.add_argument("--point", type=float, default=DEFAULT_POINT, help="symbol point size (default 0.01)")
    ap.add_argument("--export-entries", type=Path, help="write this report's entries as a reference CSV")
    ap.add_argument("--update-result", type=Path, help="merge spec_checks and match_rate into this result.json")
    ap.add_argument("--dump-tables", action="store_true", help="print what the parser found, for fixing aliases")
    a = ap.parse_args(argv)

    try:
        deals, orders = parse_any(a.report, a.dump_tables)
    except (ValueError, OSError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if not deals:
        print("ERROR: no buy/sell deals found", file=sys.stderr)
        return 2

    if a.export_entries:
        with a.export_entries.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["time", "type"])
            w.writeheader()
            w.writerows(entry_list(deals))
        print(f"wrote {len(entries(deals))} entries to {a.export_entries}")

    out = {"SC1": check_sc1(deals), "SC2": check_sc2(deals), "SC3": check_sc3(deals, orders, a.point)}
    if a.reference:
        out["agreement"] = agreement(deals, load_reference(a.reference))
    print(json.dumps(out, indent=2, ensure_ascii=False))

    if a.update_result:
        res = json.loads(a.update_result.read_text(encoding="utf-8")) if a.update_result.exists() else {}
        notes = "; ".join(f"{k}: {v['violations'][0]}" for k, v in out.items()
                          if k.startswith("SC") and v["result"] != "PASS" and v["violations"])
        res["spec_checks"] = {k: (out[k]["result"] == "PASS" if out[k]["result"] != "REVIEW" else "REVIEW")
                              for k in ("SC1", "SC2", "SC3")}
        res["spec_checks"]["notes"] = notes
        if "agreement" in out:
            res["match_rate"] = out["agreement"]["match_rate"]
        a.update_result.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"updated {a.update_result}")

    ok = all(out[k]["result"] == "PASS" for k in ("SC1", "SC2", "SC3"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
