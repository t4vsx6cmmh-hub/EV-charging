# Bilrådgiver – test af betalingsvilje

Spørgsmålet, der skal besvares: **Vil bilkøbere betale 199 kr. for et Købstjek?** Hvis ikke, skal forretningen bygges på B2B og partnere (se business casen).

## Sådan virker testen i appen

1. Alle kan vurdere en bil gratis.
2. Under vurderingen står **"Køb Købstjek – 199 kr."** med en beskrivelse af, hvad man får.
3. Klikker man, står der med det samme, at Købstjek ikke er klar endnu, og at man ikke er blevet opkrævet noget. Man kan skrive sig på en venteliste (med samtykke).

Det kaldes en *fake door*-test. Den er kun i orden, fordi brugeren straks får at vide, at produktet ikke findes endnu, og aldrig bliver bedt om betalingsoplysninger. Det skal den blive ved med.

Appen tæller uden cookies og uden at gemme IP-adresser:

| Måling | Betydning |
|---|---|
| Besøg | sidevisninger (et tilfældigt id pr. visning) |
| Vurderede | besøg, hvor der blev vurderet mindst én bil |
| Klik på Købstjek | besøg, hvor der blev klikket på køb |
| Venteliste | besøg, hvor nogen skrev sig op |

```bash
python3 -m bilraadgiver --statistik --dage 30
```

## Beslutningsregler (aftal dem, før testen starter)

| Andel af dem, der vurderer en bil, som klikker "Køb" | Beslutning |
|---|---|
| **3 % eller mere** | Byg Købstjek med betaling og rigtigt nummerpladeopslag |
| **1–3 %** | Test en lavere pris (99 kr.) og et skarpere indhold i 2 uger mere |
| **Under 1 %** | Drop betaling for privatkunder. Satse på B2B og partnere. |

Klik er ikke betalinger. Typisk betaler kun en del af dem, der klikker. Ventelisten er derfor det stærkere signal: Hvis under 30 % af dem, der klikker, skriver sig op, er interessen svag.

**Hvor mange skal med?** For at skelne 3 % fra 1 % med rimelig sikkerhed (±1,5 procentpoint) kræves ca. **500 personer, der vurderer en bil**. Det er derfor, testen skal have trafik, før den kan konkludere noget.

## Trafik til testen (billigt)

1. **Facebook-grupper og fora om brugte biler og elbiler**: Del appen som et gratis værktøj, og spørg om feedback. Følg gruppernes regler.
2. **Netværket**: Folk der er i gang med at købe bil lige nu.
3. **Lille annoncebudget**: Søgeannoncer på fx "brugt Tesla Model 3 pris" for 1.500–3.000 kr. i alt. Det er nok til nogle hundrede besøg og giver samtidig et første tal for, hvad en kunde koster.
4. **Indholdssider pr. model** (senere): "Er en brugt [model] et godt køb?" med prisstatistik fra modellen.

## Interviews: 20 personer, der har købt brugt bil inden for det seneste år

Mål: Forstå, hvad de var usikre på, hvad det kostede dem, og hvad de ville betale for. 30 minutter pr. interview. Spørg om det, de **gjorde**, ikke om hvad de forestiller sig, de ville gøre.

**Rekruttering:** Netværk, Facebook-grupper og ventelisten. Bland elbil- og benzin/dieselkøbere og køb fra forhandler og fra privat.

### Spørgeguide

1. **Købet:** Hvilken bil købte du, hvornår, og til hvilken pris? Fra forhandler eller privat?
2. **Forløbet:** Fortæl, hvordan du fandt den. Hvor mange biler så du på? Hvor lang tid tog det?
3. **Usikkerhed:** Hvad var du mest i tvivl om undervejs? (Lyt efter: prisen, skjulte fejl, batteriet, sælgers ærlighed, finansiering.)
4. **Hvad gjorde du ved det?** Brugte du nogen hjælp – Motorregistret, en test, en mekaniker-ven, en historikrapport, Google? Hvad kostede det?
5. **Prisen:** Hvordan vidste du, om prisen var rimelig? Forhandlede du? Hvordan gik det?
6. **Bagefter:** Har bilen haft fejl siden? Fortryder du noget?
7. **Vis appen** (lad dem selv prøve med deres egen bil): Hvad tænker du? Hvad mangler? Hvad stoler du ikke på?
8. **Betaling:** Hvis det her havde fandtes, da du købte – hvad ville det have været værd for dig? Hvad skulle det indeholde, for at du ville betale 199 kr.? (Notér det første tal, de siger.)
9. **Hvem ellers:** Hvem ville du anbefale det til? Hvor ville du lede efter sådan noget?

### Opsamling

Notér efter hvert interview: største usikkerhed, hvad de brugte (og betalte), betalingsvilje i kr., og de tre vigtigste citater. Efter 20 interviews: Hvilke usikkerheder går igen? Er der en gruppe (fx elbilkøbere, førstegangskøbere, køb fra privat), hvor behovet er markant større? Den gruppe skal markedsføringen rettes mod først.
