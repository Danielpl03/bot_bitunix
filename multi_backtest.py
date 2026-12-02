"""Motor de backtesting multi-activo para TIC y TTR."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Callable, Iterable
import math

@dataclass
class SymbolResult:
    strategy: str; symbol: str; interval: str; candles: int
    first_time: int | None; last_time: int | None
    total: int; closed: int; open: int; wins: int; losses: int
    win_rate_pct: float; net_pnl_usdt: float; profit_factor: float | None
    avg_pnl_usdt: float; max_drawdown_pct: float; trades: list

def _max_dd(values):
    peak=None; worst=0.0
    for value in values:
        peak=value if peak is None else max(peak,value)
        if peak and peak>0: worst=min(worst,(value/peak-1)*100)
    return abs(worst)

def _clean_klines(klines):
    if not klines: raise ValueError("No hay velas para procesar.")
    rows=sorted(klines,key=lambda x:int(x['time'])); clean=[]; seen=set()
    for row in rows:
        ts=int(row['time'])
        if ts in seen: continue
        seen.add(ts)
        for key in ('open','high','low','close','time'):
            if key not in row or not math.isfinite(float(row[key])): raise ValueError(f"Vela inválida en {key}.")
        clean.append(row)
    return clean

def run_symbol(strategy, symbol, interval, klines, *, signal_start=None, signal_end=None,
               tic_params=None, ttr_params=None, ttr_nominal_usdt=2.0):
    rows=_clean_klines(klines)
    if len(rows)<10: raise ValueError(f"{symbol}: solo {len(rows)} velas; se requieren al menos 10.")
    o=[float(x['open']) for x in rows]; h=[float(x['high']) for x in rows]
    l=[float(x['low']) for x in rows]; c=[float(x['close']) for x in rows]; ts=[int(x['time']) for x in rows]
    strategy=strategy.lower()
    if strategy=='tic':
        from strategies.trend_impulse_channels.engine import run_backtest
        native,_=run_backtest(o,h,l,c,ts,**(tic_params or {}))
        if signal_start is not None: native=[t for t in native if signal_start<=int(t.signal_time)<=int(signal_end)]
        trades=[asdict(t) for t in native]; closed=[t for t in native if t.outcome!='OPEN']
        pnls=[float(t.pnl_usdt) for t in closed]
        net_all=sum(float(t.pnl_usdt) for t in native)  # incluye parciales ya realizados en posiciones aún abiertas
        eq=100.0; curve=[]
        for t in sorted(closed,key=lambda x:int(x.exit_time or x.entry_time)):
            eq+=float(t.pnl_usdt); curve.append(eq)
        total=len(native); opened=sum(t.outcome=='OPEN' for t in native)
    elif strategy=='ttr':
        from backtest_trend_trader_remastered import run_backtest
        if ttr_nominal_usdt<=0: raise ValueError('El nominal TTR debe ser mayor que cero.')
        result=run_backtest(c,h,l,o,ts,**(ttr_params or {})); native=result['trades']
        if signal_start is not None: native=[t for t in native if signal_start<=int(t.get('entry_time') or 0)<=int(signal_end)]
        trades=native; closed=[t for t in native if t.get('pnl_pct') is not None]
        pnls=[float(t.get('pnl_pct') or 0)*ttr_nominal_usdt/100 for t in closed]
        eq=100.0; curve=[]
        for t in sorted(closed,key=lambda x:int(x.get('exit_time') or x.get('entry_time') or 0)):
            eq*=max(0.0,1+float(t.get('pnl_pct') or 0)/100); curve.append(eq)
        total=len(native); opened=sum(t.get('pnl_pct') is None for t in native)
    else: raise ValueError('Estrategia no compatible. Usa tic o ttr.')
    wins=sum(x>0 for x in pnls); losses=sum(x<0 for x in pnls)
    gw=sum(x for x in pnls if x>0); gl=abs(sum(x for x in pnls if x<0)); net=net_all if strategy=='tic' else sum(pnls)
    return SymbolResult(strategy,symbol,interval,len(rows),ts[0],ts[-1],total,len(closed),opened,wins,losses,
        wins/len(closed)*100 if closed else 0.0,net,gw/gl if gl else (None if not gw else float('inf')),
        net/len(closed) if closed else 0.0,_max_dd(curve),trades)

def run_multi_backtest(strategy: str, symbols: Iterable[str], interval: str,
                       candle_loader: Callable[[str], tuple[list[dict],int|None,int|None]], *,
                       tic_params=None, ttr_params=None, ttr_nominal_usdt=2.0):
    normalized=[]
    for raw in symbols:
        symbol=str(raw).strip().upper()
        if symbol and symbol not in normalized: normalized.append(symbol)
    if not normalized: raise ValueError('Indica al menos un símbolo.')
    results=[]; errors=[]
    for symbol in normalized:
        try:
            klines,start,end=candle_loader(symbol)
            results.append(run_symbol(strategy,symbol,interval,klines,signal_start=start,signal_end=end,
                tic_params=tic_params,ttr_params=ttr_params,ttr_nominal_usdt=ttr_nominal_usdt))
        except Exception as exc: errors.append({'symbol':symbol,'error':str(exc)})
    if not results: raise RuntimeError('No se pudo completar ningún símbolo: '+'; '.join(f"{x['symbol']}: {x['error']}" for x in errors))
    all_pnls=[]
    for x in results:
        for t in x.trades:
            if x.strategy=='tic':
                if t.get('outcome')!='OPEN': all_pnls.append(float(t.get('pnl_usdt') or 0))
            elif t.get('pnl_pct') is not None: all_pnls.append(float(t.get('pnl_pct') or 0)*ttr_nominal_usdt/100)
    gw=sum(p for p in all_pnls if p>0); gl=abs(sum(p for p in all_pnls if p<0)); closed=sum(x.closed for x in results)
    return {'strategy':strategy.lower(),'interval':interval,'symbols':normalized,'results':results,'errors':errors,
      'summary':{'symbols_ok':len(results),'symbols_failed':len(errors),'total':sum(x.total for x in results),
       'closed':closed,'open':sum(x.open for x in results),'wins':sum(x.wins for x in results),'losses':sum(x.losses for x in results),
       'win_rate_pct':sum(x.wins for x in results)/closed*100 if closed else 0.0,'net_pnl_usdt':sum(x.net_pnl_usdt for x in results),
       'profit_factor':gw/gl if gl else (None if not gw else float('inf')),'avg_pnl_usdt':sum(x.net_pnl_usdt for x in results)/closed if closed else 0.0,
       'nominal_ttr_usdt_per_trade':ttr_nominal_usdt if strategy.lower()=='ttr' else None},
      'assumptions':{'portfolio_mode':'ledgers independientes por símbolo','capital_referencia_por_simbolo':100.0,
       'ttr_nominal_usdt_por_operacion':ttr_nominal_usdt if strategy.lower()=='ttr' else None,
       'warning':'No modela margen compartido, liquidaciones, financiación real ni concurrencia de posiciones entre símbolos.'}}

def build_multi_workbook(report):
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Font,PatternFill
    from openpyxl.utils import get_column_letter
    wb=Workbook(); ws=wb.active; ws.title='Resumen'; dark=PatternFill('solid',fgColor='1F2937'); white=Font(bold=True,color='FFFFFF'); bold=Font(bold=True)
    ws['A1']=f"Backtest multi-activo {report['strategy'].upper()} · {report['interval']}"; ws['A1'].font=Font(bold=True,size=14)
    for r,(k,v) in enumerate(report['summary'].items(),3): ws.cell(r,1,k).font=bold; ws.cell(r,2,v)
    headers=['Símbolo','Velas','Operaciones','Cerradas','Abiertas','Win rate %','PnL neto USDT','PF','Promedio USDT','DD %']
    for j,h in enumerate(headers,4): ws.cell(3,j,h).fill=dark; ws.cell(3,j).font=white
    for i,x in enumerate(report['results'],4):
        vals=[x.symbol,x.candles,x.total,x.closed,x.open,x.win_rate_pct,x.net_pnl_usdt,x.profit_factor,x.avg_pnl_usdt,x.max_drawdown_pct]
        for j,v in enumerate(vals,4): ws.cell(i,j,v)
    for col in range(1,14): ws.column_dimensions[get_column_letter(col)].width=21
    op=wb.create_sheet('Operaciones'); headers=['Estrategia','Símbolo','Entrada UTC','Salida UTC','Lado','Entrada','Salida','Motivo','PnL nativo','PnL USDT estimado','Estado']
    for j,h in enumerate(headers,1): op.cell(1,j,h).fill=dark; op.cell(1,j).font=white
    rr=2
    for x in report['results']:
        for t in x.trades:
            if x.strategy=='tic':
                entry=t.get('entry_time'); exit_=t.get('exit_time'); side=t.get('side'); ep=t.get('entry'); xp=t.get('exit_price'); native=t.get('pnl_usdt'); pnl=native; status=t.get('outcome')
            else:
                entry=t.get('entry_time'); exit_=t.get('exit_time'); side=t.get('side'); ep=t.get('entry_price'); xp=t.get('exit_price'); native=t.get('pnl_pct'); pnl=float(native or 0)*report['summary']['nominal_ttr_usdt_per_trade']/100 if native is not None else None; status=t.get('exit_reason') or ('OPEN' if native is None else 'CLOSED')
            dt=lambda v: datetime.fromtimestamp(int(v)/1000,timezone.utc).replace(tzinfo=None) if v else None
            vals=[x.strategy,x.symbol,dt(entry),dt(exit_),side,ep,xp,status,native,pnl,status]
            for j,v in enumerate(vals,1): op.cell(rr,j,v)
            op.cell(rr,3).number_format=op.cell(rr,4).number_format='yyyy-mm-dd hh:mm'; rr+=1
    op.freeze_panes='A2'; op.auto_filter.ref=op.dimensions
    for j in range(1,len(headers)+1): op.column_dimensions[get_column_letter(j)].width=22
    er=wb.create_sheet('Errores'); er.append(['Símbolo','Error'])
    for c in er[1]: c.fill=dark;c.font=white
    for e in report['errors']: er.append([e['symbol'],e['error']])
    er.column_dimensions['A'].width=20; er.column_dimensions['B'].width=100
    ass=wb.create_sheet('Supuestos'); ass.append(['Parámetro','Valor'])
    for c in ass[1]: c.fill=dark;c.font=white
    for k,v in report['assumptions'].items(): ass.append([k,str(v)])
    ass.column_dimensions['A'].width=40;ass.column_dimensions['B'].width=110
    out=BytesIO(); wb.save(out); out.seek(0); return out
