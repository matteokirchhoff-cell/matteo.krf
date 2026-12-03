"""Berechnet Charttechnik-Kennzahlen und -Signale für die Watchlist.

Quelle der Titel: Google Sheet "Watchlist Core" (Spalte A ab Zeile 2),
Zuordnung zum Ticker über tickers.csv. Kursdaten: Yahoo Finance (yfinance),
Tagesschlusskurse, 2 Jahre Historie.

Ergebnis:
- data/charttechnik.json (Stand je Titel plus Signale des letzten Handelstags)
- data/watchlist.csv (unveränderte Kopie des Google Sheets, alle Spalten).
  Die Aktien-Agenten lesen diese Datei, weil sie das Sheet selbst nicht abrufen
  können. Ist das Sheet nicht lesbar, bleibt die letzte gute Kopie stehen.
"""
import csv, io, json, os, sys, unicodedata, urllib.request
from datetime import datetime, timezone

import pandas as pd

SHEET_CSV = ("https://docs.google.com/spreadsheets/d/"
             "1SqsnypMA8kg_Xu3aR_E7gJG4wpq1kYaL3yfcriM7Zyc/export?format=csv")


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return "".join(ch for ch in s.lower() if ch.isalnum())


def load_mapping(path="tickers.csv"):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_sheet():
    """Liefert (Namen aus Spalte A ab Zeile 2, CSV-Text des Sheets) oder (None, None)."""
    try:
        with urllib.request.urlopen(SHEET_CSV, timeout=30) as r:
            text = r.read().decode("utf-8-sig")
        if text.lstrip().startswith("<"):  # HTML statt CSV (z. B. Login-Seite)
            raise ValueError("Antwort ist kein CSV")
        rows = list(csv.reader(io.StringIO(text)))
        names = [row[0].strip() for row in rows[1:] if row and row[0].strip()]
        if not names:
            raise ValueError("Sheet enthält keine Titel")
        return names, text
    except Exception as e:  # Sheet nicht lesbar -> alle Titel aus tickers.csv
        print(f"Sheet nicht lesbar: {e}", file=sys.stderr)
        return None, None


def write_watchlist_csv(text, path="data/watchlist.csv"):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text if text.endswith("\n") else text + "\n")


def previous_stand(path="data/charttechnik.json"):
    """Zeitpunkt der letzten erfolgreich geschriebenen watchlist.csv (aus dem letzten Lauf)."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f).get("watchlist_csv_stand_utc")
    except Exception:
        return None


def select_titles(mapping, sheet_names):
    by_key = {}
    for m in mapping:
        by_key[norm(m["depot_name"])] = m
        by_key.setdefault(norm(m["name"]), m)
    if sheet_names is None:
        return mapping, [], "tickers.csv (Sheet nicht lesbar)"
    chosen, unknown = [], []
    for n in sheet_names:
        m = by_key.get(norm(n))
        (chosen.append(m) if m else unknown.append(n))
    return chosen, unknown, "Google Sheet"


def rsi_wilder(close, n=14):
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = gain / loss
    return 100 - 100 / (1 + rs)


def perf(close, days):
    if len(close) <= days:
        return None
    return round(float(close.iloc[-1] / close.iloc[-1 - days] - 1) * 100, 2)


def r(x, nd=2):
    return None if x is None or pd.isna(x) else round(float(x), nd)


def analyse(close):
    """close: pd.Series der Tagesschlusskurse (aufsteigend nach Datum)."""
    close = close.dropna()
    if len(close) < 60:
        return None
    sma50 = close.rolling(50).mean()
    sma200 = close.rolling(200).mean()
    rsi = rsi_wilder(close)
    c, c1 = close.iloc[-1], close.iloc[-2]
    s50, s50p = sma50.iloc[-1], sma50.iloc[-2]
    s200, s200p = sma200.iloc[-1], sma200.iloc[-2]
    rs, rsp = rsi.iloc[-1], rsi.iloc[-2]
    window = close.iloc[-253:-1]  # 52 Wochen vor dem letzten Handelstag
    hi, lo = window.max(), window.min()

    sig = []
    def cross(a_now, b_now, a_prev, b_prev):
        if any(pd.isna(v) for v in (a_now, b_now, a_prev, b_prev)):
            return 0
        if a_prev <= b_prev and a_now > b_now:
            return 1
        if a_prev >= b_prev and a_now < b_now:
            return -1
        return 0
    x = cross(s50, s200, s50p, s200p)
    if x == 1: sig.append("GOLDEN_CROSS")
    if x == -1: sig.append("DEATH_CROSS")
    x = cross(c, s200, c1, s200p)
    if x == 1: sig.append("KURS_UEBER_200T")
    if x == -1: sig.append("KURS_UNTER_200T")
    x = cross(c, s50, c1, s50p)
    if x == 1: sig.append("KURS_UEBER_50T")
    if x == -1: sig.append("KURS_UNTER_50T")
    if not pd.isna(rs) and not pd.isna(rsp):
        if rsp <= 70 < rs: sig.append("RSI_UEBER_70")
        if rsp >= 30 > rs: sig.append("RSI_UNTER_30")
    if len(close) >= 253:
        if c > hi: sig.append("NEUES_52W_HOCH")
        if c < lo: sig.append("NEUES_52W_TIEF")

    return {
        "datum": close.index[-1].strftime("%Y-%m-%d"),
        "kurs": r(c), "kurs_vortag": r(c1),
        "sma50": r(s50), "sma200": r(s200),
        "abstand_sma50_pct": r((c / s50 - 1) * 100) if not pd.isna(s50) else None,
        "abstand_sma200_pct": r((c / s200 - 1) * 100) if not pd.isna(s200) else None,
        "sma50_ueber_sma200": None if pd.isna(s200) else bool(s50 > s200),
        "rsi14": r(rs, 1),
        "hoch_52w": r(hi), "tief_52w": r(lo),
        "perf_1m_pct": perf(close, 21), "perf_3m_pct": perf(close, 63),
        "perf_6m_pct": perf(close, 126), "perf_12m_pct": perf(close, 252),
        "signale": sig,
    }


def fetch(tickers):
    import yfinance as yf
    data = yf.download(tickers, period="2y", interval="1d", auto_adjust=True,
                       progress=False, group_by="ticker", threads=True)
    out = {}
    for t in tickers:
        try:
            s = data[t]["Close"] if len(tickers) > 1 else data["Close"]
            out[t] = s.dropna()
        except Exception:
            out[t] = pd.Series(dtype=float)
    return out


def main():
    os.makedirs("data", exist_ok=True)
    jetzt = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    mapping = load_mapping()
    sheet_names, sheet_text = load_sheet()
    if sheet_text is not None:
        write_watchlist_csv(sheet_text)
        csv_stand, csv_titel = jetzt, len(sheet_names)
    else:
        csv_stand, csv_titel = previous_stand(), None
    titles, unknown, quelle = select_titles(mapping, sheet_names)
    tickers = [t["ticker"] for t in titles]
    closes = fetch(tickers)
    result, fehler = {}, []
    for t in titles:
        a = analyse(closes.get(t["ticker"], pd.Series(dtype=float)))
        if a is None:
            fehler.append(t["ticker"])
            continue
        a["name"] = t["name"]
        result[t["ticker"]] = a
    # Momentum-Rang nach 3-Monats-Performance (1 = stärkster Titel)
    ranked = sorted((v["perf_3m_pct"], k) for k, v in result.items() if v["perf_3m_pct"] is not None)
    for i, (_, k) in enumerate(reversed(ranked), 1):
        result[k]["momentum_rang_3m"] = i
    out = {
        "erstellt_utc": jetzt,
        "watchlist_quelle": quelle,
        "watchlist_csv_stand_utc": csv_stand,
        "watchlist_csv_titel": csv_titel,
        "anzahl_titel": len(result),
        "ohne_daten": fehler,
        "unbekannte_namen_im_sheet": unknown,
        "titel": result,
    }
    with open("data/charttechnik.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"{len(result)} Titel berechnet, ohne Daten: {fehler}, unbekannt: {unknown}")


if __name__ == "__main__":
    main()
