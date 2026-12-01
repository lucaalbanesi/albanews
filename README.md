# AlbaNews

La rassegna stampa privata di Luca e Alessandra: ogni mattina alle 7:00 i 15 fatti del giorno, ogni sera alle 19:00 le 5 novità.
Uso personale, senza scopo commerciale.

## Come funziona

1. **Raccolta.** Legge circa 20 feed RSS (`config.yaml`): ANSA, RaiNews, AGI, Adnkronos, Sky TG24, Il Post, BBC, BCE, più i soli titoli di Repubblica, Corriere e Sole 24 Ore.
2. **Fatti.** Raggruppa gli articoli che parlano dello stesso evento (`albanews/cluster.py`).
3. **Rilevanza.** Un fatto pesa di più se lo coprono più testate. Nessuna personalizzazione sui click (`albanews/rank.py`).
4. **Quote per sezione** (edizione del mattino, 15 notizie): Economia ≥3, Politica ≥2, Esteri ≥3, Cronaca ≥2, Scienza ≥1, Tecnologia ≥1, Cultura ≥1, Sport esattamente 1, Roma e Lazio al massimo 1 e con priorità bassa.
5. **Testo e foto.** Estratto e foto solo dalle fonti gratuite; le pagine a pagamento non vengono mai aperte (`albanews/enrich.py`).
6. **Scrittura.** Un'attività pianificata su Claude (abbonamento, nessun costo API) legge la bozza con `show-draft`, scrive titolo, sommario, testo di 150-250 parole, "Perché conta" e spunto di conversazione, e li inserisce con `apply-texts`. Se l'attività non passa, la notizia mostra l'articolo integrale di una fonte gratuita.
7. **Pagina.** Sito statico in `site/`, pensato per il telefono e installabile sulla schermata Home.

I "tick" di mercato (spread, Borsa, petrolio, gas, oro, cambio) non diventano notizie: finiscono nella striscia Mercati in alto.

## Comandi

```
pip install -r requirements.txt
python -m albanews check-feeds
python -m albanews run --edition mattino
python -m albanews run --edition mattino --no-ai
python -m pytest
```

## Automazione

- `albanews.yml` (GitHub Actions) alle 6:40 e 18:40 ora di Roma crea la bozza dell'edizione in `data/editions/` e la pagina in `site/`.
- Attività pianificata su Claude alle 6:50 e 18:50: scrive le schede e salva **solo** il file dell'edizione.
- `pubblica.yml` rigenera la pagina quando arrivano i testi.

- La pagina è in `docs/` e GitHub Pages la pubblica su **https://lucaalbanesi.github.io/albanews/**.

Nessuna chiave a pagamento necessaria. Il repository è pubblico: dei testi delle testate gratuite la bozza salva
solo un breve estratto iniziale (400 caratteri), che serve a scrivere le schede e viene cancellato subito dopo.
La pagina contiene solo le schede scritte da AlbaNews, brevi sommari dei feed, foto e link alle fonti.

## App sul telefono

La pagina è una PWA: si installa dalla schermata Home (Safari su iPhone, Chrome su Android) e l'ultima edizione resta leggibile senza rete.
Alla prima apertura una guida in 4 schermate spiega l'uso e l'installazione. Nessun account: notizie lette e "Ti sei perso" sono legati al dispositivo; il nome è facoltativo.

## Da fare (fasi successive)

- Fase 2: pubblicazione privata con accesso per due persone, letto/non letto, commenti condivisi, "Ne parliamo stasera".
- Fase 3: video dai canali ufficiali, riepilogo del sabato, audio, ricerca nell'archivio.
