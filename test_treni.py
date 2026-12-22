import datetime as dt
import json
import pathlib
import tempfile

import treni


def finto(dep, arr, giorno, ora, persone):
    g = giorno.isoformat()
    if dep == treni.TORINO_PORTA_SUSA:
        sol = [("9292", "07:10", "13:22", 226.0 if giorno.month == 1 else None), ("9296", "16:40", "22:36", 178.0)]
    else:
        sol = [("9287", "15:26", "21:20", 160.0 if giorno.month == 1 else None)]
    return {"solutions": [{"solution": {"departureTime": f"{g}T{p}:00.000+01:00", "arrivalTime": f"{g}T{a}:00.000+01:00",
                                         "trains": [{"name": n}], "price": None if c is None else {"amount": c}}}
                           for n, p, a, c in sol] +
            [{"solution": {"departureTime": f"{g}T06:05:00", "arrivalTime": f"{g}T13:00:00",
                           "trains": [{"name": "2013"}, {"name": "9268"}], "price": {"amount": 50}}}]}


def test():
    oggi = dt.date(2026, 12, 22)
    viaggi = [{"id": "a", "tipo": "weekend", "nome": "", "partenza": dt.date(2027, 1, 8), "ritorno": dt.date(2027, 1, 10)},
              {"id": "b", "tipo": "weekend", "nome": "", "partenza": dt.date(2027, 3, 5), "ritorno": dt.date(2027, 3, 7)},
              {"id": "c", "tipo": "weekend", "nome": "", "partenza": dt.date(2027, 10, 8), "ritorno": dt.date(2027, 10, 10)}]
    with tempfile.TemporaryDirectory() as d:
        cart = pathlib.Path(d)
        r = treni.esegui({"persone": 2}, oggi, cart, viaggi, fetch=finto, pausa=0)
        v = {x["viaggio"]: x for x in r["viaggi"]}
        assert v["a"]["totale"] == 386.0 and v["a"]["novita"] == "nuovo", v["a"]
        assert list(v["a"]["andata"]) == ["9292"] and v["a"]["andata"]["9292"]["parte"] == "07:10"
        assert v["b"]["totale"] is None and v["b"]["stato"] == "treni non trovati" or v["b"]["stato"].startswith("solo") or v["b"]["stato"] == "non ancora in vendita", v["b"]
        assert v["c"]["stato"] == "non ancora in vendita" and r["chiamate"] == 4
        # secondo giorno: prezzo sceso
        dati = json.loads((cart / "docs" / "treni.json").read_text())
        dati["viaggi"][0]["totale"] = 400
        (cart / "docs" / "treni.json").write_text(json.dumps(dati))
        r2 = treni.esegui({"persone": 2}, oggi, cart, viaggi, fetch=finto, pausa=0)
        assert r2["viaggi"][0]["novita"] == "−€ 14", r2["viaggi"][0]

        def rotto(*a):
            raise OSError("HTTP Error 403: Forbidden")
        r3 = treni.esegui({"persone": 2}, oggi, cart, viaggi, fetch=rotto, pausa=0)
        p = treni.esegui({"persone": 2}, oggi, cart, [dict(viaggi[0]), dict(viaggi[0], tipo="ponte", nome="X")], fetch=finto, pausa=0)
        assert [x["viaggio"] for x in p["viaggi"]] == ["a", "a-ponte"]
        assert r3["errori"] == 2 and r3["viaggi"][0]["stato"] == "errore di lettura" and "403" in r3["ultimo_errore"]
    print("Test treni passati.")


if __name__ == "__main__":
    test()
