//+------------------------------------------------------------------+
//|                                        MultiEstrategia_FX.mq5     |
//|  EA Multi-Estrategia Avanzado para Forex                          |
//|  EUR/USD | GBP/USD | USD/CAD | USD/JPY                             |
//|  Auto-detecta par, ajusta pips/puntos (3 y 5 digitos),            |
//|  aplica filtro de tendencia diaria (D1) y H1, e incluye modulo    |
//|  de Regimenes de Mercado (Tendencial ADX >= 22 / Rango ADX < 22   |
//|  con Bandas de Bollinger + RSI Reversal).                         |
//+------------------------------------------------------------------+
#property copyright "MultiEstrategia FX Optimizado"
#property version   "2.50"
#property strict

#include <Trade/Trade.mqh>
CTrade trade;

//====================== INPUTS ======================================
input string _gen = "===== GENERAL & RISK MANAGEMENT =====";
input bool   Usar_Riesgo_Dinamico= true;  // Usar lotaje dinamico basado en % de riesgo de la cuenta
input double Pct_Riesgo_Cuenta  = 1.0;   // Porcentaje de riesgo por operacion (% del Balance)
input double Lote_Fijo          = 0.10;  // Lotaje fijo si Usar_Riesgo_Dinamico = false
input double SL_ATR          = 2.5;     // Stop Loss = ATR x esto (Ajustado por perfil)
input double TP_R            = 2.5;     // Take Profit = SL x esto (Risk:Reward Ratio)
input int    ATR_Periodo     = 14;      // Periodo ATR
input int    Desviacion      = 20;      // Slippage maximo en puntos (2.0 pips)
input long   Magic_Base      = 77000;   // Magic base (cada estrategia usa base+1..+5)
input bool   Guardar_CSV     = true;    // Exportar ejecucion de operaciones a CSV
input bool   Alertas_Movil   = false;   // Notificaciones push al movil
input bool   Auto_Perfil_Par = true;    // Auto-configurar estrategias optimizadas segun el par detectado

input string _rm = "===== TRAILING STOP & CIRCUIT BREAKER =====";
input bool   Usar_BreakEven     = true;   // Mover a Break-Even + lock beneficio al alcanzar trigger
input double BE_Trigger_R     = 1.2;    // Trigger Break-Even (multiplo de la distancia del SL)
input double BE_Lock_Pips     = 1.5;    // Pips garantizados por encima/debajo de la entrada
input bool   Usar_Max_Loss_Dia  = true;   // Detener trading si se supera el maximo de perdida diaria
input double Max_Perdida_Dia_USD= 50.0;   // Perdida maxima diaria en USD
input bool   Usar_Max_SL_Seguidos= true;  // Detener trading si se alcanzan 2 Stop Loss seguidos en el dia
input int    Max_SL_Seguidos_Dia= 2;      // Numero de SL seguidos para pausar operaciones hasta mañana

input string _mtf = "===== FILTROS DE TENDENCIA & REGIMEN =====";
input bool   Usar_Filtro_Daily = true;    // Medir tendencia en D1 (EMA20 vs EMA50) para sesgo mayor
input int    Daily_EMA_Fast    = 20;      // EMA Rapida D1
input int    Daily_EMA_Slow    = 50;      // EMA Lenta D1
input bool   Usar_Filtro_H1    = true;    // Medir tendencia en H1 para validar entradas M5/H1
input int    H1_EMA_Fast       = 20;      // EMA Rapida H1
input int    H1_EMA_Slow       = 100;     // EMA Lenta H1
input int    Mom_ADX_Periodo   = 14;      // Periodo ADX
input double ADX_Min_Tendencia = 22.0;    // Umbral ADX para clasificar mercado Tendencial vs Rango Lateral

input string _t1 = "===== 1) TENDENCIA (Donchian Breakout) =====";
input bool   Usar_Trend      = true;
input int    Trend_Donchian  = 20;      // Periodo Canal Donchian (velas)

input string _t2 = "===== 2) ORB / RANGO ASIATICO (Breakout) =====";
input bool   Usar_ORB        = true;
input int    ORB_Hora_Inicio = 0;       // Hora inicio rango asiatico (00:00 GMT)
input int    ORB_Rango_Min   = 480;     // Duracion del rango asiatico (480 min = 8 horas para GBPUSD)
input double ORB_Buffer_Pips = 1.0;     // Pips extra de filtro de ruptura
input int    ORB_Max_Horas   = 12;      // Ventana max de operacion tras el rango

input string _t3 = "===== 3) RANGO LATERAL & REVERSION (Bollinger + RSI) =====";
input bool   Usar_Rango_BB   = true;    // Estrategia de reversion a la media para rangos laterales
input int    BB_Periodo      = 20;      // Periodo Bandas de Bollinger
input double BB_Desviacion   = 2.0;     // Desviacion estandar
input int    RSI_Periodo     = 14;      // Periodo RSI
input double RSI_Sobrecompra = 62.0;    // RSI limite sobrecompra para ventas en rango
input double RSI_Sobreventa  = 38.0;    // RSI limite sobreventa para compras en rango

input string _t4 = "===== 4) PULLBACK a EMA =====";
input bool   Usar_Pullback   = true;
input int    PB_EMA_Fast     = 20;      // EMA Rapida M5/CURRENT/H1
input int    PB_EMA_Slow     = 100;     // EMA Lenta M5/CURRENT/H1

input string _hr = "===== HORARIO DE OPERACION =====";
input bool   Usar_Hora_Local = true;    // Referencia: Hora Broker/PC (true) o GMT (false)
input bool   Operar_24H      = true;    // Operar 24 horas continuas en Forex
input int    Hora_Inicio     = 0;       // Hora inicio operaciones
input int    Hora_Fin        = 23;      // Hora fin operaciones

//====================== VARIABLES DE ESTADO Y RUNTIME ===============
int    hATR=INVALID_HANDLE;
int    hH1_Fast=INVALID_HANDLE, hH1_Slow=INVALID_HANDLE;
int    hD1_Fast=INVALID_HANDLE, hD1_Slow=INVALID_HANDLE;
int    hM5_Fast=INVALID_HANDLE, hM5_Slow=INVALID_HANDLE;
int    hADX=INVALID_HANDLE, hRSI=INVALID_HANDLE, hBB=INVALID_HANDLE;
datetime g_lastBar=0;

// Variables dinámicas modificables en runtime
bool   g_usar_trend, g_usar_orb, g_usar_pullback, g_usar_rango_bb;
double g_sl_atr, g_tp_r;
bool   g_usar_breakeven;
double g_be_trigger_r;
int    g_orb_hora_inicio, g_orb_rango_min;

// Estado ORB
int    g_orbDay=-1;
double g_orbHi=-1.0, g_orbLo=DBL_MAX;
bool   g_orbTraded=false;
uint   g_lastPanel=0;

double g_pipScale = 1.0;
double g_pipPoint = 0.0001;

// Magic numbers
long MagTrend(){ return Magic_Base+1; }
long MagORB(){   return Magic_Base+2; }
long MagRange(){ return Magic_Base+3; }
long MagPB(){    return Magic_Base+4; }

string StrategyName(long m)
{
   if(m==MagTrend()) return "TREND";
   if(m==MagORB())   return "ORB";
   if(m==MagRange()) return "RANGE";
   if(m==MagPB())    return "PULLBACK";
   return "?";
}

long PositionMagicFromName(string name)
{
   if(name=="TREND") return MagTrend();
   if(name=="ORB") return MagORB();
   if(name=="RANGE") return MagRange();
   if(name=="PULLBACK") return MagPB();
   return Magic_Base;
}

// Auto detect pair profile and adjust runtime options
void ApplyPairOptimizationProfile()
{
   // Copy inputs to runtime variables
   g_usar_trend      = Usar_Trend;
   g_usar_orb        = Usar_ORB;
   g_usar_rango_bb   = Usar_Rango_BB;
   g_usar_pullback   = Usar_Pullback;
   g_sl_atr          = SL_ATR;
   g_tp_r            = TP_R;
   g_usar_breakeven  = Usar_BreakEven;
   g_be_trigger_r    = BE_Trigger_R;
   g_orb_hora_inicio = ORB_Hora_Inicio;
   g_orb_rango_min   = ORB_Rango_Min;

   if(!Auto_Perfil_Par) return;

   string sym = _Symbol;
   StringToUpper(sym);

   if(StringFind(sym, "EURUSD") >= 0)
   {
      g_usar_trend = true; g_usar_orb = false; g_usar_rango_bb = true; g_usar_pullback = false;
      g_sl_atr = 2.0; g_tp_r = 2.5; g_usar_breakeven = false; g_be_trigger_r = 1.2;
      Print("[PROFILER] Perfil cargado para EURUSD: Donchian Trend + BB Range SL=2.0x TP=2.5x");
   }
   else if(StringFind(sym, "GBPUSD") >= 0)
   {
      g_usar_trend = true; g_usar_orb = true; g_usar_rango_bb = true; g_usar_pullback = false;
      g_orb_hora_inicio = 0; g_orb_rango_min = 480;
      g_sl_atr = 2.5; g_tp_r = 2.5; g_usar_breakeven = true; g_be_trigger_r = 1.0;
      Print("[PROFILER] Perfil cargado para GBPUSD: London Asian Breakout + BB Range SL=2.5x TP=2.5x");
   }
   else if(StringFind(sym, "USDCAD") >= 0)
   {
      g_usar_trend = false; g_usar_orb = false; g_usar_rango_bb = true; g_usar_pullback = true;
      g_sl_atr = 2.5; g_tp_r = 2.5; g_usar_breakeven = true; g_be_trigger_r = 1.5;
      Print("[PROFILER] Perfil cargado para USDCAD: EMA Pullback + BB Range SL=2.5x TP=2.5x");
   }
   else if(StringFind(sym, "USDJPY") >= 0)
   {
      g_usar_trend = true; g_usar_orb = true; g_usar_rango_bb = true; g_usar_pullback = true;
      g_orb_hora_inicio = 0; g_orb_rango_min = 360;
      g_sl_atr = 2.5; g_tp_r = 3.0; g_usar_breakeven = true; g_be_trigger_r = 2.0;
      Print("[PROFILER] Perfil cargado para USDJPY: Tokyo Breakout + BB Range + Pullback SL=2.5x TP=3.0x");
   }
}

// Calculo de Lotaje basado en Riesgo de Cuenta y Distancia de Stop Loss
double CalculateLotSize(double sl_distance)
{
   if(!Usar_Riesgo_Dinamico) return Lote_Fijo;
   if(sl_distance <= 0) return Lote_Fijo;

   double balance = AccountInfoDouble(ACCOUNT_BALANCE);
   double riskUSD = balance * (Pct_Riesgo_Cuenta / 100.0);
   double tickSize = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   double tickValue = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE);

   if(tickSize <= 0 || tickValue <= 0) return Lote_Fijo;

   double slTicks = sl_distance / tickSize;
   double riskPerLot = slTicks * tickValue;

   if(riskPerLot <= 0) return Lote_Fijo;

   double rawLot = riskUSD / riskPerLot;
   double minLot = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double maxLot = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   double stepLot= SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);

   double lot = MathFloor(rawLot / stepLot) * stepLot;
   lot = MathMax(minLot, MathMin(maxLot, lot));

   return NormalizeDouble(lot, 2);
}

//====================== UTILIDADES Y PIP CONVERSION =================
datetime RefTime(){ return (Usar_Hora_Local? TimeLocal() : TimeGMT()); }

bool NewBar()
{
   datetime t=iTime(_Symbol,PERIOD_CURRENT,0);
   if(t!=g_lastBar){ g_lastBar=t; return true; }
   return false;
}

double BufV(int handle,int buf,int shift)
{
   double b[]; ArraySetAsSeries(b,true);
   if(handle==INVALID_HANDLE || CopyBuffer(handle,buf,shift,1,b)<1) return 0.0;
   return b[0];
}

double ATRv(int sh){ return BufV(hATR,0,sh); }

double HighestHigh(int count,int startShift)
{
   double m=-DBL_MAX;
   for(int i=0;i<count;i++){ double h=iHigh(_Symbol,PERIOD_CURRENT,startShift+i); if(h>m) m=h; }
   return m;
}

double LowestLow(int count,int startShift)
{
   double m=DBL_MAX;
   for(int i=0;i<count;i++){ double l=iLow(_Symbol,PERIOD_CURRENT,startShift+i); if(l<m) m=l; }
   return m;
}

bool EnHorario()
{
   if(Operar_24H) return true;
   MqlDateTime t; TimeToStruct(RefTime(),t);
   if(Hora_Inicio<=Hora_Fin) return (t.hour>=Hora_Inicio && t.hour<=Hora_Fin);
   return (t.hour>=Hora_Inicio || t.hour<=Hora_Fin);
}

// Tendencia en Daily (D1): 1 = Alcista, -1 = Bajista, 0 = Neutral
int GetDailyTrend()
{
   if(!Usar_Filtro_Daily) return 0;
   double ef = BufV(hD1_Fast, 0, 1);
   double es = BufV(hD1_Slow, 0, 1);
   if(ef <= 0 || es <= 0) return 0;
   if(ef > es) return 1;
   if(ef < es) return -1;
   return 0;
}

// Tendencia en H1: 1 = Alcista, -1 = Bajista, 0 = Neutral
int GetH1Trend()
{
   if(!Usar_Filtro_H1) return 0;
   double ef = BufV(hH1_Fast, 0, 1);
   double es = BufV(hH1_Slow, 0, 1);
   if(ef <= 0 || es <= 0) return 0;
   if(ef > es) return 1;
   if(ef < es) return -1;
   return 0;
}

// Validar alineacion de tendencia MTF (D1 + H1)
bool IsTrendAligned(int dir)
{
   if(Usar_Filtro_Daily && GetDailyTrend() != dir) return false;
   if(Usar_Filtro_H1 && GetH1Trend() != dir) return false;
   return true;
}

// Calculo PnL acumulado hoy
double GetDailyPnL()
{
   double pnl = 0.0;
   datetime d0 = StringToTime(TimeToString(TimeCurrent(), TIME_DATE));
   if(!HistorySelect(d0, TimeCurrent() + 60)) return 0.0;
   int total = HistoryDealsTotal();
   for(int i = 0; i < total; i++)
   {
      ulong tk = HistoryDealGetTicket(i);
      if(tk == 0) continue;
      if(HistoryDealGetString(tk, DEAL_SYMBOL) != _Symbol) continue;
      if(HistoryDealGetInteger(tk, DEAL_ENTRY) != DEAL_ENTRY_OUT) continue;
      pnl += HistoryDealGetDouble(tk, DEAL_PROFIT) + HistoryDealGetDouble(tk, DEAL_SWAP) + HistoryDealGetDouble(tk, DEAL_COMMISSION);
   }
   return pnl;
}

int GetDailyConsecutiveSL()
{
   int consecutiveSL = 0;
   datetime d0 = StringToTime(TimeToString(TimeCurrent(), TIME_DATE));
   if(!HistorySelect(d0, TimeCurrent() + 60)) return 0;
   int total = HistoryDealsTotal();
   for(int i = 0; i < total; i++)
   {
      ulong tk = HistoryDealGetTicket(i);
      if(tk == 0) continue;
      if(HistoryDealGetString(tk, DEAL_SYMBOL) != _Symbol) continue;
      if(HistoryDealGetInteger(tk, DEAL_ENTRY) != DEAL_ENTRY_OUT) continue;
      long reason = HistoryDealGetInteger(tk, DEAL_REASON);
      if(reason == DEAL_REASON_SL)
         consecutiveSL++;
      else if(reason == DEAL_REASON_TP)
         consecutiveSL = 0;
   }
   return consecutiveSL;
}

bool CircuitBreakerTriggered()
{
   if(Usar_Max_Loss_Dia && GetDailyPnL() <= -Max_Perdida_Dia_USD)
      return true;
   if(Usar_Max_SL_Seguidos && GetDailyConsecutiveSL() >= Max_SL_Seguidos_Dia)
      return true;
   return false;
}

bool HasPos(long magic)
{
   for(int i=PositionsTotal()-1;i>=0;i--)
   {
      ulong tk=PositionGetTicket(i);
      if(tk==0) continue;
      if(PositionGetString(POSITION_SYMBOL)==_Symbol && PositionGetInteger(POSITION_MAGIC)==magic)
         return true;
   }
   return false;
}

// Dynamic Trailing Stop / Break-Even Trailing
void ManageTrailingStops()
{
   if(!g_usar_breakeven) return;
   for(int i=PositionsTotal()-1; i>=0; i--)
   {
      ulong tk = PositionGetTicket(i);
      if(tk == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;

      long posType = PositionGetInteger(POSITION_TYPE);
      double entryP = PositionGetDouble(POSITION_PRICE_OPEN);
      double currentSL = PositionGetDouble(POSITION_PRICE_SL);
      double currentTP = PositionGetDouble(POSITION_PRICE_TP);
      double currentPrice = (posType == POSITION_TYPE_BUY) ? SymbolInfoDouble(_Symbol, SYMBOL_BID) : SymbolInfoDouble(_Symbol, SYMBOL_ASK);

      double slDist = MathAbs(entryP - currentSL);
      if(slDist <= 0) continue;

      double triggerDist = slDist * g_be_trigger_r;
      double lockDist = BE_Lock_Pips * g_pipPoint;

      if(posType == POSITION_TYPE_BUY)
      {
         double targetBE = NormalizeDouble(entryP + lockDist, _Digits);
         if(currentPrice >= entryP + triggerDist && currentSL < targetBE)
         {
            trade.PositionModify(tk, targetBE, currentTP);
            PrintFormat("[BREAK-EVEN] BUY pos %s ajustado a %.*f", (string)tk, _Digits, targetBE);
         }
      }
      else if(posType == POSITION_TYPE_SELL)
      {
         double targetBE = NormalizeDouble(entryP - lockDist, _Digits);
         if(currentPrice <= entryP - triggerDist && (currentSL > targetBE || currentSL == 0))
         {
            trade.PositionModify(tk, targetBE, currentTP);
            PrintFormat("[BREAK-EVEN] SELL pos %s ajustado a %.*f", (string)tk, _Digits, targetBE);
         }
      }
   }
}

//====================== APERTURA Y LOGS =============================
void LogOpen(string estrategia,ENUM_ORDER_TYPE type,double price,double lot,
             double sl,double tp,double atr,double slDist,long posid)
{
   string dir=(type==ORDER_TYPE_BUY)?"BUY":"SELL";
   double slPips=slDist/g_pipPoint, tpPips=MathAbs(tp-price)/g_pipPoint;
   double sprPips=(SymbolInfoDouble(_Symbol,SYMBOL_ASK)-SymbolInfoDouble(_Symbol,SYMBOL_BID))/g_pipPoint;
   PrintFormat("[OPEN] %s %s %s | entrada=%.*f lote=%.2f SL=%.*f (%.1f pips) TP=%.*f (%.1f pips) ATR=%.1f pips Spread=%.1f pips",
      estrategia, dir, _Symbol, _Digits, price, lot, _Digits, sl, slPips, _Digits, tp, tpPips, atr/g_pipPoint, sprPips);
   if(Alertas_Movil)
      SendNotification(StringFormat("%s %s %s lote %.2f", estrategia, dir, _Symbol, lot));
   if(!Guardar_CSV) return;
   string fn="MultiEstrategia_"+_Symbol+"_trades.csv";
   int h=FileOpen(fn, FILE_READ|FILE_WRITE|FILE_CSV|FILE_ANSI, ';');
   if(h==INVALID_HANDLE) return;
   if(FileSize(h)==0)
      FileWrite(h,"fecha","hora","estrategia","magic","pos_id","dir","entrada","lote",
                  "sl","sl_pips","tp","tp_pips","atr_pips","spread_pips");
   FileSeek(h,0,SEEK_END);
   FileWrite(h, TimeToString(TimeCurrent(),TIME_DATE), TimeToString(TimeCurrent(),TIME_SECONDS),
      estrategia, (string)PositionMagicFromName(estrategia), (string)posid, dir,
      DoubleToString(price,_Digits), DoubleToString(lot,2),
      DoubleToString(sl,_Digits), DoubleToString(slPips,1),
      DoubleToString(tp,_Digits), DoubleToString(tpPips,1),
      DoubleToString(atr/g_pipPoint,1), DoubleToString(sprPips,1));
   FileClose(h);
}

void OpenTrade(long magic,ENUM_ORDER_TYPE type,string estrategia, double sl_mult=2.5, double tp_mult=2.5)
{
   if(CircuitBreakerTriggered())
   {
      PrintFormat("[%s] Entrada bloqueada: Circuit Breaker activado (PnL hoy: %.2f USD)", estrategia, GetDailyPnL());
      return;
   }

   double atr=ATRv(1); if(atr<=0) return;
   double slDist=atr*sl_mult, tpDist=slDist*tp_mult;
   double ask=SymbolInfoDouble(_Symbol,SYMBOL_ASK), bid=SymbolInfoDouble(_Symbol,SYMBOL_BID);
   double price=(type==ORDER_TYPE_BUY)?ask:bid;
   double sl=(type==ORDER_TYPE_BUY)? price-slDist : price+slDist;
   double tp=(type==ORDER_TYPE_BUY)? price+tpDist : price-tpDist;
   sl=NormalizeDouble(sl,_Digits); tp=NormalizeDouble(tp,_Digits);

   double tradeLot = CalculateLotSize(slDist);

   trade.SetExpertMagicNumber(magic);
   trade.SetDeviationInPoints(Desviacion);
   bool ok=(type==ORDER_TYPE_BUY)? trade.Buy(tradeLot,_Symbol,price,sl,tp,estrategia)
                                  : trade.Sell(tradeLot,_Symbol,price,sl,tp,estrategia);
   if(ok)
   {
      long posid=0; ulong dTk=trade.ResultDeal();
      if(dTk>0 && HistoryDealSelect(dTk)) posid=HistoryDealGetInteger(dTk,DEAL_POSITION_ID);
      LogOpen(estrategia,type,price,tradeLot,sl,tp,atr,slDist,posid);
   }
   else PrintFormat("[%s] Fallo apertura. Retcode: %d", estrategia, trade.ResultRetcode());
}

//====================== EVALUACION DE LAS ESTRATEGIAS =============
// 1) TENDENCIA: Donchian Channel Breakout (Regimen Tendencial: ADX >= 22)
void CheckTrend()
{
   if(!g_usar_trend || HasPos(MagTrend())) return;
   double adx = BufV(hADX, 0, 1);
   if(adx < ADX_Min_Tendencia) return;

   double hh=HighestHigh(Trend_Donchian,2);
   double ll=LowestLow(Trend_Donchian,2);
   double c1=iClose(_Symbol,PERIOD_CURRENT,1);

   if(c1>hh && IsTrendAligned(1))
      OpenTrade(MagTrend(),ORDER_TYPE_BUY,"TREND", g_sl_atr, g_tp_r);
   else if(c1<ll && IsTrendAligned(-1))
      OpenTrade(MagTrend(),ORDER_TYPE_SELL,"TREND", g_sl_atr, g_tp_r);
}

// 2) ORB / RANGO ASIATICO (Regimen Tendencial: ADX >= 22)
void ORBTick()
{
   if(!g_usar_orb) return;
   MqlDateTime st; TimeToStruct(RefTime(),st);
   if(st.day_of_year!=g_orbDay)
   { g_orbDay=st.day_of_year; g_orbHi=-1.0; g_orbLo=DBL_MAX; g_orbTraded=false; }

   int mins=st.hour*60+st.min;
   int wStart=g_orb_hora_inicio*60, wEnd=wStart+g_orb_rango_min;
   int wLimit=wEnd+ORB_Max_Horas*60;

   double ask=SymbolInfoDouble(_Symbol,SYMBOL_ASK), bid=SymbolInfoDouble(_Symbol,SYMBOL_BID);
   if(mins>=wStart && mins<wEnd)
   {
      if(ask>g_orbHi) g_orbHi=ask;
      if(bid<g_orbLo) g_orbLo=bid;
      return;
   }

   double buf=ORB_Buffer_Pips*g_pipPoint;

   if(mins>=wEnd && mins<wLimit && g_orbHi>0 && g_orbLo<DBL_MAX && !g_orbTraded && !HasPos(MagORB()))
   {
      double adx = BufV(hADX, 0, 1);
      if(adx >= ADX_Min_Tendencia)
      {
         if(bid>g_orbHi+buf && IsTrendAligned(1))
         {
            OpenTrade(MagORB(),ORDER_TYPE_BUY,"ORB", g_sl_atr, g_tp_r);
            g_orbTraded=true;
         }
         else if(ask<g_orbLo-buf && IsTrendAligned(-1))
         {
            OpenTrade(MagORB(),ORDER_TYPE_SELL,"ORB", g_sl_atr, g_tp_r);
            g_orbTraded=true;
         }
      }
   }
}

// 3) RANGO LATERAL & ALTA VOLATILIDAD (Regimen Lateral: ADX < 22)
void CheckRangeBB()
{
   if(!g_usar_rango_bb || HasPos(MagRange())) return;
   double adx = BufV(hADX, 0, 1);
   if(adx >= ADX_Min_Tendencia) return; // Solo opera en consolidaciones laterales

   double bb_low = BufV(hBB, 2, 1); // Lower band
   double bb_high = BufV(hBB, 1, 1); // Upper band
   double rsi = BufV(hRSI, 0, 1);

   double l1=iLow(_Symbol,PERIOD_CURRENT,1);
   double h1=iHigh(_Symbol,PERIOD_CURRENT,1);
   double c1=iClose(_Symbol,PERIOD_CURRENT,1);

   // Reversion en sobreventa
   if(l1 <= bb_low && c1 > bb_low && rsi <= RSI_Sobreventa)
   {
      OpenTrade(MagRange(), ORDER_TYPE_BUY, "RANGE", 1.8, 2.0);
   }
   // Reversion en sobrecompra
   else if(h1 >= bb_high && c1 < bb_high && rsi >= RSI_Sobrecompra)
   {
      OpenTrade(MagRange(), ORDER_TYPE_SELL, "RANGE", 1.8, 2.0);
   }
}

// 4) PULLBACK: Retroceso a EMA M5/H1 + Filtros MTF
void CheckPullback()
{
   if(!g_usar_pullback || HasPos(MagPB())) return;
   double ef=BufV(hM5_Fast,0,1), es=BufV(hM5_Slow,0,1);
   double rsi=BufV(hRSI,0,1);
   if(ef<=0||es<=0) return;

   double c1=iClose(_Symbol,PERIOD_CURRENT,1), l1=iLow(_Symbol,PERIOD_CURRENT,1), h1=iHigh(_Symbol,PERIOD_CURRENT,1);

   if(ef>es && l1<=ef && c1>ef && rsi<RSI_Sobrecompra && IsTrendAligned(1))
      OpenTrade(MagPB(),ORDER_TYPE_BUY,"PULLBACK", g_sl_atr, g_tp_r);
   else if(ef<es && h1>=ef && c1<ef && rsi>RSI_Sobreventa && IsTrendAligned(-1))
      OpenTrade(MagPB(),ORDER_TYPE_SELL,"PULLBACK", g_sl_atr, g_tp_r);
}

//====================== REGISTRO AL CIERRE ==========================
void LogClose(ulong dealTk)
{
   long magic=HistoryDealGetInteger(dealTk,DEAL_MAGIC);
   string est=StrategyName(magic);
   if(est=="?") return;

   long posid=HistoryDealGetInteger(dealTk,DEAL_POSITION_ID);
   long dt=HistoryDealGetInteger(dealTk,DEAL_TYPE);
   string dir=(dt==DEAL_TYPE_SELL)?"BUY":"SELL";
   double exitP=HistoryDealGetDouble(dealTk,DEAL_PRICE), vol=HistoryDealGetDouble(dealTk,DEAL_VOLUME);
   double profit=HistoryDealGetDouble(dealTk,DEAL_PROFIT)+HistoryDealGetDouble(dealTk,DEAL_SWAP)+HistoryDealGetDouble(dealTk,DEAL_COMMISSION);
   datetime tOut=(datetime)HistoryDealGetInteger(dealTk,DEAL_TIME);
   long reason=HistoryDealGetInteger(dealTk,DEAL_REASON);
   string motivo=(reason==DEAL_REASON_SL?"SL":(reason==DEAL_REASON_TP?"TP":(reason==DEAL_REASON_SO?"StopOut":"otro")));
   double entry=0; datetime tIn=0;

   if(HistorySelectByPosition(posid))
   {
      int n=HistoryDealsTotal();
      for(int i=0;i<n;i++)
      {
         ulong d=HistoryDealGetTicket(i);
         if(HistoryDealGetInteger(d,DEAL_POSITION_ID)!=posid) continue;
         if(HistoryDealGetInteger(d,DEAL_ENTRY)==DEAL_ENTRY_IN)
         { entry=HistoryDealGetDouble(d,DEAL_PRICE); tIn=(datetime)HistoryDealGetInteger(d,DEAL_TIME); }
      }
   }

   double pips=(entry>0)? ((dir=="BUY")?(exitP-entry):(entry-exitP))/g_pipPoint : 0.0;
   int durMin=(tIn>0)? (int)((tOut-tIn)/60) : 0;
   PrintFormat("[CIERRE %s] %s pos=%s | %.*f->%.*f | %.1f pips | PnL=%.2f | dur=%d min | %s",
      est, dir, (string)posid, _Digits, entry, _Digits, exitP, pips, profit, durMin, motivo);
   if(Alertas_Movil)
      SendNotification(StringFormat("%s CIERRE %s | %.1f pips | PnL %.2f | %s", est, dir, pips, profit, motivo));
   if(!Guardar_CSV) return;
   string fn="MultiEstrategia_"+_Symbol+"_cierres.csv";
   int h=FileOpen(fn, FILE_READ|FILE_WRITE|FILE_CSV|FILE_ANSI, ';');
   if(h==INVALID_HANDLE) return;
   if(FileSize(h)==0)
      FileWrite(h,"fecha","hora","estrategia","pos_id","dir","entrada","salida","pnl_usd","pips","dur_min","motivo","lote");
   FileSeek(h,0,SEEK_END);
   FileWrite(h, TimeToString(tOut,TIME_DATE), TimeToString(tOut,TIME_SECONDS), est, (string)posid, dir,
      DoubleToString(entry,_Digits), DoubleToString(exitP,_Digits), DoubleToString(profit,2),
      DoubleToString(pips,1), (string)durMin, motivo, DoubleToString(vol,2));
   FileClose(h);
}

void OnTradeTransaction(const MqlTradeTransaction &trans,const MqlTradeRequest &request,const MqlTradeResult &result)
{
   if(trans.type!=TRADE_TRANSACTION_DEAL_ADD) return;
   ulong dealTk=trans.deal;
   if(dealTk==0 || !HistoryDealSelect(dealTk)) return;
   if(HistoryDealGetString(dealTk,DEAL_SYMBOL)!=_Symbol) return;
   if(HistoryDealGetInteger(dealTk,DEAL_ENTRY)!=DEAL_ENTRY_OUT) return;
   LogClose(dealTk);
}

//====================== PANEL (Comment) =============================
void DayStats(long magic,int &ops,double &pnl)
{
   ops=0; pnl=0.0;
   datetime d0=StringToTime(TimeToString(TimeCurrent(),TIME_DATE));
   if(!HistorySelect(d0,TimeCurrent()+60)) return;
   int total=HistoryDealsTotal();
   for(int i=0;i<total;i++)
   {
      ulong tk=HistoryDealGetTicket(i);
      if(tk==0) continue;
      if(HistoryDealGetString(tk,DEAL_SYMBOL)!=_Symbol) continue;
      if(HistoryDealGetInteger(tk,DEAL_MAGIC)!=magic) continue;
      if(HistoryDealGetInteger(tk,DEAL_ENTRY)!=DEAL_ENTRY_OUT) continue;
      pnl+=HistoryDealGetDouble(tk,DEAL_PROFIT)+HistoryDealGetDouble(tk,DEAL_SWAP)+HistoryDealGetDouble(tk,DEAL_COMMISSION);
      ops++;
   }
}

string LineaEstrategia(string name,bool on,long magic)
{
   int ops; double pnl; DayStats(magic,ops,pnl);
   string pos=HasPos(magic)?"  [POS ABIERTA]":"";
   return StringFormat("  %-10s %-4s | hoy: %d ops  PnL %+.2f%s\n", name, (on?"ON":"off"), ops, pnl, pos);
}

void ShowPanel()
{
   double dailyPnL = GetDailyPnL();
   int d1Trend = GetDailyTrend();
   int h1Trend = GetH1Trend();
   string d1Str = (d1Trend == 1) ? "ALCISTA" : ((d1Trend == -1) ? "BAJISTA" : "NEUTRAL");
   string h1Str = (h1Trend == 1) ? "ALCISTA" : ((h1Trend == -1) ? "BAJISTA" : "NEUTRAL");

   string s="=== MULTI-ESTRATEGIA OPTIMIZADA "+_Symbol+" v2.50 ===\n";
   s+="Tendencia D1 (EMA "+(string)Daily_EMA_Fast+"/"+(string)Daily_EMA_Slow+"): " + d1Str + "\n";
   s+="Tendencia H1 (EMA "+(string)H1_EMA_Fast+"/"+(string)H1_EMA_Slow+"): " + h1Str + "\n";
   s+="PnL Hoy: $" + DoubleToString(dailyPnL, 2) + (CircuitBreakerTriggered() ? " [CIRCUIT BREAKER ACTIVADO]" : "") + "\n\n";
   s+=LineaEstrategia("1 TREND",   g_usar_trend,   MagTrend());
   s+=LineaEstrategia("2 ORB/Breakout", g_usar_orb, MagORB());
   s+=LineaEstrategia("3 BB RANGE",g_usar_rango_bb,MagRange());
   s+=LineaEstrategia("4 PULLBACK",g_usar_pullback,MagPB());
   s+="\nGestión de Riesgo: " + (Usar_Riesgo_Dinamico ? DoubleToString(Pct_Riesgo_Cuenta,1)+"% / Op" : "Lote Fijo "+DoubleToString(Lote_Fijo,2)) + "\n";
   s+="SL "+DoubleToString(g_sl_atr,1)+"xATR | TP "+DoubleToString(g_tp_r,1)+"xSL\n";
   s+="Break-Even Trigger: "+DoubleToString(g_be_trigger_r,1)+"xSL | Lock: "+DoubleToString(BE_Lock_Pips,1)+" pips\n";
   Comment(s);
}

//====================== INIT / DEINIT / TICK ========================
int OnInit()
{
   // Auto detect 3 vs 5 decimal digits for pip calculation
   if(_Digits == 3 || _Digits == 5)
   {
      g_pipPoint = _Point * 10.0;
      g_pipScale = 10.0;
   }
   else
   {
      g_pipPoint = _Point;
      g_pipScale = 1.0;
   }

   // Auto configure profile for detected currency pair
   ApplyPairOptimizationProfile();

   // Handles de indicadores
   hATR      = iATR(_Symbol,PERIOD_CURRENT,ATR_Periodo);
   hM5_Fast  = iMA(_Symbol,PERIOD_CURRENT,PB_EMA_Fast,0,MODE_EMA,PRICE_CLOSE);
   hM5_Slow  = iMA(_Symbol,PERIOD_CURRENT,PB_EMA_Slow,0,MODE_EMA,PRICE_CLOSE);
   hADX      = iADX(_Symbol,PERIOD_CURRENT,Mom_ADX_Periodo);
   hRSI      = iRSI(_Symbol,PERIOD_CURRENT,RSI_Periodo,PRICE_CLOSE);
   hBB       = iBands(_Symbol,PERIOD_CURRENT,BB_Periodo,0,BB_Desviacion,PRICE_CLOSE);

   hH1_Fast  = iMA(_Symbol,PERIOD_H1,H1_EMA_Fast,0,MODE_EMA,PRICE_CLOSE);
   hH1_Slow  = iMA(_Symbol,PERIOD_H1,H1_EMA_Slow,0,MODE_EMA,PRICE_CLOSE);

   hD1_Fast  = iMA(_Symbol,PERIOD_D1,Daily_EMA_Fast,0,MODE_EMA,PRICE_CLOSE);
   hD1_Slow  = iMA(_Symbol,PERIOD_D1,Daily_EMA_Slow,0,MODE_EMA,PRICE_CLOSE);

   if(hATR==INVALID_HANDLE||hM5_Fast==INVALID_HANDLE||hM5_Slow==INVALID_HANDLE||
      hADX==INVALID_HANDLE||hRSI==INVALID_HANDLE||hBB==INVALID_HANDLE||
      hH1_Fast==INVALID_HANDLE||hH1_Slow==INVALID_HANDLE||hD1_Fast==INVALID_HANDLE||hD1_Slow==INVALID_HANDLE)
   { Print("Error creando handles de indicadores"); return INIT_FAILED; }

   ShowPanel();
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   if(hATR!=INVALID_HANDLE)     IndicatorRelease(hATR);
   if(hM5_Fast!=INVALID_HANDLE) IndicatorRelease(hM5_Fast);
   if(hM5_Slow!=INVALID_HANDLE) IndicatorRelease(hM5_Slow);
   if(hADX!=INVALID_HANDLE)     IndicatorRelease(hADX);
   if(hRSI!=INVALID_HANDLE)     IndicatorRelease(hRSI);
   if(hBB!=INVALID_HANDLE)      IndicatorRelease(hBB);
   if(hH1_Fast!=INVALID_HANDLE) IndicatorRelease(hH1_Fast);
   if(hH1_Slow!=INVALID_HANDLE) IndicatorRelease(hH1_Slow);
   if(hD1_Fast!=INVALID_HANDLE) IndicatorRelease(hD1_Fast);
   if(hD1_Slow!=INVALID_HANDLE) IndicatorRelease(hD1_Slow);
   Comment("");
}

void OnTick()
{
   ManageTrailingStops(); // Monitorear posiciones para Trailing BE
   ORBTick();              // Rango de apertura evaluado intrabar

   if(EnHorario() && NewBar())
   {
      if(g_usar_trend)    CheckTrend();
      if(g_usar_rango_bb) CheckRangeBB();
      if(g_usar_pullback) CheckPullback();
   }

   // Actualizar panel visual
   uint now=GetTickCount();
   if(now-g_lastPanel>2000){ g_lastPanel=now; ShowPanel(); }
}
//+------------------------------------------------------------------+
