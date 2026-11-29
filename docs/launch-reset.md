# Mängu alguse lähtestus 29.11.2026

See on haldaja käsitsi käivitatav ühekordne toiming. See ei kuulu tavalisse
`activate-community.sql` faili ega käivitu veebilehe avaldamisel.

Lähtestus viib kõigi olemasolevate mängijate XP ja nädalapunktid nulli, lukustab
kohad uuesti ning eemaldab külastused ja teenitud skinid, raamid ja laulud.
Alles jäävad alguses antavad esemed, kasutajanimed, kontod, paroolid ja
sisselogimine. Kasutatud QR-koodid jäävad kasutatuks; lähtestus ei anna neile
uut kasutuskorda.

Loo üks terviklik fail:

```sh
python3 tools/build_launch_reset_sql.py --output /workspace/artifacts/lahtesta-mangijate-progress.sql
```

See fail sisaldab esmalt tavalist korduvkäivitatavat serveri uuendust, et
server kaitseks lähtestatud punktiseisu ka vanade brauserisalvestuste eest.
Seejärel tehakse lähtestus koos privaatse varukoopiaga ühes tehingus.

Ava oma projekti **Supabase → SQL Editor → New query**, asenda editori sisu
**terve loodud failiga** ning vajuta **Run**. Ära käivita ainult funktsiooni
keskmist katkendit. Vaata viimase päringu tulemust: see näitab lähtestatud
mängijate arvu ning kas toiming oli juba varem tehtud. Sama toimingu uuesti
käivitamine ei tohi pärast mängu algust kogutud punkte nullida.

Pärast edukat käivitamist tuleb mäng avada või lehte uuendada
Internetiühendusega. Võrguühenduseta seadmel võib vana kohalik seis kuni
järgmise eduka pilvesünkroonimiseni veel nähtav olla.

Varukoopia asub ainult haldajale ligipääsetavas `qrandurid_admin` skeemis.
Mängu kliendil ei ole sellele ligipääsu. Konto hilisem kustutamine peab
kustutama ka selle konto varukoopia.

Faili loomine ja kohalike testide läbimine ei tähenda, et päris Supabase’i
andmed on juba lähtestatud. Selleks peab viimane SQL-päring projekti omaniku
õigustega edukalt käivituma.
