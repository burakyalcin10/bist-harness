"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

One-page gallery of every chart kind for ``ui/static/charts.js`` (to look at it with a browser).

Chart data comes from ``bist_harness.ui.charts.chart_for``: the recorded prova-2 tool outputs plus
the macro, speech and news shapes used in the tests, and a few edge cases (missing values,
negatives, an empty period, an unknown tool). Everything is copied into ``--out`` so that
``index.html`` opens from disk; nothing is fetched and the page has no inline style attributes.

    uv run python scripts/ui_chart_gallery.py --out <folder>/gallery
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from bist_harness.ui import charts

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "bist_harness" / "ui" / "static"
PROVA = ROOT / "data" / "demo" / "prova-2.jsonl"

INDEX_HTML = """<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Grafik galerisi</title>
<link rel="stylesheet" href="gallery.css">
<link rel="stylesheet" href="charts.css">
</head>
<body>
<main>
<h1>Grafik galerisi</h1>
<p class="lede">Her grafik türü iki boyda: kart içi ve sahne. Üzerine gelince ipucu görünür.</p>
<div id="root"></div>
</main>
<script src="gallery-data.js"></script>
<script src="charts.js"></script>
<script src="gallery.js"></script>
</body>
</html>
"""

GALLERY_CSS = """@font-face {
  font-family: "Instrument Sans";
  font-weight: 400 700;
  src: url("fonts/InstrumentSans-latin.woff2") format("woff2");
  unicode-range: U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC,
    U+2000-206F, U+20AC, U+2212;
}
@font-face {
  font-family: "Instrument Sans";
  font-weight: 400 700;
  src: url("fonts/InstrumentSans-latin-ext.woff2") format("woff2");
  unicode-range: U+0100-02BA, U+02BD-02C5, U+02C7-02CC, U+02CE-02D7, U+02DD-02FF, U+0304,
    U+0308, U+0329, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C0,
    U+2113, U+2C60-2C7F, U+A720-A7FF;
}
@font-face {
  font-family: "Tektur";
  font-weight: 400 700;
  src: url("fonts/Tektur-latin.woff2") format("woff2");
  unicode-range: U+0000-00FF, U+0131, U+0152-0153, U+2000-206F, U+2212;
}
@font-face {
  font-family: "Tektur";
  font-weight: 400 700;
  src: url("fonts/Tektur-latin-ext.woff2") format("woff2");
  unicode-range: U+0100-02BA, U+1E00-1E9F, U+20A0-20AB, U+20AD-20C0;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: #F7F5F2;
  color: #14213D;
  font: 400 16px/1.55 "Instrument Sans", system-ui, sans-serif;
}
main { max-width: 1180px; margin: 0 auto; padding: 32px 24px 64px; }
h1 { font: 600 32px/1.1 "Tektur", system-ui, sans-serif; margin: 0 0 6px; }
.lede { margin: 0 0 28px; color: #56636F; }
section { margin: 0 0 40px; }
h2 { font: 600 20px/1.2 "Tektur", system-ui, sans-serif; margin: 0 0 4px; }
.kind { color: #56636F; font-size: 13.5px; margin: 0 0 12px; }
.pair {
  display: grid;
  grid-template-columns: minmax(0, 420px) minmax(0, 1fr);
  gap: 24px;
  align-items: start;
}
.card { background: #FFFFFF; border: 1px solid #E3E0DA; padding: 14px 16px; }
.card h3 { font: 600 15px/1.3 "Instrument Sans", system-ui, sans-serif; margin: 0 0 2px; }
.card p { margin: 0 0 10px; color: #56636F; font-size: 13.5px; }
.size { color: #56636F; font-size: 12.5px; margin: 0 0 6px; }
@media (max-width: 900px) { .pair { grid-template-columns: minmax(0, 1fr); } }
"""

GALLERY_JS = """(function () {
  "use strict";
  var root = document.getElementById("root");
  (window.GALLERY || []).forEach(function (entry) {
    var section = document.createElement("section");
    var h2 = document.createElement("h2");
    h2.textContent = entry.label;
    var kind = document.createElement("p");
    kind.className = "kind";
    kind.textContent = entry.chart.kind;
    var pair = document.createElement("div");
    pair.className = "pair";
    [true, false].forEach(function (compact) {
      var card = document.createElement("div");
      card.className = "card";
      var size = document.createElement("p");
      size.className = "size";
      size.textContent = compact ? "Kart içi" : "Sahne";
      var title = document.createElement("h3");
      title.textContent = entry.chart.title || "";
      var caption = document.createElement("p");
      caption.textContent = entry.chart.caption || "";
      var host = document.createElement("div");
      card.append(size, title, caption, host);
      pair.appendChild(card);
      window.BistCharts.draw(host, entry.chart, { compact: compact });
    });
    section.append(h2, kind, pair);
    root.appendChild(section);
  });
})();
"""


def _recorded() -> dict[str, list[tuple[str, dict]]]:
    found: dict[str, list[tuple[str, dict]]] = {}
    for line in PROVA.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        for call in record.get("tool_calls", []):
            out = call.get("output")
            if isinstance(out, dict) and "error" not in out:
                found.setdefault(call["tool"], []).append((record["question_id"], out))
    return found


def _first(rec: dict[str, list[tuple[str, dict]]], tool: str, qid: str | None = None) -> dict:
    for q, out in rec[tool]:
        if qid is None or q == qid:
            return out
    raise SystemExit(f"no recorded {tool} for {qid}")


def build_entries() -> list[dict]:
    rec = _recorded()
    entries: list[tuple[str, dict | None]] = []

    def add(label: str, tool: str, out: dict, subject: str | None = None) -> None:
        entries.append((label, charts.chart_for(tool, out, subject=subject)))

    sector = _first(rec, "rank_sector_relative_strength", "A-01")
    add("Sektör çubukları", "rank_sector_relative_strength", sector, "PGSUS")
    members = list(sector["members"])
    # Edge: a missing return and a negative leader among many members.
    many = dict(sector, members=[*members, *[dict(m, ticker=m["ticker"] + "X") for m in members]])
    many["members"][1] = dict(many["members"][1], return_pct=None)
    add("Sektör çubukları, çok üye ve eksik değer", "rank_sector_relative_strength", many)

    weekday = _first(rec, "test_weekday_pattern")
    add("Haftanın günü", "test_weekday_pattern", weekday)
    gappy = dict(weekday, weekdays=[dict(w) for w in weekday["weekdays"]])
    gappy["weekdays"][2]["average_return_pct"] = None
    add("Haftanın günü, eksik gün", "test_weekday_pattern", gappy)

    reversal = _first(rec, "detect_reversal_events")
    add("Dönüş olayları", "detect_reversal_events", reversal)
    add(
        "Dönüş olayları, bekleyenli",
        "detect_reversal_events",
        dict(
            reversal, event_count=23, successful_events=14, pending_events=4, success_rate_pct=60.87
        ),
    )

    add(
        "Destek ve direnç",
        "find_support_resistance",
        _first(rec, "find_support_resistance", "A-01"),
    )

    quarters = _first(rec, "calculate_fundamental_change")
    add("Çeyrek tepkisi", "calculate_fundamental_change", quarters)
    holes = dict(quarters, quarters=[dict(q) for q in quarters["quarters"]])
    holes["quarters"][0]["reaction_5d_pct"] = None
    holes["quarters"][1]["net_profit_q_yoy_pct"] = None
    add("Çeyrek tepkisi, eksik değerler", "calculate_fundamental_change", holes)

    add("Temel göstergeler", "get_fundamental_metrics", _first(rec, "get_fundamental_metrics"))
    add(
        "Teknik gösterge kutuları",
        "calculate_indicators",
        {
            "macd": -1.234,
            "macd_state": "Bearish",
            "rsi_state": "Neutral",
            "close": 1234.5,
            "as_of": "2024-06-28",
            "ticker": "AKBNK",
        },
    )
    add("RSI şeridi", "calculate_indicators", _first(rec, "calculate_indicators", "A-01"))
    add(
        "RSI şeridi, aşırı satım",
        "calculate_indicators",
        dict(_first(rec, "calculate_indicators", "A-01"), rsi=24.3, rsi_state="Oversold"),
    )

    add("Strateji testi", "run_backtest", _first(rec, "run_backtest", "A-01"))

    stock = charts.chart_for("get_stock_history", _first(rec, "get_stock_history", "A-01"))
    index = charts.chart_for("get_index_history", _first(rec, "get_index_history", "A-01"))
    if stock and index:
        entries.append(("Dönem getirisi, hisse ve endeks", charts.merge_return_pair(stock, index)))
    entries.append(("Dönem getirisi, tek çubuk (kutu)", stock))

    add(
        "Makro kutular",
        "get_macro_context",
        {
            "usdtry_start": 29.5,
            "usdtry_end": 32.7,
            "usdtry_change_pct": 10.85,
            "eurtry_start": 32.5,
            "eurtry_end": 35.0,
            "eurtry_change_pct": 7.69,
            "policy_rate_start": 42.5,
            "policy_rate_end": 50.0,
            "policy_rate_change_pp": 7.5,
            "cpi_period": "2024-05",
            "cpi_annual_pct": 75.45,
            "warnings": [],
        },
    )
    add("Makro kutular, eksik değerler", "get_macro_context", {"cpi_annual_pct": None})

    add(
        "Konuşma konuları",
        "get_speech_features",
        {
            "title": "Para Politikası Kurulu konuşması",
            "speaker": "A. Konuşmacı",
            "published_at": "2024-05-14T00:00:00",
            "asr_wer": 0.04,
            "asr_low_quality": True,
            "stance": "hawkish",
            "topics": [
                {"topic": "inflation", "mentions": 9},
                {"topic": "interest_rates", "mentions": 6},
                {"topic": "growth", "mentions": 2},
            ],
            "claims": [
                {"sentence": "Enflasyon yıllık bazda geriledi.", "verification": "verified"},
                {"sentence": "Politika faizi yüzde 60 oldu.", "verification": "contradicted"},
                {
                    "sentence": "Rezervler arttı, ayrıntı için https://example.org/x bakın.",
                    "verification": "unverifiable",
                },
            ],
        },
    )
    add(
        "Haber olayları",
        "get_news_events",
        {
            "total": 11,
            "by_topic": {"temettü": 5, "sermaye artırımı": 4, "yönetim değişikliği": 2},
            "warnings": [],
        },
    )
    add(
        "Haber olayları, boş dönem",
        "get_news_events",
        {"total": 0, "by_topic": {}, "warnings": ["Bu aralıkta olay bulunamadı."]},
    )

    add("Veri kalitesi", "check_data_quality", _first(rec, "check_data_quality"))
    add(
        "Tablo",
        "some_new_tool",
        {
            "rows_loaded": 1234,
            "mean_return": -0.0123,
            "gap": None,
            "flag": True,
            "note": "kısa metin",
            "nested": {"a": {"b": 1234.5}},
            "items": [1, 2, 3],
        },
    )

    return [{"label": label, "chart": chart} for label, chart in entries if chart]


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the chart gallery to a folder.")
    parser.add_argument("--out", required=True, type=Path, help="output folder (created)")
    args = parser.parse_args()
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)

    entries = build_entries()
    kinds = {e["chart"]["kind"] for e in entries}
    missing = set(charts.KINDS) - kinds
    if missing:
        raise SystemExit(f"gallery lacks kinds: {sorted(missing)}")

    (out / "gallery-data.js").write_text(
        "window.GALLERY = " + json.dumps(entries, ensure_ascii=False, indent=1) + ";\n",
        encoding="utf-8",
    )
    (out / "index.html").write_text(INDEX_HTML, encoding="utf-8")
    (out / "gallery.css").write_text(GALLERY_CSS, encoding="utf-8")
    (out / "gallery.js").write_text(GALLERY_JS, encoding="utf-8")
    for name in ("charts.js", "charts.css"):
        shutil.copy2(STATIC / name, out / name)
    shutil.copytree(STATIC / "fonts", out / "fonts", dirs_exist_ok=True)
    print(f"wrote {out / 'index.html'} ({len(entries)} charts, {len(kinds)} kinds)")


if __name__ == "__main__":
    main()
