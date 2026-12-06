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
    candles_in_period: int = 0
    warmup_candles: int = 0
    signals_before_filter: int = 0
    signals_in_period: int = 0
    signals_outside_period: int = 0
    indicator_ready_candles: int = 0
    long_breakout_candidates: int = 0
    short_breakout_candidates: int = 0
    diagnostic: str = ""
    expected_period_candles: int = 0
    period_coverage_pct: float = 0.0

def _max_dd(values):
    peak=None; worst=0.0
    for value in values:
        peak=value if peak is None else max(peak,value)
        if peak and peak>0: worst=min(worst,(value/peak-1)*100)
    return abs(worst)

def _to_ms(value):
    value=int(value)
    return value*1000 if 0 < abs(value) < 100_000_000_000 else value

def _clean_klines(klines):
    if not klines: raise ValueError("No hay velas para procesar.")
    rows=[]
    for original in klines:
        row=dict(original); row['time']=_to_ms(row['time']); rows.append(row)
    rows=sorted(rows,key=lambda x:int(x['time'])); clean=[]; seen=set()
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
    l=[float(x['low']) for x in rows]; c=[float(x['close']) for x in rows]
    ts=[int(x['time']) for x in rows]
    if signal_start is not None: signal_start=_to_ms(signal_start)
    if signal_end is not None: signal_end=_to_ms(signal_end)
    indexes=[i for i,t in enumerate(ts) if signal_start is None or signal_start<=t<=signal_end]
    candles_in_period=len(indexes); warmup=min(indexes) if indexes else 0
    interval_ms={'1m':60000,'5m':300000,'15m':900000,'30m':1800000,'1h':3600000,'2h':7200000,'4h':14400000,'6h':21600000,'8h':28800000,'12h':43200000,'1d':86400000,'3d':259200000,'1w':604800000}.get(interval)
    expected_period_candles=(max(0,(signal_end-signal_start)//interval_ms+1)
        if signal_start is not None and signal_end is not None and interval_ms else candles_in_period)
    coverage_pct=(candles_in_period/expected_period_candles*100 if expected_period_candles else 100.0)
    strategy=strategy.lower(); long_candidates=short_candidates=ready=0
    if strategy=='tic':
        from strategies.trend_impulse_channels.engine import run_backtest
        params=dict(tic_params or {})
        native,ind=run_backtest(o,h,l,c,ts,**params)
        upper_series=ind.get('upper',[]); lower_series=ind.get('lower',[]); bars_series=ind.get('bars_in_trend',[])
        ready=sum(v is not None for v in upper_series)
        sl=int(params.get('sl_candles',2))
        for i in range(1,len(rows)):
            up=upper_series[i] if i<len(upper_series) else None; low=lower_series[i] if i<len(lower_series) else None
            if up is None or low is None or (i<len(bars_series) and int(bars_series[i] or 0)==1) or i<sl-1: continue
            if h[i]>float(up) and c[i]>o[i] and c[i]>min(l[i-sl+1:i+1]): long_candidates+=1
            elif l[i]<float(low) and c[i]<o[i] and max(h[i-sl+1:i+1])>c[i]: short_candidates+=1
        raw_count=len(native)
        filtered=[t for t in native if signal_start is None or signal_start<=_to_ms(t.signal_time)<=signal_end]
        outside=raw_count-len(filtered); trades=[asdict(t) for t in filtered]
        closed=[t for t in filtered if t.outcome!='OPEN']; pnls=[float(t.pnl_usdt) for t in closed]
        net=sum(float(t.pnl_usdt) for t in filtered); eq=100.0; curve=[]
        for t in sorted(closed,key=lambda x:int(x.exit_time or x.entry_time)):
            eq+=float(t.pnl_usdt); curve.append(eq)
        total=len(filtered); opened=sum(t.outcome=='OPEN' for t in filtered)
    elif strategy=='ttr':
        from backtest_trend_trader_remastered import run_backtest
        if ttr_nominal_usdt<=0: raise ValueError('El nominal TTR debe ser mayor que cero.')
        native=run_backtest(c,h,l,o,ts,**(ttr_params or {}))['trades']; raw_count=len(native)
        filtered=[t for t in native if signal_start is None or signal_start<=_to_ms(t.get('entry_time') or 0)<=signal_end]
        outside=raw_count-len(filtered); trades=filtered
        closed=[t for t in filtered if t.get('pnl_pct') is not None]
        pnls=[float(t.get('pnl_pct') or 0)*ttr_nominal_usdt/100 for t in closed]
        eq=100.0; curve=[]
        for t in sorted(closed,key=lambda x:_to_ms(x.get('exit_time') or x.get('entry_time') or 0)):
            eq*=max(0.0,1+float(t.get('pnl_pct') or 0)/100); curve.append(eq)
        total=len(filtered); opened=sum(t.get('pnl_pct') is None for t in filtered); ready=len(rows)
        long_candidates=sum(str(t.get('side','')).upper() in ('BUY','LONG') for t in native)
        short_candidates=sum(str(t.get('side','')).upper() in ('SELL','SHORT') for t in native)
    else: raise ValueError('Estrategia no compatible. Usa tic o ttr.')
    wins=sum(x>0 for x in pnls); gw=sum(x for x in pnls if x>0); gl=abs(sum(x for x in pnls if x<0))
    diagnostic="OK"
    if not candles_in_period:
        diagnostic="El histórico no contiene velas dentro del período solicitado: revisar cobertura y timestamps."
    elif expected_period_candles and coverage_pct < 90.0:
        diagnostic=f'Cobertura incompleta: {candles_in_period}/{expected_period_candles} velas esperadas ({coverage_pct:.1f}%).'
    elif strategy=='tic' and ready < int(params.get('indicator_params',{}).get('atr_period',200)):
        diagnostic="Calentamiento insuficiente: no hay suficientes velas ATR válidas."
    elif total==0 and outside:
        diagnostic="El motor generó operaciones, pero todas quedaron fuera del período."
    elif total==0 and strategy=='tic' and long_candidates+short_candidates==0:
        diagnostic="No se detectaron rupturas que cumplan las condiciones OHLC de TIC."
    elif total==0:
        diagnostic="No se generaron operaciones; revisar señales y parámetros."
    return SymbolResult(strategy,symbol,interval,len(rows),ts[0],ts[-1],total,len(closed),opened,
        wins,sum(x<0 for x in pnls),wins/len(closed)*100 if closed else 0.0,net,
        gw/gl if gl else (None if not gw else float('inf')),
        net/len(closed) if closed else 0.0,_max_dd(curve),trades,
        candles_in_period,warmup,raw_count,len(filtered),outside,ready,
        long_candidates,short_candidates,diagnostic,expected_period_candles,coverage_pct)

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
    dg=wb.create_sheet('Diagnóstico')
    dh=['Símbolo','Primera vela UTC','Última vela UTC','Velas descargadas','Velas período','Velas warmup','Operaciones antes filtro','Dentro período','Fuera período','Velas indicador listo','Candidatos LONG','Candidatos SHORT','Cobertura %','Diagnóstico']
    for j,hdr in enumerate(dh,1): dg.cell(1,j,hdr).fill=dark; dg.cell(1,j).font=white
    for i,x in enumerate(report['results'],2):
        vals=[x.symbol,datetime.fromtimestamp(x.first_time/1000,timezone.utc).replace(tzinfo=None),datetime.fromtimestamp(x.last_time/1000,timezone.utc).replace(tzinfo=None),x.candles,x.candles_in_period,x.warmup_candles,x.signals_before_filter,x.signals_in_period,x.signals_outside_period,x.indicator_ready_candles,x.long_breakout_candidates,x.short_breakout_candidates,x.period_coverage_pct,x.diagnostic]
        for j,v in enumerate(vals,1): dg.cell(i,j,v)
        dg.cell(i,2).number_format=dg.cell(i,3).number_format='yyyy-mm-dd hh:mm'
    dg.freeze_panes='A2'; dg.auto_filter.ref=dg.dimensions
    for j in range(1,len(dh)+1): dg.column_dimensions[get_column_letter(j)].width=24
    dg.column_dimensions['N'].width=85
    ass=wb.create_sheet('Supuestos'); ass.append(['Parámetro','Valor'])
    for c in ass[1]: c.fill=dark;c.font=white
    for k,v in report['assumptions'].items(): ass.append([k,str(v)])
    ass.column_dimensions['A'].width=40;ass.column_dimensions['B'].width=110
    out=BytesIO(); wb.save(out); out.seek(0); return out
