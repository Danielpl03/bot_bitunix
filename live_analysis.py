"""Net-performance analysis for TIC/TTR Live ledgers.

Costs are estimates, not exchange-reconciled fills. TIC uses recorded quantity;
TTR is converted to USDT using a configurable assumed notional per trade.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from typing import Iterable

@dataclass(frozen=True)
class CostModel:
    ttr_notional_usdt: float = 100.0
    fee_bps_per_side: float = 5.0
    slippage_bps_per_side: float = 2.0
    funding_bps_per_8h: float = 1.0
    starting_equity_usdt: float = 1000.0

    def validate(self):
        for name in ("ttr_notional_usdt", "fee_bps_per_side", "slippage_bps_per_side",
                     "funding_bps_per_8h", "starting_equity_usdt"):
            value = float(getattr(self, name))
            if not isfinite(value) or value < 0:
                raise ValueError(f"{name} debe ser un número finito >= 0")
        if self.ttr_notional_usdt <= 0 or self.starting_equity_usdt <= 0:
            raise ValueError("El nominal TTR y el capital inicial deben ser mayores que cero")
        return self

def _f(value, default=0.0):
    try:
        n=float(value)
        return n if isfinite(n) else default
    except (TypeError,ValueError):
        return default

def _ms(value):
    try: return int(value) if value is not None else None
    except (TypeError,ValueError): return None

def _hours(entry, exit_):
    a,b=_ms(entry),_ms(exit_)
    return max(0.0,(b-a)/3_600_000) if a is not None and b is not None else 0.0

def _bps_cost(notional, bps):
    return max(0.0,notional)*max(0.0,bps)/10_000.0

def analyze_trade(strategy: str, trade: dict, model: CostModel, now_ms: int | None=None):
    model.validate()
    strategy=strategy.upper()
    entry=_f(trade.get("entry_price"))
    exit_price=_f(trade.get("exit_price"))
    qty=_f(trade.get("quantity"))
    status=str(trade.get("status") or "").upper()
    end_ts=trade.get("exit_time") if status=="CLOSED" else now_ms
    hours=_hours(trade.get("entry_time"),end_ts)
    if strategy=="TIC":
        gross=_f(trade.get("pnl_usdt"))
        entry_notional=abs(entry*qty)
        # TIC can close a first tranche at TP1 and the balance at TP2/SL.
        tp1_qty=qty*_f(trade.get("tp1_pct"))/100.0 if trade.get("tp1_time") else 0.0
        tp1_notional=abs(_f(trade.get("tp1_price"))*tp1_qty)
        remaining_qty=max(0.0,qty-tp1_qty)
        final_notional=abs(exit_price*remaining_qty) if status=="CLOSED" else 0.0
        exit_notional=tp1_notional+final_notional
        # For an OPEN trade with a realized TP1, only the realized tranche incurs exit costs.
        if status!="CLOSED": exit_notional=tp1_notional
        traded_notional=entry_notional+exit_notional
        fee=_bps_cost(traded_notional,model.fee_bps_per_side)
        slippage=_bps_cost(traded_notional,model.slippage_bps_per_side)
        funding=_bps_cost(entry_notional,model.funding_bps_per_8h)*(hours/8.0)
        net=gross-fee-slippage-funding
        unit="USDT"
        notional=entry_notional
    elif strategy=="TTR":
        gross_pct=_f(trade.get("realized_pnl_pct"))
        notional=model.ttr_notional_usdt
        gross=notional*gross_pct/100.0
        # The ledger stores weighted underlying-price return, not execution notionals.
        # Round-trip costs therefore use the configured reference notional.
        exit_fraction=1.0 if status=="CLOSED" else min(1.0,max(0.0,(100.0-_f(trade.get("remaining_pct",100.0)))/100.0))
        traded_notional=notional*(1.0+exit_fraction)
        fee=_bps_cost(traded_notional,model.fee_bps_per_side)
        slippage=_bps_cost(traded_notional,model.slippage_bps_per_side)
        funding=_bps_cost(notional,model.funding_bps_per_8h)*(hours/8.0)
        net=gross-fee-slippage-funding
        unit="USDT (nominal estimado)"
    else:
        raise ValueError(f"Estrategia no soportada: {strategy}")
    return {
        "strategy":strategy,"id":trade.get("id"),"symbol":trade.get("symbol"),
        "interval":trade.get("interval") or ("15m" if strategy=="TTR" else ""),
        "status":status,"side":trade.get("side"),
        "entry_time":_ms(trade.get("entry_time")),"exit_time":_ms(trade.get("exit_time")),
        "entry_price":entry,"exit_price":exit_price if status=="CLOSED" else None,
        "holding_hours":hours,"gross_pnl":gross,"fee":fee,"slippage":slippage,
        "funding":funding,"total_cost":fee+slippage+funding,"net_pnl":net,
        "unit":unit,"reference_notional":notional,"is_closed":status=="CLOSED",
        "exit_reason":trade.get("exit_reason"),
    }

def analyze_ledgers(tic_trades: Iterable[dict], ttr_trades: Iterable[dict],
                    model: CostModel, now_ms: int | None=None):
    model.validate()
    rows=[analyze_trade("TIC",t,model,now_ms) for t in tic_trades]
    rows += [analyze_trade("TTR",t,model,now_ms) for t in ttr_trades]
    rows.sort(key=lambda x:(x["strategy"],x["symbol"] or "",x["entry_time"] or 0,x["id"] or 0))
    groups={}
    for row in rows:
        groups.setdefault((row["strategy"],row["symbol"],row["interval"]),[]).append(row)
    summaries=[]
    curves=[]
    for key,items in sorted(groups.items()):
        closed=sorted((x for x in items if x["is_closed"]),key=lambda x:(x["exit_time"] or x["entry_time"] or 0,x["id"] or 0))
        pnls=[x["net_pnl"] for x in closed]
        gross=sum(x["gross_pnl"] for x in closed)
        costs=sum(x["total_cost"] for x in closed)
        net=sum(pnls)
        wins=sum(p>0 for p in pnls); losses=sum(p<0 for p in pnls)
        gp=sum(p for p in pnls if p>0); gl=abs(sum(p for p in pnls if p<0))
        running=peak=0.0; max_dd=0.0
        equity=model.starting_equity_usdt; eq_peak=equity; max_dd_pct=0.0
        for item in closed:
            running += item["net_pnl"]; peak=max(peak,running)
            dd=running-peak; max_dd=min(max_dd,dd)
            equity += item["net_pnl"]; eq_peak=max(eq_peak,equity)
            dd_pct=(equity/eq_peak-1.0)*100.0 if eq_peak else 0.0
            max_dd_pct=min(max_dd_pct,dd_pct)
            curves.append({**{k:item[k] for k in ("strategy","symbol","id","exit_time","unit")},
                "gross_pnl":item["gross_pnl"],"costs":item["total_cost"],"net_pnl":item["net_pnl"],
                "equity":equity,"peak_equity":eq_peak,"drawdown_usdt":equity-eq_peak,
                "drawdown_pct":dd_pct})
        summaries.append({
            "strategy":key[0],"symbol":key[1],"interval":key[2],"trades":len(items),
            "closed":len(closed),"open":len(items)-len(closed),"wins":wins,"losses":losses,
            "win_rate":wins/len(closed)*100 if closed else 0.0,
            "gross_pnl":gross,"estimated_costs":costs,"net_pnl":net,
            "profit_factor":gp/gl if gl else (float("inf") if gp else None),
            "avg_net":net/len(closed) if closed else 0.0,
            "max_drawdown":abs(max_dd),"max_drawdown_pct":abs(max_dd_pct),
            "unit":"USDT" if key[0]=="TIC" else "USDT (nominal estimado)",
            "starting_equity":model.starting_equity_usdt,
            "ending_equity":model.starting_equity_usdt+net,
        })
    return rows,summaries,curves
