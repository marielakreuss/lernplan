#!/usr/bin/env python3
"""
notion_sync.py – GitHub Actions Version
Liest Fälle aus Notion, erzeugt notion-data.js (ohne Anki).
"""

import json
import os
import urllib.request
import urllib.error
from collections import defaultdict
from datetime import date, datetime

NOTION_TOKEN = os.environ["NOTION_TOKEN"]
DATABASE_ID  = "268539e733aa806e856cec92f278d2b9"
PLAN_START   = date(2025, 9, 29)

def get_week(d: date) -> int:
    return max(1, (d - PLAN_START).days // 7 + 1)


def notion_query(cursor=None) -> dict:
    url  = f"https://api.notion.com/v1/databases/{DATABASE_ID}/query"
    body = {"page_size": 100}
    if cursor:
        body["start_cursor"] = cursor
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={
            "Authorization":  f"Bearer {NOTION_TOKEN}",
            "Content-Type":   "application/json",
            "Notion-Version": "2022-06-28",
        },
        method="POST",
    )
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


def extract_cases() -> list:
    cases, cursor = [], None
    while True:
        data = notion_query(cursor)
        for page in data.get("results", []):
            props = page.get("properties", {})

            title_arr = props.get("Klausur", {}).get("title", [])
            title = "".join(t.get("plain_text", "") for t in title_arr).strip()
            if not title:
                continue

            status_obj = (props.get("Status", {}).get("status") or {})
            status = status_obj.get("name", "Nicht nachbereitet")

            datum_obj = (props.get("Datum", {}).get("date") or {})
            datum_str = datum_obj.get("start", "")
            woche = None
            if datum_str:
                try:
                    woche = get_week(date.fromisoformat(datum_str[:10]))
                except ValueError:
                    pass

            rg_arr = props.get("Rechtsgebiet", {}).get("multi_select", [])
            rechtsgebiet = [r["name"] for r in rg_arr]

            fach_obj = (props.get("Fach", {}).get("select") or {})
            fach = fach_obj.get("name", "")

            typ_obj = (props.get("Typ", {}).get("status") or {})
            typ = typ_obj.get("name", "")

            bewertung = props.get("Bewertung", {}).get("number")
            # Die Checkbox heißt in Notion "Geschrieben + Abgegeben"
            # ("Abgegeben" nur als Fallback, falls sie mal umbenannt wird).
            abgegeben = bool(props.get("Geschrieben + Abgegeben", {}).get("checkbox")
                             or props.get("Abgegeben", {}).get("checkbox", False))

            cases.append({
                "title":        title,
                "status":       status,
                "woche":        woche,
                "datum":        datum_str[:10] if datum_str else None,
                "rechtsgebiet": rechtsgebiet,
                "fach":         fach,
                "typ":          typ,
                "bewertung":    bewertung,
                "abgegeben":    abgegeben,
                "url":          page.get("url", ""),
            })

        if not data.get("has_more"):
            break
        cursor = data.get("next_cursor")

    return cases


def main():
    print("Lade Fälle von Notion …")
    cases = extract_cases()

    nachbereitet   = sum(1 for c in cases if c["status"] == "Nachbereitet")
    in_bearbeitung = sum(1 for c in cases if c["status"] == "In Bearbeitung")
    klk_gesamt     = sum(1 for c in cases if c["typ"] == "Klausurenkurs")
    klk_abgegeben  = sum(1 for c in cases if c["typ"] == "Klausurenkurs" and c["abgegeben"])
    nachbereitet_hk = sum(1 for c in cases if c["typ"] == "Hauptkurs" and c["status"] == "Nachbereitet")

    # Anki läuft nur auf dem Mac (AnkiConnect, localhost:8765) – hier in der
    # Cloud ist es nie erreichbar. Deshalb den letzten bekannten Anki-Stand aus
    # der vorhandenen notion-data.js übernehmen, statt ihn zu überschreiben.
    # Wichtig: auch "ankiFach", "wiederholung", "ankiVerlauf" und "ankiThemen" mitnehmen, sonst
    # fällt die Karteikarten-Kachel bei jedem Cloud-Sync wieder auf „Kein
    # Anki-Stand" zurück und die Kachel „Wiederholung heute" verschwindet. Jedes neue
    # Anki-Feld in sync-notion.py muss hier ergänzt werden – genau das war schon
    # zweimal die Ursache verschwundener Anki-Zahlen.
    import re
    old_anki = None
    old_anki_fach = None
    old_wiederholung = None
    old_verlauf = None
    old_themen = None
    try:
        with open("notion-data.js", "r", encoding="utf-8") as f:
            content = f.read()
        m = re.search(r'window\.NOTION_DATA\s*=\s*(\{.*\})\s*;', content, re.DOTALL)
        if m:
            old = json.loads(m.group(1))
            old_anki         = old.get("anki")
            old_anki_fach    = old.get("ankiFach")
            old_wiederholung = old.get("wiederholung")
            old_verlauf      = old.get("ankiVerlauf")
            old_themen       = old.get("ankiThemen")
    except Exception:
        pass

    payload = {
        "lastSync":     datetime.now().strftime("%d.%m.%Y %H:%M"),
        "anki":         old_anki,
        "ankiFach":     old_anki_fach,
        "wiederholung": old_wiederholung,
        "ankiVerlauf":  old_verlauf,
        "ankiThemen":   old_themen,
        "rhythmCheck": {"currentWeek": get_week(date.today()), "nachbereitet": nachbereitet_hk},
        "cases":       cases,
        "stats": {
            "nachbereitet":  nachbereitet,
            "inBearbeitung": in_bearbeitung,
            "total":         len(cases),
            "klkGesamt":     klk_gesamt,
            "klkAbgegeben":  klk_abgegeben,
        },
    }

    content = ("// Automatisch generiert von GitHub Actions\n"
               f"window.NOTION_DATA = {json.dumps(payload, ensure_ascii=False, indent=2)};\n")

    with open("notion-data.js", "w", encoding="utf-8") as f:
        f.write(content)

    print(f"✓ {len(cases)} Fälle · Nachbereitet: {nachbereitet} · In Bearbeitung: {in_bearbeitung}")


if __name__ == "__main__":
    main()
