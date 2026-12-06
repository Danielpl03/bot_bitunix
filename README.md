# Bot de Telegram para análisis y backtesting de estrategias cripto

> **Documento de contexto para desarrolladores e IA.** Este README describe la arquitectura, la responsabilidad de cada archivo, las reglas conocidas de las estrategias, los comandos disponibles y las limitaciones que deben conservarse al modificar el proyecto. Debe leerse antes de proponer o implementar cambios.

## Estrategia RSI + media móvil del RSI: `/backtest_rsi`

La capa de indicador está en `indicators.py`; la regla de señal, el motor y la exportación están aislados en `strategy_rsi.py`, `backtest_rsi.py` y `xlsx_export_rsi.py`. El RSI sigue la fórmula del Pine Script v6 de TradingView (RMA de Wilder); la media se calcula sobre el RSI y puede ser SMA, SMA + Bollinger Bands, EMA, SMMA/RMA, WMA o VWMA. VWMA utiliza el volumen de las velas.

Reglas actuales:
- Al entrar en sobrecompra (RSI >= 70), se habilitan únicamente SHORT hasta que RSI entre en sobreventa (RSI <= 30); al entrar en sobreventa se habilitan únicamente LONG hasta sobrecompra.
- La primera entrada de cada régimen se genera por giro del RSI. Las entradas adicionales se generan con cruces RSI/media: LONG si RSI termina por debajo de 55; SHORT si termina por encima de 45.
- Opcionalmente, `--omitir-primer-cruce` descarta el primer cruce RSI/media válido de cada régimen y permite señales de cruce desde el segundo.
- Si el RSI sale de un extremo y vuelve a entrar en ese mismo extremo sin haber tocado el opuesto, se reinicia el giro inicial y el contador de cruces. Las operaciones que ya estaban abiertas no se cancelan por este reinicio.
- **Take Profit:** una operación LONG se cierra al cierre de la primera vela cuyo RSI termina en sobrecompra (RSI >= nivel configurado); una SHORT se cierra al cierre de la primera vela cuyo RSI termina en sobreventa (RSI <= nivel configurado). No se espera a que el RSI salga de la zona extrema. El SL conserva su comprobación intrabar.
- Entrada en la apertura de la vela siguiente. Se permiten varias operaciones simultáneas. TP fijo 2R.
- Stop por defecto en el mínimo/máximo de las últimas 10 velas, incluida la señal. Opcionalmente `--stop-mode pivot` utiliza el último pivote local confirmado; `--pivot-left` y `--pivot-right` determinan las velas a cada lado y `--pivot-buffer` define el colchón porcentual (por defecto 0.1%). Si no hay pivote confirmado, usa el extremo de la ventana como alternativa.
- Si una vela toca stop y objetivo, se considera stop primero. No se modelan comisiones, funding ni deslizamiento.

Ejemplos:
- `/backtest_rsi BTCUSDT 4h 500`
- `/backtest_rsi BTCUSDT 15m 2025-01-01 2025-01-31 --rsi 14 --tipo-media EMA --media 9 --stop 10`
- `/backtest_rsi BTCUSDT 1h 1000 --stop-mode pivot --pivot-left 2 --pivot-right 2 --pivot-buffer 0.1 --omitir-primer-cruce`

Parámetros: `--rsi N`, `--tipo-media SMA|EMA|RMA|WMA|VWMA|BB`, `--media N`, `--stop N`, `--stop-mode lookback|pivot`, `--pivot-left N`, `--pivot-right N`, `--pivot-buffer PORCENTAJE`, `--omitir-primer-cruce`. `--zonas-extremas` se conserva por compatibilidad, pero el régimen 30/70 ya forma parte de la estrategia. El comando produce estadísticas y un Excel con resumen, operaciones y velas. Las estrategias anteriores permanecen en sus propios módulos y comandos.

Pruebas unitarias: `pytest -q` (incluye pruebas del indicador, regímenes, reinicio de extremo, pivotes, cruces opcionales y operaciones simultáneas).

## 1. Objetivo del proyecto

El proyecto es un bot de Telegram escrito en Python que consulta datos de mercado de Bitunix, calcula indicadores técnicos, informa sobre señales y permite ejecutar backtests de varias estrategias sobre velas históricas. También incluye funciones para consultar datos privados de la cuenta de futuros y abrir/cerrar posiciones mediante Bitunix.

La necesidad principal actual es **investigar de forma reproducible estrategias de trading y comparar sus resultados**, sin mezclar las reglas de entrada de una estrategia con las de otra. La rentabilidad no está demostrada: los backtests actuales no incorporan todos los costes reales de trading.

El proyecto debe permitir probar símbolos y temporalidades distintas. Los intervalos aceptados por el bot son: `1m`, `5m`, `15m`, `30m`, `1h`, `2h`, `4h`, `6h`, `8h`, `12h`, `1d`, `3d`, `1w` y `1M`. **Nota técnica:** el intervalo mensual `1M` está en la lista aceptada, pero el mapa de duración usado para consultar rangos de fechas en `backtest_common.py` no incluye `1M`; el modo por cantidad de velas puede funcionar, mientras que el modo por fechas necesita que se implemente esa duración.

## 2. Estado funcional actual

Hay backtests registrados como comandos separados:

1. `/backtest`: estrategia original basada en Bollinger + Estocástico.
2. `/backtest_keltner`: estrategia de cruces del Canal de Keltner.
3. `/backtest_reversion`: estrategia experimental de reversión a la media con Bollinger + Estocástico.
4. `/backtest_squeeze`: ruptura tras compresión de volatilidad con Bollinger + Keltner.
5. `/backtest_dual_thrust`: ruptura de rango Dual Thrust con reversión ante señal opuesta.
6. `/backtest_rsi`: estrategia RSI por regímenes 30/70, giro inicial y cruces RSI/media opcionales.

Las cuatro estrategias comparten cliente de datos de Bitunix, utilidades de carga de velas y parte de la infraestructura de gestión de riesgo/exportación, pero mantienen lógicas de entrada y simulación distintas.

### 2.1 Estrategia original: `/backtest`

La estrategia original está implementada en `strategy.py` y su simulación en `backtest.py`.

A nivel general combina cruces del Estocástico con la posición del cierre respecto a las Bandas de Bollinger, la dirección de la vela y la ubicación del stop. Sus reglas exactas están documentadas en el docstring de `strategy.py`; **no sustituirlas por las reglas de la estrategia de reversión**.

Admite filtros opcionales de señales:

- `--filtro-rango VELAS LIMITE`: limita la densidad de señales dentro de una ventana de velas.
- `--filtro-banda RATIO`: exige que haya espacio hasta la banda contraria superior a `RATIO` veces el riesgo hasta el stop.
- `--filtro-anchura PORCENTAJE`: exige una anchura mínima del canal expresada como porcentaje del precio.
- `--riesgo fijo USDT` o `--riesgo porcentaje PORCENTAJE CAPITAL_USDT`: configura los cálculos auxiliares de riesgo y exposición.

Los filtros de banda y anchura utilizan los atributos de banda y precio de las señales producidas por esta estrategia. Todos los filtros están desactivados por defecto.

### 2.2 Estrategia Keltner: `/backtest_keltner`

Implementada en `strategy_keltner.py` y simulada en `backtest_kelner.py` (el nombre del archivo contiene históricamente la grafía `kelner`; no renombrarlo sin actualizar todos los imports).

Reglas generales:

- LONG: la vela cruza de abajo hacia arriba la banda inferior o la media del Canal de Keltner.
- SHORT: la vela cruza de arriba hacia abajo la banda superior o la media.
- La detección del cruce usa apertura y cierre; una mecha aislada no cuenta como cruce.
- El stop inicial se coloca en el mínimo de la vela de señal para LONG o el máximo para SHORT.
- El backtest estudia objetivos por múltiplos de riesgo (R); la lógica y las estadísticas concretas están en `backtest_kelner.py`.

Opciones opcionales:

- `--solo-bandas-limite`: LONG solo cruza la banda inferior y SHORT solo cruza la superior.
- `--filtro-rango VELAS LIMITE`.
- `--filtro-banda RATIO`.
- `--filtro-anchura PORCENTAJE`.
- `--riesgo fijo USDT` o `--riesgo porcentaje PORCENTAJE CAPITAL_USDT`.

Los filtros son opcionales y no se aplican por defecto. No asumir que el modo de bandas límite está activado si el parámetro no aparece.

### 2.3 Estrategia experimental de reversión: `/backtest_reversion`

Es la primera estrategia del nuevo ciclo de investigación. Se añadió como módulo separado para poder comparar su hipótesis con las estrategias anteriores sin alterar estas últimas.

Archivos principales: `strategy_reversion.py`, `backtest_reversion.py` y `xlsx_export_reversion.py`.

Parámetros iniciales de indicadores:

- Bandas de Bollinger: período 20, desviación 2.
- Estocástico lento: `14, 3, 3`.
- Sobreventa: 20.
- Sobrecompra: 80.
- Ventana del stop: 10 velas.

Reglas actuales (modo original, predeterminado):

- **LONG:** el cierre de la vela de señal está por debajo de la banda inferior de Bollinger; `%K` cruza al alza `%D`; ambas líneas están por debajo de 20; el stop calculado con el mínimo de las últimas 10 velas queda debajo del cierre y la banda media está por encima del cierre.
- **SHORT:** el cierre está por encima de la banda superior; `%K` cruza a la baja `%D`; ambas líneas están por encima de 80; el stop calculado con el máximo de las últimas 10 velas queda por encima del cierre y la banda media debajo del cierre.

Variante opcional de comparación: `--recuperacion-banda`.

- **LONG:** durante las últimas 5 velas el precio debe haber tocado/perforado la banda inferior (mínimo de vela <= banda inferior de esa misma vela) o haber cerrado por debajo de ella. La vela de señal debe cerrar otra vez por encima de la banda inferior, y el Estocástico debe confirmar cruce alcista con `%K` y `%D` bajo 20.
- **SHORT:** regla simétrica: durante las últimas 5 velas el precio toca/perfora o cierra por encima de la banda superior; la vela de señal cierra otra vez por debajo de la banda superior y el Estocástico confirma cruce bajista con ambas líneas sobre 80.
- El lookback compara cada vela con sus propias bandas de Bollinger calculadas hasta esa vela, no con las bandas actuales.
- El modo de recuperación no cambia el modo original ni lo activa por defecto; se selecciona añadiendo el flag al comando. Las reglas de stop, objetivo, ejecución en la siguiente apertura y simulación siguen siendo las mismas.
- La señal se conoce al cierre de una vela y la entrada del backtest se intenta en la **apertura de la siguiente vela**, para no simular una entrada retrospectiva al cierre de la señal.
- El objetivo es la banda media de Bollinger calculada en la vela de señal y queda fijo durante esa operación.
- Solo puede existir una operación simultánea por símbolo en esta simulación.
- Si la apertura de la vela de entrada ya invalida el orden lógico entre stop, entrada y objetivo, se descarta la operación.
- Si una misma vela toca stop y objetivo y el OHLC no permite conocer cuál se alcanzó primero, se considera el stop primero (supuesto conservador).
- Si se indica un horizonte máximo y no se toca ni stop ni objetivo, la operación se cierra al cierre de la última vela del horizonte. Sin horizonte, puede quedar pendiente al final del histórico.

Esta estrategia **no acepta los filtros heredados** `--filtro-rango`, `--filtro-banda`, `--filtro-anchura` ni `--solo-bandas-limite`: el comando devuelve un aviso si se intentan usar. La opción de riesgo se usa para el cálculo auxiliar/exportación, pero las estadísticas base de esta estrategia se expresan en R y variación porcentual.

No se debe describir esta estrategia como rentable hasta medirla con costes y en datos fuera de muestra.


### 2.5 Dual Thrust Breakout: `/backtest_dual_thrust`

Implementada de forma independiente en `strategy_dual_thrust.py`, `backtest_dual_thrust.py` y `xlsx_export_dual_thrust.py`, siguiendo el primer sistema de la investigación adjunta.

**Reglas base:**
- `HH`/`LL`: máximo/mínimo de los máximos/mínimos de las N velas anteriores.
- `HC`/`LC`: máximo/mínimo de los cierres de las N velas anteriores.
- `Range = max(HH - LC, HC - LL)`.
- `BuyTrack = Open_actual + K1 × Range`; `SellTrack = Open_actual - K2 × Range`.
- Una ruptura intrabar alcista abre largo; una ruptura bajista abre corto. Si existe posición opuesta, se cierra y se invierte.
- Valores iniciales: N=4, K1=0.6, K2=0.7. Son valores de partida dentro de los rangos sugeridos, no una optimización ni una garantía de rentabilidad.
- Si una misma vela alcanza ambos niveles, se omite la señal de ruptura porque OHLC no permite conocer el orden intrabar. Si vence un horizonte externo, la posición se cierra en la apertura de esa vela, incluso si la vela resulta ambigua.
- Los precios de entrada/salida incluyen deslizamiento adverso configurable por lado. Las comisiones se descuentan del PnL neto de cada operación. Las tasas reales dependen de la cuenta y deben configurarse; no se inventa una tarifa Bitunix.
- La financiación/funding no se modela porque requiere las tasas históricas aplicables al contrato y a cada instante.
- El Excel incorpora PnL bruto (ya afectado por slippage), comisiones, deslizamiento estimado, PnL neto, rentabilidad compuesta y una hoja de curva de capital con drawdown calculado sobre máximos previos. La curva teórica supone reinvertir el 100% del capital por operación, sin apalancamiento; no es un cálculo de margen ni una simulación del saldo real de futuros.
- Las posiciones abiertas al final se muestran como pendientes y no se incluyen en la rentabilidad realizada ni en la curva de capital.
- El trailing stop de 1.5 × ATR(14) se deja desactivado en la variante base porque la investigación lo plantea como protección opcional. La estrategia tampoco define stop-loss ni tamaño de posición por riesgo.

**Uso:**

```text
/backtest_dual_thrust BTCUSDT 4h 1000
/backtest_dual_thrust BTCUSDT 4h 1000 50 --n 4 --k1 0.6 --k2 0.7 --fee-bps 5 --slippage-bps 2
/backtest_dual_thrust BTCUSDT 4h 1000 --subintervalo 1h --n 4 --k1 0.6 --k2 0.7 --fee-bps 5 --slippage-bps 2
/backtest_dual_thrust BTCUSDT 4h 2025-01-01 2025-06-30 --subintervalo 1h --n 4 --k1 0.6 --k2 0.7 --fee-bps 5 --slippage-bps 2
```

`--fee-bps` y `--slippage-bps` son puntos básicos **por lado** (1 bp = 0,01 %); ambos valen 0 por defecto porque debes indicar una estimación acorde a tu cuenta y mercado. El ejemplo 5/2 es solo un escenario de prueba, no una afirmación sobre las tarifas de Bitunix.

#### Ejecución con subvelas (`--subintervalo`)

Se puede mantener la temporalidad de la estrategia y usar una temporalidad menor para reconstruir la secuencia intrabar. Por ejemplo, con `4h --subintervalo 1h`, los niveles Dual Thrust se calculan usando velas de 4h y cada vela de 4h se construye a partir de cuatro velas de 1h completas; las velas de 1h se recorren cronológicamente para ejecutar entradas y reversiones. Se admiten intervalos inferiores que dividan exactamente la temporalidad objetivo (por ejemplo, `4h` con `1h`, `30m` o `15m`). Las velas objetivo incompletas o con subvelas faltantes se descartan.

Si una misma subvela inferior toca ambos niveles, el orden sigue siendo desconocido y esa subvela se omite; las subvelas posteriores de la misma vela objetivo se procesan normalmente. Si la subvela abre más allá del nivel de ruptura, la ejecución se simula en su apertura para reflejar el gap. Los timestamps de las operaciones corresponden a la temporalidad de ejecución, mientras que los niveles y el horizonte se calculan en la temporalidad objetivo.

Los parámetros aceptan N entre 2 y 10, y K1/K2 entre 0.3 y 1.8, conforme a los rangos de búsqueda del documento. La estrategia utiliza su propio motor y no aplica los filtros genéricos de las demás estrategias.

**Validación y comparación:**
- Compara activos y temporalidades sobre exactamente las mismas fechas UTC, no sobre el mismo número de velas (1000 velas de 1h y 4h cubren horizontes distintos).
- Reserva un tramo cronológico posterior como fuera de muestra. No ajustes parámetros usando ese tramo; ejecuta el mismo comando sobre ese rango solo después de fijar N/K1/K2.
- Ejecuta primero sin costes para compararlo con resultados anteriores y luego con comisiones/deslizamiento realistas. Las estadísticas netas son las relevantes para valorar viabilidad.
- Las pruebas automatizadas están en `test_dual_thrust.py` y `test_dual_thrust_multitimeframe.py`; ejecuta `python -m unittest -v test_dual_thrust test_dual_thrust_multitimeframe`.

### 2.4 Squeeze Bollinger + Keltner: `/backtest_squeeze`

Implementada de forma independiente en `strategy_squeeze.py`, `backtest_squeeze.py` y `xlsx_export_squeeze.py`. Busca rupturas posteriores a una compresión de volatilidad.

Parámetros iniciales:
- Bollinger: período 20, desviación 2.
- Keltner: EMA 20, ATR 20 y multiplicador 1.5.
- Momentum direccional: cambio del cierre respecto al de hace 12 velas.
- Stop: mínimo/máximo de las últimas 10 velas, incluida la señal.
- Objetivo: 2R fijo.

Reglas de señal:
- La vela anterior debe tener las bandas de Bollinger completamente dentro del Canal de Keltner (squeeze).
- En la vela actual debe haberse liberado la compresión.
- LONG: cierre por encima de las bandas superior de Bollinger y Keltner, con momentum positivo.
- SHORT: cierre por debajo de las bandas inferiores de ambos canales, con momentum negativo.
- La señal se calcula al cierre; la entrada se intenta en la apertura de la siguiente vela.
- Si la apertura ya está más allá del stop, se descarta la entrada. Solo una operación simultánea; si una vela toca stop y objetivo, se considera stop primero.

Es una definición inicial explícita para probar la hipótesis de ruptura, no una estrategia validada ni una promesa de rentabilidad. No incorpora comisiones, financiación ni deslizamiento. El comando rechaza filtros heredados que no forman parte de estas reglas.

## 3. Comandos de Telegram

### 3.1 Comandos generales

- `/start`: ayuda y listado de comandos.
- `/price [SIMBOLO]`: consulta precio/ticker.
- `/watchlist`: ver o editar la lista de símbolos para `/price`.
- `/indicators SIMBOLO [INTERVALO]`: muestra valores de indicadores.
- `/alerts`: administra o consulta símbolos vigilados por alertas de la estrategia clásica y RSI.
- `/balance [MONEDA]`: consulta balance privado de futuros.
- `/positions [SIMBOLO]`: consulta posiciones abiertas.
- `/open SIMBOLO BUY|SELL CANTIDAD`: solicita abrir una posición; revisar cuidadosamente antes de usar.
- `/close POSITION_ID`: solicita cerrar una posición; revisar cuidadosamente antes de usar.

Los comandos privados requieren credenciales de Bitunix. El bot puede enviar botones de confirmación para las acciones de apertura/cierre; son operaciones potencialmente reales, no un simulador.

#### Suscripciones del Job de alertas

El Job programado revisa las estrategias al cierre de las velas de 1h y 4h. Las suscripciones de la estrategia clásica y RSI son independientes:

- `/alerts add BTCUSDT` / `/alerts remove BTCUSDT`: estrategia clásica existente.
- `/alerts rsi add BTCUSDT`: suscribe BTCUSDT a la estrategia RSI por regímenes en 1h y 4h.
- `/alerts rsi remove BTCUSDT`: elimina esa suscripción RSI.
- `/alerts rsi`: lista las monedas suscritas a RSI.
- `/alerts rsi check [BTCUSDT] [1h|4h]`: consulta RSI/media y si hay una señal reciente.
- `/alerts rsi reset`: vacía únicamente la lista RSI.

La alerta RSI se evalúa sobre la última vela cerrada. Incluye LONG/SHORT, tipo de señal (giro RSI o cruce de la media), RSI, media, stop sugerido y objetivo teórico 2R. La entrada es de referencia para la apertura de la vela siguiente; el Job alerta, no ejecuta órdenes. Se guarda el último cierre procesado por símbolo e intervalo para evitar repetir la alerta de una misma vela.

### 3.2 Formato de backtests

Formato por cantidad de velas:

```text
/backtest SIMBOLO INTERVALO NUM_VELAS [HORIZONTE]
/backtest_keltner SIMBOLO INTERVALO NUM_VELAS [HORIZONTE]
/backtest_reversion SIMBOLO INTERVALO NUM_VELAS [HORIZONTE] [--recuperacion-banda]
/backtest_squeeze SIMBOLO INTERVALO NUM_VELAS [HORIZONTE]
```

Formato por fechas UTC inclusivas:

```text
/backtest SIMBOLO INTERVALO AAAA-MM-DD AAAA-MM-DD [HORIZONTE]
/backtest_keltner SIMBOLO INTERVALO AAAA-MM-DD AAAA-MM-DD [HORIZONTE]
/backtest_reversion SIMBOLO INTERVALO AAAA-MM-DD AAAA-MM-DD [HORIZONTE] [--recuperacion-banda]
/backtest_squeeze SIMBOLO INTERVALO AAAA-MM-DD AAAA-MM-DD [HORIZONTE]
```

Ejemplos:

```text
/backtest_reversion BTCUSDT 4h 1000
/backtest_squeeze BTCUSDT 1h 1000
/backtest_squeeze ETHUSDT 4h 2025-01-01 2025-06-30
/backtest_reversion ETHUSDT 15m 2025-01-01 2025-03-31
/backtest_reversion BTCUSDT 4h 500 20
/backtest_keltner BTCUSDT 4h 500 --solo-bandas-limite --filtro-banda 2
/backtest BTCUSDT 1h 500 --filtro-rango 10 3 --filtro-anchura 1.5
/backtest BTCUSDT 4h 500 --riesgo fijo 10
/backtest BTCUSDT 4h 500 --riesgo porcentaje 1 1000
```

El parámetro `HORIZONTE`, cuando se proporciona, es un número máximo de velas que dura una operación; no es la duración del histórico. El parser limita la cantidad de velas al rango permitido por el bot (actualmente máximo 1500 para comandos de backtest). Los rangos de fechas están limitados por `backtest_common.py` a un máximo aproximado de 10.000 velas incluyendo calentamiento y seguimiento. La carga histórica añade velas previas para calentar indicadores y velas posteriores para observar salidas; las señales se cuentan dentro del período pedido.

### 3.3 Indicadores disponibles

Los cálculos principales están en `indicators.py`:

- Bandas de Bollinger.
- Estocástico `%K` y `%D`.
- EMA, ATR y serie del Canal de Keltner.

## 4. Arquitectura y flujo de datos

Flujo típico de un backtest:

1. Telegram recibe el comando en `bot.py`.
2. El comando analiza símbolo, intervalo, rango histórico, horizonte y opciones.
3. `backtest_common.py` coordina la carga de velas históricas desde `bitunix_client.py`, el calentamiento de indicadores y la delimitación del período.
4. `indicators.py` calcula series de indicadores.
5. El módulo `strategy*.py` determina las señales sin conocer Telegram ni realizar llamadas a la API.
6. El módulo `backtest*.py` simula entradas/salidas y calcula resultados.
7. `risk_management.py` calcula tamaños orientativos de posición, PnL en USDT y estimaciones relacionadas con riesgo/margen para los informes.
8. `xlsx_export*.py` genera el archivo Excel en memoria.
9. `bot.py` envía el resumen y el Excel al chat de Telegram.

**Principio de diseño:** los módulos de estrategia deben permanecer lo más puros posible: reciben datos numéricos ya ordenados y devuelven señales; no deben hacer peticiones a Telegram ni a Bitunix. Las simulaciones y exportadores se mantienen separados.

## 5. Inventario de archivos

### `bot.py`
Punto de entrada principal y capa de Telegram. Registra comandos, valida/normaliza argumentos, controla la autorización por `TELEGRAM_ALLOWED_USER_ID`, consulta datos a través del cliente, invoca backtests, formatea estadísticas y envía informes/Excel. También contiene las funciones de alertas y las operaciones privadas de cuenta.

### `run_local.py`
Entrada para ejecución local. Carga variables de entorno desde un archivo `.env` situado en la misma carpeta y después importa/ejecuta `bot.main()`.

### `bitunix_client.py`
Cliente HTTP para Bitunix. Consulta tickers y velas de mercado públicas y ofrece endpoints privados para balance, posiciones y órdenes. Gestiona la firma de solicitudes privadas. La carga de datos de mercado no necesita claves privadas; las funciones de cuenta/órdenes sí.

### `indicators.py`
Implementaciones numéricas de Bollinger, Estocástico, EMA, ATR y Canal de Keltner. Es la base compartida de indicadores. Los cambios aquí pueden afectar varias estrategias y deben validarse con pruebas de regresión.

### `strategy.py`
Reglas de la estrategia original Bollinger + Estocástico. Expone estructuras de señal/condiciones y funciones para evaluar la última vela, detectar señal y calcular niveles de take-profit por múltiplos de R.

### `backtest.py`
Motor de simulación y estadísticas de la estrategia original. Evalúa resultados de operaciones y escenarios con distintos ratios de take-profit.

### `strategy_keltner.py`
Reglas de la estrategia de cruces del Canal de Keltner. Incluye selección de cruces de bandas externas mediante `only_outer_bands` y objetos de estado/señal.

### `backtest_kelner.py`
Motor de backtest de Keltner. El nombre está escrito `kelner` en el repositorio y así lo importa `bot.py`. Calcula operaciones, resultados y curvas/escenarios por ratios.

### `strategy_reversion.py`
Reglas de entrada de la nueva estrategia de reversión Bollinger + Estocástico. Calcula la señal al cierre de la vela actual y determina stop y objetivo iniciales a partir del histórico disponible hasta esa vela.

### `backtest_reversion.py`
Simula las operaciones de reversión. Ejecuta al open de la siguiente vela, sigue stop/objetivo/horizonte, impide solapamiento de operaciones por símbolo y calcula estadísticas en R, porcentaje, profit factor y drawdown.

### `backtest_common.py`
Infraestructura compartida de backtesting: parseo de períodos, conversión de fechas UTC, descarga de velas, calentamiento y seguimiento, filtrado por período y filtros opcionales de densidad, espacio hasta banda contraria y anchura del canal.

### `risk_management.py`
Configuración común de riesgo y funciones para estimar tamaño de posición, PnL en USDT y margen. Las estimaciones de margen son aproximadas: el código documenta que no reproduce todos los tiers de mantenimiento, comisiones ni precio de marca de Bitunix.

### `xlsx_export.py`
Genera el libro Excel del backtest original. Incluye hojas de resumen, señales/operaciones, velas históricas, escenarios de riesgo y configuración de filtros.

### `xlsx_export_keltner.py`
Genera el libro Excel del backtest Keltner, con resumen, operaciones, velas, curva/escenarios y hoja de riesgo.

### `xlsx_export_reversion.py`
Genera el Excel del backtest de reversión con los resultados y operaciones de esa estrategia, más información de riesgo y datos históricos.

### Archivos de estado creados en ejecución

- `watchlist.json`: lista de símbolos para la función de watchlist; la ruta puede cambiar con `WATCHLIST_FILE`.
- `alerts_watchlist.json`: lista de símbolos de la estrategia clásica; ruta configurable con `ALERTS_FILE`.
- `rsi_alerts_watchlist.json`: lista de símbolos suscritos a alertas RSI; ruta configurable con `RSI_ALERTS_FILE`.
- `rsi_alert_state.json`: última vela procesada por símbolo/intervalo para evitar alertas RSI duplicadas; ruta configurable con `RSI_ALERT_STATE_FILE`.
- `.env`: configuración local de secretos/variables de entorno. No debe subirse al control de versiones ni compartirse con una IA si contiene credenciales.

Estos archivos no están incluidos necesariamente en el ZIP de código; se crean o configuran según la instalación.

## 6. Configuración y dependencias

Variables de entorno utilizadas:

- `TELEGRAM_BOT_TOKEN`: token del bot de Telegram (obligatorio para ejecutar el bot).
- `TELEGRAM_ALLOWED_USER_ID`: ID numérico de Telegram autorizado. Muy recomendado. Si no se define, el código permite el acceso a cualquier usuario a los comandos; no es adecuado para producción.
- `BITUNIX_API_KEY`: clave API privada de Bitunix para operaciones de cuenta.
- `BITUNIX_API_SECRET`: secreto API privado de Bitunix.
- `WATCHLIST_FILE`: ruta opcional para la lista de símbolos de precio.
- `ALERTS_FILE`: ruta opcional para la lista de alertas de la estrategia clásica.
- `RSI_ALERTS_FILE`: ruta opcional para la lista de suscripciones RSI.
- `RSI_ALERT_STATE_FILE`: ruta opcional para el estado de deduplicación de alertas RSI.
- `PORT` y `RENDER_EXTERNAL_URL`: variables usadas para el despliegue en Render/webhook cuando corresponda.

El ZIP actual no contiene `requirements.txt`. Por los imports del código, las dependencias externas principales son `python-telegram-bot`, `requests`, `python-dotenv` y `openpyxl`; la versión exacta compatible no está fijada en este README. Antes de preparar un despliegue reproducible conviene crear un `requirements.txt` con versiones probadas.

Ejemplo de `.env` local (sustituir valores y no publicar este archivo):

```dotenv
TELEGRAM_BOT_TOKEN=REEMPLAZAR_CON_TOKEN
TELEGRAM_ALLOWED_USER_ID=REEMPLAZAR_CON_ID_NUMERICO
BITUNIX_API_KEY=
BITUNIX_API_SECRET=
```

Instalación orientativa en un entorno virtual:

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Linux/macOS:
# source .venv/bin/activate
python -m pip install python-telegram-bot requests python-dotenv openpyxl
python run_local.py
```

El bot también puede iniciarse con `python bot.py` si las variables de entorno ya están exportadas. `run_local.py` es preferible en local porque carga `.env`.

## 7. Limitaciones actuales que una IA debe conservar y señalar

1. **Rentabilidad no demostrada.** Las estrategias son hipótesis de investigación, no recomendaciones financieras.
2. **Costes incompletos.** Los backtests no descuentan de forma integral comisiones, funding ni deslizamiento. Los resultados deben considerarse preliminares hasta incorporarlos.
3. **Datos OHLC.** Cuando una misma vela alcanza stop y objetivo, el orden intravela es desconocido; en reversión se adopta stop primero.
4. **Riesgo/margen aproximado.** `risk_management.py` declara que la estimación no replica exactamente los tiers de margen de mantenimiento ni todos los detalles de Bitunix.
5. **Temporalidad mensual.** `1M` está en la lista de intervalos aceptados, pero falta su duración en `INTERVAL_MS` para backtests por fechas.
6. **Sin manifiesto de dependencias.** El proyecto no contiene `requirements.txt` en el paquete actual.
7. **Pruebas limitadas.** No se incluye una suite formal de pruebas automatizadas en este paquete. Antes de afirmar que un cambio funciona, ejecutar compilación, pruebas unitarias y un smoke test con datos sintéticos; las pruebas de API real requieren credenciales/red y deben separarse de pruebas de órdenes.
8. **No ejecutar operaciones reales para probar estrategias.** Usar backtests o entornos de prueba; los comandos `/open` y `/close` pueden actuar sobre la cuenta real de futuros.
9. **Sin look-ahead.** Las señales se calculan con la información disponible al cierre de la vela de señal; cuando la estrategia lo define, la ejecución se hace en la siguiente apertura. No utilizar máximos, mínimos o indicadores futuros para decidir una entrada pasada.
10. **No mezclar reglas entre estrategias.** Los filtros heredados de Bollinger/Keltner no deben aplicarse automáticamente a `/backtest_reversion`; el código actual los rechaza para ese comando.

## 8. Próximas líneas de desarrollo acordadas

La intención de investigación es desarrollar y comparar tres enfoques independientes:

1. **Reversión:** Bollinger + Estocástico. Es el primer módulo experimental actual (`/backtest_reversion`).
2. **Ruptura de volatilidad (Squeeze):** Bollinger + Keltner, implementada en `/backtest_squeeze`; hipótesis aún no validada.
3. **Continuación de tendencia:** retroceso en Keltner + Estocástico. Aún no está implementada como estrategia separada en este paquete.

La siguiente tarea es evaluar la estrategia de reversión con datos históricos y mejorar la calidad del backtest antes de desarrollar las otras dos. Se recomienda que toda nueva estrategia tenga su propio módulo `strategy_*.py`, motor `backtest_*.py` y exportador `xlsx_export_*.py`, reutilizando las utilidades comunes cuando la semántica coincida.

## 9. Guía de trabajo para una IA que reciba este README

Al continuar el desarrollo:

1. Lee primero `README.md`, `bot.py` y los módulos de la estrategia que se va a tocar.
2. Inspecciona el código real antes de dar por cierta una descripción; este README resume el estado documentado y puede quedar desactualizado tras cambios futuros.
3. Mantén cada estrategia aislada y evita alterar el comportamiento de comandos existentes sin una petición explícita.
4. Antes de cambiar argumentos de Telegram, actualiza validación, mensajes de ayuda, ejemplos y pruebas.
5. Evita introducir sesgo de anticipación: documenta cuándo se conoce la señal y cuándo se simula la ejecución.
6. Incluye comisiones, deslizamiento y funding como parámetros explícitos cuando se implementen; no los supongas iguales a cero sin avisarlo.
7. Prueba los casos de LONG, SHORT, stop, objetivo, salida por horizonte, operación pendiente, vela que toca stop y objetivo, fechas UTC y ausencia de datos suficientes.
8. No inventes métricas de rentabilidad ni afirmes que una estrategia está validada sin ejecutar el backtest y analizar los resultados.
9. Nunca incluyas tokens, claves privadas ni secretos en código, README, logs, Excel o mensajes.
10. Si modificas archivos, actualiza este README para que siga sirviendo como contexto de transferencia a otra IA.

---

**Fin del documento de contexto.** Este archivo explica el propósito y las responsabilidades de los módulos; el código fuente sigue siendo la fuente definitiva para el comportamiento exacto.


## Trend Trader-Remastered (TTR)

El motor Python está adaptado a los fuentes Pine v6 entregados (`ttr.txt`, `tac.txt`, `toolsPos.txt`, `toolsFluent.txt`) mediante `ttr_pine.py`. Replica el `Tac.sar` personalizado (resultado, lagging y fast), los cruces exactos sobre lagging PSAR, fractales BW de cinco velas con confirmación diferida, breakout con vela previa y las condiciones engulfing/TP/RE. La entrada usa el valor lagging PSAR de la vela de señal, como `pos.enter(..., psar_lagging)` en Pine. El Pine no define stop-loss ni trailing stop; el PSAR solo determina entradas y reversiones. `--tp` asigna porcentajes contables de reducción por señal TP (extensión del backtester, no del Pine). La señal RE solo se registra; `ToolsPos.action(RE)` no aumenta la posición. Aunque la exposición contable llegue a 0% tras los TP, el estado del indicador sigue activo hasta un cruce opuesto. `--re-entry` se conserva por compatibilidad, pero no debe usarse para cambiar la posición al comparar con Pine.


### TTR: reporte de cierres parciales

El comando `/backtest_ttr` adjunta un Excel con las hojas Resumen, Operaciones, Cierres parciales, Señales y Curva de capital. El resumen de Telegram muestra el PnL con cuatro decimales y separa el PnL acumulado de los TP del PnL de la reversión/fin de datos. Esto permite distinguir un PnL pequeño que se redondeaba a `+0.00%` de un error de acumulación.

## TTR paper trading en tiempo real

`/ttr_live` es paper trading, no ejecución real de órdenes. Calcula las señales al cierre de velas 15m usando `ttr_pine.py`; el feed WebSocket/REST solo actualiza cotización. No existe stop intrabar porque el Pine no define stop. Estado, operaciones y eventos se guardan en SQLite/PostgreSQL. Consulte `API_REST_README.md`.


## TTR Live: monitor de precio y estado

El indicador se calcula exclusivamente con velas 15m cerradas. El monitor de precio consulta el ticker REST de Bitunix con una frecuencia configurable entre 2 y 30 segundos (por defecto 5s): `TTR_POLL_SECONDS=5` o `--poll 5` en `/ttr_live start`. La frecuencia de 2s es un sondeo REST rápido, no un flujo realmente instantáneo; para latencia inferior se recomienda integrar el WebSocket público de trades/ticker de Bitunix y conservar REST como reconciliación.

Ejemplo: `/ttr_live start BTCUSDT --dir Both --tp 40,30,30 --re-entry false --poll 3`. Las reentradas siguen siendo opcionales mediante `--re-entry true|false`. `/ttr_status` muestra precio consultado, PSAR/lagging PSAR, hora de vela, lado, entrada, exposición restante y PnL realizado. `GET /api/ttr/live/status` devuelve las mismas configuraciones y estado estructurado.

El sondeo REST tiene límites de latencia y rate limit; la cotización no activa stops. Las señales se calculan únicamente al cierre 15m.


## TTR Live: WebSocket + REST fallback

- Feed predeterminado: WebSocket público Bitunix (`trade`), sin credenciales y sin enviar órdenes.
- REST se conserva como respaldo automático si el WebSocket no entrega datos recientes (`TTR_WS_STALE_SECONDS`, predeterminado 10s).
- El parámetro `--poll` controla la frecuencia de respaldo REST, no el WebSocket.
- El PSAR se calcula exclusivamente al cierre de cada vela de 15m; el stream de trades solo vigila el stop ya confirmado.
- Comandos: `/ttr_live start BTCUSDT --feed websocket --poll 5 --re-entry false`; para REST puro usar `--feed rest`.
- `/ttr_status` informa fuente del último precio y salud/antigüedad del WebSocket.
- No se envían órdenes reales.

El WebSocket usa `wss://fapi.bitunix.com/public/` y el canal público `trade`. Ante desconexión se reconecta con backoff exponencial; mientras el stream esté obsoleto el monitor usa REST.


### Despliegue WebSocket TTR
1. Reemplazar el backend por esta versión completa.
2. Confirmar que `requirements.txt` instala `websockets>=12,<16`.
3. Mantener el servicio bot con Start Command `python bot.py`.
4. Mantener el API como servicio independiente `python api_server.py` si se utiliza.
5. **Render Free (prueba temporal):** no necesita Persistent Disk. Configura `TTR_DB_BACKEND=sqlite` y `TTR_LIVE_DB=/tmp/ttr_live.sqlite3`. La base funciona mientras la instancia siga viva, pero Render puede borrar `/tmp` al reiniciar, redeployar o reemplazar la instancia; no usar para conservar el historial a largo plazo.
6. **Supabase PostgreSQL (persistencia definitiva):** configura `TTR_DB_BACKEND=postgres` y `DATABASE_URL` con la cadena PostgreSQL de Supabase (preferiblemente Session Pooler si Render no alcanza el host directo). También acepta `SUPABASE_DB_URL`. No subas esa URL al repositorio. El servicio crea las tres tablas automáticamente al arrancar; el SQL equivalente está en `supabase_ttr_schema.sql`. Añade `psycopg[binary]` (ya incluido en requirements.txt).
7. `TTR_WS_STALE_SECONDS=10` y `TTR_POLL_SECONDS=5` siguen siendo opcionales.
7. Tras desplegar, iniciar `/ttr_live start BTCUSDT --feed websocket --poll 5 --re-entry false` y verificar `/ttr_status`: fuente `websocket_trade`, WebSocket `CONECTADO`, datos recientes `True`.
8. Simular una caída de WebSocket o bloquear temporalmente el acceso y verificar que fuente cambie a `rest_fallback`; al recuperar conexión debe volver a `websocket_trade`.

### Persistencia PostgreSQL + recuperación de operaciones

Para usar Supabase en Render configura `TTR_DB_BACKEND=postgres` y `DATABASE_URL` (o `SUPABASE_DB_URL`) con la URI PostgreSQL de Supabase. Mantén la URI como secreto de entorno, nunca en Git. El adaptador crea las tablas `ttr_live_config`, `ttr_live_events` y `ttr_live_trades` al arrancar. `psycopg[binary]` ya está incluido.

Al iniciar cada ciclo, el monitor reconcilia la posición guardada con la tabla `ttr_live_trades`: si encuentra una operación `OPEN`, reconstruye lado, entrada, stop, porcentaje restante, PnL y estado de TP desde PostgreSQL; si la instantánea dice abierta pero el ledger dice cerrada, no la resucita. Volver a ejecutar `/ttr_live start SIMBOLO` actualiza configuración/chat sin borrar la posición ni `last_bar_time`. Las velas cerradas posteriores al último `last_bar_time` se recorren para recuperar señales TP/RE pendientes.

**Migración única de SQLite a Supabase:** copia el archivo SQLite existente a un entorno donde puedas ejecutar Python, define `TTR_SQLITE_SOURCE=/ruta/ttr_live.sqlite3` y `DATABASE_URL`, instala `pip install -r requirements.txt` y ejecuta `python migrate_ttr_sqlite_to_postgres.py`. La migración conserva IDs, operaciones, eventos y suscripciones; puede reejecutarse sin duplicar IDs. No borres el SQLite hasta verificar `/ttr_history SIMBOLO` y `/ttr_status` contra PostgreSQL.

Nota: el TP live usa la misma aproximación Python de fractales/engulfing que el backtest, no garantiza identidad exacta con TradingView mientras no tengamos el código fuente de las librerías Pine importadas. Ahora el cálculo se ejecuta sobre la posición real persistida y cada vela cerrada pendiente, en vez de reconstruir un backtest independiente y filtrar solo el evento de la última vela.


### Actualizar o detener un TTR Live por símbolo

- Detener solo una moneda: `/ttr_stop BTCUSDT` (también disponible como `/ttr_live stop BTCUSDT`). Se desactiva su monitor y se cierra su WebSocket; los datos históricos y posiciones registradas se conservan.
- Cambiar parámetros sin reiniciar el estado: volver a ejecutar `/ttr_live start BTCUSDT` con las opciones que se quieran modificar, por ejemplo `/ttr_live start BTCUSDT --tp 40,30,30` o `/ttr_live start BTCUSDT --feed rest --poll 3`. Las opciones omitidas conservan su configuración anterior.
- Dirección con espacios: `/ttr_live start BTCUSDT --dir Both`.
- El último TP configurado liquida todo el margen que aún quede en esa operación y la registra como `CLOSED` (`TP_EXHAUSTED`), aunque la suma de los porcentajes parciales configurados sea inferior al 100%.
- `/ttr_restart` muestra primero una advertencia; para confirmar el borrado irreversible usa `/ttr_restart CONFIRMAR`. El reinicio elimina todas las suscripciones, estados, operaciones abiertas/cerradas, eventos e históricos y registros de salud de TTR Live. No borra datos de las demás estrategias ni ejecuta órdenes en Bitunix.
- El comando `/ttr_health` responde en texto plano para que nombres de componentes y mensajes con caracteres especiales no provoquen errores de parseo Markdown de Telegram.

## RSI Extremos — nuevo motor independiente

La estrategia RSI usa RSI(14) Wilder/RMA sobre `close`, niveles configurables 30/70,
entrada en el primer giro del RSI después de entrar en una zona extrema, stop estructural
y salida a mercado cuando el RSI **abandona la zona extrema opuesta**:

- LONG: entra tras RSI <= 30 y primer RSI superior al anterior; stop bajo el último
  pivote low confirmado formado desde el inicio del régimen, o bajo el mínimo de ese
  régimen si todavía no existe pivote confirmado. TP al cruzar de >= 70 a < 70.
- SHORT: entra tras RSI >= 70 y primer RSI inferior al anterior; stop sobre el último
  pivote high confirmado, o sobre el máximo del régimen si no existe. TP al cruzar de
  <= 30 a > 30.
- Backtest: señal al cierre y entrada en apertura siguiente. Si stop y TP ocurren en
  la misma vela, se prioriza el stop por prudencia OHLC. Riesgo fijo por operación,
  cantidad = riesgo USDT / distancia al stop.
- Tras el primer giro, el motor también identifica candidatos de reentrada mientras
  se mantiene el mismo régimen: un nuevo giro local del RSI o una divergencia regular
  precio/RSI (LONG: precio marca mínimo menor y RSI mínimo mayor; SHORT: precio marca
  máximo mayor y RSI máximo menor). No exige salir de la zona extrema y volver a entrar.
- Los candidatos de reentrada solo se convierten en operación si la operación anterior
  de ese símbolo/temporalidad cerró por SL; no se dispara una reentrada mientras exista
  otra posición abierta. Cada nuevo SL vuelve a habilitar una única oportunidad.
- La primera entrada conserva el giro inicial y el stop estructural. Las reentradas usan
  el último pivote confirmado desde el último patrón, o el extremo local de ese tramo,
  con el mismo buffer configurado.
- Live: paper trading, nunca envía órdenes a Bitunix. Stop supervisado por precio
  de mercado; TP confirmado exclusivamente al cierre de la vela que sale de la zona
  extrema opuesta (LONG: RSI cruza de >= sobrecompra a < sobrecompra; SHORT: RSI cruza
  de <= sobreventa a > sobreventa).
- Las posiciones RSI se guardan en tablas `rsi_live_*` de la misma base PostgreSQL
  configurada para TTR, pero su ledger/estado es independiente; no se pisan posiciones
  ni configuraciones TTR. Se admiten simultáneamente varios símbolos y temporalidades.

Comandos Telegram:

```
/backtest_rsi BTCUSDT 15m 1000 --risk-usdt 10 --rsi 14 --oversold 30 --overbought 70
/rsi_live add BTCUSDT 15m 10
/rsi_live add ETHUSDT 1h 20
/rsi_live list
/rsi_live remove BTCUSDT 15m
/rsi_status [BTCUSDT]
```

API adicional: `GET /api/rsi/live/status` y `GET /api/rsi/live/history[/SIMBOLO]`.

## Indicador Trend Impulse Channels (Zeiierman)

El port Python del indicador Pine v6 y sus pruebas viven aislados en
`strategies/trend_impulse_channels/`. Expone las series ATR, línea de tendencia,
bandas superior/inferior, dirección, retests y pasos estructurales para que un
futuro motor breakout las consuma. Por ahora no incorpora reglas de trading.
Consulta `strategies/trend_impulse_channels/README.md` para la API y parámetros.

### Trend Impulse Channels Breakout

La carpeta `strategies/trend_impulse_channels/` contiene indicador Pine-portado, motor breakout, exportador Excel y motor Live paper persistente. Comandos: `/backtest_tic`, `/tic_live add|remove|list` y `/tic_status`. El porcentaje de TP1 se configura por ejecución/suscripción. Ver `strategies/trend_impulse_channels/README.md` para las reglas y ejemplos.


## Optimización de consumo (V2.7)

- `get_kline_history(..., start_time=...)` pagina hacia delante desde el checkpoint. El histórico profundo (10.000 velas) solo se descarga al inicializar/reconstruir; las revisiones normales solicitan únicamente la página incremental (máximo 200 velas).
- TIC Live y RSI Live revisan velas cerradas cada 30 segundos; TTR mantiene su supervisor y sus comprobaciones intrabar por WebSocket. No se modifican señales, SL, TP ni la recuperación de posiciones.
- PostgreSQL/Supabase utiliza un pool compartido y acotado de conexiones (`psycopg_pool`) en lugar de abrir una conexión física por consulta. Variables opcionales: `TTR_DB_POOL_MIN=1` y `TTR_DB_POOL_MAX=4` (máximo permitido por el código: 6).
- Las cotizaciones rápidas de TTR se mantienen en memoria y se persisten como máximo cada 60 segundos cuando no hay una vela nueva; los cambios de posición, operaciones, eventos y cierres de vela siguen persistiendo inmediatamente. Los mensajes INFO de finalización de cada ciclo TTR pasan a DEBUG para reducir ruido de logs. Los errores y transiciones de salud se conservan.
- Se mantienen tablas, datos, checkpoints, historial y operaciones existentes; no hay borrados ni migraciones destructivas.

## Nueva estrategia: Iván Scherman (3 velas bajistas)

Se incorpora el motor `strategies/ivan_scherman/` con backtesting y seguimiento paper live diario. Consulta `strategies/ivan_scherman/README.md` para reglas, parámetros, comandos Telegram y endpoints API.

Comandos: `/backtest_ivan BTCUSDT 1d 1000`, `/ivan_live start BTCUSDT`, `/ivan_status`, `/ivan_history BTCUSDT` y `/ivan_stats`. No se envían órdenes reales.


## Exportación de resultados Live TIC / TTR

El comando `/live_export` genera un Excel a partir de las operaciones y eventos que los supervisores TIC Live y TTR Live han guardado en la base de datos. No vuelve a ejecutar backtests ni depende de las velas históricas disponibles en el exchange.

Uso:
- `/live_export` — exporta todos los símbolos de TIC y TTR.
- `/live_export BTCUSDT` — limita el informe a ese símbolo en ambas estrategias.

El libro incluye:
- `Resumen`: operaciones cerradas/abiertas, acierto, profit factor, PnL bruto realizado y drawdown por estrategia, símbolo y temporalidad.
- `Operaciones`: cada operación con entrada, salida, estado, precios, PnL y datos persistidos.
- `Eventos`: entradas, cierres, TP, SL y otros eventos registrados por cada motor.
- `Configuración`: parámetros y última vela procesada por suscripción.
- `Curva por símbolo`: evolución de operaciones cerradas separada por estrategia/símbolo. TIC acumula PnL en USDT; TTR compone el PnL porcentual desde un índice 100. No se mezclan monedas ni unidades. El resumen sí incluye los cierres parciales ya realizados en operaciones que siguen abiertas.

**Importante para evaluar rentabilidad:** los motores Live actuales registran PnL bruto y no descuentan comisiones, slippage ni funding. El Excel lo deja indicado; por tanto, no debe interpretarse como rentabilidad neta real hasta incorporar esos costes. Las operaciones abiertas se muestran, pero no se marcan a mercado ni se incluyen en PnL realizado. Los registros históricos empiezan cuando cada suscripción fue activada; no son un backfill completo de períodos anteriores.

## Análisis neto de TIC/TTR Live

Consulta `LIVE_ANALYSIS_README.md` para configurar y usar `/live_analysis`. El comando genera un informe independiente con estimación de comisiones, slippage y funding, curvas de capital por mercado, comparación TIC/TTR y advertencias de calidad de datos. No modifica los motores Live.

## Backtesting multi-activo (TIC y TTR)

El comando `/backtest_multi` ejecuta una de las dos estrategias sobre varios símbolos en una sola solicitud. No obliga a ejecutar TIC y TTR juntas: selecciona `tic` o `ttr`.

Ejemplos:

- `/backtest_multi tic BTCUSDT,ETHUSDT,SOLUSDT 1h 1000 --tp1 50 --risk-usdt 10 --fee 0.05 --sl-candles 2`
- `/backtest_multi ttr BTCUSDT,ETHUSDT,SOLUSDT 15m 1000 --tp 25,25,25,25 --dir Both --fee 0.05 --slippage 0.02 --nominal 2`
- `/backtest_multi tic BTCUSDT,ETHUSDT 1h 2026-01-01 2026-03-01 --risk-usdt 10`

Entrega un resumen por símbolo y un Excel con resumen, operaciones, errores de descarga/procesamiento y supuestos. Los símbolos se procesan de forma independiente; el PnL consolidado es una suma de ledgers, no una simulación de margen compartido. Para TTR, `--nominal` convierte el PnL porcentual de cada operación a USDT con un nominal fijo por operación. Las fechas se interpretan en UTC. Los motores originales TIC/TTR siguen siendo la fuente de las señales y reglas de ejecución.


## Diagnóstico del backtest multi-activo (actualización)

El comando `/backtest_multi` ahora normaliza timestamps Unix en segundos o milisegundos
antes de filtrar operaciones, informa cobertura del período solicitado, fechas reales
del histórico, velas de calentamiento, operaciones detectadas antes/después del filtro,
rupturas LONG/SHORT candidatas y un diagnóstico por símbolo. El Excel incluye la hoja
`Diagnóstico`.

Para TIC se reutiliza directamente `strategies.trend_impulse_channels.engine.run_backtest`,
el mismo motor llamado por `/backtest_tic`; con idénticos OHLC, tiempos y parámetros,
la lógica de generación de operaciones es la misma. La diferencia del multi-backtest
queda limitada a la carga de datos, el filtrado del período y la agregación por símbolo.
Los resultados sin operaciones ya no deben interpretarse sin revisar primero la hoja
`Diagnóstico`, especialmente la cobertura de velas y el conteo de señales previas al filtro.


## Corrección de paginación del histórico Bitunix

`get_kline_history()` distingue ahora explícitamente dos casos:
- Solo `start_time`: paginación hacia delante para sincronización incremental/Live.
- `start_time` y `end_time`: paginación hacia atrás desde `end_time`, para recuperar rangos históricos completos y sus velas de calentamiento.

En rangos históricos se avanza con `endTime = oldest_time - 1`, se deduplican velas por timestamp y se detiene al alcanzar el límite inicial. Se añadieron pruebas que verifican la recuperación de más de 200 velas, la conservación del modo incremental Live y el corte en el límite del rango.
