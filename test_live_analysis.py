import unittest
from openpyxl import load_workbook
from live_analysis import CostModel, analyze_trade, analyze_ledgers
from xlsx_export_analysis import build_analysis_workbook

class LiveAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.model=CostModel(ttr_notional_usdt=100,fee_bps_per_side=5,
            slippage_bps_per_side=2,funding_bps_per_8h=1,starting_equity_usdt=1000)

    def test_tic_costs_use_recorded_quantity_and_partial_exit(self):
        trade={"id":1,"symbol":"BTCUSDT","interval":"1h","side":"LONG",
            "entry_time":0,"entry_price":100,"exit_time":8*3600*1000,
            "exit_price":110,"status":"CLOSED","pnl_usdt":10,
            "quantity":2,"tp1_pct":50,"tp1_time":4*3600*1000,
            "tp1_price":105}
        row=analyze_trade("TIC",trade,self.model)
        # Entry 200 + TP1 105 + final 110 = 415 notional.
        self.assertAlmostEqual(row["fee"],0.2075)
        self.assertAlmostEqual(row["slippage"],0.083)
        self.assertAlmostEqual(row["funding"],0.02)
        self.assertAlmostEqual(row["net_pnl"],9.6895)

    def test_ttr_conversion_uses_assumed_notional(self):
        trade={"id":2,"symbol":"ETHUSDT","side":"buy","entry_time":0,
            "entry_price":100,"exit_time":3600000,"exit_price":105,
            "status":"CLOSED","realized_pnl_pct":5}
        row=analyze_trade("TTR",trade,self.model)
        self.assertAlmostEqual(row["gross_pnl"],5)
        self.assertAlmostEqual(row["fee"],0.1)
        self.assertAlmostEqual(row["slippage"],0.04)
        self.assertAlmostEqual(row["net_pnl"],4.85875)

    def test_open_ttr_charges_only_realized_exit_fraction(self):
        trade={"id":3,"symbol":"SOLUSDT","side":"buy","entry_time":0,
            "entry_price":100,"status":"OPEN","realized_pnl_pct":1,
            "remaining_pct":50}
        row=analyze_trade("TTR",trade,self.model,now_ms=3600000)
        # Entry 100% + realized exit 50% = 150 USDT turnover.
        self.assertAlmostEqual(row["fee"],0.075)
        self.assertAlmostEqual(row["slippage"],0.03)

    def test_summary_excludes_open_from_closed_win_rate(self):
        tic=[{"id":1,"symbol":"BTCUSDT","interval":"1h","entry_time":1,
              "entry_price":100,"exit_time":2,"exit_price":110,"status":"CLOSED",
              "pnl_usdt":5,"quantity":1},
             {"id":2,"symbol":"BTCUSDT","interval":"1h","entry_time":3,
              "entry_price":100,"status":"OPEN","pnl_usdt":0,"quantity":1}]
        rows,summary,curve=analyze_ledgers(tic,[],self.model)
        self.assertEqual(summary[0]["closed"],1)
        self.assertEqual(summary[0]["open"],1)
        self.assertEqual(summary[0]["wins"],1)
        self.assertEqual(len(curve),1)

    def test_workbook_contains_analysis_sheets_and_assumptions(self):
        tic=[{"id":1,"symbol":"BTCUSDT","interval":"1h","side":"LONG",
            "entry_time":1000,"entry_price":100,"exit_time":2000,"exit_price":110,
            "status":"CLOSED","pnl_usdt":5,"quantity":1,"remaining_qty":0,"payload":"{}"}]
        ttr=[{"id":2,"symbol":"ETHUSDT","side":"buy","entry_time":1000,"entry_price":100,
            "exit_time":3000,"exit_price":105,"status":"CLOSED","realized_pnl_pct":5,
            "remaining_pct":0,"payload":"{}"}]
        wb=load_workbook(build_analysis_workbook(tic,ttr,self.model))
        self.assertEqual(wb.sheetnames,["Dashboard","Operaciones netas","Comparativa",
            "Curva de capital","Supuestos","Limitaciones","Eventos","Configuración"])
        self.assertEqual(wb["Dashboard"]["A8"].value,"TIC")
        self.assertEqual(wb["Supuestos"]["B2"].value,100)
        self.assertEqual(wb["Operaciones netas"].max_row,3)

    def test_cost_model_rejects_negative_inputs(self):
        with self.assertRaises(ValueError):
            CostModel(fee_bps_per_side=-1).validate()

if __name__=="__main__": unittest.main()
