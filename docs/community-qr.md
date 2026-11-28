# Päris mängijate edetabel ja 30 ühekordset QR-koodi

## Aktiveerimine Supabase’is

Lihtsaim viis: ava hoidlas `supabase/activate-community.sql`, vajuta **Raw** ning
kopeeri **terve faili sisu** oma projekti SQL Editorisse. See ühendfail sisaldab
allolevaid samme. Asenda editori varasem sisu täielikult ja käivita kõik koos.
Faili alguses peab olema `-- QRANDURID: COPY AND RUN THIS ENTIRE FILE`.

Ühendfail luuakse käsuga `python3 tools/build_activation_sql.py`. Ära muuda selle
üksikuid katkendeid eraldi. Samad algfailid võib omaniku õigustega käivitada ka järjest:

1. `supabase/schema.sql` (olemasolev privaatne kontosalvestus).
2. `supabase/migrations/20261128_community_qr.sql`.
3. `supabase/migrations/20261128_production.sql`.
4. `supabase/batches/20261128_30_codes.sql`.

Kõik sammud on uuesti käivitatavad. Korduv käivitamine ei nulli kulutatud koode.
See lisab kontode kustutamise, serveripoolse külastuse kinnitamise ning QR-koodide
kontrolli olemasolevat mänguprogressi kustutamata.
Seejärel avalda veebilehe muudatused. Brauseris ei kasutata teenusekonto võtit.
Kui SQL pole rakendatud või ühendus puudub, näidatakse veateadet, mitte näidismängijaid.

Selle töö ajal pole ligipääsu projekti SQL Editorile ega haldusühendusele.
Kohalik PostgreSQL-test ei tähenda, et migratsioon on päris projektis rakendatud.

## Edetabel

- Pärineb ainult `qrandurid_progress` salvestustest, mis kuuluvad olemasolevale Auth kontole.
- Järjestus on **kogutud XP**, mitte nullimata „nädalapunktid”; maksimaalselt 30 mängijat.
- Avalikud on kasutajanimi, XP, kaartide arv ja valitud skin/raam/laul.
- E-post, parool, sessioon, privaatne progress ja QR-koodide andmed ei ole avalikud.
- Külalisi ega genereeritud mängijaid ei lisata tabeli täitmiseks.
- Edasise XP, inventari ja külastused kinnitab andmebaas. Vanu kontosalvestusi
  selle uuendusega ei nullita. Seadme GPS-teade ei ole füüsilise kohalolu
  võltsimiskindel tõend; server kontrollib kaugust ja sama külastuse kordumist.

## QR-koodid

30 erinevat 256-bitist juhuslikku koodi. Iga kood töötab **ühe korra kokku**, mitte
ühe korra iga konto kohta. Vajalik on sisselogimine ja Internetiühendus.

Kood avab viis erinevat serveris valitud juhuslikku kohta. Kui vähemalt viis
avamata kohta on alles, valitakse viis neist. Vähema arvu korral lisatakse juba
avatud kohti, kuid ühe koodi viis tulemust on alati omavahel erinevad. Kood ei
anna duplikaatide XP-d ega tee kohapealseid külastusi mängija eest.

QR-i avamine või kaamera eelvaade ei kuluta koodi: kasutaja peab vajutama
**AVA 5 KOHTA**. Andmebaas lukustab koodirea ning salvestab nii kulutamise kui
ka kohad ühes tehingus. Sama koodi kahe samaaegse skannija puhul võidab üks.

Kui vastus kaob, saab sama konto sama koodiga algse tulemuse tagasi. See ei
loosita uusi kohti ega anna uut preemiat. Teine konto saab teate „juba kasutatud”.
Konto kustutamine ei muuda koodi uuesti kasutatavaks. Kohtade loend ja kasutuskord
asuvad andmebaasis; brauseri salvestusruumi kustutamine neid ei lähtesta.

Koodid kannavad tokenit URL-i fragmendis `#redeem=...`, et see ei läheks tavalise
HTTP-päringu ega Refereriga serverile. Koodid ise on üleantavad kupongid: jaga neid
ainult inimestega, kellele soovid preemia anda. Avalikus hoidlas on ainult SHA-256
räsid. Ära lisa QR-pilte, manifesti ega prindi-PDF-i GitHubi või veebilehe failideks.
Vanad `?place=` lingid ei ole enam lunastatavad QR-koodid. Näidis-avamise
nupud ja kohalik punktide lisamine on eemaldatud.

## Uue partii loomine

Installeeri `tools/requirements.txt` eraldi Python-keskkonda. Käivita näiteks:

```sh
python tools/generate_qr_batch.py \
  --output /workspace/artifacts/new-qr-batch \
  --seed-sql supabase/batches/new-qr-batch.sql
```

Väljund peab asuma väljaspool avalikku hoidlat. Iga käivitus loob täiesti uue
partii ning keeldub olemasolevat üle kirjutamast. Väljundis on 30 PNG-d,
6 koodiga lehed viielehelises PDF-is, privaatne manifest ja ZIP.
Andmebaasi tuleb importida just selle partii räsid, mitte luua printimise järel uusi.
Teise domeeni korral anna `--base-url https://sinu-domeen/mangu-tee/` enne printimist.

## Kontrollimine

Tavalised brauseritestid:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

Andmebaasitestid vajavad tööriistade nõudeid ja **eraldi kohalikku PostgreSQL-i
andmebaasi nimega `qrandurid_test...`**. Ära kasuta päris Supabase’i ühendust.

```sh
QRANDURID_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:55432/qrandurid_test \
  PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_database.py -v
```

Need loovad kohaliku Auth-liidese minimaalse testvariandi ning kontrollivad RPC-sid,
õigusi, tehingu tagasipööramist, samaaegset lunastamist, algse vastuse taastamist
ja konto kustutamise järel koodi kulunuks jäämist.
