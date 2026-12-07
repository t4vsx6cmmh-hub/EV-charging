# Bilrådgiver – business case

*Udkast, december 2026. Tal markeret med **(antagelse)** er ikke målt endnu. De skal valideres, før der investeres for alvor.*

## Konklusion

**Ja, der er en fornuftig business case, men ikke som en ren app med betaling pr. rapport.** Problemet er stort og dyrt for køberne. Teknologien er billig at drive: AI og statistik koster under 1 kr. pr. vurdering. Svagheden er, at folk kun køber bil hvert 4.–6. år. Derfor kan man ikke bygge en abonnementsforretning på privatkunder, og betalt annoncering bliver for dyr i forhold til, hvad den enkelte kunde betaler.

Den model, der hænger sammen, er en blanding af:

1. **Gratis basisvurdering** (pris og røde flag). Den trækker trafik og opbygger tillid.
2. **Betalt "Købstjek" til 149–249 kr.**, med fuld rapport, AI-rådgiver, nummerpladeopslag, forhandlingsoplæg og totaløkonomi.
3. **Provision fra partnere**, der hjælper køberen videre: uvildig brugtbiltest, batteritest, billån, forsikring og brugtvognsgaranti.
4. **B2B-licens** (white label) til banker, leasingselskaber, forsikringsselskaber og bilklubber, der vil tilbyde deres kunder købsrådgivning.

Det afgørende spørgsmål er **adgang til data**, ikke teknologi. Projektet bør først skaleres, når der er en stabil kilde til rigtige handelspriser og bilhistorik (se Risici).

## Problemet

- **Markedet er stort og vokser.** I 2025 skiftede ca. 471.000 brugte biler ejer i Danmark. Det er rekord for andet år i træk. Heraf var ca. 146.000 brugte elbiler, 46 % flere end året før.
- **Køberen ved mindre end sælgeren.** Over 7 ud af 10 brugte biler sælges nu af forhandlere. Den private køber står altså oftest over for en professionel.
- **Fejlene koster.** FDM's brugtbiltests finder i gennemsnit fejl for ca. 4.500 kr. pr. bil.
- **Elbiler giver en ny usikkerhed.** Batteriet er bilens dyreste del, og de fleste købere kan ikke vurdere dets tilstand. FDM lancerede i 2025 en særlig test af brugte elbiler, fordi behovet er der.
- **Flere biler har en historik i udlandet.** Brugtimporten var på ca. 85.000 biler i 2025 ifølge de officielle tal (Bilbasen skønner ca. 101.000). Det giver flere biler med udenlandsk historik, som er svær at tjekke.

Køberen kan i dag få dele af svaret: en annoncepris, et opslag i Motorregistret, en historikrapport eller en fysisk test til 3.500–4.100 kr. **Ingen samler det til ét klart råd på køberens side:** *Er det her et fornuftigt køb, hvad skal jeg tjekke, og hvad skal jeg byde?*

## Løsningen (prototypen i dette repository)

| Funktion | Hvad den gør | Status |
|---|---|---|
| Statistisk prismodel | Ridge-regression på log-pris (alder, km, drivmiddel, pålidelighed) med empirisk Bayes-korrektion pr. model. Giver forventet pris, 80 %-interval og percentil. Præcisionen måles på et testsæt, modellen ikke har set. | Bygget, trænet på **demodata** |
| Risikotjek | Km mod synsrapporter (tilbageskruet km), mistænkeligt lav pris, km/år, servicehistorik, ejere, skade, import, privat sælger, batterisundhed og kendte svagheder ved modellen | Bygget |
| Totaløkonomi | Værditab (fra prismodellen), energi, forsikring, service og ejerafgift pr. måned og pr. km | Bygget, forsikring/service/afgift er skøn |
| Forhandling | Åbningsbud, målpris og smertegrænse, med argumenter | Bygget |
| AI-rådgiver (Claude) | Forklarer vurderingen i et klart sprog, svarer på spørgsmål og læser en indsat annonce. Må kun bruge modellens tal. | Bygget, kræver API-nøgle |
| Nummerpladeopslag, automatiske synsdata | Henter data fra Motorregistret/DMR ud fra nummerpladen | **Mangler** |
| Rigtige handelspriser | Træning på faktiske annoncer/handler | **Mangler (vigtigst)** |

"AI-statistik" betyder her to ting, som gør hver sit. Den statistiske model står for tallene, fordi de skal kunne efterprøves og måles. Sprogmodellen står for forklaringen og dialogen. Køberen får dermed både dokumenterbar præcision og et råd, de forstår.

## Marked

| | Antal pr. år | Grundlag |
|---|---|---|
| Handler med brugte biler | ca. 471.000 | Bilbasen/Bilinfo/DMR 2025 |
| – heraf private købere | ca. 400.000 | **(antagelse: 85 %)** |
| Bruger en gratis vurdering (år 3) | 60.000 | **(antagelse: 15 % af private købere)** |
| Køber et Købstjek (år 3) | 9.000 | **(antagelse: 15 % af brugerne)** |

Hver køber ser typisk på flere biler, før de køber. Gratis vurderinger vil derfor være flere end antallet af købere, mens betalte rapporter normalt kun købes for den bil, man er ved at købe.

## Indtægter – scenarie for år 3

| Kilde | Forsigtig | Basis | Optimistisk |
|---|---:|---:|---:|
| Købstjek (199 kr. ekskl. moms ≈ 159 kr.) | 4.000 stk. → 0,6 mio. | 9.000 stk. → 1,4 mio. | 20.000 stk. → 3,2 mio. |
| Partnerprovision (test, lån, forsikring, garanti) **(antagelse: gns. 400 kr. pr. formidlet kunde; 8/12/15 % af Købstjek-kunderne)** | 0,1 mio. | 0,4 mio. | 1,2 mio. |
| B2B-licenser **(antagelse: 150–400 t.kr. pr. kunde/år)** | 0 | 2 kunder → 0,5 mio. | 5 kunder → 1,5 mio. |
| **Omsætning i alt** | **0,8 mio.** | **2,3 mio.** | **5,9 mio.** |

## Enhedsøkonomi pr. Købstjek

| Post | Kr. |
|---|---:|
| Pris for kunden ekskl. moms | 159 |
| AI (Claude Opus 5.5, ca. 5.000 tokens ind og 2.000 ud inkl. tænkning, to kald) | ≈ 0,5 |
| Opslag af nummerplade og bilhistorik **(antagelse)** | 5–15 |
| Betalingsgebyr | ≈ 3 |
| **Dækningsbidrag** | **≈ 130–150 (82–94 %)** |

Driften er altså ikke problemet. **Udfordringen er at skaffe kunder.** Med en klikpris på bilsøgeord på 5–15 kr. og 2–3 % konvertering til betaling **(antagelse)** koster en betalende kunde 200–700 kr. via betalt søgning. Det er mere, end rapporten indbringer. Væksten skal derfor komme fra kanaler, der ikke koster pr. klik:

- **SEO og indhold**: én side pr. model og årgang ("Er en brugt Tesla Model 3 fra 2021 et godt køb?") med prisstatistik fra modellen. Det er her, den gratis vurdering skaber værdi.
- **Partnere, der allerede har køberen**: banker og billånsudbydere, forsikring, bilklubber og testcentre. Her er B2B-licensen også en distributionskanal.
- **Browserudvidelse eller del-knap**, så køberen kan få vurderingen direkte fra annoncen.

## Faste omkostninger og break-even

| | Kr./år |
|---|---:|
| 2 personer (udvikling/data + marked/partnere) **(antagelse)** | 1,6 mio. |
| Data, licenser, drift, jura og regnskab **(antagelse)** | 0,4 mio. |
| **I alt** | **2,0 mio.** |

Med ca. 85 % dækningsgrad kræver break-even en omsætning på ca. **2,3–2,4 mio. kr./år**. Det svarer til **basisscenariet i år 3**. Det kan lade sig gøre, men det er ikke en hurtig forretning. Det realistiske udfald er en lille, profitabel virksomhed, medmindre B2B-sporet eller en opkøber (fx en markedsplads eller et forsikringsselskab) løfter den.

## Konkurrence

| Aktør | Hvad de tilbyder | Bilrådgivers forskel |
|---|---|---|
| Bilbasen (Vend) | Markedsplads med flest annoncer og data | Står på sælgers/markedspladsens side; ingen samlet købsrådgivning. **Kan bygge det selv – største strategiske risiko.** |
| AutoUncle | Prisvurdering af annoncer på tværs af sider | Pris, men ikke risikotjek, batteri, totaløkonomi og forhandling |
| carVertical m.fl. | Historikrapport ud fra stelnummer eller nummerplade | Historik, men intet råd om køb eller pris. Kan være en datapartner. |
| FDM brugtbiltest | Fysisk test, 3.523 kr. (medlem) / 4.145 kr. | Komplement, ikke konkurrent. Bilrådgiver kan henvise til testen (provision) og frasortere de dårlige biler, før køberen betaler for en test. |
| Motorregister (skat.dk) | Gratis synsrapporter, km og afgift | Rådata, som Bilrådgiver bruger og forklarer |

## Risici

1. **Dataadgang (høj).** Systematisk kopiering af annoncer fra markedspladser er i strid med deres vilkår og kan krænke databaseretten. Brug i stedet aftaler: datapartnerskab, forhandlerfeeds, historikleverandører, åbne data fra Motorregistret/DMR og Danmarks Statistik samt køberens egne indtastninger. Appen er bygget, så den kan trænes på hvilken som helst CSV med handelspriser.
2. **Præcision og ansvar (middel).** En forkert vurdering kan koste køberen penge. Vis altid usikkerhed (interval, datagrundlag) og målt præcision, og skriv tydeligt, at rådgivningen ikke erstatter en fysisk test. Det gør prototypen allerede.
3. **AI, der finder på (lav–middel).** Tallene kommer fra den statistiske model, og AI'en har besked på kun at forklare dem. Annoncetekst behandles som data og ikke som instruktioner. Der bør stadig laves en løbende evaluering af svarene.
4. **Uafhængighed (middel).** Provision fra partnere kan undergrave tilliden. Det kræver fuld åbenhed om provisioner, og vurderingen må aldrig afhænge af partnere.
5. **Kopiering fra store aktører (middel–høj).** Det forsvares med fokus på køberens side, uafhængighed og partnerskaber, som en markedsplads ikke kan indgå.

## Næste skridt (8–12 uger) og kriterier for at stoppe

1. **Data:** Skaf 10.000+ rigtige handelspriser via én partner eller åbne data, og mål modellens præcision på dem. *Mål: median fejl under 8 %.*
2. **Betalingsvilje:** Landingsside med den gratis vurdering og en "Køb Købstjek"-knap (fake door). *Mål: ≥ 3 % af brugerne klikker køb ved 199 kr.*
3. **20 interviews** med folk, der har købt brugtbil inden for det seneste år: Hvad var de mest usikre på, og hvad ville de have betalt for?
4. **3 partnersamtaler**: et testcenter, en bank eller låneudbyder og et forsikringsselskab, om provision og B2B.

**Stop eller skift retning**, hvis der ikke kan skaffes rigtige prisdata på lovlig vis, eller hvis under 1 % vil betale for Købstjek. I så fald er den bedste vej at sælge løsningen som B2B-værktøj til en eksisterende aktør.

## Kilder

- Bilbasen: [Rekord: aldrig før er der solgt så mange brugte biler som i 2025](https://blog.bilbasen.dk/rekord-aldrig-for-er-der-solgt-sa-mange-brugte-biler-som-i-2025)
- AutoBranchen Danmark: [2025 blev et godt år for salget af brugte biler](https://autobranchendanmark.dk/2025-blev-et-godt-aar-for-salget-af-brugte-biler/)
- Motormagasinet: [Brugtimporten slog alle rekorder i 2025](https://www.motormagasinet.dk/article/view/1204166/brugtimporten_slog_alle_rekorder_i_2025_isaer_et_bilmaerke_overrasker)
- DI Bilbranchen: [Landets nybilforhandlere står for 71 pct. af brugtbilhandlen](https://www.danskindustri.dk/medlemsforeninger/foreningssites/bilbranchen/nyhedsmappe/nyheder-/2026/11/landets-nybilforhandlere-star-for-71-pct.-af-brugtbilhandlen)
- FDM: [Brugtbiltest – priser](https://fdm.dk/test-og-bilsyn/kontrol-og-biltest/priser), [Pas på: brugte biler har fejl for tusindvis af kroner](https://fdm.dk/nyheder/nyt-om-trafik-og-biler/2024-02-pas-paa-brugte-biler-har-fejl-tusindvis-af-kroner), [Ny FDM-test gør køb af brugt elbil mere trygt](https://fdm.dk/nyheder/nyt-om-trafik-og-biler/2025-05-ny-fdm-test-goer-koeb-af-brugt-elbil-mere-trygt)
- carVertical: [Bilhistorik i Danmark](https://www.carvertical.com/dk)
- Danmarks Statistik: [Nyregistrerede og brugte biler](https://www.dst.dk/da/Statistik/emner/transport/transportmidler/nyregistrerede-og-brugte-biler)
