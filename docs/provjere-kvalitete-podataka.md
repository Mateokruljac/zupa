# Read-only provjere kvalitete podataka

## Čemu služe

Management naredba `check_tenant_integrity` služi developerima i tehničkim
administratorima za ručnu provjeru ključnih poslovnih invarijanti prije pilot
produkcije, nakon importa ili nakon veće migracije. Prolazi kroz sve tenant
sheme ili kroz jednu zadanu shemu i prijavljuje postojeće nedosljednosti.

Naredba ne mijenja podatke, ne pokušava automatski popraviti nalaz i ne stvara
trajne zapise u bazi. Na PostgreSQLu se svaka tenant provjera izvršava unutar
transakcije koju baza označava kao read-only.

## Pokretanje

```shell
python manage.py check_tenant_integrity
python manage.py check_tenant_integrity --schema naziv_sheme
python manage.py check_tenant_integrity --format json
python manage.py check_tenant_integrity --stuck-days 30
```

Bez `--schema` provjeravaju se sve tenant sheme osim `public`. Parametar
`--stuck-days` određuje nakon koliko dana prijava u statusu obrade postaje
upozorenje; zadana vrijednost je 14 dana.

## Što se provjerava

- više otvorenih SCD2 verzija istog poslovnog identiteta u svim konkretnim
  SCD2 modelima projekta;
- veze matičnog upisa ili javne prijave prema objektu druge župe;
- potvrđeni ili zaključani matični upisi bez broja ili datuma;
- aktivne matične knjige i opći matični zapisi bez verzije predloška;
- duplicirani brojevi i nelogičan sljedeći broj godišnje matične knjige;
- negativan, preplaćen ili statusno nedosljedan račun;
- javne prijave koje su predugo ostale u obradi;
- aktivna članstva izvan razdoblja valjanosti;
- liturgijski datumi bez glavnog slavlja ili s više glavnih slavlja.

Ovo nije zamjena za validaciju pri spremanju. Modeli i poslovne naredbe i dalje
moraju spriječiti nastanak nevaljanih podataka; provjera otkriva povijesni drift,
posljedice importa, ručne SQL promjene i greške koje su postojale prije današnjih
ograničenja.

## Očekivano ponašanje

Svaki nalaz sadrži stabilni kod pravila, ozbiljnost, tenant shemu, naziv modela,
tehnički ID objekta, odgovornu ulogu i sanitizirani opis. Ne ispisuju se imena,
adrese, kontaktni podaci, sadržaj javne prijave, bilješke ni opis računa.

- `warning` traži poslovni pregled, ali naredba završava izlaznim kodom 0;
- `error` označava narušenu poslovnu invarijantu i naredba završava izlaznim
  kodom različitim od 0;
- pogreška baze za pojedini tenant prikazuje se kao sanitizirani
  `CHECK_EXECUTION_FAILED`, bez sadržaja interne iznimke, a ostali se tenanti
  nastavljaju provjeravati;
- `--format json` daje strojno čitljiv rezultat za buduću CI ili operativnu
  integraciju.

## Vlasništvo i ovlasti

`responsible_role` je za sada samo smjernica kome nalaz pripada: župnom uredu,
financijama, župniku/upravitelju ili tehničkom administratoru. Nije nova razina
ovlasti i ne mijenja postojeći Django admin.

Vidljivost i dopuštene admin akcije treba graditi na standardnim Django grupama
i permissions, povezano s postojećim `ParishMembership` ulogama. Trajni model
nalaza, dodjela konkretnoj osobi, status rješavanja i admin ekran imaju smisla
tek kada se uvede raspoređeno izvršavanje i potvrdi operativna potreba. Tada
vlasnik poslovne odluke i tehnički primatelj alarma trebaju ostati odvojeni.
