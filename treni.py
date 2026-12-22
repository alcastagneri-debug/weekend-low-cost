"""Treni Torino Porta Susa <-> Parigi Gare de Lyon (Frecciarossa di Trenitalia).

Ogni mattina, per ogni weekend e ponte del periodo, legge il prezzo per tutte le
persone dei Frecciarossa scelti e scrive docs/treni.json per l'app.

Fonte: il servizio che usa il sito lefrecce.it (non ufficiale, gratuito).
Trenitalia mette in vendita i treni per Parigi solo alcune settimane prima:
fino ad allora il prezzo resta vuoto ("non ancora in vendita").
I TGV di SNCF non sono leggibili in automatico: nell'app restano come link.
"""
import datetime as dt
import json
import time
import urllib.request

URL = "https://www.lefrecce.it/Channels.Website.BFF.WEB/website/ticket/solutions"
TORINO_PORTA_SUSA = 830000222
PARIGI_GARE_DE_LYON = 870068600

PREDEFINITI = {
    "attivo": True,
    "andata": {"treni": ["9292"], "cerca_dalle": "06:00"},   # Frecciarossa Torino 7:10 -> Parigi 13:22
    "ritorno": {"treni": ["9287"], "cerca_dalle": "12:00"},  # Frecciarossa Parigi 15:26 -> Torino 21:20
    "giorni_avanti": 100,   # oltre, Trenitalia non vende ancora: non chiedo
    "pausa_secondi": 1.5,
}

INTESTAZIONI = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "it-IT,it;q=0.9",
    "Origin": "https://www.lefrecce.it",
    "Referer": "https://www.lefrecce.it/Channels.Website.WEB/",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
}


def richiesta(partenza, arrivo, giorno, ora, persone):
    corpo = {
        "departureLocationId": partenza, "arrivalLocationId": arrivo,
        "departureTime": f"{giorno.isoformat()}T{ora}:00.000",
        "adults": persone, "children": 0,
        "criteria": {"frecceOnly": False, "regionalOnly": False, "intercityOnly": False,
                     "tourismOnly": False, "noChanges": False, "order": "DEPARTURE_DATE",
                     "offset": 0, "limit": 10},
        "advancedSearchRequest": {"bestFare": False, "bikeFilter": False, "forwardDiscountCodes": []},
    }
    req = urllib.request.Request(URL, data=json.dumps(corpo).encode(), headers=INTESTAZIONI, method="POST")
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)


def leggi(dati, giorno):
    """Treni diretti del giorno: {numero: {parte, arriva, prezzo}}. prezzo = totale per tutte le persone."""
    out = {}
    for o in dati.get("solutions") or []:
        s = o.get("solution") or {}
        treni = s.get("trains") or []
        if len(treni) != 1 or not str(s.get("departureTime", "")).startswith(giorno.isoformat()):
            continue
        prezzo = (s.get("price") or {}).get("amount")
        out[str(treni[0].get("name"))] = {
            "parte": s["departureTime"][11:16], "arriva": s["arrivalTime"][11:16],
            "prezzo": round(prezzo, 2) if isinstance(prezzo, (int, float)) else None,
        }
    return out


def scegli(trovati, voluti):
    return {n: trovati[n] for n in voluti if n in trovati}


def esegui(cfg, oggi, cartella, viaggi, fetch=richiesta, pausa=None):
    t = {**PREDEFINITI, **cfg.get("treno_parigi", {})}
    file = cartella / "docs" / "treni.json"
    if not t["attivo"]:
        return None
    prec = {}
    if file.exists():
        try:
            prec = {x["viaggio"]: x.get("totale") for x in json.loads(file.read_text(encoding="utf-8"))["viaggi"]}
        except Exception:
            prec = {}
    persone = cfg.get("persone", 2)
    pausa = t["pausa_secondi"] if pausa is None else pausa
    elenco, chiamate, errori, ultimo_errore = [], 0, 0, ""
    for v in viaggi:
        chiave = v["id"] if v["tipo"] == "weekend" else f'{v["id"]}-ponte'
        riga = {"viaggio": chiave, "tipo": v["tipo"], "ponte": v.get("nome", ""),
                "dal": v["partenza"].isoformat(), "al": v["ritorno"].isoformat(),
                "andata": {}, "ritorno": {}, "totale": None, "stato": "non ancora in vendita", "novita": ""}
        if (v["partenza"] - oggi).days <= t["giorni_avanti"]:
            try:
                chiamate += 1
                a = leggi(fetch(TORINO_PORTA_SUSA, PARIGI_GARE_DE_LYON, v["partenza"], t["andata"]["cerca_dalle"], persone), v["partenza"])
                time.sleep(pausa)
                chiamate += 1
                r = leggi(fetch(PARIGI_GARE_DE_LYON, TORINO_PORTA_SUSA, v["ritorno"], t["ritorno"]["cerca_dalle"], persone), v["ritorno"])
                time.sleep(pausa)
                riga["andata"] = scegli(a, t["andata"]["treni"])
                riga["ritorno"] = scegli(r, t["ritorno"]["treni"])
                pa = [x["prezzo"] for x in riga["andata"].values() if x["prezzo"] is not None]
                pr = [x["prezzo"] for x in riga["ritorno"].values() if x["prezzo"] is not None]
                if pa and pr:
                    riga["totale"] = round(min(pa) + min(pr), 2)
                    riga["stato"] = "in vendita"
                    vecchio = prec.get(chiave)
                    if vecchio is None:
                        riga["novita"] = "nuovo"
                    elif riga["totale"] < vecchio - 0.5:
                        riga["novita"] = f"−€ {round(vecchio - riga['totale'])}"
                elif pa or pr:
                    riga["stato"] = "solo " + ("andata" if pa else "ritorno") + " in vendita"
                elif not riga["andata"] and not riga["ritorno"]:
                    riga["stato"] = "treni non trovati"
            except Exception as e:
                errori += 1
                ultimo_errore = str(e)[:200]
                riga["stato"] = "errore di lettura"
        elenco.append(riga)
    try:
        from zoneinfo import ZoneInfo
        adesso = dt.datetime.now(ZoneInfo("Europe/Rome"))
    except Exception:
        adesso = dt.datetime.now()
    dati = {"aggiornato": adesso.strftime("%d/%m/%Y ore %H:%M"), "persone": persone,
            "chiamate": chiamate, "errori": errori, "ultimo_errore": ultimo_errore,
            "treni": {"andata": t["andata"]["treni"], "ritorno": t["ritorno"]["treni"]},
            "viaggi": elenco}
    file.parent.mkdir(exist_ok=True)
    file.write_text(json.dumps(dati, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    in_vendita = sum(1 for x in elenco if x["totale"] is not None)
    print(f"Treni Parigi: {chiamate} ricerche, {errori} errori, {in_vendita} weekend con prezzo.")
    if ultimo_errore:
        print("Treni Parigi, ultimo errore:", ultimo_errore)
    return dati
