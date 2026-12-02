# Análisis de rentabilidad Live TIC/TTR

## Comando de Telegram

`/live_analysis` genera un Excel adicional al exportador histórico `/live_export`.
No modifica las estrategias, las suscripciones ni las operaciones persistidas.

Uso:
- `/live_analysis` — todos los símbolos con supuestos predeterminados.
- `/live_analysis BTCUSDT` — filtra por símbolo.
- `/live_analysis BTCUSDT 100 5 2 1 1000` — símbolo, nominal TTR por operación (USDT), comisión por lado (bps), slippage por lado (bps), funding absoluto por 8h (bps), capital inicial de cada curva (USDT).

Si se omite el símbolo, los argumentos numéricos se pueden pasar en este orden:
`/live_analysis 100 5 2 1 1000`.

## Variables de entorno

- `LIVE_ANALYSIS_TTR_NOTIONAL_USDT=100`
- `LIVE_ANALYSIS_FEE_BPS=5`
- `LIVE_ANALYSIS_SLIPPAGE_BPS=2`
- `LIVE_ANALYSIS_FUNDING_BPS_8H=1`
- `LIVE_ANALYSIS_STARTING_EQUITY_USDT=1000`

Los valores de ejemplo son supuestos iniciales, no las comisiones reales de una cuenta. Ajustarlos según el exchange, nivel de comisiones, mercado y tipo de orden.

## Modelo de cálculo

- TIC: utiliza la cantidad registrada y estima volumen de entrada y salida, incluyendo TP1 parcial.
- TTR: el ledger almacena retorno porcentual, pero no nominal ejecutado; se convierte a USDT con `TTR_NOTIONAL_USDT`.
- Comisión y slippage: bps por lado aplicados al volumen estimado de entrada + salida.
- Funding: coste conservador usando el valor absoluto de bps por 8 horas y el tiempo de tenencia. No modela pagos recibidos ni tasas históricas reales.
- Las métricas de rentabilidad y drawdown se calculan solo con operaciones cerradas.
- Operaciones abiertas se muestran separadamente; no se estima PnL flotante por falta de mark price persistido.

## Hojas del Excel

`Dashboard`, `Operaciones netas`, `Comparativa`, `Curva de capital`, `Supuestos`, `Limitaciones`, `Eventos`, `Configuración`.

## Limitaciones esenciales

Los módulos TIC Live y TTR Live mantienen libros de operaciones simuladas (paper); no envían órdenes al exchange. El informe no puede demostrar rentabilidad real ejecutada.
Tampoco puede inferir régimen de mercado sin OHLC histórico asociado a cada operación ni reconstruir cartera simultánea, margen, liquidación o sizing dinámico. Para eso hace falta almacenar fills/órdenes reales y datos de velas/mark price durante el período.
