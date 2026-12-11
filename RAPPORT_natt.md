# Nattrapport – jakt på +EV / smutthull i Polymarket sport (7.–8. des 2026)

**Kort sagt:**
- **Betting-edge:** Jeg har testet ~30 nye hypoteser i natt på ~160 000 avgjorte sportsmarkeder (juni–desember 2026), med ekte kjørbare priser (fra faktiske handler) og avgifter. Ingen ny robust edge ble funnet. Polymarket-sportsprisene er overraskende effektive – pre-game, in-play og på tvers av relaterte markeder.
- **Mest lovende nye funn:** et smutthull utenfor selve bettingen. PMs **liquidity rewards** betaler deg for å stille priser i sesong- og futures-markeder.
  - Historisk test: fyllingstapene (ca. −$17/dag) er mye mindre enn estimert belønning (ca. $87/dag) for 40 sportsmarkeder med ca. $4k kvotert.
  - Det er ikke bekreftet før en liten live-test viser faktisk utbetaling. Detaljer i avsnitt 1.
- **Gammel kandidat:** "underdog på spread / Under i fotball" lever fortsatt, men har en alvorlig svakhet. Den paper-trades nå som S4, sammen med prop-strategien S5.

Alle tall er ROI per innsats, etter taker-avgift. Klamme = 95 % konfidensintervall (event-klyngede bootstrap). H1/H2 = første/andre halvdel av perioden (stabilitetssjekk).

---

## 1. Det som fortsatt lever (kandidater – IKKE bevist)

### S4: Underdog på spread + Under i fotball (main line, 30 min før start)
| Marked | ROI | 95 % KI |
|---|---|---|
| CBB spread, underdog | +5,1 % | [−1,3, +11,4] |
| NBA spread, underdog | +4,9 % | [−1,7, +11,2] |
| Fotball spread, underdog | +7,6 % | [−0,3, +15,2] |
| Fotball totals, Under | +5,2 % | [−0,1, +10,8] |
| Samlet | ≈ +4,6 % | [+0,6, +8,5] |

**Men:**
- CBB- og fotballdataene dekker bare nov–des (ca. 6 uker). Det kan være en periodeeffekt (få mål/poeng akkurat nå).
- **Betfair-sjekk (fotball):** PM sin O/U 2,5-pris er *lik* Betfair-sluttkursen (0,581 vs 0,580). Å kjøpe Under på PM-ask gir −4 % CLV. Altså er ikke PM feilpriset mot den skarpeste referansen. Gevinsten i fotball skyldes trolig flaks/periode.
- **Poisson-sjekk (fotball):** Når jeg utleder rettferdig spread-pris fra PM sine egne 1X2- og O/U-priser, er underdogs heller litt *overpriset* (−1,3 pp). Det motsier hypotesen.
- Effekten forsvinner i markeder med > $50k volum (de skarpeste).

**Status:** Paper-trades som S4 fra i kveld. Konklusjonen må vente på ekte forward-data (sluttevaluering er planlagt 11. des).

### S5: Fade populære props (Under på lagtotal / 1. omgang, +1,5 i esport map-handicap)
- Fotball lag-total Under: +12,7 % [+2,7, +24] (m5) i liten prøve.
- Esport map-handicap +1,5: stor-prøve-testen i natt (se 2.9) viser ≈ 0 % etter spread. Den delen av S5 er sannsynligvis død.
- Paper-trades som S5.

### NY: Liquidity rewards på sports-futures ("betalt for å stille priser") – mest lovende nye spor
Dette er ikke en spill-edge, men et smutthull i Polymarkets belønningsprogram. PM betaler daglige USDC-belønninger til market makers som legger kjøps- og salgsordre nær midtprisen.
- Totalt rundt $94k/dag på hele PM, hvorav ca. $5–8k/dag på sesong- og futures-markeder i sport.
- Eksempler: "CeeDee Lamb flest mottakelser" $20/dag, "Kings dårligst i NBA" $26/dag og en rekke NFL-spillerprops (yards, TDs) til $3–5/dag.
- Vanlige kamp-markeder (moneyline, spread) har ingen slike belønninger.
- Mange av disse markedene har nesten ingen konkurrerende kvoter innenfor belønningsspreaden. Andelen vi ville fått er 4–84 % per marked.
- **Naiv beregning:** $100 kvotert på hver side i 40 slike markeder (ca. $4 000 bundet) ≈ $0,30 per 5 min ≈ **$80–90/dag i belønninger**. Det er før tap.
- **Risikoen er adverse selection:** når nyheter kommer (skade, bytte), fyller informerte tradere kvotene dine til gammel pris. Eksempel: en RB skades, og "1 324+ rushing yards" går fra 0,50 til 0,05. Da taper du ca. $45 på en fylt ordre på 100 aksjer. I tillegg er kapitalen bundet til sesongslutt.
- **Historisk test (siste 30 dager, 40 markeder, kvote på $100 per side):**
  - Jeg simulerte kvoter rundt løpende midtpris. Kvoten fylles når en ekte handel går gjennom nivået.
  - Belønningen er estimert fra dagens konkurranse.

  | Avstand fra mid | Fyllinger | Lager-P&L (tap til informerte) | Est. belønning | Netto 30 d |
  |---|---|---|---|---|
  | 1 cent | 775 | −$816 | ~$2 600 | **+$1 800** |
  | 2 cent | 557 | −$553 | ~$2 600 | **+$2 070** |
  | 3 cent | 425 | −$437 | ~$2 600 (litt mindre i praksis) | **+$2 180** |

  - **Fyllingsmodell:** resultatet endres nesten ikke om kvoten også fylles når en handel treffer *nøyaktig* vår pris (−$551 vs −$553).
  - **Minstestørrelse:** de fleste av disse markedene krever bare 20 aksjer per ordre (maks spread 4,5 cent), så det kan testes med lite kapital.
  - **60 dager (robusthet):** fyllingstapet er stabilt, ca. −$17/dag ved 2 cent (−$1 007 på 60 dager), mot estimert belønning på ca. $87/dag. Netto blir +$3 700 til +$4 500 på 60 dager. Vi trenger bare ca. 20 % av estimert belønningsandel for å gå i null.
  - Fyllingstapene er reelle, men mindre enn belønningene. Eksempel: Amon-Ra St. Brown −$123 på én nyhet.
  - Kapitalbehov: ca. $4 000 i kvoter + opptil ca. $10 000 i lagerbeholdning.
  - **Svakhet:** belønningsestimatet bygger på ett øyeblikksbilde av konkurransen. Markedene er dessuten valgt fordi konkurransen er lav *akkurat nå* (seleksjonsskjevhet). Én enkelt markedsandel (CeeDee Lamb, $16/dag) utgjør ca. 18 % av belønningen.
- **Utenfor sport er potten mye større.** Samme test på de 40 beste ikke-sport-markedene:
  - Eksempler: israelsk regjeringsdannelse $300/dag, rentebeslutninger i New Zealand $100/dag, julesanger, KI-markeder.
  - Resultat: estimert belønning ca. $31 700 mot fyllingstap ca. $2 400 på 30 dager.
  - Dette er nesten for godt til å være sant. Mange av satsene er midlertidige kampanjer (hele 30 dager er ikke reelt), og den virkelige utbetalingsandelen er ukjent. Begge settene paper-testes nå.
- **Viktigste ukjente:** stemmer faktisk utbetaling med estimatet mitt? Det kan bare en liten live-test avgjøre. Forslag: $200–500 fordelt på 5–10 markeder i én uke, deretter sammenligne faktisk utbetaling med estimatet. Det krever API-nøkkel og en enkel kvote-bot. Jeg har ikke laget noe som handler med ekte penger.
- **Status:** en forward paper-test kjører nå (`rw/reward_paper.py`, logg i `rw/reward_paper.log`). Den bruker ekte ordrebøker hvert 5. minutt, vår andel beregnes mot faktiske konkurrenter, og fyllinger telles når ekte handler går gjennom vårt nivå. Lagerbeholdning verdsettes til midtpris. Den restartes automatisk hver 3. time.
- Etter noen dager vet vi om belønning minus fyllingstap er positivt.
- Krever en bot med API-nøkkel og kapital. Det er en "reell" og kjent strategi som mange driver med, så konkurransen kan øke.

---

## 2. Testet i natt – døde (ingen edge)

1. **In-play overreaksjon (nytt, stort):** 160 000 kamper, alle in-game prisbevegelser ≥ 15 pp på < 3 min (mål, break, runde osv.).
   - Kjøp av siden som falt (reversering): −2,7 % [−3,7, −1,6].
   - Kjøp av siden som steg (momentum): −2,1 % [−2,7, −1,4].
   - Treffraten er lik prisen i alle sporter, så in-play-prisene er godt kalibrert etter sjokk. Bare spread og avgift gjenstår.
2. **50-50-regelen (tennis walkover, cricket regn):**
   - Fakta: ca. 4 % av ATP/WTA-kamper og 5,4 % av cricketkamper avgjøres 50-50 på PM. Det hadde mine tidligere kalibreringer utelatt.
   - Med 50-50-utbetaling inkludert gir tennis-underdogs −0,5 til −4 % og cricket-underdogs −13 %.
   - Walkovers er som regel priset til 0,5 lenge før start.
3. **Serie-for-serie skann (alle ligaer × 5 prisbånd):**
   - m30: 0 av 64 celler var signifikante.
   - h6: 2 av 48 celler var svake, som forventet av ren tilfeldighet.
4. **Back-to-back-tretthet (NBA, NHL, CBB):** er priset inn, uten signifikant effekt.
5. **Fotball spread vs 1X2 (Poisson-konsistens):** strategien basert på modell-avvik ga −17 % (6 t) og −2 % (fersk ask).
6. **Tennis set-handicap (−1,5):**
   - I nov-dataene så favoritten ut til å vinne 2-0 oftere enn prisen tilsa: +1,5-siden −13,6 % [−25, −3].
   - Ut-av-utvalget (okt) var effekten borte: PM 0,39–0,41 vs 0,38 faktisk.
7. **Tennis "completed match" (fullføres kampen?):**
   - Det så ut som "Yes" ble priset 0,53 mens 93–95 % fullføres.
   - Det var en artefakt: tomme ordrebøker (volum ≈ $55) gir default-pris. Markedstypen ble dessuten fjernet ca. 1. nov.
8. **Tennis games O/U og "begge lag scorer" (BTTS):** begge sider taper (−4 til −15 %) på grunn av vid spread.
9. **Esport map-handicap +1,5 (stor prøve, jul–nov, n ≈ 2 100):**
   - Den kjørbare edgen er ≈ 0 %.
   - Et filter som så ut til å gi +27–30 % [+18, +38] var en artefakt. Prishistorikkens "mid" i tomme bøker (bud 0,12 / ask 0,88 → 0,50) er ikke en pris man kan handle på.
   - Live-bøker bekrefter det: +1,5-ask ligger 0,70–0,96, over modellens rettferdige pris.
   - Lærdom: i tynne PM-markeder er pris-historikk-API-et misvisende. Bruk faktiske handler.
10. **Esport maps O/U 2,5:** PM-prisen er lik modellen (0,457 vs 0,460).
11. **Logisk implikasjons-arbitrasje på tvers av markeder i samme kamp:**
    - Testet: ML + motsatt spread, totals-stige, 1. omgang vs fulltid, BTTS vs O1,5. Det er ca. 10 800 par live.
    - Resultat: 0 reelle arbitrasjer. Beste var 0,09 % edge på $10 dybde.
    - En skanner kjører videre hvert 15. min (`arb/implied_arb.log`) for å fange kortvarige tilfeller.

12. **"Åpningspriser" (kjøp 24–48 t før start eller rett etter at markedet åpner):**
    - Holdt til resultat: −3 til −9 % i alle prisbånd og sporter.
    - Selge igjen 5 min før start (CLV-trade): −5 til −9 %.
    - Tidlige priser er ikke lettere å slå. De er bare dyrere å handle.
13. **Samme kamp listet to ganger med ulik pris:** 0 duplikater blant 616 moneylines de neste 48 t.
14. **Vær i NFL-totals:** værarkivet er sperret (kvote), og utvalget er for lite (~250 kamper). Ikke testet. PM kopierer bookmakere som allerede priser vær.

### Døde fra tidligere i kveld (oppsummert)
- Futures-prisbånd: ikke robust.
- Market making: makere tjener −0,7 % brutto, og simulerte passive bud ga −1 til −21 % (adverse selection).
- Følge "hvaler" (store tradere): −2 til −4,5 %.
- Etterslep i resolusjon etter kamp: ca. $2k/mnd totalt i hele markedet, og bots tar det.
- PM vs Kalshi (arbitrasje, eller Kalshi som fasit) i MLB, tennis og esport: død.
- Elo-modeller i alle nisjer: døde.
- Uavgjort/seier-kalibrering i fotball, og cup-hypotesen om uavgjort etter 90 min: døde.
- PM vs Betfair-skjevhet etter liga, klokkeslett, ukedag, storklubb og volum: alt innenfor ±0,5 %.
- Esport kart-momentum og kart 1 vs serie: døde.
- Spread vs moneyline (NBA/CBB/NFL): bare støy.

---

## 3. Hva betyr dette?
- Polymarket-sport er i hovedsak priset av profesjonelle market makers som kopierer skarpe bøker (Pinnacle/Betfair). Systematiske skjevheter som finnes, er mindre enn spread + avgift (2–5 %).
- Der det *ser ut* som store edger (props, tynne markeder), er bøkene tomme eller vide. Prisen er da ikke en pris man faktisk kan handle til.
- Den eneste dokumenterte, robuste edgen fra hele prosjektet er fortsatt bookmaker-varianten (PM vs myke bookmakere), som du har valgt bort.
- Realistisk vei videre er paper-resultatene for S4/S5 frem til 11. des. Er de flate eller negative, bør vi konkludere at det ikke finnes en statistisk sports-edge på PM med offentlige data.

## 4. Det som kjører nå
- **Paper trader** (`paper_trader.py loop 600`), med strategiene S1–S5 og kontroll. Sjekket i natt: S2, S4 og S5 genererer signaler uten feil. Ledgeren hadde bare 5 kontroll-trades ved midnatt (få kamper i vinduet mandag kveld).
- **Reward-farming paper-test**, to sett med 40 markeder hver:
  - `rw/reward_paper.py` (sport) logger til `rw/reward_paper.log`.
  - `rw/reward_paper_ns.py` (ikke-sport) logger til `rw/reward_paper_ns.log`.
  - Første 5 min: sport ca. $0,30 per 5 min (≈ $86/dag), ikke-sport ca. $2,83 per 5 min. Det er estimater; reell utbetaling er ikke bekreftet.
- **Implikasjons-arbitrasje-skanner** (`arb/implied_arb.py loop`), som logger til `arb/implied_arb.jsonl`.
- **Planlagte oppgaver:**
  - Hver 3. time: restart av paper-loop og NHL-logger, pluss backup.
  - 8. des 05:30 UTC: rapport om NHL-latens.
  - 11. des 19:30 UTC: sluttevaluering av paper-trading.

## Oppdatering 8. des: S4/S4b testet på uavhengige perioder (ble ikke brukt til å lage reglene)

| Periode | Utvalg | S4b maker-only ROI [95 % KI] |
|---|---|---|
| Nov–des 2026 (in-sample, walk-forward) | ~1000 | +7 % til +10 % (gevinsten ligger etter 20. nov) |
| Fotball jul–okt 2026 | 4151 | −1,2 % [−4,6, +2,2] (spreads −5,3 %, O/U 2.5 +0,3 %) |
| Sesongen jan–jun 2026 (CBB, NBA, fotball) | 4961 | −0,9 % [−3,8, +2,0] |
| – CBB-spreads jan–mar 2026 | 1008 | +2,5 % [−2,9, +9,7] (skjevhet +2,1 %, se 1,0) |
| – NBA-spreads jan–jun 2026 | 682 | −6,1 % |
| – fotballspreads jan–jun 2026 | 558 | +3,7 % (men −5,3 % i jul–okt) |
| – fotball O/U 2.5 jan–jun 2026 | 2713 | −1,8 % |

Konklusjon: S4/S4b-effekten var en periodeeffekt i nov–des 2026 og holder ikke over tid. Bankroll-fremskrivingene ($200 → $3 000+) er ikke gyldige.
Eneste svake rest: CBB-underdog-spreads har positiv skjevhet i begge sesonger (+2,1 % jan–mar, +3,8–5,4 % nov–des), men den er ikke signifikant med maker-entry.
Skript: niche/wf_model.py, niche/wf_eval.py, niche/early_soccer.py, niche/season_test.py.

## Oppdatering 8. des: kombinert reward-portefølje (rw/reward_wf.py, rw/reward_paper_combo.py)
- Kamp-markeder (spreads/totals/moneyline) har ingen rewards, så S4-skjevheten kan ikke kombineres med reward-farming der.
- Walk-forward på 150 reward-markeder (sport + ikke-sport, 60 dager med ekte handler): markeder og avstand D velges på dag −60 til −30 og testes på dag −30 til 0.
  - Uten utvalg (D=0,02 overalt): rewards (estimat) $8 880, lagertap −$5 041, netto ≈ +$3 840 / 30 d på $5 950 kapital.
  - Budsjett $200 (6 markeder, $147): estimert netto +$1 139 / 30 d. Med halve rewards: +$442.
  - Budsjett $1 000 (38 markeder): +$4 112 / 30 d. Med halve rewards: +$1 343.
  - Budsjett $4 000: +$7 076 / 30 d. Med halve rewards: +$836.
- Mitt anslag på konkurrentenes dybde rangerer markedene som PMs eget mål market_competitiveness (Spearman 0,88). Nivået på utbetalingen er fortsatt ubekreftet.
- Paper-test av den kombinerte porteføljen: 44 markeder, $1 000, pluss et $200-utsnitt (8 markeder). Logg: rw/reward_paper_combo.log.

## Oppdatering 8. des: nye spor
- **Maker-rebates finnes** (feeSchedule.rebateRate i Gamma: sport 0,15, politikk/tech/økonomi 0,25, krypto 0,2 av taker-gebyret). For sport utgjør det ca. +0,4 % av innsatsen per maker-fill. Det redder ikke S4b (−0,9 % OOS).
- **Holding rewards finnes** (holdingRewardsEnabled på bl.a. 2028-valg, BTC-dip og Ornn). Satsen er ukjent (docs er blokkert av nettverket).
- **Nye reward-markeder** (3–7 dager): 62 % uten konkurrenter, median estimert avkastning 372 % i året, mot 87 % for markeder over 30 dager. Walk-forward-porteføljen krever 60 dagers historikk og går derfor glipp av disse.
- **Krypto-barrierer** («What price will BTC hit …»), 2025, 56 events: markedsprisene er kalibrert, og NO på langskudd gir 0 etter kostnader.
  - Modell (spot + 30 d realisert vol, refleksjonsprinsippet, uten tidslekkasje) kombinert 50/50 med markedet gir bedre logloss (0,291) enn markedet alene (0,297).
  - NO når modellen < markedet med mer enn 3 pp: +16 % [+7, +25] (227 spill). Med mer enn 7 pp: +30 % [+14, +43] (47 spill).
  - YES-siden er støyete, og effekten var svakere i andre halvdel av perioden.
  - Forbehold: mid-priser + antatt 1c spread, lite utvalg, og signalene er sterkt korrelert (samme underliggende).
  - Paper-test: mk/crypto_paper.py (ekte ordrebøker, $10 per signal, kant > 5 pp).

## Oppdatering 8. des (ettermiddag): optimalisering
- **Kvoteringsregler for rewards** (rw/reward_variants.py, 44 markeder, 60 d ekte handler, vindu B = siste 30 d):
  - Alltid tosidig: netto +$4 455, eller +$1 438 hvis rewards bare er halvparten. Lagertap −$1 579.
  - **Pause 6 t etter fill:** netto +$4 341, eller **+$2 008 med halve rewards**. Lagertap −$324, og fills 543 mot 2 194.
  - Pause 24 t: lagertap −$159, +$1 964 med halve rewards.
  - Pausen kutter tapet på lager med ca. 80 %, og resultatet tåler et lavere rewards-nivå mye bedre. Paper-variant: rw/reward_paper_combo.py --pause (RW_PAUSE=6).
- **Nye reward-markeder:** rw/reward_paper_young.py (27 markeder, $1 000), krever ingen historikk.
- **Krypto, utvidet** (mk/crypto_above.py): 317 «above»-stiger (103 dager) og 65 barriere-events, med Monte Carlo på 90 dager med timebaner (fete haler, høy/lav innen timen).
  - Med prishistorikk (mid): modellen slår markedet, og ROI er +20–60 %. **Men** med kjørbare priser (siste ekte handel innen 1 t, mk/crypto_exec.py):
    - «above»: +13 % [−6, +39], ikke signifikant. Mesteparten var en artefakt av gamle midpriser.
    - «hit»: +51 % [+2, +102] ved kant over 5 pp (93 spill, 40 events). YES-siden er sterkest. Lite utvalg.
  - Paper-testen bruker nå Monte Carlo-modellen og ekte ordrebøker for både «hit» og «above».

## Oppdatering 8. des (kveld): nye spor utenfor sport
- **Holding rewards** (3,25–4 % årlig på posisjonsverdi til mid, gjelder JA og NEI, også hvis man har begge):
  - 854 markeder er kvalifisert (2027–2029: valg, geopolitikk, «BTC reach X by 31. des», AI/GPU), og 586 av dem har også likviditets-rewards.
  - Et komplett sett (JA + NEI, laget for $1 via split) gir ca. 4 % årlig uten prisrisiko og kan merges tilbake når som helst. Dette er en bunn-rente på parkert kapital, ikke en edge.
  - Dette kan kombineres med reward-kvotering: man selger fra settet (ask på begge sider) og får både likviditets- og holding-rewards.
  - Mid-inflasjon i tynne bøker (f.eks. bud 0,07 / ask 0,87 → mid 0,47) ville gitt kunstig høy verdi, men å utnytte det krever å påvirke prisen. Det har jeg droppet.
- **«Nesten sikre» utfall** (hp/, 15 845 avsluttede markeder utenom sport, mai–des 2026, volum over $20k, 7 d / 3 d / 1 d / 6 t før planlagt slutt):
  - Favoritter priset 0,95–0,995 vinner omtrent så ofte som prisen sier, eller litt sjeldnere. Avkastningen er −1 til +1 % før spread, uten konsistent mønster.
  - Krypto-favoritter er litt overpriset (−1,2 %), som stemmer med at langskudd på krypto-stiger er underpriset (krypto-paper-testen).
  - Konklusjon: død.
- **Momentum utenfor sport** (prisendring fra 7 d til 3 d før slutt): ingen effekt i noen gruppe (±2 pp, innenfor ±1 SE). Død.
- **Vær-nowcast (METAR):** kjørt på nytt, markedet er klart bedre enn modellen. Død.
- **GPU-leiepris (Ornn), nytt lovende spor** (gpu/, 33 avsluttede events mai–nov, «end of month»-stiger med 6 prisintervaller):
  - Favoritt-langskudd-skjevhet. Med kjørbare priser (ekte handler, median innen 12 t):
    - Kjøp JA på favoritt-intervallet (ask 0,70–0,95) 2–5 d før slutt: 38 spill, 38 vunnet, snittpris 0,85, **+16 til +20 %**. Ett tap ved 7 d.
    - NEI på langskudd: +2 til +5 %.
  - Mulig forklaring: indeksen er daglig leiepris og beveger seg sakte, så utfallet er nesten avgjort dagene før, men markedet priser bare ca. 85 %.
  - Avgift 0. Bøkene er tynne (ca. $2–3k likviditet per intervall, $50–370 handlet per 12 t), så kapasiteten er ca. $100–300 per spill.
  - Forbehold: bare ca. 25 events, korrelerte intervaller innen samme event, og ingen indeksdata (Ornn-henting ble stoppet av tillatelsessjekken).
  - Paper-test: gpu/paper.py (ingen signaler før 25.–29. des for desember-eventene).
- **Ornn-data hentet** (data.ornn.com/api/public-index, gratis, 90 dager daglig). Funn:
  - H100, H200 og B300 er sterkt middelreverterende (variansratio 20 d = 0,13–0,33). Indeksen er altså «støy rundt et nivå», ikke en random walk. B200 trender (VR 1,6–2,0).
  - Modellen (empiriske k-dagers endringer) slår **ikke** markedet på avsluttede «end of month»-stiger (16 events, sep–nov). Spill basert på modellen gir ca. 0 %.
  - Den enkle favoritt-regelen (+16–20 %) står fortsatt, men uten en modell som forklarer den.
  - Desember-snitt: begge modellvariantene sier at B200-snittet er underpriset (snitt over $8,40–9,00). Det er paper-loggført med 4 × $10 JA (gpu/paper_state.json, strategi avg_model_b200).
- **Planlagte kjøringer:** daglig GPU-paper 25.–31. des kl. 14:17 UTC, og oppgjør 3. jan 2027.

## Revisjon av paper-testene (8. des, 13:15 UTC)
Funn og rettelser:
1. **Lager verdsatt til mid** i stedet for det man faktisk får ved salg (beste bud). For sport-futures-testen var det +$169 til mid, men bare +$96 til exit-pris. Nå verdsettes lageret til beste bud.
2. **Rewards ble kreditert mens prosessen var nede** (containeren sover). Opptil 4 t per hull ble ekstrapolert. I sport-futures-testen var ca. 70 % av de 15,4 timene slike hull. Nå krediteres bare observert tid (maks 10 min per tick, feltet «obs»).
3. **Sport-futures-testen («ns») ga reward for min-størrelse** (max(100, min_size)) men fills bare for 100 aksjer. Utgjorde $2 av $147. Nå er størrelsen den samme for begge.
4. **Krypto:** inngang til beste ask uten dybdesjekk. Nå brukes snittpris gjennom ordreboka for $10. Avgiften (rate·p(1−p)) var allerede med.
5. **Sjekket og OK:**
   - Maker betaler ingen avgift. Rebates er ikke tatt med (konservativt).
   - YES- og NO-bøkene er speilet, så konkurrentdybden telles riktig.
   - Min-størrelse-filteret mangler for konkurrentenes ordre (konservativt), og min(Q_YES, Q_NO) i nevneren er konservativt mot PMs formel.
   - Fill-regelen krever at handelen går gjennom vårt nivå (konservativt).
   - GPU-markeder har avgift 0.
6. **Backtest med exit-kostnad** (mid − 1,5 c på restlager): endres bare ca. $45. 6 t pause, siste 30 d: +$4 294 (+$1 974 med halve rewards).

Reward-testene ble nullstilt 13:15 UTC med de rettede reglene (gamle tilstander i rw/*_v1.json).
Gamle tall til exit-pris: sport-futures netto +$243 (ikke +$309), kombinert +$39, pause −$4, nye markeder +$5.

## Regel-forskjeller og «BS»-markeder (8. des, ettermiddag)
Idé: Polymarket-regler som skiller seg fra bookmakernes, eller som vanlige tradere overser. Alle tester bruker ekte handler. Etter at seleksjonsskjevheten ble funnet, brukes **nøytral pris** (median av alle handler i vinduet, begge sider omregnet) pluss halv spread.
- **Døde:**
  - Golf topp-N («inkludert uavgjort» teller som JA) og FRL-uavgjort (avgjøres på OWGR): ingen skjevhet.
  - Esport, map/game 3 (50-50 hvis det ikke spilles): handles nesten bare etter kampstart.
  - VAR/ikke-VAR i fotball-totaler: ikke-VAR −1,3 pp ±2,9.
  - NBA-props «Under» (inaktiv = «No»): +1,8 % [−3, +6] med nøytral pris. Først så det bra ut, men det var seleksjonsskjevhet. Kjører som kontroll (nbap/paper.py).
- **Svakt spor:** NFL yards Under: rushing +10 % [−3,6, +22,8], receiving +6 %. For få markeder.
- **Mention-markeder:** takere taper på begge sider. Retningsspill er dødt, men det kan være en maker-mulighet (ikke testet).
- **Levende: NEI på tweet-/post-antall-intervaller** (tag tweets-markets, Elon, Trump m.fl.)
  - Regel: YES-mid 0,05–0,70, nøytral pris + 1 c.
  - Resultat 2026: 6 t før slutt +9,6 % [+6,9, +12,9]; 12 t +7,9 % [+5,4, +10,4]; 24 t +5,2 % [+3,2, +6,9].
  - Per konto: Elon +5,2 %, Trump +9,2 %, andre +9,5 %. Positivt i alle måneder.
  - Avgift 1 %, spread 0,1–2 c, likviditet $50–500k.
  - Mulig forklaring: retail kjøper «lotteri» på enkeltintervaller nær dagens takt, slik at summen av JA-priser blir over 1.
  - Paper-test: tw/paper.py ($10 NEI, 3–24 t før slutt, dybdejustert ask + avgift). Startet 13:55 UTC med 2 spill.

### RETTELSE 8. des 14:40 UTC: tweet-kanten var en feil i målingen
- Tweet-NEI-backtesten målte tiden «før slutt» fra **closedTime**. Intervaller som er passert, lukkes ofte flere dager før slutt (25 % lukkes mer enn 44 t før endDate), og de er nettopp de som blir NEI. Backtesten valgte altså tapere ut fra fasit.
- Målt fra endDate blir NEI-regelen −1 til −3 % ved 6 t og −1 til −2 % ved 24 t. **Død.** tw/paper.py er stoppet.
- **Modell basert på telleren** (xtracker.polymarket.com, avgjøringskilden, hele posthistorikken):
  - Med tellingen slik den var synlig på tidspunktet, og pris fra handler *etter* signalet, er modellen dårligere enn markedet (Brier 0,082 mot 0,049 ved 3 t). **Død.**
  - Uten disse rettelsene så den ut som +20–40 %. Det er nok en lekkasje.
- **«Døde intervaller»** (telleren har passert øvre grense, så NEI er sikkert): 0 brudd i 3 413 markeder, men prisen er allerede 0,999. Bare ca. $400 i måneden finnes totalt. Ikke verdt det.
- **Berørt av samme feil:** retail/eval.py og golf/eval.py brukte også closedTime. Konklusjonen «mention-markeder: takere taper på begge sider» er derfor usikker.
- **Ikke berørt:** krypto, GPU og NBA-props bruker endDate eller gameStartTime.

### Earnings-markeder (8. des)
- 1 591 avsluttede «Vil X slå EPS-konsensus»-markeder (jul 2025–des 2026). Regelen er «strengt større enn» konsensus *ved opprettelse*, avrundet til nærmeste cent. Likt tall gir NEI.
- **Non-GAAP:** faktisk slå-rate 80 %, markedet priser ca. 77 %.
  - JA (pris 0,30–0,97), 30–102 t før slutt: **+5 % [+1, +9]**, n ≈ 780.
  - Uendret når markeder som ble avgjort tidlig fjernes.
  - Kvartalene: +12 %, +5 %, −7 %, +5 %, +4 %. Svakt, men konsistent med kjent basisrate.
- **GAAP:** slå-rate 63 %, kalibrert. Ingen kant.
- Kapasiteten er liten: median $200–450 handlet per dag per marked, avgift ca. 0,5 %.
- Paper-test: earn/paper.py ($10 JA, 30–100 t før, spread ≤ 4 c). Desember er lavsesong, så det blir få spill før januar.

### Mention-markeder: gjentagelse (8. des)
- Pris: median av handler de første 3 t etter første handel, pluss 1 c. Bare handler før markedet lukket er med. Ingen filtrering på lukketid.
- **Generell NEI:** +9 % [+5, +14], men den svekkes. Okt. −4 %, nov. −7 %. Ikke brukbar alene.
- **Gjentagelse per taler** (samme taler, samme ord og terskel; forrige arrangement ga NEI) → NEI: **+22 % [+15, +29]**, n = 2 286. Positivt i alle måneder 2026.
  - Med JA-pris > 0,4: +41 % [+27, +54], n = 1 054.
  - Trump +24 % (n = 965), NFL-kommentatorer bare +4 %.
- Forrige = JA → JA: bare +3 % [−2, +9]. Markedet priser gjentatte JA riktig, men tror for mye på at ord som ikke ble sagt, kommer nå.
- Forbehold: lite volum tidlig (median $59 de første 6 t), så kanskje $10–30 per marked. Ukesseriene («Trump say this week» og liknende) ser ut til å ha stoppet. Det er mest enkeltarrangementer nå.
- Paper-test: mention/paper.py. Startet 14:40 med 2 spill (Warsh-pressekonferansen).
- **Død:** uavgjort i krypto Up/Down. Avgjøres på Chainlinks 60 s snittpris med full presisjon, så uavgjort skjer ikke.

### Optimalisering og nye tester (8. des ettermiddag)
- **Mention, gjentagelse per taler (walk-forward):**
  - H1 +19 %, H2 +24 %.
  - Effekten krever JA-pris ≥ 0,35–0,4. Under 0,2 er den bare ca. +2 %.
  - Uten sportskommentatorer: H1 +27 %, H2 +26 %.
  - **Tidspunkt er avgjørende:** inngang 0–3 t etter første handel +42 % [+26, +55]; 3–8 t +13 %; over 8 t ca. +4 %.
  - Paper-testen er strammet inn: bare markeder ≤ 4 t gamle, skanning hvert 10. min, JA-mid 0,35–0,95, uten kommentatorer.
  - Ingen historikk (generell NEI) er ustabil og negativ i jun.–aug. og okt.–nov. Forrige = JA gir −9 %. Bare forrige = NEI brukes.
- **Earnings:** JA-avkastning etter pris: 0,3–0,6 +17 %; 0,6–0,8 +6 %; 0,8–0,9 +2 %; over 0,9 −1,5 %. Paper er begrenset til ask ≤ 0,88. Markedets alder betyr ingenting.
- **Død – vær, skjevhet i markedets temperatur:** implisert minus faktisk = −0,04 til +0,03 °F (±0,05), n ≈ 9 500. PM bruker LaGuardia timesobservasjoner og Kalshi Central Park, men PM-markedet er likevel forventningsrett.
- **Død – Rotten Tomatoes, box office, Spotify, Billboard (målt fra endDate):** ingen robuste mønstre, bare støy.
- Innsamlingen av intervall-markeder på tvers av kategorier ble stoppet (over 625 000 arrangementer), fordi hypotesen bak den falt bort.

### Åpningsvindu-effekten (8. des kveld)
Nye markeder åpner ofte med naive priser (nær 0,5 eller tomme bøker). De retter seg i løpet av timer, og den som er tidlig ute kan ta riktig side.
- **Earnings non-GAAP, JA** til faktiske JA-kjøpspriser:
  - 0–1 t etter første handel +22 % [+17, +27]; 1–3 t +17 %; 3–6 t +18 %; 6–12 t +12 %; 12–24 t +9 %; 24–48 t +7 %.
  - Positivt i alle kvartaler (+6 til +36 %).
  - Lite volum: median $10–40 JA-kjøp per vindu.
  - earn/paper.py går nå inn fra åpning (alle markeder > 30 t før slutt, ask ≤ 0,88).
- **Mention:** samme effekt, se over. A-signalet er sterkest de første 3 t.
  - Nytt B-signal: ingen historikk for taleren, men ordet er sagt i ≤ 67 % av tidligere arrangementer → NEI, ca. +18 % (bred usikkerhet).
  - A + ordet aldri sagt av noen: +89 %.
- **Box office**, NEI når JA 0,35–0,65:
  - 0–3 t +24 % [+10, +39]; 3–12 t +17 % [+1, +33]; etter 12 t −10 %.
  - Paper: bo/paper.py.
  - Viktig: de første forsøkene traff tomme bøker (NEI-ask 0,97 mot JA-mid 0,39). Det er nå lagt inn spread-sperre i bo og mention.
- **Arbitrasje i nye negRisk-arrangementer** (sum av NEI-ask < n−1): logger arb/open_arb.py hvert 2. min. Første skanning: 160 unge arrangementer, 0 muligheter.
- **Reward-tap:** konsentrert i geopolitiske nyhetsmarkeder (Israel–Syria −$13,7, Iran–UAE −$4). I backtesten tjener disse markedene likevel omtrent like mye per kapital, så ingen endring.

## Åpningsvindu på sportsprops (8. des kveld)
- NBA-props (337 kamper, 7 140 rader første time): Over/Yes ~2 pt for dyrt ved åpning, men Under til mid+1c gir bare +1,5 % [-1,7, +5,4], og andre halvdel er negativ. Dødt.
- Den tilsynelatende +84 % (kjøp No når Yes 0,65–0,95) var seleksjonsskjevhet: bare 109 faktiske No-kjøp, gjort av informerte takere. Forkastet.
- NFL-props (200 kamper): Over ~4,9 pt for dyrt første time. Under til mid+1c gir +8,7 % [+1,3, +15,8]. Positivt alle 4 måneder (okt/des ~0). Tynt: ~$10–25 per marked.
- Ny papertest nflo/paper.py: $10 Under i markeder ≤90 min gamle, Under-mid 0,05–0,65, spread-vakt. Lagt i timesjekken (k).

## Egne sannsynligheter (8. des natt)
- **Earnings, egen modell:** slagrate per selskap fra tidligere kvartaler gir lite ekstra. Hovedfunnet er at slagraten er ~0,82 *uansett* åpningspris. YES med ask ≤0,75 i første 6 t: +47 % [+36, +57], positivt alle 5 kvartaler. Ask 0,75–0,88: bare +5 % [0, +10]. Kapasitet ~$27 per marked.
- **Vær, egen modell (Open-Meteo previous-runs, ingen look-ahead, 26 stasjoner, 1 160 events okt–des):** markedet er klart bedre enn modellen (logloss 0,28 mot 0,36; blanding dårligere enn markedet alene). Alle handelsregler negative. Dødt.
- **Bred familieskanner (fam/):** 433 000 avsluttede markeder siden mai, 147 tilbakevendende typer, 11 457 markeder med full handelshistorikk.
  - VIKTIG FELLE: katalogen var filtrert på volum ≥$2k. Det velger ut vinnere (markeder som ender JA får mer volum), og ga falske kanter.
  - Netflix-topplister («+124 %») og jordskjelv («+76 %») forsvant helt med alle markeder inkludert. Netflix-longshots: −44 %. Døde.
  - SPY/WTI daglig sluttkurs: åpningseffekten var look-ahead (handler nær stengetid). Forankret mot slutt: ingenting, bortsett fra favoritter 3 t før stengning +6 % [+2, +10]. Marginalt.
  - Hit-month (SPY, gull, sølv, olje, aksjer «hit $X i måned»): favoritter overpriset første time. YES-rate 0,77 mot pris 0,83, så NO ~+48 %. Bare 43 events, alle månedsstart; neste mulighet 1. jan. Kandidat.
  - Jordskjelv med egen NB-modell (klimatologi): omtrent like god som markedet. For lite data.
  - Earnings sjekket for samme felle: bare 55 av 1 646 markeder ble filtrert bort, så funnet står.

## Reward-optimalisering v2 (9. des kveld)
- **Ordrebøkene er speilet.** Bud på JA er de samme ordrene som salg på NEI, så det er riktig å regne konkurranse fra bud på hver token.
- **Estimat fra ett øyeblikksbilde forvitrer:**
  - Øverste 50 markeder etter reward per $ 7. des. hadde bare 51 % av estimatet igjen 9. des.; potten ble kuttet til 0,71.
  - Midtsjiktet steg i stedet (regresjon mot snittet).
  - 1 323 av 8 742 markeder mistet reward på to døgn.
- **Paper combo-test:**
  - Sum stemmer med estimatet: $201 per dag forventet, $205 realisert.
  - Hvert enkelt marked bommer med en faktor 3–10 begge veier.
  - Ett marked bærer $200-utvalget: Israel–Syria gir 73 %.
- **Allokering, testet 7. des. → 9. des.** (rw/opt.py):
  - Bredde, dvs. minimumsstørrelse i mange markeder, er mest robust. Med $1 000 ble realisert/estimat 1,00, med $4 000 1,19.
  - Water-filling med større størrelse i færre markeder ga bare 0,55–0,70.
- **Gyldige ordrepriser:** kurs i 0,01-steg gjør at mid på halvt steg koster score. Gamle varianter overvurderer reward med 10–18 %.
- **Ny paper-test:**
  - rw/reward_paper_dyn.py omfordeler hvert 30. min ut fra ferskt bilde av hele universet (rw/snap.py), med $200 og $1 000.
  - Bredde, pause 6 t etter fylling, gyldige priser. Lager selges til beste bud når et marked droppes.
  - Bildene lagres i data/rw_snap for å måle hvor fort konkurransen endrer seg.
