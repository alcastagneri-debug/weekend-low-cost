"""Test senza rete: python test_scan.py"""
import datetime as dt
import json
from pathlib import Path

import scan

cfg = json.loads((Path(__file__).parent / "config.json").read_text(encoding="utf-8"))
OGGI = dt.date(2026, 11, 22)


def tariffa(meta, citta, andata, ritorno, data_a, data_r, prezzo):
    return {
        "outbound": {"departureDate": f"{data_a}T{andata}:00", "arrivalDate": f"{data_a}T{andata}:00",
                     "arrivalAirport": {"iataCode": meta, "name": citta, "city": {"name": citta}, "countryName": "X"},
                     "price": {"value": prezzo / 2}},
        "inbound": {"departureDate": f"{data_r}T{ritorno}:00", "arrivalDate": f"{data_r}T{ritorno}:00",
                    "price": {"value": prezzo / 2}},
        "summary": {"price": {"value": prezzo}},
    }


def finto_fetch(aeroporto, v, cfg):
    a, r = v["partenza"].isoformat(), v["ritorno"].isoformat()
    return [
        tariffa("BCN", "Barcellona", "18:30", "20:00", a, r, 80),   # ok da TRN, fuori da MXP (62)
        tariffa("AMS", "Amsterdam", "19:00", "20:00", a, r, 40),    # meta esclusa
        tariffa("LIS", "Lisbona", "09:00", "20:00", a, r, 50),      # parte troppo presto il venerdì
        tariffa("PMO", "Palermo", "15:00", "12:00", a, r, 50),      # rientra troppo presto
        tariffa("CTA", "Catania", "16:00", "18:00", a, r, 60),      # ok ovunque (MXP 62, CUF 79)
        {"rotto": True},                                            # risposta malformata
    ]


def test():
    assert scan.costo_auto(cfg, "TRN", 3) == 36
    assert scan.costo_auto(cfg, "MXP", 3) == 111
    assert scan.costo_auto(cfg, "CUF", 3) == 78
    assert scan.budget_volo(cfg, "TRN", 3) == 100
    assert scan.budget_volo(cfg, "MXP", 3) == 62
    assert scan.budget_volo(cfg, "CUF", 3) == 79

    vv = scan.viaggi(cfg, OGGI)
    ids = {v["id"] for v in vv if v["tipo"] == "weekend"}
    assert "2027-03-05" in ids and "2027-12-17" in ids and min(ids) == "2027-03-05"
    assert "2027-05-07" not in ids, "Amsterdam"
    assert not any(v["partenza"].month == 8 or v["ritorno"].month == 8 for v in vv), "agosto"
    assert "2027-07-30" not in ids and "2027-12-24" not in ids
    assert len(ids) == 36, len(ids)
    ponti = [v for v in vv if v["tipo"] == "ponte"]
    assert [p["nome"] for p in ponti] == ["Pasqua", "2 giugno", "Ognissanti", "Immacolata"]
    giugno = next(p for p in ponti if p["nome"] == "2 giugno")
    assert scan.ora_andata(cfg, giugno) == "00:00"  # parte di mercoledì festivo

    ris, err, ch = scan.ricerca(cfg, OGGI, fetch=finto_fetch, pausa=0)
    assert ch == 3 * len(vv) and err == 0
    mete = {(r["aeroporto"], r["meta"]) for r in ris}
    assert ("TRN", "BCN") in mete and ("MXP", "BCN") not in mete and ("CUF", "BCN") not in mete
    assert ("MXP", "CTA") in mete and ("CUF", "CTA") in mete
    assert not any(r["meta"] in ("AMS", "PMO") for r in ris)
    # La partenza alle 09:00 passa solo nei ponti che iniziano con un festivo (2 giugno, Immacolata)
    assert {r["ponte"] for r in ris if r["meta"] == "LIS"} == {"2 giugno", "Immacolata"}
    assert ris[0]["meta"] == "LIS" and ris[0]["totale"] == 50 * 2 + 46  # ponte di 5 giorni
    r0 = next(r for r in ris if r["tipo"] == "weekend")
    assert r0["totale"] == 60 * 2 + 36 and r0["aeroporto"] == "TRN" and r0["meta"] == "CTA"

    stato = scan.confronta(ris, {})
    assert all(r["novita"] == "nuova" for r in ris)
    stato["TRN|CTA|2027-03-05|weekend"] = 75
    scan.confronta(ris, stato)
    assert next(r for r in ris if r["chiave"] == "TRN|CTA|2027-03-05|weekend")["novita"] == "−€ 15"

    # --- Google Voli (finto) ---
    chiamate_g = []
    def finto_google(cfg_, v, key):
        chiamate_g.append(v["id"])
        def item(meta, nome, ora, prezzo, comp, da="TRN"):
            return {"price": prezzo, "flights": [{"airline": comp,
                    "departure_airport": {"id": da, "time": f"{v['partenza']} {ora}"},
                    "arrival_airport": {"id": meta, "name": nome, "time": f"{v['partenza']} 21:00"}}]}
        return {"search_metadata": {"google_flights_url": "https://www.google.com/travel/flights?x"},
                "best_flights": [item("BCN", "Barcellona El Prat", "19:10", 95, "Vueling"),
                                 item("BCN", "Barcellona El Prat", "15:00", 70, "Wizz Air")],
                "other_flights": [item("AMS", "Schiphol", "18:00", 50, "KLM"),       # esclusa
                                  item("ORY", "Parigi Orly", "18:00", 130, "Volotea"),  # oltre budget
                                  item("BUD", "Budapest", "10:00", 40, "Wizz Air"),     # parte presto
                                  item("NAP", "Napoli", "16:00", 75, "Aeroitalia", "CUF"),  # ok da Cuneo (max 79)
                                  item("PMO", "Palermo", "16:00", 85, "Aeroitalia", "CUF"),  # oltre budget Cuneo
                                  {"rotto": 1}]}
    # Fasce: 3 vicini ogni giorno, 9 medi ogni 3 giorni, tutti gli altri ogni 14 giorni
    visti, per_giorno = set(), []
    for g in range(14):
        vg = scan.viaggi_google(cfg, OGGI + dt.timedelta(days=g))
        per_giorno.append(len(vg))
        assert [v["id"] for v in vg[:3]] == ["2027-03-05", "2027-03-12", "2027-03-19"]
        visti |= {(v["id"], v["tipo"]) for v in vg}
    assert len(visti) == len(vv), (len(visti), len(vv))      # in 14 giorni ogni viaggio è cercato
    assert sum(per_giorno) * 30 / 14 <= 245, per_giorno       # sta nel piano gratuito
    print("Google Voli, ricerche al giorno:", per_giorno)
    quota = {}
    rg, eg, cg, nota = scan.ricerca_google(cfg, OGGI, quota, fetch=finto_google, key="x")
    assert cg == len(scan.viaggi_google(cfg, OGGI)) and eg == 0 and quota["2026-11"] == cg, (cg, quota)
    assert {(r["aeroporto"], r["meta"], r["compagnia"], r["prezzo"]) for r in rg if r["tipo"] == "weekend"} == {
        ("TRN", "BCN", "Wizz Air", 70), ("CUF", "NAP", "Aeroitalia", 75)}, rg
    # Budapest alle 10:00 passa solo nel ponte del 2 giugno, che parte di mercoledì festivo
    assert {r["ponte"] for r in rg if r["meta"] == "BUD"} <= {"2 giugno", "Immacolata"}
    assert min(r["totale"] for r in rg if r["tipo"] == "weekend") == 70 * 2 + 36
    quota = {"2026-11": 243}
    _, _, cg, nota = scan.ricerca_google(cfg, OGGI, quota, fetch=finto_google, key="x")
    assert cg == 2 and quota["2026-11"] == 245, "limite mensile"
    ris = sorted(ris + rg, key=lambda r: (r["totale"], r["dal"]))
    scan.confronta(ris, {})

    oggetto, testo, corpo = scan.componi_email(cfg, ris, 0, ch, OGGI, "Ryanair + Google Voli")
    md = scan.tabella_markdown(cfg, ris, "Ryanair + Google Voli", OGGI)
    assert md.count("| [Prenota](") == min(len(ris), cfg["email"]["max_righe"]) and "**nuova**" in md
    Path("/tmp/anteprima_issue.md").write_text(md, encoding="utf-8")
    Path("/tmp/anteprima_email.html").write_text(corpo, encoding="utf-8")
    print(oggetto)
    print("\n".join(testo.splitlines()[:6]))
    print("Tutti i test passati.")


if __name__ == "__main__":
    test()
