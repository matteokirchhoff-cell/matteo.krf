# Charttechnik für den Aktien-Agenten

Eine GitHub Action rechnet werktags zweimal (nach Xetra- und nach US-Schluss) für alle Titel
aus dem Google Sheet "Watchlist Core" die Charttechnik aus und schreibt das Ergebnis nach
`data/charttechnik.json`. Der Aktien-Agent liest diese Datei bei seinen Läufen.

- `tickers.csv`: Zuordnung Depot-Bezeichnung (Spalte A im Sheet) -> Yahoo-Ticker.
  Neue Titel im Sheet ohne Zeile hier erscheinen in `unbekannte_namen_im_sheet`.
- Kennzahlen: Kurs, 50- und 200-Tage-Linie, RSI(14) nach Wilder, 52-Wochen-Hoch/-Tief,
  Performance 1/3/6/12 Monate, Momentum-Rang (3 Monate).
- Signale (bezogen auf den letzten Handelstag): GOLDEN_CROSS, DEATH_CROSS,
  KURS_UEBER_200T, KURS_UNTER_200T, KURS_UEBER_50T, KURS_UNTER_50T,
  RSI_UEBER_70, RSI_UNTER_30, NEUES_52W_HOCH, NEUES_52W_TIEF.
- Manuell starten: Actions -> "Charttechnik berechnen" -> Run workflow.
