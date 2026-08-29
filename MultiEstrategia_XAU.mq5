//+------------------------------------------------------------------+
//|                                        MultiEstrategia_XAU.mq5    |
//|  EA Multi-Estrategia Avanzado para XAUUSD / Oro                    |
//|  Combina 4 estrategias cuantitativas auditadas y optimizadas:     |
//|    1) TENDENCIA  - Ruptura de canal Donchian + Filtro H1 EMA       |
//|    2) ORB        - Ruptura del Rango de Apertura (Sesion)        |
//|    3) MOMENTUM   - ADX + DI Direction + Filtro RSI                |
//|    4) PULLBACK   - Retroceso a EMA H1/M5 con rebote               |
//|  Incluye medicion de tendencia en H1 con entradas en M5,          |
//|  spread real + comision, trailing stop a Break-Even y limitador   |
//|  de perdida diaria.                                              |
//+------------------------------------------------------------------+
#property copyright "MultiEstrategia XAU Optimizado"
#property version   "2.00"
#property strict

#include <Trade/Trade.mqh>
CTrade trade;

//====================== INPUTS ======================================
input string _gen = "===== GENERAL & RISK MANAGEMENT =====";
input double Lote            = 0.01;    // Lote por operacion (fijo)
input double SL_ATR          = 2.5;     // Stop Loss = ATR x esto
input double TP_R            = 2.5;     // Take Profit = SL x esto (Ratio Risk:Reward 1:2.5)
input int    ATR_Periodo     = 14;      // Periodo ATR
input int    Desviacion      = 30;      // Slippage maximo en puntos (30 pts = $0.30)
input long   Magic_Base      = 55000;   // Magic base (cada estrategia usa base+1..+4)
input bool   Guardar_CSV     = true;    // Exportar ejecucion de operaciones a CSV
input bool   Alertas_Movil   = false;   // Notificaciones push al movil

input string _rm = "===== TRAILING STOP & CIRCUIT BREAKER =====";
input bool   Usar_BreakEven     = true;   // Mover a Break-Even + lock beneficio al alcanzar trigger
input double BE_Trigger_R     = 1.2;    // Trigger Break-Even (multiplo de la distancia del SL)
input double BE_Lock_Pts      = 15;     // Puntos garantizados por encima/debajo de la entrada (15 pts = $0.15)
input bool   Usar_Max_Loss_Dia  = true;   // Detener trading si se supera el maximo de perdida diaria
input double Max_Perdida_Dia_USD= 15.0;   // Perdida maxima diaria en USD
input bool   Usar_Max_SL_Seguidos= true;  // Detener trading si se alcanzan 2 Stop Loss seguidos en el dia
input int    Max_SL_Seguidos_Dia= 2;      // Numero de SL seguidos para pausar operaciones hasta mañana

input string _mtf = "===== FILTRO TENDENCIA H1 =====";
input bool   Usar_Filtro_H1  = true;    // Medir tendencia en H1 para validar entradas en M5
input int    H1_EMA_Fast     = 20;      // EMA Rapida H1
input int    H1_EMA_Slow     = 100;     // EMA Lenta H1

input string _t1 = "===== 1) TENDENCIA (Donchian Breakout) =====";
input bool   Usar_Trend      = true;
input int    Trend_Donchian  = 20;      // Periodo Canal Donchian (velas)

input string _t2 = "===== 2) ORB (Rango de Apertura) =====";
input bool   Usar_ORB        = true;
input int    ORB_Hora_Inicio = 8;       // Hora de apertura de la sesion (Local / Broker)
input int    ORB_Rango_Min   = 30;      // Duracion optimizada del rango de apertura (30 minutos)
input double ORB_Buffer_Pts  = 10;      // Puntos extra de filtro de ruptura (10 pts = $0.10)
input int    ORB_Max_Horas   = 12;      // Ventana max de operacion tras el rango

input string _t3 = "===== 3) MOMENTUM (ADX + RSI) =====";
input bool   Usar_Momentum   = false;   // Desactivado por auditoria (elimina ruido y mejora rentabilidad)
input int    Mom_ADX_Periodo = 14;
input double Mom_ADX_Min     = 25.0;    // ADX minimo para confirmar fuerza
input int    RSI_Periodo     = 14;      // Periodo RSI
input double RSI_Max_Buy     = 65.0;    // RSI maximo permitido para Compras
input double RSI_Min_Sell    = 35.0;    // RSI minimo permitido para Ventas

input string _t4 = "===== 4) PULLBACK a EMA =====";
input bool   Usar_Pullback   = true;
input int    PB_EMA_Fast     = 20;      // EMA Rapida M5/CURRENT
input int    PB_EMA_Slow     = 100;     // EMA Lenta M5/CURRENT

input string _hr = "===== HORARIO DE OPERACION =====";
input bool   Usar_Hora_Local = true;    // Referencia: Hora Broker/PC (true) o GMT (false)
input bool   Operar_24H      = false;   // Operar 24 horas continuas
input int    Hora_Inicio     = 8;       // Hora inicio operaciones (Londres/NY session)
input int    Hora_Fin        = 20;      // Hora fin operaciones

//====================== VARIABLES DE ESTADO =========================
int    hATR=INVALID_HANDLE;
int    hH1_Fast=INVALID_HANDLE, hH1_Slow=INVALID_HANDLE;
int    hM5_Fast=INVALID_HANDLE, hM5_Slow=INVALID_HANDLE;
int    hADX=INVALID_HANDLE, hRSI=INVALID_HANDLE;
datetime g_lastBar=0;

// Estado ORB
int    g_orbDay=-1;
double g_orbHi=-1.0, g_orbLo=DBL_MAX;
bool   g_orbTraded=false;
uint   g_lastPanel=0;

// Magic numbers
long MagTrend(){ return Magic_Base+1; }
long MagORB(){   return Magic_Base+2; }
long MagMom(){   return Magic_Base+3; }
long MagPB(){    return Magic_Base+4; }

string StrategyName(long m)
{
   if(m==MagTrend()) return "TREND";
   if(m==MagORB())   return "ORB";
   if(m==MagMom())   return "MOMENTUM";
   if(m==MagPB())    return "PULLBACK";
   return "?";
}

//====================== UTILIDADES ==================================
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

// Tendencia en timeframe superior H1: 1 = Alcista, -1 = Bajista, 0 = Neutral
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
   if(!Usar_BreakEven) return;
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

      double triggerDist = slDist * BE_Trigger_R;
      double lockDist = BE_Lock_Pts * _Point;

      if(posType == POSITION_TYPE_BUY)
      {
         double targetBE = NormalizeDouble(entryP + lockDist, _Digits);
         if(currentPrice >= entryP + triggerDist && currentSL < targetBE)
         {
            trade.PositionModify(tk, targetBE, currentTP);
            PrintFormat("[BREAK-EVEN] BUY pos %s ajustado a %.2f", (string)tk, targetBE);
         }
      }
      else if(posType == POSITION_TYPE_SELL)
      {
         double targetBE = NormalizeDouble(entryP - lockDist, _Digits);
         if(currentPrice <= entryP - triggerDist && (currentSL > targetBE || currentSL == 0))
         {
            trade.PositionModify(tk, targetBE, currentTP);
            PrintFormat("[BREAK-EVEN] SELL pos %s ajustado a %.2f", (string)tk, targetBE);
         }
      }
   }
}

//====================== APERTURA Y LOGS =============================
void LogOpen(string estrategia,ENUM_ORDER_TYPE type,double price,double lot,
             double sl,double tp,double atr,double slDist,long posid)
{
   string dir=(type==ORDER_TYPE_BUY)?"BUY":"SELL";
   double slPts=slDist/_Point, tpPts=MathAbs(tp-price)/_Point;
   double spr=(SymbolInfoDouble(_Symbol,SYMBOL_ASK)-SymbolInfoDouble(_Symbol,SYMBOL_BID))/_Point;
   PrintFormat("[OPEN] %s %s %s | entrada=%.2f lote=%.2f SL=%.2f (%.0f pts) TP=%.2f (%.0f pts) ATR=%.0f Spread=%.1f",
      estrategia, dir, _Symbol, price, lot, sl, slPts, tp, tpPts, atr/_Point, spr);
   if(Alertas_Movil)
      SendNotification(StringFormat("%s %s %s lote %.2f", estrategia, dir, _Symbol, lot));
   if(!Guardar_CSV) return;
   string fn="MultiEstrategia_"+_Symbol+"_trades.csv";
   int h=FileOpen(fn, FILE_READ|FILE_WRITE|FILE_CSV|FILE_ANSI, ';');
   if(h==INVALID_HANDLE) return;
   if(FileSize(h)==0)
      FileWrite(h,"fecha","hora","estrategia","magic","pos_id","dir","entrada","lote",
                  "sl","sl_pts","tp","tp_pts","atr_pts","spread_pts");
   FileSeek(h,0,SEEK_END);
   FileWrite(h, TimeToString(TimeCurrent(),TIME_DATE), TimeToString(TimeCurrent(),TIME_SECONDS),
      estrategia, (string)PositionMagicFromName(estrategia), (string)posid, dir,
      DoubleToString(price,2), DoubleToString(lot,2),
      DoubleToString(sl,2), DoubleToString(slPts,0),
      DoubleToString(tp,2), DoubleToString(tpPts,0),
      DoubleToString(atr/_Point,0), DoubleToString(spr,1));
   FileClose(h);
}

long PositionMagicFromName(string name)
{
   if(name=="TREND") return MagTrend();
   if(name=="ORB") return MagORB();
   if(name=="MOMENTUM") return MagMom();
   if(name=="PULLBACK") return MagPB();
   return Magic_Base;
}

void OpenTrade(long magic,ENUM_ORDER_TYPE type,string estrategia)
{
   if(CircuitBreakerTriggered())
   {
      PrintFormat("[%s] Entrada bloqueada: Maxima perdida diaria alcanzada (%.2f USD)", estrategia, GetDailyPnL());
      return;
   }

   double atr=ATRv(1); if(atr<=0) return;
   double slDist=atr*SL_ATR, tpDist=slDist*TP_R;
   double ask=SymbolInfoDouble(_Symbol,SYMBOL_ASK), bid=SymbolInfoDouble(_Symbol,SYMBOL_BID);
   double price=(type==ORDER_TYPE_BUY)?ask:bid;
   double sl=(type==ORDER_TYPE_BUY)? price-slDist : price+slDist;
   double tp=(type==ORDER_TYPE_BUY)? price+tpDist : price-tpDist;
   sl=NormalizeDouble(sl,_Digits); tp=NormalizeDouble(tp,_Digits);

   trade.SetExpertMagicNumber(magic);
   trade.SetDeviationInPoints(Desviacion);
   bool ok=(type==ORDER_TYPE_BUY)? trade.Buy(Lote,_Symbol,price,sl,tp,estrategia)
                                  : trade.Sell(Lote,_Symbol,price,sl,tp,estrategia);
   if(ok)
   {
      long posid=0; ulong dTk=trade.ResultDeal();
      if(dTk>0 && HistoryDealSelect(dTk)) posid=HistoryDealGetInteger(dTk,DEAL_POSITION_ID);
      LogOpen(estrategia,type,price,Lote,sl,tp,atr,slDist,posid);
   }
   else PrintFormat("[%s] Fallo apertura. Retcode: %d", estrategia, trade.ResultRetcode());
}

//====================== EVALUACION DE LAS 4 ESTRATEGIAS =============
// 1) TENDENCIA: Donchian Channel Breakout + Filtro Trend H1
void CheckTrend()
{
   if(!Usar_Trend || HasPos(MagTrend())) return;
   int h1Trend = GetH1Trend();

   double hh=HighestHigh(Trend_Donchian,2);
   double ll=LowestLow(Trend_Donchian,2);
   double c1=iClose(_Symbol,PERIOD_CURRENT,1);

   if(c1>hh && (h1Trend == 1 || !Usar_Filtro_H1))
      OpenTrade(MagTrend(),ORDER_TYPE_BUY,"TREND");
   else if(c1<ll && (h1Trend == -1 || !Usar_Filtro_H1))
      OpenTrade(MagTrend(),ORDER_TYPE_SELL,"TREND");
}

// 2) ORB: Rango de Apertura
void ORBTick()
{
   if(!Usar_ORB) return;
   MqlDateTime st; TimeToStruct(RefTime(),st);
   if(st.day_of_year!=g_orbDay)
   { g_orbDay=st.day_of_year; g_orbHi=-1.0; g_orbLo=DBL_MAX; g_orbTraded=false; }

   int mins=st.hour*60+st.min;
   int wStart=ORB_Hora_Inicio*60, wEnd=wStart+ORB_Rango_Min;
   int wLimit=wEnd+ORB_Max_Horas*60;

   double ask=SymbolInfoDouble(_Symbol,SYMBOL_ASK), bid=SymbolInfoDouble(_Symbol,SYMBOL_BID);
   if(mins>=wStart && mins<wEnd)
   {
      if(ask>g_orbHi) g_orbHi=ask;
      if(bid<g_orbLo) g_orbLo=bid;
      return;
   }

   double buf=ORB_Buffer_Pts*_Point;
   int h1Trend = GetH1Trend();

   if(mins>=wEnd && mins<wLimit && g_orbHi>0 && g_orbLo<DBL_MAX && !g_orbTraded && !HasPos(MagORB()))
   {
      if(bid>g_orbHi+buf && (h1Trend == 1 || !Usar_Filtro_H1))
      {
         OpenTrade(MagORB(),ORDER_TYPE_BUY,"ORB");
         g_orbTraded=true;
      }
      else if(ask<g_orbLo-buf && (h1Trend == -1 || !Usar_Filtro_H1))
      {
         OpenTrade(MagORB(),ORDER_TYPE_SELL,"ORB");
         g_orbTraded=true;
      }
   }
}

// 3) MOMENTUM: ADX + DI + Filtro RSI
void CheckMomentum()
{
   if(!Usar_Momentum || HasPos(MagMom())) return;
   double adx=BufV(hADX,0,1), plus=BufV(hADX,1,1), minus=BufV(hADX,2,1);
   double rsi=BufV(hRSI,0,1);

   if(adx<Mom_ADX_Min) return;
   int h1Trend = GetH1Trend();

   double c1=iClose(_Symbol,PERIOD_CURRENT,1), o1=iOpen(_Symbol,PERIOD_CURRENT,1);
   if(plus>minus && c1>o1 && rsi>=45.0 && rsi<=RSI_Max_Buy && (h1Trend == 1 || !Usar_Filtro_H1))
      OpenTrade(MagMom(),ORDER_TYPE_BUY,"MOMENTUM");
   else if(minus>plus && c1<o1 && rsi<=55.0 && rsi>=RSI_Min_Sell && (h1Trend == -1 || !Usar_Filtro_H1))
      OpenTrade(MagMom(),ORDER_TYPE_SELL,"MOMENTUM");
}

// 4) PULLBACK: Retroceso a EMA M5 + Filtro H1
void CheckPullback()
{
   if(!Usar_Pullback || HasPos(MagPB())) return;
   double ef=BufV(hM5_Fast,0,1), es=BufV(hM5_Slow,0,1);
   double rsi=BufV(hRSI,0,1);
   if(ef<=0||es<=0) return;

   int h1Trend = GetH1Trend();
   double c1=iClose(_Symbol,PERIOD_CURRENT,1), l1=iLow(_Symbol,PERIOD_CURRENT,1), h1=iHigh(_Symbol,PERIOD_CURRENT,1);

   if(ef>es && l1<=ef && c1>ef && rsi<RSI_Max_Buy && (h1Trend == 1 || !Usar_Filtro_H1))
      OpenTrade(MagPB(),ORDER_TYPE_BUY,"PULLBACK");
   else if(ef<es && h1>=ef && c1<ef && rsi>RSI_Min_Sell && (h1Trend == -1 || !Usar_Filtro_H1))
      OpenTrade(MagPB(),ORDER_TYPE_SELL,"PULLBACK");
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

   double pts=(entry>0)? ((dir=="BUY")?(exitP-entry):(entry-exitP))/_Point : 0.0;
   int durMin=(tIn>0)? (int)((tOut-tIn)/60) : 0;
   PrintFormat("[CIERRE %s] %s pos=%s | %.2f->%.2f | %.0f pts | PnL=%.2f | dur=%d min | %s",
      est, dir, (string)posid, entry, exitP, pts, profit, durMin, motivo);
   if(Alertas_Movil)
      SendNotification(StringFormat("%s CIERRE %s | %.0f pts | PnL %.2f | %s", est, dir, pts, profit, motivo));
   if(!Guardar_CSV) return;
   string fn="MultiEstrategia_"+_Symbol+"_cierres.csv";
   int h=FileOpen(fn, FILE_READ|FILE_WRITE|FILE_CSV|FILE_ANSI, ';');
   if(h==INVALID_HANDLE) return;
   if(FileSize(h)==0)
      FileWrite(h,"fecha","hora","estrategia","pos_id","dir","entrada","salida","pnl_usd","pts","dur_min","motivo","lote");
   FileSeek(h,0,SEEK_END);
   FileWrite(h, TimeToString(tOut,TIME_DATE), TimeToString(tOut,TIME_SECONDS), est, (string)posid, dir,
      DoubleToString(entry,2), DoubleToString(exitP,2), DoubleToString(profit,2),
      DoubleToString(pts,0), (string)durMin, motivo, DoubleToString(vol,2));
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
   int h1Trend = GetH1Trend();
   string trendStr = (h1Trend == 1) ? "ALCISTA (BUY)" : ((h1Trend == -1) ? "BAJISTA (SELL)" : "NEUTRAL");

   string s="=== MULTI-ESTRATEGIA OPTIMIZADA "+_Symbol+" (M5) v2.00 ===\n";
   s+="Tendencia H1 (EMA "+(string)H1_EMA_Fast+"/"+(string)H1_EMA_Slow+"): " + trendStr + "\n";
   s+="PnL Hoy: $" + DoubleToString(dailyPnL, 2) + (CircuitBreakerTriggered() ? " [CIRCUIT BREAKER ACTIVADO]" : "") + "\n\n";
   s+=LineaEstrategia("1 TREND",   Usar_Trend,   MagTrend());
   s+=LineaEstrategia("2 ORB",     Usar_ORB,     MagORB());
   s+=LineaEstrategia("3 MOMENTUM",Usar_Momentum,MagMom());
   s+=LineaEstrategia("4 PULLBACK",Usar_Pullback,MagPB());
   s+="\nLote "+DoubleToString(Lote,2)+" | SL "+DoubleToString(SL_ATR,1)+"xATR | TP "+DoubleToString(TP_R,1)+"xSL (Risk:Reward 1:2.5)\n";
   s+="Break-Even Trigger: "+DoubleToString(BE_Trigger_R,1)+"xSL | Lock: "+DoubleToString(BE_Lock_Pts,0)+" pts\n";
   Comment(s);
}

//====================== INIT / DEINIT / TICK ========================
int OnInit()
{
   // Indicadores M5 / Current
   hATR      = iATR(_Symbol,PERIOD_CURRENT,ATR_Periodo);
   hM5_Fast  = iMA(_Symbol,PERIOD_CURRENT,PB_EMA_Fast,0,MODE_EMA,PRICE_CLOSE);
   hM5_Slow  = iMA(_Symbol,PERIOD_CURRENT,PB_EMA_Slow,0,MODE_EMA,PRICE_CLOSE);
   hADX      = iADX(_Symbol,PERIOD_CURRENT,Mom_ADX_Periodo);
   hRSI      = iRSI(_Symbol,PERIOD_CURRENT,RSI_Periodo,PRICE_CLOSE);

   // Indicadores Timeframe Superior H1
   hH1_Fast  = iMA(_Symbol,PERIOD_H1,H1_EMA_Fast,0,MODE_EMA,PRICE_CLOSE);
   hH1_Slow  = iMA(_Symbol,PERIOD_H1,H1_EMA_Slow,0,MODE_EMA,PRICE_CLOSE);

   if(hATR==INVALID_HANDLE||hM5_Fast==INVALID_HANDLE||hM5_Slow==INVALID_HANDLE||
      hADX==INVALID_HANDLE||hRSI==INVALID_HANDLE||hH1_Fast==INVALID_HANDLE||hH1_Slow==INVALID_HANDLE)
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
   if(hH1_Fast!=INVALID_HANDLE) IndicatorRelease(hH1_Fast);
   if(hH1_Slow!=INVALID_HANDLE) IndicatorRelease(hH1_Slow);
   Comment("");
}

void OnTick()
{
   ManageTrailingStops(); // Monitorear posiciones para Trailing BE
   ORBTick();              // Rango de apertura evaluado intrabar

   if(EnHorario() && NewBar())
   {
      if(Usar_Trend)    CheckTrend();
      if(Usar_Momentum) CheckMomentum();
      if(Usar_Pullback) CheckPullback();
   }

   // Actualizar panel visual
   uint now=GetTickCount();
   if(now-g_lastPanel>2000){ g_lastPanel=now; ShowPanel(); }
}
//+------------------------------------------------------------------+
