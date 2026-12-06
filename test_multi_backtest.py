import unittest
from openpyxl import load_workbook
from unittest.mock import patch
from types import SimpleNamespace
from multi_backtest import run_multi_backtest, run_symbol, build_multi_workbook
from strategies.trend_impulse_channels.engine import TICTrade

class MultiBacktestTests(unittest.TestCase):
    def test_deduplicates_symbols_and_keeps_per_symbol_errors(self):
        rows=[{'time':i*60000,'open':100+i,'high':102+i,'low':99+i,'close':101+i} for i in range(30)]
        def loader(symbol):
            if symbol=='BADUSDT': raise RuntimeError('sin histórico')
            return rows,None,None
        fake=TICTrade(signal_time=0,entry_time=0,side='LONG',entry=100,stop_loss=95,exit_time=60000,exit_price=102,outcome='TP2',quantity=2,remaining_qty=0,pnl_usdt=4,pnl_pct=2)
        with patch('strategies.trend_impulse_channels.engine.run_backtest',return_value=([fake],{})):
            report=run_multi_backtest('tic',['btcusdt','BTCUSDT','BADUSDT'],'1h',loader)
        self.assertEqual(report['summary']['symbols_ok'],1)
        self.assertEqual(report['summary']['symbols_failed'],1)
        self.assertEqual(report['summary']['net_pnl_usdt'],4)
        self.assertEqual(report['symbols'],['BTCUSDT','BADUSDT'])

    def test_excel_contains_expected_sheets(self):
        rows=[{'time':i*60000,'open':100+i,'high':102+i,'low':99+i,'close':101+i} for i in range(30)]
        fake=TICTrade(signal_time=0,entry_time=0,side='LONG',entry=100,stop_loss=95,exit_time=60000,exit_price=102,outcome='TP2',quantity=2,remaining_qty=0,pnl_usdt=4,pnl_pct=2)
        with patch('strategies.trend_impulse_channels.engine.run_backtest',return_value=([fake],{})):
            report=run_multi_backtest('tic',['BTCUSDT'],'1h',lambda s:(rows,None,None))
        wb=load_workbook(build_multi_workbook(report))
        self.assertEqual(wb.sheetnames,['Resumen','Operaciones','Errores','Diagnóstico','Supuestos'])

if __name__=='__main__': unittest.main()
