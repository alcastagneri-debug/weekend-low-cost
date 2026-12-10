# Ricerca weekend low cost: guida di attivazione

Ogni mattina verso le 6–7 il programma fa due ricerche.

- **Ryanair, gratis:** tutti i weekend dal 5 marzo al 17–19 dicembre 2027, da Torino, Malpensa e Cuneo.
- **Altre compagnie con Google Voli** (Wizz Air, easyJet, Volotea, Vueling…): da Torino, con il piano gratuito di SerpApi (funzione Google Travel Explore: una ricerca per weekend trova il volo diretto più economico verso ogni meta). Tutti i weekend fino a dicembre, con una frequenza che dipende dalla distanza: i 3 più vicini ogni giorno, i 9 successivi ogni 3 giorni, tutti gli altri ogni 14 giorni. In totale circa 240 ricerche al mese.

Poi ti manda un'email con i voli che rientrano nel budget, mettendo in cima le offerte nuove e i ribassi.
La prima email segna tutto come "nuova": dal secondo giorno vedi solo le vere novità in cima.

Gira gratis su GitHub, quindi non serve un computer acceso.
Ci vogliono circa 15 minuti, una volta sola.

## Cosa applica già

- Andata il venerdì dalle 14:00. Nei ponti che iniziano con un festivo (2 giugno, Immacolata) va bene qualsiasi ora.
- Ritorno dalle 17:00.
- Esclude Amsterdam, Danzica, il weekend del 7–9 maggio e agosto.
- Cerca anche i ponti: Pasqua, 2 giugno, Ognissanti, Immacolata.
- Budget volo andata e ritorno a persona: Torino 100 €, Malpensa 62 €, Cuneo 79 €. Sono calcolati per 2 persone, con auto e parcheggio, e sui ponti contano i giorni in più.
- Tariffa base Ryanair, cioè solo la borsa piccola sotto il sedile.

## 1. Crea l'account e il progetto su GitHub

1. Vai su github.com e crea un account gratuito, se non ce l'hai.
2. In alto a destra premi **+** e poi **New repository**.
3. Come nome scrivi `weekend-low-cost`, scegli **Private** e premi **Create repository**.
4. Nella pagina che si apre premi **uploading an existing file**.
5. Trascina dentro **tutto il contenuto** dello zip, compresa la cartella `.github`, e premi **Commit changes**.
   - Se la cartella `.github` non viene caricata (è nascosta su Mac e Windows), creala a mano.
   - Premi **Add file → Create new file**, scrivi come nome `.github/workflows/ricerca.yml`, incolla il contenuto di quel file e premi **Commit changes**.

## 2. Crea la password per le email (Gmail)

L'email parte dal tuo Gmail. Google non permette di usare la password normale,
quindi ne serve una apposita per le app.

1. La verifica in due passaggi deve essere attiva sull'account Google (myaccount.google.com → Sicurezza).
2. Apri myaccount.google.com/apppasswords.
3. Come nome scrivi `Weekend low cost`, premi **Crea** e copia il codice di 16 lettere.

## 3. Inserisci i dati segreti su GitHub

Nel progetto su GitHub vai in **Settings → Secrets and variables → Actions → New repository secret**.
Crea questi tre secret (il quarto, per Google Voli, è al punto 3b):

| Nome | Valore |
|---|---|
| `GMAIL_USER` | il tuo indirizzo Gmail |
| `GMAIL_APP_PASSWORD` | il codice di 16 lettere |
| `MAIL_TO` | dove vuoi ricevere l'email (anche più indirizzi, separati da virgola) |

Nessuno li può leggere, nemmeno tu dopo averli salvati.

## 3b. Chiave per Google Voli (facoltativa ma consigliata)

1. Registrati gratis su serpapi.com (piano Free: 250 ricerche al mese, nessuna carta di credito).
2. Nella tua dashboard copia la **API Key**.
3. Su GitHub crea un quarto secret, `SERPAPI_KEY`, con quella chiave.

Senza questa chiave il programma funziona lo stesso, ma solo con Ryanair.
Il programma si ferma da solo a 245 ricerche al mese, così non superi mai il piano gratuito.

## 4. Primo avvio di prova

1. Vai nella scheda **Actions**. Se GitHub lo chiede, premi **I understand my workflows, go ahead and enable them**.
2. A sinistra scegli **Ricerca weekend low cost**, poi premi **Run workflow → Run workflow**.
3. Dopo 3–5 minuti dovrebbe arrivarti l'email.
4. Se l'esecuzione diventa rossa, aprila e mandami una foto del messaggio di errore.

Da quel momento parte da sola ogni mattina.

## Cambiare le impostazioni

Apri `config.json` su GitHub, premi la matita, modifica e premi **Commit changes**:

- `mete_escluse`: aggiungi codici aeroporto, per esempio `"PRG"`.
- `budget_volo_ar_a_persona_da_torino`: il budget.
- `weekend_esclusi`, `mesi_esclusi`, `ponti`: le date.
- `auto`: consumi, pedaggi e parcheggi. I budget di Malpensa e Cuneo si ricalcolano da soli.
- `google.aeroporti`: gli aeroporti di partenza per Google Voli. Ognuno costa una ricerca in più per weekend: con TRN, MXP e CUF le ricerche triplicano.
- `google.mete`: le mete da mostrare per Google Voli. Con `google.solo_mete_scelte` a `false` mostra tutte le mete trovate. Le mete non consumano ricerche.
- `google.fasce`: quanti weekend per fascia e ogni quanti giorni cercarli. Ricerche al giorno = somma di (viaggi ÷ ogni_giorni). Oggi: 3 ÷ 1 + 9 ÷ 3 + 28 ÷ 14 = 8, circa 240 al mese. Tienile sotto 8 per restare nel piano gratuito.
- `email.invia_anche_senza_novita`: metti `false` se vuoi l'email solo quando c'è qualcosa di nuovo.

## Limiti da sapere

- **Ryanair.** Usa il motore tariffe pubblico del sito Ryanair, che non è un servizio ufficiale per programmi esterni. Ryanair può cambiarlo o bloccarlo senza preavviso.
- **Google Voli.** Copre Torino con tutti i weekend (i più lontani controllati ogni 14 giorni), solo voli diretti. Non fornisce gli orari: nel riepilogo compare "da verificare" e il link apre Google Voli con le date giuste, dove controlli che l'andata sia venerdì dopo le 14 e il ritorno domenica dopo le 17.
- **Prezzi da verificare.** Il prezzo è quello mostrato al momento della ricerca: controlla sempre sul sito prima di prenotare.
- **Budget di Torino.** Sono 100 € per andata e ritorno a persona. Il link "Prenota" apre la ricerca per 2 adulti.
- **Durata delle ricerche.** Ogni giorno fa circa 140 ricerche, distanziate di un secondo, quindi ci mette qualche minuto.

## File

- `scan.py`: il programma (Python, solo librerie standard)
- `config.json`: le tue regole
- `.github/workflows/ricerca.yml`: l'orario giornaliero
- `test_scan.py`: prova senza rete (`python test_scan.py`)
- `stato.json`, `ultimi_risultati.json`, `quota_google.json`: li crea il programma, servono per riconoscere le novità e contare le ricerche Google
