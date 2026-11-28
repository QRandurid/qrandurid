# Avalik mäng: käivitamine 29. novembril 2026

Avalik aadress: https://qrandurid.github.io/qrandurid/ . Logo ja mängu enda
lingid jäävad samale aadressile; teise domeeni brauserisalvestus on eraldi.

## Vajalik andmebaasi uuendus

Käivita Supabase’i SQL Editoris **terve** `supabase/activate-community.sql` fail.
See sisaldab olemasolevat kontotabelit, sama 30 QR-koodi räsisid ning uut
avaliku mängu uuendust. Fail luuakse käsuga `python3 tools/build_activation_sql.py`.
Uuesti käivitamine ei kustuta olemasolevaid kontosid ega muuda kasutatud koode
uuesti kasutatavaks. Varasem edukas SQL-käivitamine ei asenda uut migratsiooni.

Uuendus loob muu hulgas kaks uut kontoõigustega funktsiooni:

- `qrandurid_claim_visit`: kontrollib avatud kohta, koordinaate ja juba kogutud
  külastusi; salvestab XP, preemia ning mängu ühes tehingus.
- `qrandurid_delete_account`: kustutab sisselogitud konto ja selle salvestuse.

Brauser ei vaja haldusvõtit. Teenusekonto või andmebaasi parool ei kuulu
`account-config.js` faili. Seal on ainult avalik Project URL ja publishable key.

## Auth seaded ja päris kontroll

Supabase’i Authentication → URL Configuration:

- Site URL: `https://qrandurid.github.io/qrandurid/`
- Redirect URLs: lisa sama täpne aadress.

Email/Password peab olema lubatud. Avalike mängijate kinnituskirjad peavad
jõudma ka aadressidele, mis ei kuulu Supabase’i projekti meeskonnale; seadista
selleks oma SMTP teenus ja kontrolli saatmise limiite. Kasutaja kinnitas
28. novembril, et päris konto loomine, kinnituskirja saamine ja sisselogimine
avalikul aadressil töötavad. Uue kustutamise ja punktiarvestuse toimimine vajab
allpool kirjeldatud uue SQL-i rakendamist.

Enne mängijatele jagamist kontrolli avalikul aadressil ühe päris testkontoga:

1. Loo konto uue e-postiga, ava kinnituskiri ja logi sisse.
2. Uuenda lehte ning sulge ja ava sama brauseri vaheleht. Konto peab taastuma
   automaatselt; uus konto alustab 0 XP ja avamata kohtadega.
3. Skanni üks päris QR-kood ning vajuta **AVA 5 KOHTA**. See kulutab selle
   koodi päriselt. Viis kohta peavad säilima ka lehe uuendamisel.
4. Mine ühe avatud koha juurde, kinnita asukoht ning kontrolli, et sama
   külastuse kordus ei annaks uut XP-d ega preemiat.
5. Kustuta ainult selleks loodud testkonto konto kustutamise nupuga.
   Konto ei tohi enam sisse logida ega edetabelis esineda; selle kasutatud
   QR-kood peab jääma kasutatuks.

Kohalikud automaattestid kasutavad eraldi PostgreSQL-i ning kontrollitud
Auth HTTP-vastuseid. Need ei tõenda sinu Supabase’i SMTP, päris sessioonide
serveripoolset tühistamist ega GitHub Pagesi avaldamise lõppseisu. Siinses
pilvemasinas blokeeris võrguvahendaja päris Supabase’i päringud 403 veaga.

## Mängu käitumine

- Sisselogimist ja tokenite uuendamist haldab ametlik Supabase’i klient.
  Taastamise ajal näidatakse laadimisolekut. Paroole mäng ei salvesta.
- Konto püsib samas brauseris ja samal veebiaadressil kuni väljalogimise,
  konto kustutamise või brauserisalvestuse eemaldamiseni.
- Uutele kontodele ei lisata demo-XP-d, avatud kohti ega näidispreemiat.
  Senised kontosalvestused jäävad alles; neid ei nullita automaatselt.
- Kohad tulevad ühekordsetest QR-koodidest. Juhuslikud külastuspreemiad,
  inventar ja XP salvestab server. Otse brauserist saadetud mänguväljad ei
  anna enam serveris lisapunkte ega lukustatud esemeid.
- Asukohakontroll kasutab seadme teatatud GPS-koordinaate. Server kontrollib
  kaugust ja korduskasutust, kuid see ei ole seadme asukoha võltsimise vastane
  riistvaraline tõend.
- Kaardid ja inventar on loetavad ka võrguühenduseta. Konto loomine, uue
  QR-koodi kasutamine, külastuse kinnitamine ning kustutamine vajavad ühendust.
- QR-kaamera ja kaarditeegi skriptid on kohalikud; taustakaardi pildid ning
  muusikateenused vajavad Internetti.
- Olemasolevad 30 QR-koodi, kaasa arvatud 2 × 2 cm failid, jäävad samaks.
  Üks kood annab ühele mängijale viis kohta ja töötab kokku ainult ühe korra.

## Kontrollide käivitamine

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

Andmebaasi testide jaoks kasuta eraldi kohalikku `qrandurid_test...` nimega
PostgreSQL-i andmebaasi ning tööriistade nõudeid, nagu kirjeldatud failis
`docs/community-qr.md`. Ära käivita andmebaasiteste oma päris Supabase’i projektis.
