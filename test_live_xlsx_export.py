import unittest
from openpyxl import load_workbook
from io import BytesIO
from xlsx_export_live import build_live_workbook

class LiveExportTests(unittest.TestCase):
    def test_workbook_contains_ledgers_metrics_and_curve(self):
        tic=[{"id":1,"symbol":"BTCUSDT","interval":"1h","side":"LONG","entry_time":1000,
              "entry_price":100,"exit_time":2000,"exit_price":110,"status":"CLOSED",
              "pnl_usdt":5.0,"quantity":1,"remaining_qty":0,"payload":"{}"}]
        ttr=[{"id":2,"symbol":"ETHUSDT","side":"buy","entry_time":1000,"entry_price":100,
              "exit_time":3000,"exit_price":105,"status":"CLOSED","realized_pnl_pct":5.0,
              "remaining_pct":0,"payload":"{}"}]
        wb=load_workbook(build_live_workbook(tic,ttr))
        self.assertEqual(set(wb.sheetnames),{"Resumen","Operaciones","Eventos","Configuración","Curva por símbolo"})
        self.assertEqual(wb["Resumen"]["A8"].value,"TIC")
        self.assertEqual(wb["Resumen"]["J8"].value,5.0)
        self.assertEqual(wb["Operaciones"]["A2"].value,"TIC")
        self.assertEqual(wb["Operaciones"]["A3"].value,"TTR")
        self.assertEqual(wb["Curva por símbolo"]["G2"].value,5.0)
        self.assertEqual(wb["Curva por símbolo"]["G3"].value,105.0)

    def test_open_trade_partial_realized_pnl_is_in_summary(self):
        tic=[{"id":3,"symbol":"SOLUSDT","interval":"1h","side":"LONG","entry_time":1000,
              "entry_price":100,"status":"OPEN","pnl_usdt":2.5,"quantity":1,"remaining_qty":0.5,"payload":"{}"}]
        wb=load_workbook(build_live_workbook(tic,[]))
        self.assertEqual(wb["Resumen"]["F8"].value,1)
        self.assertEqual(wb["Resumen"]["J8"].value,2.5)
        self.assertEqual(wb["Operaciones"]["E2"].value,"OPEN")

if __name__=="__main__": unittest.main()
