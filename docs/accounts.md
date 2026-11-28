# Kontod ja salvestamine

Mängu avalik aadress on https://qrandurid.github.io/qrandurid/ . Staatilist
veebilehte teenindab GitHub Pages. E-posti kinnitamist, paroole ja sessioone
haldab Supabase Auth; mängusalvestus on sama projekti Postgresi andmebaasis.

## Seadistus

1. Kasuta olemasolevat Supabase’i projekti. Käivita SQL Editoris omaniku
   õigustega **terve** `supabase/activate-community.sql` faili sisu. See on
   uuesti käivitatav ja säilitab olemasolevad kasutajad ning kasutatud koodid.
2. Authentication → Providers: luba Email/Password ja e-posti kinnitamine.
   Avalikuks konto loomiseks seadista SMTP ning kontrolli saatmislimiite.
3. Authentication → URL Configuration: kasuta Site URL-i ja Redirect URL-ina
   `https://qrandurid.github.io/qrandurid/`.
4. `account-config.js` sisaldab Project URL-i ja avalikku publishable/anon võtit.
   Ära lisa sinna service_role, sb_secret_… võtit ega andmebaasiparooli.
5. Avaldamise järel kontrolli päris kontoga loomist, kinnituskirja, sisselogimist,
   lehe uuendamist ja parooli taastamist. Uue avaliku mängu kontroll on täpsemalt
   failis [release.md](release.md).

## Püsiv sisselogimine

- Ametlik Supabase’i klient salvestab sessiooni sama veebiaadressi localStorage’i
  ning uuendab access-tokenit refresh-tokeniga. Parooli rakendus ei salvesta.
- Lehe uuendamisel oodatakse `getSession()` vastus ära ja kuvatakse
  **Taastan sisselogimist…**, mitte uut sisselogimisvormi.
- Ajutine taastamise võrgutõrge annab ühenduse taastamise nupu. See ei ole sama
  mis kasutaja soovil väljalogimine. Pilvesalvestuse viga ei kustuta sessiooni.
- Sama brauseri uus vaheleht taastab sama konto. Teise domeeni, teise brauseri
  või eemaldatud/keelatud brauserisalvestuse puhul ei ole sama sessioon saadaval.
- Testides kontrollitakse nii tavalist lehe uuendamist kui ka aegunud tokeni
  uuendamist. Kasutaja algse tõrke üks täpne põhjus ei olnud reprodutseeritav;
  samas parandasime teisele domeenile viinud logo ja asünkroonse taastamise vaate.

## Mängu salvestamine

- Sisselogimisel laaditakse konto enda serverisse salvestatud mäng. Külalise
  ega varasema demo XP-d kontole üle ei kanta.
- Uus konto alustab 0 XP ja avamata kohtadega; olemas on ainult algne kujundus.
  Varasemaid päris kontosalvestusi ei nullita selle uuendusega.
- Avatud kohad, külastused, inventar ja XP tulevad serverist. Klient saab
  salvestada kasutajanime ning valida ainult talle kuuluva kujunduse/laulu.
- Külastus ja QR-kood salvestatakse eraldi atomaarsete funktsioonidega. Sama
  sündmuse kordus ei anna uut preemiat. Vaata [community-qr.md](community-qr.md).
- Seadmes hoitakse konto ID järgi eraldatud puhvrit. Väljalogimine taastab
  eraldi külalisvaate. Pooleliolev vastus ei tohi muuta järgmise konto mängu.
- Edetabelis on ainult päris Auth kontode avalik kasutajanimi, XP ja kujundus;
  e-posti, sessiooni ega täielikku salvestust ei avaldata.

## Konto kustutamine

Nupp **KUSTUTA KONTO JÄÄDAVALT** küsib enne toimingut kinnitust. Funktsioon
`qrandurid_delete_account()` kasutab autentitud konto ID-d ja kustutab
`auth.users` rea. Välisvõtmed eemaldavad konto mängusalvestuse ning Auth
sessioonid/identiteedid. Edetabeli kirje kaob koos salvestusega.

Kasutatud QR-koodidest eemaldatakse konto seos, kuid kulutamise aeg ja algne
kohtade tulemus jäävad alles, et konto kustutamine ei aktiveeriks koodi uuesti.
Edu kinnitamise järel eemaldab brauser selle konto puhvri ja sessiooni. Teiste
kontode kohalikke andmeid ei kustutata. Kustutamise vastuse kadumisel ei väideta,
et toiming kindlasti õnnestus või ebaõnnestus: sama kontoga saab uuesti proovida.

## Testid

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

Brauseritestid kasutavad Python Playwrighti, Chromiumi ja kontrollitud Auth HTTP
vastuseid. Need ei saada päris kirju ega kustuta päris kontosid. Eraldi kohaliku
PostgreSQL-i testid kontrollivad SQL-i õigusi, punktiarvestust, kustutamist ja
paralleelseid päringuid; nende käivitamine on kirjeldatud failis `community-qr.md`.
