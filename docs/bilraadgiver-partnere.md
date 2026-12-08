# Bilrådgiver – partnere og jura

Partnere er den indtægt, der kan komme hurtigst: køberen står lige før en beslutning og har brug for en test, et lån, en forsikring eller en garanti. Men den største risiko for produktet er at miste tilliden. Hvis køberne tror, at dommen kan købes, er appen intet værd. Derfor gælder reglerne nedenfor, og de er bygget ind i koden.

## Regler, der er bygget ind i koden

| Regel | Hvordan |
|---|---|
| Partnere kan ikke påvirke dommen | Partnerne vælges i `partnere.relevante()` **efter** `vurder()`, og de bruger kun analysen til at filtrere. Der er en test, der kontrollerer, at dommen er den samme med og uden partnere. |
| Provisionen vises altid | `provision` er et krævet felt. En partner uden provision kan ikke indlæses. |
| Ingen "anbefalet"-placering mod betaling | Partnere vises i filens rækkefølge under overskriften "Få hjælp til næste skridt" og aldrig i selve dommen. |
| Ingen åbne videresendelser | `/gaa/<id>` sender kun videre til en url fra partnerfilen, og den skal være https. |
| Ingen data til partneren | Linket indeholder ingen oplysninger om bilen eller brugeren. Partneren får kun at vide, at brugeren kom fra os. |
| Kliks måles anonymt | `partner_klik` gemmes med besøgs-id og partner-id, uden IP og uden cookies. |

## Hvilke partnere og hvad vi kan tilbyde dem

Gå efter dem i denne rækkefølge. Rækkefølgen følger, hvor stor nytten er for køberen, og hvor nemt aftalen er at lave.

1. **Uvildig test af bilen** (FDM-lignende tests, kæder af værksteder). Testen er det mest naturlige næste skridt efter "Få bilen tjekket". Tilbud til partneren: kunder, der står lige før et køb, og et link fra tjeklisten. Forventet provision er 100–200 kr. pr. bestilling.
2. **Batteritest til elbiler.** Den er relevant for alle brugte elbiler over to år, og der er få udbydere, så det er let at blive deres vigtigste kanal.
3. **Billån.** Her er provisionen højest (typisk et fast beløb pr. lån eller en procentdel af lånet). Men der er krav om, at man er registreret som kreditformidler. **Tal med en advokat, før vi formidler lån** (se nedenfor).
4. **Brugtvognsgaranti og forsikring.** Mest relevant ved privatkøb, hvor køberen ikke har reklamationsret. Forsikringsformidling kræver også registrering.

### Pitch (5 linjer til første mail)

> Vi driver en uafhængig købsrådgiver for brugte biler. Brugerne får en vurdering af pris og risiko, lige før de køber.
> Når vurderingen viser, at bilen bør tjekkes, viser vi 1–3 relevante tjenester med tydelig angivelse af vores provision.
> Vi sender ingen persondata, kun kunder, der selv klikker.
> Vi måler kliks og bestillinger anonymt og deler tallene med jer hver måned.
> Kunne I være interesserede i en pilot på 3 måneder med provision pr. bestilling?

## Sådan sætter du partnere op

1. Kopiér `docs/partnere.eksempel.json` til fx `data/partnere.json`, og ret felterne. Eksemplets firmaer er fiktive.
2. Start med `python3 -m bilraadgiver --partnere data/partnere.json`.
3. Hvis filen har en fejl, nægter serveren at starte og fortæller hvilken (manglende provision, url uden https, ukendt kategori, dublet-id).

Felter: `id` (a-z, 0-9 og -), `kategori` (`test`, `batteri`, `laan`, `forsikring`, `garanti`), `navn`, `tekst`, `url`, `provision`, samt valgfrit `drivmiddel` (liste), `saelger` (`privat`/`forhandler`) og `min_alder` (år).

## Jura – skal gennemgås af en advokat før lancering

Siderne `/vilkaar` og `/privatliv` er **udkast**. Felterne i [klammer] skal udfyldes. Spørg advokaten om især:

- **Markedsføringsloven:** Er det tydeligt nok, at partnerlinks er reklame? Er provisionsteksten god nok?
- **Kreditaftaleloven og lov om forbrugerkreditvirksomheder:** Kræver det registrering hos Finanstilsynet at vise billån med provision?
- **Forsikringsdistribution:** Det samme spørgsmål for forsikring og garanti.
- **Ansvar for rådgivningen:** Er ansvarsfraskrivelsen ("vejledende, ikke en garanti") gyldig over for forbrugere? Hvad sker der, hvis en bruger køber en bil, som vi har kaldt "Godt køb", og den er defekt?
- **GDPR:** Behandlingsgrundlag for e-mails på ventelisten og for indsendte købspriser (samtykke). Databehandleraftaler med hosting, Anthropic og leverandøren af nummerpladeopslag. Hvor lang tid må data gemmes?
- **Data fra nummerpladeopslag:** Vilkårene hos leverandøren for, hvad vi må vise og gemme.
- **Prisdata:** Licensen for den kilde, vi træner prismodellen på. Brug ikke data fra Bilbasen eller lignende uden en aftale.
