"""Excel report for estimated net performance of TIC/TTR Live."""
from __future__ import annotations
from datetime import datetime, timezone
import time
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from live_analysis import CostModel, analyze_ledgers

DARK=PatternFill("solid",fgColor="1F2937")
BLUE=PatternFill("solid",fgColor="DCE6F1")
WHITE=Font(bold=True,color="FFFFFF")
TITLE=Font(bold=True,size=15,color="1F2937")
NOTE=Font(italic=True,color="666666")
def _dt(ms):
    try:return datetime.fromtimestamp(int(ms)/1000,timezone.utc).replace(tzinfo=None) if ms is not None else None
    except (TypeError,ValueError,OverflowError):return None
def _head(ws,headers):
    ws.append(headers)
    for c in ws[1]:
        c.fill=DARK;c.font=WHITE;c.alignment=Alignment(wrap_text=True)
    ws.freeze_panes="A2";ws.auto_filter.ref=ws.dimensions
def _width(ws):
    for col in range(1,ws.max_column+1):
        vals=[str(ws.cell(r,col).value or "") for r in range(1,min(ws.max_row,250)+1)]
        ws.column_dimensions[get_column_letter(col)].width=max(13,min(42,max((len(v) for v in vals),default=13)+2))
def build_analysis_workbook(tic_trades,ttr_trades,model:CostModel,tic_events=(),ttr_events=(),tic_configs=(),ttr_configs=()):
    rows,summaries,curves=analyze_ledgers(tic_trades,ttr_trades,model,now_ms=int(time.time()*1000))
    wb=Workbook(); dash=wb.active;dash.title="Dashboard"
    dash["A1"]="Análisis de rentabilidad neta estimada — TIC / TTR";dash["A1"].font=TITLE
    dash["A2"]="Generado UTC: "+datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    dash["A3"]="Los costes son estimaciones configurables; no son liquidaciones confirmadas del exchange."
    dash["A4"]="TTR se convierte a USDT con el nominal supuesto por operación. TIC usa cantidades registradas."
    dash["A5"]="Operaciones abiertas: no se incluye PnL flotante ni se mezclan con operaciones cerradas."
    dash["A6"]="Rendimiento por símbolo aislado; no modela exposición simultánea ni correlación de cartera."
    headers=["Estrategia","Símbolo","TF","Operaciones","Cerradas","Abiertas","Ganadoras","Perdedoras","Acierto %","PnL bruto USDT*","Costes estimados","PnL neto USDT*","PF neto","PnL medio neto","DD máximo USDT","DD máximo %","Capital inicial","Capital final"]
    _head(dash,headers)
    for x in summaries:
        dash.append([x["strategy"],x["symbol"],x["interval"],x["trades"],x["closed"],x["open"],x["wins"],x["losses"],x["win_rate"],x["gross_pnl"],x["estimated_costs"],x["net_pnl"],x["profit_factor"],x["avg_net"],x["max_drawdown"],x["max_drawdown_pct"],x["starting_equity"],x["ending_equity"]])
    for r in range(2,dash.max_row+1):
        for c in (9,16):dash.cell(r,c).number_format="0.00"
        for c in range(10,16):
            if c!=13:dash.cell(r,c).number_format="0.0000"
        if dash.cell(r,13).value==float("inf"):dash.cell(r,13).value="∞"
    dash["A"+str(dash.max_row+2)]="* TTR: conversión a USDT basada en el nominal asumido; no es un importe real de exchange."
    dash.cell(dash.max_row,1).font=NOTE

    op=wb.create_sheet("Operaciones netas")
    _head(op,["Estrategia","ID","Símbolo","TF","Estado","Lado","Entrada UTC","Salida UTC","Precio entrada","Precio salida","Horas","PnL bruto USDT*","Comisión estimada","Slippage estimado","Funding estimado","Coste total","PnL neto USDT*","Unidad/base","Motivo salida"])
    for x in rows:
        op.append([x["strategy"],x["id"],x["symbol"],x["interval"],x["status"],x["side"],_dt(x["entry_time"]),_dt(x["exit_time"]),x["entry_price"],x["exit_price"],x["holding_hours"],x["gross_pnl"],x["fee"],x["slippage"],x["funding"],x["total_cost"],x["net_pnl"],x["unit"],x["exit_reason"]])
    for r in range(2,op.max_row+1):
        for c in (7,8):op.cell(r,c).number_format="yyyy-mm-dd hh:mm:ss"
        for c in range(9,18):op.cell(r,c).number_format="0.000000"
    _width(op)

    comp=wb.create_sheet("Comparativa")
    _head(comp,["Símbolo","Estrategia","PnL neto USDT*","Costes estimados","Capital inicial","Retorno sobre capital %","Profit Factor neto","Acierto %","DD máximo %"])
    for x in summaries:
        comp.append([x["symbol"],x["strategy"],x["net_pnl"],x["estimated_costs"],x["starting_equity"],x["net_pnl"]/x["starting_equity"]*100 if x["starting_equity"] else 0,x["profit_factor"] if x["profit_factor"]!=float("inf") else "∞",x["win_rate"],x["max_drawdown_pct"]])
    for r in range(2,comp.max_row+1):
        for c in (6,8,9):comp.cell(r,c).number_format="0.00"
        for c in (3,4,5):comp.cell(r,c).number_format="0.0000"
    _width(comp)

    curve=wb.create_sheet("Curva de capital")
    _head(curve,["Estrategia","Símbolo","ID operación","Salida UTC","PnL bruto USDT*","Costes","PnL neto","Equity","Máximo equity","DD USDT","DD %"])
    for x in curves:
        curve.append([x["strategy"],x["symbol"],x["id"],_dt(x["exit_time"]),x["gross_pnl"],x["costs"],x["net_pnl"],x["equity"],x["peak_equity"],x["drawdown_usdt"],x["drawdown_pct"]])
    for r in range(2,curve.max_row+1):
        curve.cell(r,4).number_format="yyyy-mm-dd hh:mm:ss"
        for c in range(5,12):curve.cell(r,c).number_format="0.000000"
    _width(curve)

    assumptions=wb.create_sheet("Supuestos")
    _head(assumptions,["Parámetro","Valor","Unidad","Alcance / advertencia"])
    for row in [
        ("Nominal TTR por operación",model.ttr_notional_usdt,"USDT","Necesario porque el ledger TTR guarda retorno porcentual, no tamaño ejecutado."),
        ("Comisión por lado",model.fee_bps_per_side,"bps","Se aplica a nominal de entrada y salida."),
        ("Slippage por lado",model.slippage_bps_per_side,"bps","Estimación simétrica; no sustituye fills reales."),
        ("Funding por cada 8 horas",model.funding_bps_per_8h,"bps","Se carga como coste conservador absoluto; no modela funding recibido."),
        ("Capital inicial por curva",model.starting_equity_usdt,"USDT","Cada símbolo/estrategia inicia su curva por separado."),
        ("TIC tamaño", "quantity registrada","", "Entrada y salidas parciales estimadas con TP1 y salida final."),
        ("TTR tamaño", "nominal fijo configurable","", "Los resultados TTR se convierten a USDT con el nominal indicado."),
        ("Posiciones abiertas","Excluidas del net PnL","", "Sin mark price fiable no se inventa PnL flotante."),
        ("Modo de ejecución","Según configuración / ledger","", "La hoja Configuración conserva paper_only y demás parámetros si existen."),
    ]:assumptions.append(list(row))
    _width(assumptions)

    quality=wb.create_sheet("Limitaciones")
    _head(quality,["Tema","Tratamiento del informe"])
    notes=[
        ("Ejecuciones reales","TIC y TTR Live registran operaciones simuladas/paper; estos módulos no envían órdenes al exchange. No son resultados de fills reales."),
        ("Comisiones","Estimadas por bps; no se consultan tiers ni comisiones reales de la cuenta."),
        ("Slippage","Estimado por bps; no hay bid/ask ni precio de fill almacenado en todos los trades."),
        ("Funding","Se estima con tasa absoluta configurada por cada 8h y duración; el funding real depende de tasa, lado y timestamps."),
        ("TTR tamaño","El ledger TTR no almacena cantidad/nominal real. El valor TTR es una simulación con nominal configurable."),
        ("Regímenes de mercado","No se asigna tendencia/lateralidad/volatilidad porque el ledger no contiene OHLC histórico completo vinculado a cada trade."),
        ("Cartera conjunta","No se modelan simultaneidad, margen compartido, liquidaciones, correlación ni límites de exposición."),
        ("Operaciones abiertas","No se marca a mercado; se muestran en operaciones con costes de entrada estimados y no se incluyen en resumen de PnL cerrado."),
        ("Rentabilidad compuesta","Curva ilustrativa por símbolo con PnL neto secuencial y capital inicial configurado; no replica sizing dinámico del bot."),
    ]
    for x in notes:quality.append(list(x))
    _width(quality)

    ev=wb.create_sheet("Eventos")
    _head(ev,["Estrategia","ID","Símbolo","Fecha UTC","Evento","Lado","Precio","Payload"])
    for strategy,events in (("TIC",tic_events),("TTR",ttr_events)):
        for e in events:
            ev.append([strategy,e.get("id"),e.get("symbol"),_dt(e.get("event_time")),e.get("event_type"),e.get("side"),e.get("price"),str(e.get("payload") or "")])
    for r in range(2,ev.max_row+1):ev.cell(r,4).number_format="yyyy-mm-dd hh:mm:ss"
    _width(ev)

    cfg=wb.create_sheet("Configuración")
    _head(cfg,["Estrategia","Símbolo","TF","Activo","Configuración JSON"])
    import json
    for strategy,configs in (("TIC",tic_configs),("TTR",ttr_configs)):
        for c in configs:
            cfg.append([strategy,c.get("symbol"),c.get("interval") or "15m",bool(c.get("enabled")),json.dumps(c.get("config") or "{}",ensure_ascii=False,default=str)])
    _width(cfg)
    for sheet in wb.worksheets:
        sheet.sheet_view.showGridLines=False
        sheet.row_dimensions[1].height=30
    out=BytesIO();wb.save(out);out.seek(0);return out
