"""Turns indicators into explained signals. No signal is a buy/sell call."""
import math

import numpy as np
import pandas as pd

from . import indicators as I
from . import patterns as P

TF_NAME = {"1d": "Daily", "1w": "Weekly", "1M": "Monthly"}


def f(x, n=2):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) or pd.isna(x) else round(float(x), n)


def sig(name, value, bias, says, confirm, fails, confirmed, weight=1.0, group="trend"):
    return dict(name=name, value=value, bias=bias, says=says, confirm=confirm, fails=fails, confirmed=bool(confirmed),
                weight=weight, group=group)


def signals(df: pd.DataFrame, bench: pd.Series | None = None) -> list[dict]:
    c, n, out = df.close, len(df), []
    last = float(c.iloc[-1])
    volr = float(df.volume.iloc[-1] / df.volume.tail(21).iloc[:-1].mean()) if n > 21 and df.volume.tail(21).iloc[:-1].mean() > 0 else None
    vol_ok = volr is not None and volr > 1.2
    r = f(I.rsi(c).iloc[-1])
    if r is not None:
        b = "bearish" if r < 45 else "bullish" if r > 55 else "neutral"
        zone = ("Overbought zone: tezi strong hai, lekin thakaan ka risk bhi" if r >= 70 else
                "Oversold zone: bahut bikwali ho chuki, bounce ho sakta hai par trend abhi kamzor" if r <= 30 else
                "Buyers thode haavi hain" if r > 55 else "Sellers thode haavi hain" if r < 45 else "Balance mein hai")
        out.append(sig("RSI (14)", r, b, f"RSI {r}. {zone}.", "RSI 50 ke paar tike aur price bhi usi direction mein close de.",
                       "Strong trend mein RSI kaafi din overbought/oversold reh sakta hai.", 40 < r < 70 and b != "neutral", 1, "momentum"))
    m, s, hist = I.macd(c)
    if f(hist.iloc[-1]) is not None:
        up = hist.iloc[-1] > 0
        fresh = np.sign(hist.iloc[-1]) != np.sign(hist.iloc[-4]) if n > 40 else False
        out.append(sig("MACD (12,26,9)", f(m.iloc[-1]), "bullish" if up else "bearish",
                       f"MACD line signal line ke {'upar' if up else 'neeche'} hai{' (naya crossover)' if fresh else ''}: momentum {'badh' if up else 'ghat'} raha hai.",
                       "Histogram lagatar 2-3 candles badhe.", "Sideways market mein baar-baar jhoothe crossover aate hain.",
                       (hist.iloc[-1] > hist.iloc[-2]) == up, 1, "momentum"))
    emas = {k: f(I.ema(c, k).iloc[-1]) for k in (9, 20, 50, 100, 200)}
    if emas[20] and emas[50]:
        al = emas[20] > emas[50]
        b = "bullish" if last > emas[20] and al else "bearish" if last < emas[20] and not al else "neutral"
        out.append(sig("EMA 20/50", f"{emas[20]} / {emas[50]}", b,
                       {"bullish": "Price aur 20 EMA dono 50 EMA ke upar: chhota-medium trend upar.",
                        "bearish": "Price aur 20 EMA dono 50 EMA ke neeche: chhota-medium trend neeche.",
                        "neutral": "Price aur EMAs mix hain: saaf trend nahi."}[b],
                       "Price 20 EMA ke paas aakar wahan se palte.", "Achanak gap ya news se EMA late signal deta hai.", b != "neutral", 1.2))
    if emas[200]:
        up = last > emas[200]
        out.append(sig("EMA 200", emas[200], "bullish" if up else "bearish",
                       f"Price 200 EMA se {abs(last / emas[200] - 1) * 100:.1f}% {'upar' if up else 'neeche'}: lamba trend {'positive' if up else 'kamzor'}.",
                       "Lagatar 3+ closes 200 EMA ke usi taraf.", "200 EMA bahut dheere badalta hai, mod par late hota hai.",
                       ((c.tail(3) > I.ema(c, 200).tail(3)) == up).all(), 1.5))
        x = np.sign((I.sma(c, 50) - I.sma(c, 200)).dropna())
        if len(x) > 20:
            fl = x.tail(20).diff().fillna(0)
            if (fl != 0).any():
                g = x.iloc[-1] > 0
                out.append(sig("MA crossover 50/200", "Golden" if g else "Death", "bullish" if g else "bearish",
                               f"Pichle 20 candles mein {'Golden' if g else 'Death'} Cross hua.", "Volume ke saath trend jaari rahe.",
                               "Range-bound stock mein ye cross aksar ulta pad jata hai.", vol_ok, 1))
    vw = f(I.vwap(df).iloc[-1])
    if vw:
        up = last > vw
        out.append(sig("VWAP (20-session)", vw, "bullish" if up else "bearish",
                       f"Price 20-session average traded price se {'upar' if up else 'neeche'}: recent buyers {'profit' if up else 'loss'} mein hain.",
                       "Volume ke saath VWAP hold ho.", "Bade block deals VWAP ko khiska dete hain.", vol_ok, .8, "volume"))
    ub, mb, lb = (f(x.iloc[-1]) for x in I.bollinger(c))
    if ub:
        pos = (last - lb) / (ub - lb) if ub > lb else .5
        w = (I.bollinger(c)[0] - I.bollinger(c)[2]) / I.bollinger(c)[1]
        sq = w.iloc[-1] <= w.tail(120).quantile(.15) if n > 140 else False
        b = "bullish" if .5 < pos <= 1 else "bearish" if 0 <= pos < .5 else "neutral"
        t = "Price upper band ke bahar: tez chaal, pullback risk." if pos > 1 else "Price lower band ke bahar: tez girawat, bounce ya aur girawat dono possible." if pos < 0 else f"Price band ke {'upari' if pos > .5 else 'nichle'} hisse mein."
        out.append(sig("Bollinger Bands (20,2)", f"{lb} – {ub}", b, t + (" Bands bahut tight hain: bada move aa sakta hai, direction pata nahi." if sq else ""),
                       "Band ke bahar close + volume.", "Trend mein price band ke saath-saath chal sakta hai (band walk).", 0 < pos < 1, .7, "volatility"))
    a, pdi, ndi = (f(x.iloc[-1]) for x in I.adx(df))
    if a is not None:
        b = "neutral" if a < 20 else "bullish" if pdi > ndi else "bearish"
        out.append(sig("ADX (14)", a, b, f"ADX {a}: {'trend kamzor / sideways' if a < 20 else 'trend majboot, direction ' + ('upar' if pdi > ndi else 'neeche')}. +DI {pdi}, -DI {ndi}.",
                       "ADX 25 ke upar aur badhta hua.", "ADX direction nahi, sirf trend ki taaqat batata hai.", a >= 25, 1.2))
    st, tr = I.supertrend(df)
    if f(st.iloc[-1]):
        up = tr.iloc[-1] > 0
        out.append(sig("Supertrend (10,3)", f(st.iloc[-1]), "bullish" if up else "bearish",
                       f"Supertrend {'green (upar)' if up else 'red (neeche)'}; flip level ₹{st.iloc[-1]:.2f}.",
                       "Price flip level se door tike.", "Sideways market mein whipsaw (baar-baar flip).", abs(last / st.iloc[-1] - 1) > .02, 1))
    k, d = (f(x.iloc[-1]) for x in I.stoch_rsi(c))
    if k is not None and d is not None:
        b = "bullish" if k > d and k < 80 else "bearish" if k < d and k > 20 else "neutral"
        out.append(sig("Stochastic RSI", f"{k} / {d}", b, f"K {k}, D {d}: bahut short-term momentum {b}.", "20 ke neeche se upar (ya 80 ke upar se neeche) cross.",
                       "Bahut sensitive hai, akela use na karein.", k < 20 or k > 80, .5, "momentum"))
    if n > 30 and df.volume.sum() > 0:
        ob = I.obv(df)
        up = ob.iloc[-1] > ob.rolling(20).mean().iloc[-1]
        agree = up == (last > c.rolling(20).mean().iloc[-1])
        out.append(sig("OBV", "rising" if up else "falling", "bullish" if up else "bearish",
                       f"Volume {'kharidari' if up else 'bikwali'} ki taraf hai{'' if agree else ' lekin price ulti direction mein: divergence par dhyan dein'}.",
                       "OBV aur price dono saath chalein.", "Ek din ka asamanya volume OBV bigaad deta hai.", agree, .8, "volume"))
    ich = {x: f(v.iloc[-1]) for x, v in I.ichimoku(df).items()}
    if ich["span_b"] and ich["span_a"]:
        hi, lo = max(ich["span_a"], ich["span_b"]), min(ich["span_a"], ich["span_b"])
        b = "bullish" if last > hi else "bearish" if last < lo else "neutral"
        out.append(sig("Ichimoku Cloud", f"{lo} – {hi}", b, f"Price cloud ke {'upar' if b == 'bullish' else 'neeche' if b == 'bearish' else 'andar (faisla baaki)'} hai.",
                       "Tenkan bhi Kijun ke usi taraf ho.", "Cloud ke andar signals bharosemand nahi.",
                       b != "neutral" and ((ich["tenkan"] or 0) > (ich["kijun"] or 0)) == (b == "bullish"), 1))
    if n > 21:
        roc = (last / c.iloc[-21] - 1) * 100
        out.append(sig("Momentum (20)", f"{roc:.1f}%", "bullish" if roc > 3 else "bearish" if roc < -3 else "neutral",
                       f"Pichli 20 candles mein {roc:+.1f}% move.", "Volume saath de.", "Tez momentum ke baad mean reversion aam hai.", vol_ok, .8, "momentum"))
    if bench is not None and n > 63:
        j = pd.concat([c, bench], axis=1, join="inner").dropna()
        if len(j) > 63:
            rs = ((j.iloc[-1, 0] / j.iloc[-64, 0]) / (j.iloc[-1, 1] / j.iloc[-64, 1]) - 1) * 100
            out.append(sig("Relative strength vs NIFTY (63)", f"{rs:+.1f}%", "bullish" if rs > 3 else "bearish" if rs < -3 else "neutral",
                           f"NIFTY ke mukable {abs(rs):.1f}% {'behtar' if rs > 0 else 'kamzor'}.", "Market girne par bhi stock tike.",
                           "Relative strength palat bhi sakti hai, khaaskar results par.", abs(rs) > 5, 1))
    if volr is not None:
        day = last >= df.open.iloc[-1]
        out.append(sig("Volume", f"{volr:.1f}x", "neutral" if volr < 1.5 else "bullish" if day else "bearish",
                       f"Aaj ka volume 20-session average ka {volr:.1f} guna{': asamanya activity' if volr >= 2 else ''}.",
                       "Agle din bhi volume rahe.", "Expiry, index rebalancing ya block deal se bhi volume badhta hai.", volr >= 1.5, .8, "volume"))
    return out


def events(df) -> list[dict]:
    """Breakouts, breakdowns, gaps, divergence and candles on the most recent bar."""
    out, c, n = [], df.close, len(df)
    if n > 60:
        volr = df.volume.iloc[-1] / max(df.volume.tail(21).iloc[:-1].mean(), 1)
        for w, nm in ((250, "52-week"), (55, "55-session"), (20, "20-session")):
            if n > w:
                hi, lo = df.high.iloc[-w - 1:-1].max(), df.low.iloc[-w - 1:-1].min()
                if c.iloc[-1] > hi:
                    out.append(dict(kind="breakout", bias="bullish", level=f(hi), confirmed=bool(volr > 1.5),
                                    text=f"{nm} high ₹{hi:.2f} ke upar close. Volume {volr:.1f}x{': confirmation mil raha hai' if volr > 1.5 else ': volume kam hai, false breakout ka risk'}."))
                    break
                if c.iloc[-1] < lo:
                    out.append(dict(kind="breakdown", bias="bearish", level=f(lo), confirmed=bool(volr > 1.5),
                                    text=f"{nm} low ₹{lo:.2f} ke neeche close. Volume {volr:.1f}x."))
                    break
    if n > 2:
        g = (df.open.iloc[-1] / c.iloc[-2] - 1) * 100
        if abs(g) > 1:
            filled = df.low.iloc[-1] <= c.iloc[-2] if g > 0 else df.high.iloc[-1] >= c.iloc[-2]
            out.append(dict(kind="gap", bias="bullish" if g > 0 else "bearish", level=f(c.iloc[-2]), confirmed=not filled,
                            text=f"{g:+.1f}% gap {'up' if g > 0 else 'down'} open; gap {'bhar gaya' if filled else 'abhi khula hai'}."))
    if n > 80 and (dv := I.divergence(df)):
        out.append(dict(kind="divergence", bias=dv["kind"], level=None, confirmed=False,
                        text=dv["text"] + ". Ye warning hai, confirmation nahi."))
    for p in P.last_patterns(df):
        out.append(dict(kind="candle", bias=p["bias"], level=None, confirmed=False, pattern=p["key"],
                        text=f"{p['name']} candle bani. Agli candle ki confirmation ka intezaar karein."))
    return out


def score(sigs) -> dict:
    """Net agreement of signals, -100..100. It measures agreement between indicators, NOT probability of profit."""
    tot = sum(s["weight"] for s in sigs) or 1
    v = sum(s["weight"] * {"bullish": 1, "bearish": -1, "neutral": 0}[s["bias"]] for s in sigs) / tot * 100
    lab = "Bullish" if v > 35 else "Bearish" if v < -35 else "Mildly bullish" if v > 12 else "Mildly bearish" if v < -12 else "Mixed"
    return dict(score=round(v), label=lab, bullish=sum(s["bias"] == "bullish" for s in sigs),
                bearish=sum(s["bias"] == "bearish" for s in sigs), neutral=sum(s["bias"] == "neutral" for s in sigs))


def analyze(df, bench=None) -> dict:
    if len(df) < 30:
        return dict(insufficient=True, bars=len(df), message="Is stock ka data 30 sessions se kam hai, isliye technical analysis reliable nahi hoga.")
    frames = {"1d": df, "1w": I.resample(df, "1w"), "1M": I.resample(df, "1M")}
    b = {"1d": bench, "1w": I.resample(pd.DataFrame(dict.fromkeys(("open", "high", "low", "close", "volume"), bench)), "1w").close if bench is not None else None, "1M": None}
    tfs = {}
    for k, d in frames.items():
        if len(d) >= 30:
            s = signals(d, b[k])
            tfs[k] = dict(name=TF_NAME[k], signals=s, summary=score(s), bars=len(d))
    main = tfs["1d"]
    dirs = {v["name"]: v["summary"]["label"] for v in tfs.values()}
    signs = {np.sign(v["summary"]["score"]) for v in tfs.values() if abs(v["summary"]["score"]) > 12}
    conflicts = []
    if len(signs) > 1:
        conflicts.append("Timeframes aapas mein sehmat nahi: " + ", ".join(f"{a} {x}" for a, x in dirs.items()) + ".")
    for g, nm in (("trend", "Trend"), ("momentum", "Momentum"), ("volume", "Volume")):
        bs = {s["bias"] for s in main["signals"] if s["group"] == g} - {"neutral"}
        if len(bs) > 1:
            bl = [s["name"] for s in main["signals"] if s["group"] == g and s["bias"] == "bullish"]
            br = [s["name"] for s in main["signals"] if s["group"] == g and s["bias"] == "bearish"]
            conflicts.append(f"{nm}: {', '.join(bl)} bullish hain, lekin {', '.join(br)} bearish.")
    a = I.atr(df)
    ret = df.close.pct_change().dropna()
    return dict(insufficient=False, as_of=str(df.index[-1].date()), close=f(df.close.iloc[-1]), timeframes=tfs, conflicts=conflicts,
                events=events(df), zones=I.support_resistance(df), fibonacci=I.fibonacci(df),
                atr=f(a.iloc[-1]), atr_pct=f(a.iloc[-1] / df.close.iloc[-1] * 100),
                volatility=f(ret.tail(60).std() * math.sqrt(252) * 100, 1),
                note="Score sirf ye batata hai ki kitne indicators ek direction mein hain. Ye profit ki probability nahi hai.")


def candle_info(df, date) -> dict | None:
    """Everything shown when the user clicks a candle."""
    ts = pd.Timestamp(date)
    if ts not in df.index:
        return None
    i = df.index.get_loc(ts)
    r = df.iloc[i]
    pc = df.close.iloc[i - 1] if i else None
    body, up, lo, rng = abs(r.close - r.open), r.high - max(r.open, r.close), min(r.open, r.close) - r.low, r.high - r.low
    d = df.iloc[:i + 1]
    pats = P.last_patterns(d) if i > 14 else []
    av = df.volume.iloc[max(0, i - 20):i].mean() if i else None
    t10 = (df.close.iloc[i - 1] / df.close.iloc[i - 11] - 1) * 100 if i > 11 else None
    e50 = I.ema(d.close, 50).iloc[-1] if i > 50 else None
    green = r.close >= r.open
    say = [f"Ye {'green (tezi)' if green else 'red (mandi)'} candle hai: price ₹{r.open:.2f} par khula aur ₹{r.close:.2f} par band hua."]
    if rng > 0:
        bp = body / rng
        say.append("Body badi hai, matlab " + ("buyers" if green else "sellers") + " poore din haavi rahe." if bp > .6 else
                   "Body bahut chhoti hai, matlab buyers aur sellers barabar rahe: confusion." if bp < .15 else "Body medium hai: ek taraf halka control.")
        if up > body * 1.5 and up > rng * .35:
            say.append("Upar lambi wick hai: price upar gaya tha lekin sellers ne neeche dhakel diya.")
        if lo > body * 1.5 and lo > rng * .35:
            say.append("Neeche lambi wick hai: price gira tha lekin buyers ne wapas khareeda.")
    if av:
        vr = r.volume / av
        say.append(f"Volume average ka {vr:.1f} guna tha: " + ("move ke peeche zyada participation." if vr > 1.3 else "participation kam, isliye signal kamzor." if vr < .7 else "samanya participation."))
    for p in pats:
        say.append(f"Pattern: {p['name']}. Akela pattern kabhi guarantee nahi hota, agli candle se confirmation dekhein.")
    ctx = []
    if t10 is not None:
        ctx.append(f"Isse pehle 10 sessions mein price {t10:+.1f}% chala tha ({'uptrend' if t10 > 3 else 'downtrend' if t10 < -3 else 'sideways'}).")
    if e50:
        ctx.append(f"Price 50 EMA (₹{e50:.2f}) ke {'upar' if r.close > e50 else 'neeche'} tha.")
    return dict(date=str(ts.date()) if ts == ts.normalize() else str(ts), open=f(r.open), high=f(r.high), low=f(r.low), close=f(r.close), volume=int(r.volume),
                body=f(body), upper_wick=f(up), lower_wick=f(lo), body_pct=f(body / rng * 100 if rng else 0, 1),
                change_pct=f((r.close / pc - 1) * 100) if pc else None, patterns=pats, context=" ".join(ctx), explanation=" ".join(say))
