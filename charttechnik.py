"""Berechnet Charttechnik-Kennzahlen und -Signale für die Watchlist.

Quelle der Titel: Google Sheet "Watchlist Core" (Spalte A ab Zeile 2).
Zuordnung Name -> Yahoo-Ticker, in dieser Reihenfolge:
  1. Spalte "Ticker" im Sheet (falls es eine Spalte mit dieser Überschrift gibt),
  2. tickers.csv (von Hand gepflegt),
  3. data/tickers_auto.csv (früher automatisch gefunden, von Hand korrigierbar),
  4. sonst automatische Suche bei Yahoo Finance; ein Treffer wird in
     data/tickers_auto.csv gespeichert und nie wieder überschrieben.
Ticker "-" heißt: für diesen Titel keine Charttechnik.
Kursdaten: Yahoo Finance (yfinance), Tagesschlusskurse, 2 Jahre Historie.

Ergebnis:
- data/charttechnik.json (Stand je Titel plus Signale des letzten Handelstags)
- data/watchlist.csv (unveränderte Kopie des Google Sheets, alle Spalten).
- data/tickers_auto.csv (automatisch gefundene Ticker, siehe oben).
  Die Aktien-Agenten lesen diese Datei, weil sie das Sheet selbst nicht abrufen
  können. Ist das Sheet nicht lesbar, bleibt die letzte gute Kopie stehen.
"""
import csv, io, json, os, re, sys, time, unicodedata, urllib.request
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
    """Liefert (Liste von (Name, Ticker aus dem Sheet oder ""), CSV-Text) oder (None, None)."""
    try:
        with urllib.request.urlopen(SHEET_CSV, timeout=30) as r:
            text = r.read().decode("utf-8-sig")
        if text.lstrip().startswith("<"):  # HTML statt CSV (z. B. Login-Seite)
            raise ValueError("Antwort ist kein CSV")
        rows = list(csv.reader(io.StringIO(text)))
        kopf = [norm(c) for c in rows[0]] if rows else []
        tcol = kopf.index("ticker") if "ticker" in kopf[1:] else None
        entries = []
        for row in rows[1:]:
            if row and row[0].strip():
                t = row[tcol].strip() if tcol is not None and len(row) > tcol else ""
                entries.append((row[0].strip(), t))
        if not entries:
            raise ValueError("Sheet enthält keine Titel")
        return entries, text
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


# ---------- Automatische Zuordnung neuer Namen ----------

AUTO_PATH = "data/tickers_auto.csv"
AUTO_FIELDS = ["depot_name", "ticker", "name_yahoo", "boerse", "suchbegriff", "gefunden_utc"]

US = {"NMS", "NYQ", "NGM", "NCM", "ASE", "PCX", "BTS", "NAS"}
# Zweitlistings, OTC, Hinterlegungsscheine: nie als Heimatbörse nehmen
NEBENPLAETZE = {"FRA", "STU", "BER", "MUN", "DUS", "HAM", "HAN", "PNK", "OQX", "OQB",
                "OEM", "OID", "OTC", "MEX", "BUE", "SAO", "NEO", "IOB", "CXE", "DXE",
                "BVC", "SGO", "VIE"}
EUROPA = {"LSE", "AMS", "PAR", "MIL", "EBS", "STO", "CPH", "HEL", "MCE", "BRU", "LIS",
          "OSL", "ISE", "WSE", "GER"}
DEUTSCHE_RECHTSFORM = re.compile(r"\b(AG|SE|KGAA|AKTIENGESELLSCHAFT|GMBH)\b", re.I)
EUROPAEISCHE_RECHTSFORM = re.compile(
    r"\b(PLC|N\.?V|S\.?A|SE|AG|A/S|AB|S\.?P\.?A|SPA|OYJ|ASA|GROUP)\b\.?", re.I)


def load_auto(path=AUTO_PATH):
    try:
        with open(path, encoding="utf-8") as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        return []


def save_auto(rows, path=AUTO_PATH):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=AUTO_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def suchbegriff(name):
    """Depot-Bezeichnung -> Suchbegriff, z. B. 'ALPHABET INC.CL.A DL-,001' -> 'Alphabet'."""
    s = " " + name.upper() + " "
    s = re.sub(r"\bS\.\s?P\.\s?A\.?", " ", s)
    s = re.sub(r"\b(DL|EO|SF|LS|DK|SK|NK|YN|CD|HD|AD)\s*-?[,.]?\d+[,.]?\d*", " ", s)
    s = re.sub(r"\b(DL|EO|SF|LS)\s*-[,.]?\d*", " ", s)
    for tok in [r"NA O\.N\.", r"O\.N\.", r"INH\.?", r"NAM\.?", r"NA\b", r"VZO\b",
                r"CL\.\s*[A-C]\b", r"\bA\b", r"\bNEW\b", r"REG\.?", r"\bSHS\b"]:
        s = re.sub(r"(?<![A-Z])" + tok, " ", s)
    s = re.sub(r"\b(AG|SE|PLC|INC|CORP|CO|LTD|HLDGS|HOLDINGS?|SA|NV|N\.V)\.?(?![A-Z])", " ", s)
    s = s.replace(".", " ").replace(",", " ")
    return re.sub(r"\s+", " ", s).strip().title()


def _fold(s):
    return norm(s).replace("ue", "u").replace("oe", "o").replace("ae", "a")


def passt(begriff, q):
    """Passt der Yahoo-Treffer q zum Suchbegriff? Name muss (ab einer Wortgrenze) mit dem
    Begriff beginnen; bei kurzen Begriffen (unter 5 Zeichen) muss er ganze Wörter treffen."""
    b = _fold(begriff)
    if not b:
        return False
    if b == _fold(q.get("symbol", "").split(".")[0]):
        return True
    for feld in ("longname", "shortname"):
        w = [_fold(x) for x in re.split(r"[\s/&,]+", q.get(feld) or "") if _fold(x)]
        for i in range(len(w)):
            rest = "".join(w[i:])
            if rest.startswith(b) and (len(b) >= 5 or any("".join(w[i:j]) == b for j in range(i + 1, len(w) + 1))):
                return True
    return False


def waehle_listing(quotes, begriff):
    """Wählt aus Yahoo-Suchtreffern das Heimat-Listing der gesuchten Firma (oder None)."""
    kand = []
    for q in quotes:
        sym, ex = q.get("symbol", ""), q.get("exchange", "")
        kurz = (q.get("shortname") or "") + " " + (q.get("longname") or "")
        if q.get("quoteType") != "EQUITY" or ex in NEBENPLAETZE:
            continue
        if re.search(r"\b(CDR|CEDEAR|DRN)\b", kurz.upper()) or re.search(r"-P[A-Z]*$", sym):
            continue
        if re.search(r"-(USD|EUR|GBP|CHF)\b", sym):  # Handelslinien in Fremdwährung
            continue
        if ex == "LSE" and sym[:1].isdigit():  # internationale Orderbücher (0xxx.L)
            continue
        kand.append(q)
    # erster Treffer, dessen Name (oder Symbol) zum Suchbegriff passt
    top = next((q for q in kand if passt(begriff, q)), None)
    if top is None:
        return None
    if top.get("exchange") not in US:
        return top
    # US-Listing gefunden: gibt es dieselbe Firma an einer Heimatbörse (z. B. ADR -> London)?
    lang = norm(top.get("longname") or "")
    gleiche = [q for q in kand if q is not top and lang and norm(q.get("longname") or "") == lang]
    for q in gleiche:
        ex, ln = q.get("exchange"), q.get("longname") or ""
        if ex in EUROPA and EUROPAEISCHE_RECHTSFORM.search(ln) and (
                ex != "GER" or DEUTSCHE_RECHTSFORM.search(ln)):
            return q
    for q in gleiche:
        if q.get("exchange") not in US | EUROPA:
            return q
    return top


def suche_ticker(name, search=None):
    """Sucht den Yahoo-Ticker zu einem Depot-Namen. Liefert dict für tickers_auto.csv oder None."""
    if search is None:
        import yfinance as yf
        search = lambda q: yf.Search(q, max_results=10, news_count=0).quotes
    # Suchbegriff, dann von hinten Wörter weglassen (Rest-Einzelwort mind. 4 Zeichen),
    # zuletzt der Originalname
    w = suchbegriff(name).split()
    versuche = [" ".join(w[:i]) for i in range(len(w), 0, -1)
                if i == len(w) or i > 1 or len(w[0]) >= 4]
    if name.strip() not in versuche:
        versuche.append(name.strip())
    def finde(v):
        try:
            return waehle_listing(search(v), v)
        except Exception as e:
            print(f"Suche nach {v!r} fehlgeschlagen: {e}", file=sys.stderr)
            return None
        finally:
            time.sleep(0.5)

    for v in versuche:
        q = finde(v)
        if not q:
            continue
        # Nur ein deutsches Zweitlisting einer ausländischen Firma gefunden (z. B. L'Oréal in
        # Frankfurt)? Dann mit dem offiziellen Namen nochmal suchen, um die Heimatbörse zu finden.
        lang = q.get("longname") or ""
        if q.get("exchange") == "GER" and lang and not DEUTSCHE_RECHTSFORM.search(lang):
            q2 = finde(lang)
            if q2 and q2.get("exchange") != "GER" and norm(q2.get("longname") or "") == norm(lang):
                q, v = q2, lang
        return {"depot_name": name, "ticker": q["symbol"],
                "name_yahoo": q.get("longname") or q.get("shortname") or "",
                "boerse": q.get("exchDisp") or q.get("exchange") or "",
                "suchbegriff": v}
    return None


def select_titles(mapping, sheet_entries, auto_rows, jetzt, search=None):
    """Ordnet die Sheet-Namen Tickern zu.
    Liefert (Titel-Liste, unbekannte Namen, Quelle, neue Auto-Zeilen, Auto-Zuordnungen im Sheet, ausgeschlossen)."""
    if sheet_entries is None:
        return mapping, [], "tickers.csv (Sheet nicht lesbar)", [], [], []
    by_key = {}
    for m in mapping:
        by_key[norm(m["depot_name"])] = m
        by_key.setdefault(norm(m["name"]), m)
    auto_key = {norm(a["depot_name"]): a for a in auto_rows}
    chosen, unknown, neu, auto_aktiv, aus = [], [], [], [], []
    for name, sheet_ticker in sheet_entries:
        k = norm(name)
        if sheet_ticker:
            t, n = sheet_ticker, name
        elif k in by_key:
            t, n = by_key[k]["ticker"].strip(), by_key[k]["name"]
        elif k in auto_key:
            a = auto_key[k]
            t, n = a["ticker"].strip(), a.get("name_yahoo") or name
            auto_aktiv.append(a)
        else:
            a = suche_ticker(name, search)
            if a is None:
                unknown.append(name)
                continue
            a["gefunden_utc"] = jetzt
            neu.append(a)
            auto_key[k] = a
            auto_aktiv.append(a)
            t, n = a["ticker"], a["name_yahoo"] or name
        if not t or t == "-":
            aus.append(name)
            continue
        chosen.append({"depot_name": name, "name": n, "ticker": t})
    return chosen, unknown, "Google Sheet", neu, auto_aktiv, aus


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
    sheet_entries, sheet_text = load_sheet()
    if sheet_text is not None:
        write_watchlist_csv(sheet_text)
        csv_stand, csv_titel = jetzt, len(sheet_entries)
    else:
        csv_stand, csv_titel = previous_stand(), None
    auto_rows = load_auto()
    titles, unknown, quelle, neu, auto_aktiv, aus = select_titles(
        mapping, sheet_entries, auto_rows, jetzt)
    if neu:
        save_auto(auto_rows + neu)
    tickers = list(dict.fromkeys(t["ticker"] for t in titles))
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
        "ohne_charttechnik_gewuenscht": aus,
        # automatisch zugeordnete Titel (aus data/tickers_auto.csv), die im Sheet stehen
        "auto_zuordnungen": [{k: a.get(k, "") for k in AUTO_FIELDS} for a in auto_aktiv],
        "titel": result,
    }
    with open("data/charttechnik.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"{len(result)} Titel berechnet, ohne Daten: {fehler}, unbekannt: {unknown}")
    for a in neu:
        print(f"Neu zugeordnet: {a['depot_name']} -> {a['ticker']} ({a['name_yahoo']}, {a['boerse']})")


if __name__ == "__main__":
    main()
