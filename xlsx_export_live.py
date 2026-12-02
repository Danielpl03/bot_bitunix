"""Excel export for TIC and TTR live trading ledgers."""
from __future__ import annotations
import json
from datetime import datetime, timezone
from io import BytesIO
from collections import defaultdict
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

DARK=PatternFill("solid",fgColor="1F2937")
WHITE=Font(bold=True,color="FFFFFF")
TITLE=Font(bold=True,size=14)

def _dt(ms):
    try: return datetime.fromtimestamp(int(ms)/1000,timezone.utc).replace(tzinfo=None) if ms is not None else None
    except (TypeError,ValueError,OverflowError): return None

def _json(v):
    if isinstance(v,dict): return v
    try: return json.loads(v or "{}")
    except (TypeError,ValueError): return {}

def _header(ws,headers):
    for i,h in enumerate(headers,1):
        c=ws.cell(1,i,h); c.fill=DARK; c.font=WHITE
    ws.freeze_panes="A2"

def _widths(ws):
    for col in range(1,ws.max_column+1):
        vals=[str(ws.cell(r,col).value or "") for r in range(1,min(ws.max_row,150)+1)]
        ws.column_dimensions[get_column_letter(col)].width=max(14,min(44,max((len(v) for v in vals),default=14)+2))

def build_live_workbook(tic_trades,ttr_trades,tic_events=(),ttr_events=(),tic_configs=(),ttr_configs=()):
    wb=Workbook()
    ws=wb.active; ws.title="Resumen"
    ws["A1"]="Resultados registrados — TIC / TTR Live"; ws["A1"].font=TITLE; ws.merge_cells("A1:F1")
    ws["A2"]="Origen: registros persistidos por los supervisores Live. Fechas en UTC."
    ws["A3"]="TIC informa PnL en USDT; TTR informa PnL porcentual. No sumar unidades distintas."
    ws["A4"]="Solo se contabiliza PnL realizado de operaciones cerradas; abiertas se muestran aparte."
    ws["A5"]="PnL Live bruto: no descuenta comisiones, slippage ni funding; posiciones abiertas sin mark-to-market."
    headers=["Estrategia","Símbolo","Temporalidad","Operaciones","Cerradas","Abiertas","Ganadoras","Perdedoras","Acierto %","PnL realizado bruto","Unidad","Profit factor","PnL medio","Máx. drawdown"]
    for i,h in enumerate(headers,1): c=ws.cell(7,i,h); c.fill=DARK; c.font=WHITE
    groups=defaultdict(list)
    for t in tic_trades: groups[("TIC",t.get("symbol"),t.get("interval"))].append(t)
    for t in ttr_trades: groups[("TTR",t.get("symbol"),"15m")].append(t)
    for r,(key,items) in enumerate(sorted(groups.items()),8):
        strategy,symbol,tf=key
        closed=[x for x in items if str(x.get("status","")).upper()=="CLOSED"]
        opened=[x for x in items if str(x.get("status","")).upper()=="OPEN"]
        unit="USDT" if strategy=="TIC" else "%"
        value_key="pnl_usdt" if strategy=="TIC" else "realized_pnl_pct"
        closed_pnls=[float(x.get(value_key) or 0) for x in closed]
        # Open positions may already have realized partial exits; include that
        # realized component in PnL, but never classify an open position as win/loss.
        realized_values=[float(x.get(value_key) or 0) for x in items]
        wins=[x for x in closed_pnls if x>0]; losses=[x for x in closed_pnls if x<0]
        gp=sum(x for x in realized_values if x>0); gl=abs(sum(x for x in realized_values if x<0))
        running=peak=0.0; max_dd=0.0
        for value in closed_pnls:
            running += value
            peak=max(peak,running)
            max_dd=min(max_dd,running-peak)
        vals=[strategy,symbol,tf,len(items),len(closed),len(opened),len(wins),len(losses),
              len(wins)/len(closed)*100 if closed else 0,sum(realized_values),unit,gp/gl if gl else ("∞" if gp else None),
              sum(closed_pnls)/len(closed_pnls) if closed_pnls else 0,abs(max_dd)]
        for c,v in enumerate(vals,1): ws.cell(r,c,v)
        ws.cell(r,9).number_format="0.00"
        for c in (10,13,14): ws.cell(r,c).number_format="0.000000"
    if not groups: ws.cell(8,1,"No hay operaciones TIC/TTR registradas.")

    op=wb.create_sheet("Operaciones")
    _header(op,["Estrategia","ID","Símbolo","Temporalidad","Estado","Lado","Entrada UTC","Precio entrada","Salida UTC","Precio salida","Motivo salida","PnL USDT TIC","PnL % TTR","Stop actual","Cantidad inicial","Cantidad restante","TP1 UTC","TP1 precio","TP2 UTC","TP2 precio","Payload"])
    data=[]
    for t in tic_trades:
        payload=_json(t.get("payload"))
        data.append(["TIC",t.get("id"),t.get("symbol"),t.get("interval"),t.get("status"),t.get("side"),
          _dt(t.get("entry_time")),t.get("entry_price"),_dt(t.get("exit_time")),t.get("exit_price"),payload.get("exit_reason"),
          t.get("pnl_usdt"),None,t.get("stop_price"),t.get("quantity"),t.get("remaining_qty"),
          _dt(t.get("tp1_time")) if t.get("tp1_time") else None,t.get("tp1_price"),
          _dt(t.get("tp2_time")) if t.get("tp2_time") else None,t.get("tp2_price"),json.dumps(payload,ensure_ascii=False,default=str)])
    for t in ttr_trades:
        payload=_json(t.get("payload"))
        data.append(["TTR",t.get("id"),t.get("symbol"),"15m",t.get("status"),t.get("side"),
          _dt(t.get("entry_time")),t.get("entry_price"),_dt(t.get("exit_time")),t.get("exit_price"),t.get("exit_reason"),
          None,t.get("realized_pnl_pct"),t.get("stop_price"),100,t.get("remaining_pct"),None,None,None,None,
          json.dumps(payload,ensure_ascii=False,default=str)])
    data.sort(key=lambda x:(x[6] or datetime.min,x[0],x[1] or 0))
    for r,row in enumerate(data,2):
        for c,v in enumerate(row,1): op.cell(r,c,v)
        for c in (7,9,17,19): op.cell(r,c).number_format="yyyy-mm-dd hh:mm:ss"
        for c in (8,10,12,13,14,15,16,18,20): op.cell(r,c).number_format="0.00000000"
    _widths(op)

    ev=wb.create_sheet("Eventos")
    _header(ev,["Estrategia","ID","Símbolo","Temporalidad","Fecha UTC","Evento","Lado","Precio","Detalle"])
    events=[]
    for e in tic_events:
        events.append(["TIC",e.get("id"),e.get("symbol"),e.get("interval"),_dt(e.get("event_time")),e.get("event_type"),e.get("side"),e.get("price"),json.dumps(_json(e.get("payload")),ensure_ascii=False,default=str)])
    for e in ttr_events:
        events.append(["TTR",e.get("id"),e.get("symbol"),"15m",_dt(e.get("event_time")),e.get("event_type"),e.get("side"),e.get("price"),json.dumps(_json(e.get("payload")),ensure_ascii=False,default=str)])
    events.sort(key=lambda x:x[4] or datetime.min)
    for r,row in enumerate(events,2):
        for c,v in enumerate(row,1): ev.cell(r,c,v)
        ev.cell(r,5).number_format="yyyy-mm-dd hh:mm:ss"
    _widths(ev)

    cfg=wb.create_sheet("Configuración")
    _header(cfg,["Estrategia","Símbolo","Temporalidad","Activo","Parámetros JSON","Última vela UTC","Actualizado UTC"])
    for c in tic_configs:
        cfg.append(["TIC",c.get("symbol"),c.get("interval"),bool(c.get("enabled")),json.dumps(_json(c.get("config")),ensure_ascii=False,default=str),_dt(c.get("last_bar_time")),_dt(c.get("updated_at"))])
    for c in ttr_configs:
        cfg.append(["TTR",c.get("symbol"),"15m",bool(c.get("enabled")),json.dumps(_json(c.get("config")),ensure_ascii=False,default=str),_dt(c.get("last_bar_time")),_dt(c.get("updated_at"))])
    for r in range(2,cfg.max_row+1):
        cfg.cell(r,6).number_format=cfg.cell(r,7).number_format="yyyy-mm-dd hh:mm:ss"
    _widths(cfg)
    curve=wb.create_sheet("Curva por símbolo")
    _header(curve,["Estrategia","Símbolo","ID operación","Salida UTC","PnL operación","Unidad","PnL acumulado / equity","Máximo previo","Drawdown"])
    curve_rows=[]
    for t in tic_trades:
        if str(t.get("status","")).upper()=="CLOSED":
            curve_rows.append(("TIC",t.get("symbol"),t.get("id"),t.get("exit_time") or t.get("entry_time"),float(t.get("pnl_usdt") or 0),"USDT"))
    for t in ttr_trades:
        if str(t.get("status","")).upper()=="CLOSED":
            curve_rows.append(("TTR",t.get("symbol"),t.get("id"),t.get("exit_time") or t.get("entry_time"),float(t.get("realized_pnl_pct") or 0),"%"))
    curve_rows.sort(key=lambda x:(x[0],x[1] or "",x[3] or 0,x[2] or 0))
    state={}
    for r,item in enumerate(curve_rows,2):
        strategy,symbol,tid,ts,pnl,unit=item; key=(strategy,symbol)
        if key not in state: state[key]={"cum":0.0,"peak":0.0,"equity":100.0,"eq_peak":100.0}
        st=state[key]
        if strategy=="TIC":
            st["cum"]+=pnl; st["peak"]=max(st["peak"],st["cum"])
            current,peak=st["cum"],st["peak"]
        else:
            st["equity"]*=max(0.0,1.0+pnl/100.0); st["eq_peak"]=max(st["eq_peak"],st["equity"])
            current,peak=st["equity"],st["eq_peak"]
        dd=current-peak
        vals=[strategy,symbol,tid,_dt(ts),pnl,unit,current,peak,dd]
        for c,v in enumerate(vals,1): curve.cell(r,c,v)
        curve.cell(r,4).number_format="yyyy-mm-dd hh:mm:ss"
        for c in (5,7,8,9): curve.cell(r,c).number_format="0.000000"
    _widths(curve); curve.auto_filter.ref=curve.dimensions
    for sheet in wb.worksheets: sheet.sheet_view.showGridLines=False
    out=BytesIO(); wb.save(out); out.seek(0); return out
