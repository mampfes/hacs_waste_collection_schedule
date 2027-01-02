# Changelog

All notable changes to this project will be documented in this file.

Releases are listed in reverse chronological order.

## [3.0.1] - 2027-01-02

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@bazmk2, @bnbak, @daTuzzo, @dMopp, @dotlambda, @ErRoRDoX404, @fimskiy, @FishieGoRawr, @iam-Hemanth, @ksuvar, @Mathiesen, @otavioturatti, @reitermarkus, @Sinchu-xD, @sofianegargouri, @SujailXD, @Timmy5314, @Ujjawal0711, @vovanmix and @wareczek. 🎉
Thanks as well to our returning contributors (@5ila5, @adamszalapski, @adkulik, @agentGreg, @bbr111, @BobrLab, @dawidborek, @jbyway, @ksciana, @rhubarbgarden, @SHOOP111, @sjabby, @sneumeister, @Tuhin-SnapD, @willtho89) for the fixes and additions below.

**Happy New Year!** A special thank-you to @iam-Hemanth, author of both the last change merged in 2026 and the first one merged in 2027.

**Please check after updating**

- **Set up again or update your settings** if you use ASG Wesel, Peel en Maas or a Rhein-Lahn-Kreis `ics` link (see "Removed"), `dtkh_hu` for Vecsés, Mórahalom, Kiskunlacháza, Bordány or Domaszék (a district may now be needed), or an `ecoharmonogram_pl` street with both single-family and multi-family schedules (you are now asked to choose).
- **Some waste types changed because they were wrong:** check filters, automations and customisations for `eastdunbarton_gov_uk`, `royalgreenwich_gov_uk`, `southkesteven_gov_uk`, `awg_wuppertal_de` and `abfall_kyffhaeuser_de`.

### Removed

- hausmuell_info: ASG Wesel removed, as the provider switched off its old app; set it up again with `asg_wesel_de` (#8939)
- hvcgroep_nl: Peel en Maas removed, as its old calendar is offline; set it up again with `ximmio_nl` (thanks @Timmy5314) (#9020)
- removed the Rhein-Lahn-Kreis `ics` preset in favour of `rlk_abfall_de`. Existing `ics` entries are not converted; the old `abfuhr_export.php` links no longer work, so replace the URL or set up the new source (thanks @willtho89) (#9023) (#9025)
- removed the Gmina Górno `ics` preset in favour of `gorno_pl`; existing `ics` configurations keep working (thanks @adamszalapski) (#8913)
- Stadtwerke Aschaffenburg moved from the Gipsprojekt `ics` listing, which has no 2027 dates, to `awido_de` (#9038)
- Reith im Alpbachtal moved from the muellapp.com `ics` listing to `reithia_at` (thanks @reitermarkus) (#8897)

### Added Sources

- added Reith im Alpbachtal (reithia_at), AT (thanks @reitermarkus) (#8897)
- added Stadtgemeinde Purkersdorf (purkersdorf_gv_at), AT (thanks @bnbak) (#8975)
- added MRC de Montcalm (mrcmontcalm_qc_ca), CA (thanks @FishieGoRawr) (#8976)
- added ASG Wesel (asg_wesel_de), DE (#8939)
- added Kreisstadt Neunkirchen (Saarland) (neunkirchen_de), DE (#8946)
- added Rhein-Lahn-Kreis Abfallwirtschaft (rlk_abfall_de) with town and street dropdowns, DE (thanks @willtho89) (#9025)
- added GeMoS WasteBox (wastebox_gemos_de) for Potsdam-Mittelmark, Anhalt-Bitterfeld, Ludwigslust-Parchim, SDS Schwerin, Mansfeld-Südharz and others, DE (thanks @dMopp) (#9012)
- added Provas, Haderslev (provas_dk), DK (thanks @Mathiesen) (#8964)
- added A.K.S.D. settlements around Debrecen (aksd_telepulesek_hu), HU (thanks @adkulik) (#8917)
- added Sapporo (city_sapporo_jp), Oita (city_oita_jp), Tamba (city_tamba_jp) and Sango (town_sango_jp), JP (thanks @Timmy5314) (#8997)
- added Shinagawa (city_shinagawa_tokyo_jp) and Bunkyo (city_bunkyo_lg_jp), Tokyo, JP (thanks @Timmy5314) (#9002)
- added Afvalinfolijn (afvalinfolijn_nl) for Bergen (L), Landsmeer and Oosterhout, NL (thanks @Timmy5314) (#8999)
- added Kliko Groep (klikogroep_nl) for Maassluis and Oude IJsselstreek, NL (thanks @Timmy5314) (#9000)
- added Gmina Dobrcz (gminadobrcz_pl), PL (#9036)
- added ZGKiM Golina (zgkim_golina_pl), PL (thanks @fimskiy) (#8945)
- added Gmina Górno (gorno_pl) with a village dropdown, PL (thanks @adamszalapski) (#8913)
- added Taipei (city_taipei_tw) and New Taipei (city_newtaipei_tw), TW (thanks @Timmy5314) (#9001)
- added Suburban Waste Services, Minnesota (suburbanwastemn_com), US (#8914)

**More places and collections for existing sources**

- openerz_metaodi_ch: added the rest of Switzerland that has a 2027 calendar (thanks @Timmy5314) (#8996)
- abfall_io_graphql: added REMONDIS Rheinland (thanks @5ila5) (#9022)
- hvcgroep_nl, ximmio_nl: added Dantumadiel, De Fryske Marren, Etten-Leur, Geertruidenberg, Noardeast-Fryslân and Oostzaan (thanks @Timmy5314) (#8998)
- Hungary: added bulky waste days for Budapest (mohu_bp_hu, with the new optional `bulky_sector`) (thanks @adkulik) (#8907)
- Hungary: added bulky waste days to avarajkakft_hu, geo_tapolca_hu, khg_hu, mohumiskolc_hu and nhsztisza_hu (thanks @adkulik) (#8961)
- Hungary: added bulky waste days to stkh_hu, pelsokom_hu, szelektivkft_hu and szegedihulladek_hu (thanks @adkulik) (#9042)
- Hungary: added bulky waste days to bfhullkft_hu, eakhulladek_hu, tappe_hu, viridis_pannonia_hu, zalaispa_hu and zkn_hu (thanks @adkulik) (#9043)
- delkom_hu: added bulky waste days and the missing 2027 mixed waste (thanks @adkulik) (#9041)
- mohu_agglomeracio_hu: added the mixed waste (thanks @adkulik) (#8954)
- szova_hu: added the mixed waste days by street in Szombathely (thanks @adkulik) (#8992)
- stkh_hu: added the mixed waste where the calendar names only its weekday (thanks @adkulik) (#8986)
- dtkh_hu: added general waste by the household's weekday and by outer-area rules (thanks @adkulik) (#9032)

### Fixed Sources

**Change of year (2027 calendars)**

- fixed aksd_hu: holiday make-up days, and streets that differ only in accents (thanks @adkulik) (#8990)
- fixed delkom_hu: read the 2027 calendars (thanks @adkulik) (#8933)
- fixed deponia_hu: 2027 dates for existing street settings and Pettend (thanks @adkulik) (#8991)
- fixed dunanett_hu: read Nagyvenyim's 2027 calendar (thanks @adkulik) (#8940)
- fixed kopavogur_is: find the new calendar PDFs on the waste page (thanks @rhubarbgarden) (#8938)
- fixed kozszolg_hu: find next year's calendar before the page links it (thanks @adkulik) (#8989)
- fixed monaloga_de: keep Remscheid collections available across New Year (thanks @SHOOP111) (#8962)
- fixed nhsztisza_hu: follow the announced 2027 collection day changes (thanks @adkulik) (#8987)
- fixed nkom_lt: pick the right quarterly PDF and read all its pages (thanks @BobrLab) (#9013)
- fixed prezero_bielsko_pl: fetch next year's schedule in December (thanks @wareczek) (#8949)
- fixed rybnik_pl: find the 2027 PDFs and put bulky waste dates in the right zone (thanks @agentGreg) (#8966)
- fixed zkn_hu, zalaispa_hu: read the 2027 calendars after the merger; ZALAISPA now also works for Zalaegerszeg and Vasvár (thanks @adkulik) (#8983)

**Providers that changed their website or API**

- fixed abfall_io_graphql: Landkreis Böblingen and Bayreuth were reported as a wrong key (#8959)
- fixed abfall_kyffhaeuser_de: read the new calendar. Collection names changed, for example "Papiertonne" is now "Blaue Tonne" (#9039)
- fixed gmina_sroda_slaska_pl: new website address (thanks @ksciana) (#8935)
- fixed lincoln_gov_uk: use the council's new form; food waste is now included (thanks @bazmk2) (#8963)
- fixed mzv_rotenburg_bebra_de: town suggestions and help link (#8927)
- fixed umweltverbaende_at: support the provider's new API (thanks @5ila5) (#8967)
- fixed zhk_hu: read the calendar list of the new site (thanks @adkulik) (#8982)
- fixed zys_harmonogram_pl: follow the provider's move to new commune folders (#9034)

**Wrong or missing collections**

- fixed abfall_io: restore the location and description of collections (thanks @sneumeister) (#8958)
- fixed abfall_io: no more "Unresolved waste type" warning for "Müllaktionstag" (#8944)
- fixed awg_wuppertal_de: keep "Restmüll-50%" separate from "Restmüll" (thanks @iam-Hemanth) (#8980)
- fixed ccc_govt_nz: restore the weekly organics collection (#9033)
- fixed chelmsford_gov_uk: paper and card sacks can be told apart again (#8960)
- fixed cockburn_wa_gov_au: a missing green waste date no longer stops the source from loading (thanks @jbyway) (#8904)
- fixed dtkh_hu: each area gets its own waste days and missing mixed waste is read; Vecsés now needs a district (thanks @adkulik) (#8985)
- fixed eastdunbarton_gov_uk: green is now Garden Waste, brown is Recycling and blue is Paper & Cardboard (#8916)
- fixed ecoharmonogram_pl: classify more Polish waste type labels (#8923)
- fixed ecoharmonogram_pl: choose between single-family and multi-family schedules again (#9027)
- fixed environmentfirst_co_uk: a food waste note without a date no longer breaks loading (thanks @SujailXD) (#8995)
- fixed gyhg_hu: read the "Vegyes" collection days as general waste (thanks @adkulik) (#8988)
- fixed pgh_st: "Not yet scheduled" no longer drops all collections (thanks @Sinchu-xD) (#8969)
- fixed publidata_fr: classify food waste and read more date lists (thanks @sofianegargouri) (#8956)
- fixed publidata_fr: read day ranges and multiple closure ranges correctly (thanks @ksuvar) (#9029)
- fixed royalgreenwich_gov_uk: the black top bin is now General Waste (was Food Waste), the green top bin is Food and Garden Waste, and Week B dates are correct (#9035)
- fixed royalgreenwich_gov_uk: keep bank holiday collections that moved to a later day (thanks @iam-Hemanth) (#8981)
- fixed siokom_hu: read wrapped calendar cells and add 34 missing settlements (thanks @adkulik) (#8984)
- fixed southkesteven_gov_uk: paper and card is now Paper & Cardboard, not Recycling (#8947)
- fixed szegedihulladek_hu: postal code 6728 (thanks @adkulik) (#8924)
- fixed zoldvolgy_hu: match streets that the provider's lists spell differently (thanks @adkulik) (#8941)
- "Gelbe Tonne/Gelber Sack" and "Gelbe Tonne / Säcke" are now recognised as recyclables (thanks @Sinchu-xD and @iam-Hemanth) (#8912) (#9010)

**Setup and address lookup**

- fixed app_abfallplus_de: ask for street and house number when the app cannot list the streets, instead of failing or skipping them (thanks @Sinchu-xD) (#8970) (#9040)
- fixed erlangen_hoechstadt_de: accept the full street name with the town in brackets again (#9026)
- fixed kungsbacka_se: addresses with å, ä or ö are found again (#8948)
- fixed mpo_krakow_pl: easier address search, Christmas tree collections, and Polish setup labels (thanks @dawidborek) (#8894) (#8972)
- fixed stavanger_no, sandnes_no: set up with just the address; existing configurations keep working (thanks @sjabby) (#9005)

### Other

- sensors and calendar keep upcoming collections when a fetch suddenly returns nothing (thanks @sjabby) (#8906)
- the calendar is now created even if the first fetch has no dates yet (thanks @daTuzzo) (#9045)
- "Next date per type" now respects the lead time (thanks @daTuzzo) (#8955)
- customisations for a provider's own bin name now take priority over those for the general waste type, and unset settings are inherited (#9046)
- fixed type filters and customisations for `ics` and other sources that use the provider's names, including trailing spaces; existing settings are migrated automatically (thanks @vovanmix) (#8932) (#9044)
- ics: read local UTF-8 files that start with a byte order mark (thanks @ksuvar) (#9028)
- config flow: explain that a provider may not have published upcoming dates yet (thanks @iam-Hemanth) (#8953)
- config flow: labelled dropdowns and translated confirmation steps (#9021)
- config flow: no more blocking-call warning when opening the setup form of some providers (thanks @Ujjawal0711) (#9024)
- fixed a date parsing error for 29 February (thanks @otavioturatti) (#8896)
- fixed loading the certificate bundle on systems with a non-UTF-8 locale (thanks @dotlambda) (#8898)
- stricter checking of provider responses (thanks @Tuhin-SnapD) (#8899)
- docs: MOHU provider finder link for Hungarian sources, ZAH Hildesheim (Bockenem) and asto.de instructions (thanks @adkulik, @ErRoRDoX404 and @iam-Hemanth) (#8903) (#8936) (#8951)
- internal: RiSKommunal cleanup, GitHub Actions updates, issue templates and contributor tooling (thanks @reitermarkus, @iam-Hemanth and @wareczek) (#8895) (#8950) (#8957) (#8921) (#9031)

## [3.0.0] - 2026-12-31

> ## Breaking changes: please read before updating
>
> **Waste types now have uniform names.** The name is no longer taken from the provider. Almost all sources report the same standard waste types, named in your Home Assistant system language (English if it is not supported). For example, `Restavfall`, `Domestic refuse` and `Black bin` can all become "General Waste" ("Restmüll" in German). **This is intended and not a bug.**
>
> **Create a Home Assistant backup before updating.** UI configurations are converted to a new format that 2.x cannot load, so you need the backup to go back.

3.0.0 is the first stable release of the new major version. These notes list what changes compared with 2.37.2. The fixes of the 2.x releases up to 2.37.2 are included. For the detailed history, see the `3.0.0-alpha.1` to `3.0.0-beta.16` sections of the [CHANGELOG](https://github.com/mampfes/hacs_waste_collection_schedule/blob/master/CHANGELOG.md).

### What to check after updating

1. **Automations, templates and scripts** that compare an exact waste-type name, for example in `value.types`, sensor states, sensor attributes or calendar event titles.
2. **Dashboard cards** that select, style or filter waste types by name.
3. **Sensor `types` / `exclude_types` filters.**
4. **`customize` entries** (names, hidden types, icons, pictures, dedicated calendars).
5. **Number of entries, icons and colours.** A combined round can now appear as one entry per waste type, and icons and colours follow the standard type unless you set your own.
6. **Sources that need new settings** (see below).

**How old names are matched.** Sensor filters and `customize` entries accept the waste type ID (for example `general_waste`), the displayed name, your alias, and, where the source keeps it, the provider's original label. So some old filters keep working. Do not rely on it: the original label can differ from the name 2.x showed, and some sources do not keep it. Matching is case-sensitive. Templates and automations that compare the displayed text get the new name. The waste type ID is the safest choice for filters, because it does not change with the language.

**Using your own names.** There is no option that switches all names back to the provider's wording. You can rename a type with `alias`, in the waste-type customisation of the UI or in YAML:

```yaml
customize:
  - type: general_waste
    alias: Black bin
```

(The "Show Original Provider Label" option, offered by some sources, only affects the event description, not the name.)

The `ics` and `static` sources, and a few sources not yet migrated, still show the names from your calendar, your configuration or the provider.

**When to open an issue**

- **Please do** if a collection is assigned to the **wrong waste type** (for example paper shown as glass), is **missing** or has the **wrong date**.
- **Please do not** if a name merely differs from the one your provider uses.

Include the integration version, the source name and the relevant logs, and remove addresses and other personal data.

### Sources that need new settings

Set these up again, or edit your YAML:

| Source | Change |
|---|---|
| nuernberger_land_de | `city`, `street`, `house_number` replace `id` |
| data_umweltprofis_at | `district`, `city`, `street`, `house_number` replace `url` / `xmlurl` |
| nottingham_city_gov_uk | `address` replaces `uprn` |
| coventry_gov_uk | `uprn` replaces `street` |
| eastherts_gov_uk | only `uprn`; the address arguments are gone |
| tewkesbury_gov_uk | only `uprn`; `postcode` is gone |
| subiaco_wa_gov_au | `address` replaces `area` / `day_of_week` |
| gastrikeatervinnare_se | `customer_number` and `password` of the provider's Mina sidor portal |
| gemeinde24_at | `gemeinde` and `strasse` names; `gemeinde_id` / `street_id` no longer work |
| renoweb_dk | `address` is required; `address_id` is gone |
| gotland_se | `uprn` is now `building_id` |
| midsussex_gov_uk | `house_number` is now `number` |
| landkreis_wittmund_de, lk_mecklenburgische_seenplatte_de, ostprignitz_ruppin_de | the old `city` / `street` / `location` spellings are gone; use `ort` / `strasse` |
| portsmouth_gov_uk | `postcode` is needed in addition to `uprn` |
| zvo_com | `street` and `housenumber` are required |
| ead_darmstadt_de | `house_number` is required; `street` is the street name without a number range |
| berndorf_gv_at | `strasse` and `hausnummer` are required |
| wm_com | `customer_id` is needed if an address has several usable accounts |
| dardanup_wa_gov_au | `service_area` replaces `recycling_in_even_week`; required for streets in two areas |

Some providers also changed their own names: check baden_umweltverbaende_at (Klausen-Leopoldsdorf, Leobersdorf, Pottenstein) and ismaning_de (renamed streets). gfa_lueneburg_de now rejects a misspelled city, street or house number instead of returning another address's calendar.

**Arguments no longer used** (you can delete them): `_` (mamirolle_info), `verify` (cheshire_east_gov_uk), `uprn` (doncaster_gov_uk), `gelber_sack` (landkreis_helmstedt_de, use `gelbe_tonne` with the PreZero area number), `show_volume` (buergerportal_de), `predict` (sjshire_wa_gov_au), `english` (moje_odpady_pl) and the bin on/off switches of awn_de (hide types with `customize` instead).

### Removed

**Sources**

- newcastle_gov_uk: use the ReCollect calendar via the `ics` source
- merton_gov_uk: use the "London Borough of Merton (New)" calendar via the `ics` source
- allerdale_gov_uk: use `cumberland_gov_uk`
- dillingen_saar_de: use `muellmax_de` with `service: Evs`
- lrasha_de: use `app_abfallplus_de`

**Providers that moved to another source (set up again)**

- ALBA Berlin and Landkreis Bayreuth, Ostallgäu, Sigmaringen, Traunstein, Limburg-Weilburg and Rottweil: from `abfall_io` to `abfall_io_graphql`
- Landkreis Calw: from `abfall_io` to "AWG Calw" in `abfall_io_graphql`
- Freudenstadt, Heilbronn, Kitzingen, Landsberg am Lech and Miesbach: removed from `abfall_io`; use `app_abfallplus_de`. Göttinger Entsorgungsbetriebe was removed without a replacement.
- Kreiswerke Schmalkalden-Meiningen: from `hausmuell_info` to `awido_de`
- Giussano: from `siunet_it` to `gelsiambiente_it`
- hvcgroep_nl: the `reinis` service is gone; use the `ics` source with the link from https://reinis.nl/kalender
- Peterborough, ON: from the `ics` source (ReCollect) to `recyclecoach_com`

**`ics` presets replaced by dedicated sources**

- abfallwirtschaft_sonneberg_de, openerz_metaodi_ch, gigu_de, laval_ca, abfall_hdh_de: add the source of the same name
- Knittel Entsorgung: use `knittel_entsorgung_de` (the old feed has no dates after 2026)
- Bodenseekreis and EKM Mittelsachsen: use `bodenseekreis_de` and `ekm_mittelsachsen_de`

### Deprecated

These still work and will be removed in the next major release:

- `byron_nsw_gov_au`: use `recyclecoach_com` (`project_id: 592`, `district_id: BYSC`)
- `east_ayrshire_gov_uk`: use `recollect_net`
- `hygea_be`: use `recycleapp_be`
- the `add_days_to` sensor option: `daysTo` is always available
- the `waste_object_ids` argument of `grafikai_svara_lt`: ignored, use `containers`

### Added

**Features**

- uniform, translated waste types, with UI languages added for Basque, Croatian, Danish, Finnish, Hungarian, Norwegian Bokmål, Polish, Slovak, Slovenian, Spanish and Swedish
- bundled dashboard cards (Next collection, Schedule, Bins); automatic registration needs Home Assistant 2025.5 or newer, the visual editor 2026.6 or newer
- reworked UI configuration: separate source settings, sensors and waste-type customisation; sensors keep their entity IDs and history when edited; optional device controls
- a waste-type overview in setup and options, with per-type alias, icon, picture, colour and `day_offset`
- colour synchronisation for dedicated calendars created in the UI (Home Assistant 2026.2 or newer)
- the last schedule is cached across restarts and reloads, so it stays available when a provider is down
- a repair issue when a source keeps failing
- a map picker for coordinate-based sources

**224 new source modules**

- Australia (12): alpineshire_vic_gov_au, basscoast_vic_gov_au, marion_sa_gov_au, wodonga_vic_gov_au, isaac_qld_gov_au, latrobe_vic_gov_au, randwick_nsw_gov_au, tr_qld_gov_au, upperlachlan_nsw_gov_au, wagga_nsw_gov_au, wastetrack_net, waverley_nsw_gov_au
- Austria (10): aurolzmuenster_at, ebbs_gv_at, flirsch_gv_at, gvatulln_at, kainbach_gv_at, kirchham_at, mauerkirchen_ooe_gv_at, nestelbach_graz_gv_at, gem_georgen_salzburg_at, stadt_kufstein_at
- Belgium (1): tibi_be
- Canada (6): laval_ca, mrcvr_ca, ovwrc_com, recollect_net, blainville_ca, chambly_ca
- Croatia (1): makarski_komunalac_hr
- Czech Republic (1): svozodpadu_eu
- Denmark (2): forsyningen_dk, perfectwaste_dk
- France (24): larochelle_fr, chartres_metropole_fr, circularcity_world, ca_pso_fr, cc_plainedelain_fr, kochersberg_fr, paysdecraon_fr, cc_paysdemormal_fr, cc_pays_sources_fr, cyclad_org, douaisis_agglo_com, gmvagglo_bzh, grandbelfort_fr, grandbourg_fr, grandlieu_fr, lorient_agglo_bzh, nice_cotedazur_fr, metropole_rennes_fr, select_om_com, sirtom_courville_fr, sivom_louhannais_fr, syvalorm_fr, valdegaronne_fr, valesdunes_fr
- Germany (15): abfallwirtschaft_sonneberg_de, awb_neu_ulm_de, chiemgau_recycling_rosenheim, ekm_mittelsachsen_de, gelbe_tonne_muenchen_ost_de, gelbe_tonne_muenchen_west_de, gigu_de, knittel_entsorgung_de, stadt_bad_orb_de, abfall_hdh_de, suedwestpfalz_de, bodenseekreis_de, stadt_ansbach_de, bad_wildungen_de, waldeck_stadt_de
- Hungary (37): aksd_hu, avarajkakft_hu, bfhullkft_hu, balkom_hu, collectviridis_hu, dtkh_hu, dkkozuzemi_hu, dunanett_hu, delkom_hu, geo_tapolca_hu, godihulladek_hu, inno_szolnok_hu, khg_hu, kisalfoldikhk_hu, kozszolg_hu, lentihuke_hu, mirehu_hu, mohu_agglomeracio_hu, mohumiskolc_hu, mtksz_hu, nhszszolnok_hu, nhsztatabanya_hu, nhsztisza_hu, pelsokom_hu, szegedihulladek_hu, szelektivkft_hu, szova_hu, tappe_hu, ugyfelszolgalat_vertikalgroup_hu, vertikalgroup_hu, viridis_pannonia_hu, vknk_hu, zalaispa_hu, zhk_hu, zkn_hu, zoldvolgy_hu, eakhulladek_hu
- Ireland (1): raywhelan_ie
- Italy (20): aimag_it, amaroma_it, cbbo_it, castelnovetto_pv_it, coabser_it, cogesa_it, comunesmart_it, consorziomedionovarese_it, contarina_it, econetsrl_eu, etraspa_it, gelsiambiente_it, gespaspa_it, idealservice_it, lozzolo_roasio_it, mantovaambiente_it, portapporta_it, satservizi_it, savnoservizi_it, selargiusostenibile_it
- Japan (2): gomisuke_jp, city_osaka_lg_jp
- Lithuania (3): nemenkom_lt, nkom_lt, sratc_lt
- Netherlands (1): cleanprofs_nl
- New Zealand (3): cdc_govt_nz, mpdc_govt_nz, pncc_govt_nz
- Norway (1): hra_no
- Poland (32): ekostela_pl, eko_region_pl, ekolandpolska_com_pl, segreguj_gliwice_eu, jaktorow_pl, kolbaskowo_pl, maslow_pl, nawojowa_pl, osielsko_pl, gmina_oswiecim_pl, paczkow_pl, pisz_pl, gmina_radlow_pl, elwozeco_pl, legionowo_pl, zywiec_pl, mpo_torun_pl, pgkkoszalin_pl, prowod_pl, res_remondis_pl, tamax_imielno_pl, tamax_janow_pl, tamax_koniusza_pl, tamax_ksiaz_wielki_pl, tamax_lelow_pl, tamax_bochnia_pl, tamax_net_pl, tamax_szczekociny_pl, tamax_sedziszow_pl, tamax_wlodowice_pl, tamax_wieliczka_pl, zgk_net_pl
- Portugal (1): amarsul_pt
- Slovenia (7): jkpg_si, komunala_slb_si, kostak_si, ksp_ljutomer_si, okp_si, saubermacher_komunala_si, cistomesto_si
- Sweden (9): kretsloppsydost_se, krokom_se, ljusdalenergi_se, sopdag_se, stockholmvattenochavfall_se, trollhattanenergi_se, ueab_se, vakin_se, vannas_se
- Switzerland (7): gaf_fricktal_ch, arlesheim_ch, gwpzh_ch, iweb_ch, openerz_metaodi_ch, staffelbach_ch, wetzikon_zh_ch
- USA (17): anne_arundel_county_md_us, hohokus_nj_us, beachwood_oh_us, charlotte_nc_us, lawrence_ma_us, stpaul_gov, fort_lauderdale_fl_us, cityofhanahan_com, mydisposal_com, howard_county_md_us, lrsrecycles_com, lincoln_ca_us, mcwaste_com, miamidade_gov, nobleenviro_com, phoenix_gov, huntington_ny_us
- United Kingdom (11): brighton_hove_gov_uk, causewaycoastandglens_gov_uk, edinburgh_gov_uk, leeds_gov_uk, merthyr_gov_uk, newrymournedown_org, ne_derbyshire_gov_uk, nuneatonandbedworth_gov_uk, rossendale_gov_uk, threerivers_gov_uk, trafford_gov_uk

This count includes the former `ics` presets listed under "Removed". Many further municipalities were added to existing sources and shared platforms.

### Fixed

Fixes that 2.x does not have:

- **Change of year (2027 calendars):** amberg_de, abfall_lro_de, awb_emsland_de, awb_oldenburg_de, awlneuss_de, barrie_ca, bochnia_gmina_pl, buende_de, c_trace_de (Augsburg), crawley_gov_uk, deponia_hu, eth_erd_hu, gfa_lueneburg_de, gmrmatawinie_qc_ca, hvcgroep_nl, ics, ismaning_de, kirchlengern_de, kositeast_sk, kvatg_ch, kwu_de, landkreis_helmstedt_de, landkreis_verden_de, mags_de, montreal_ca, moray_gov_uk, mrcjoliette_qc_ca, neu_ulm_de, nsr_se, phila_gov, plano_gov, real_luzern_ch, rv_de, scheibbs_umweltverbaende_at, snaga_mb_si, stadt_bamberg_de, stadtservice_bruehl_de, zva_wmk_de, zvo_com, and shared retrievers
- **Providers that changed their website or API:** affaldonline_dk, ahk_heidekreis_de, awb_bad_kreuznach_de, bathurst_nsw_gov_au, bristol_gov_uk, bundaberg_qld_gov_au, fccenvironment_co_uk, flintshire_gov_uk, fredrikstad_no, gmina_sroda_slaska_pl, grafikai_svara_lt, havering_gov_uk, isontinambiente_it, laznebohdanec_cz, merri_bek_vic_gov_au, mohu_bp_hu (also adds food waste), montri_fr, mpo_krakow_pl, msva_se, oslokommune_no, sepan_remondis_pl, shawinigan_ca, sjshire_wa_gov_au, stadtreinigung_dresden_de, stavanger_no, stevenage_gov_uk, uddevallaenergi_se, wellington_govt_nz, westoxon_gov_uk, cotswold_gov_uk and Forest of Dean, whittlesea_vic_gov_au, wingecarribee_nsw_gov_au, eastcambs_gov_uk and other AchieveForms councils
- **Wrong or missing collections:** baden_umweltverbaende_at, buergerportal_de (street names), cheshire_east_gov_uk (food waste caddy), feuerthalen_ch, gronau_de, lacity_gov (holiday delays), memotri_agglo_pau_fr, renoweb_dk (shared containers), republicservices_com (holiday weeks), toulouse_metropole_fr (fortnightly recycling one week off from 2027), and cancelled events in `ics` calendars
- **Address lookup and error messages:** chiemgau_recycling_lk_rosenheim, erlangen_hoechstadt_de, muellmax_de, rfd_no, stadtwerke_roesrath_de, vattenmiljoresurs_se
- **Concurrent entries:** umweltverbaende_at and baden_umweltverbaende_at could receive each other's calendar

### Other

- devices left behind by reconfiguring a source in 2.x can now be deleted, and reconfiguring no longer creates new ones
- sensors left behind by earlier renames are listed under Repairs for you to remove
- negative `leadtime` and pickup index values of UI sensors become zero with a warning; review those sensors
- migrated UI entries do not add sensors for newly discovered waste types automatically; you can enable this under **Configure → Sensors**
- HACS installs the release as a ZIP file; installing from a branch is no longer supported through HACS
- almost all sources now run on a shared pipeline with recorded tests

## [3.0.0-beta.16] - 2026-12-26

> **This beta is the release candidate for 3.0.0.** The final 3.0.0 is planned for **31 December 2026**. Please test this version now and report problems as [GitHub issues](https://github.com/mampfes/hacs_waste_collection_schedule/issues). Include the integration version, the source name and the relevant logs, and remove addresses and other personal data first.
>
> **Changed waste-type names are intended and are not a bug.** Please do not open an issue for them, see "Breaking changes when coming from 2.x" under beta.14 below.

This is a pre-release (beta) following beta.15. It adds 39 new sources (27 of them from one large Hungarian contribution), adds Hungarian as a display language, reworks how waste types are customised in the UI, and fixes many sources for the change to 2027. A few sources need new settings, see below. The breaking changes listed under beta.14 still apply. Stable installs are unaffected until 3.0.0 ships; to try the beta, opt in via HACS' "show beta versions" toggle.

### Action needed when updating

- **nottingham_city_gov_uk**: now takes `address` instead of `uprn`, because the council retired the old API. Set the source up again.
- **portsmouth_gov_uk**: now needs `postcode` in addition to `uprn`.
- **zvo_com**: `street` and `housenumber` are now required.
- **wm_com**: an address with several usable residential accounts now needs `customer_id`.
- **baden_umweltverbaende_at**: in Klausen-Leopoldsdorf, Leobersdorf and Pottenstein the provider renamed the calendars; select one of the names listed in the error message.
- **ismaning_de**: the provider renamed some streets, and `Biotonne`/`Papiertonne` are now reported by the provider as `Biomüll`/`Papier`.
- **gfa_lueneburg_de**: a misspelled city, street or house number is now rejected. Before, it silently returned the calendar of another address.
- **Knittel Entsorgung via `ics`**: switch to the new `knittel_entsorgung_de` source (see "Removed").

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@adam-blakey, @frankfnord, @ifi1234, @kordys, @mkverse, @Philipp-X1, @philogical, @respecreload, @sjabby, @TheNetherWatcher, @Tuhin-SnapD, @varszegik, @vincent-d, @vincentDcmps and @yuriireal. 🎉
Thanks as well to our returning contributors (@adkulik, @aliassar, @bbr111, @bglowacki, @carefulcomputer, @djz88, @ElDany90, @iScabrous, @ksandig, @satu, @sclutzo, @shaguarger, @vchatela) for the fixes and additions below.

### Removed

- removed the Knittel Entsorgung preset of the `ics` source; use `knittel_entsorgung_de`. Existing `ics` configurations still load, but the old feed has no dates after 2026 (#8741)
- removed the Peterborough, ON ReCollect listing of the `ics` source; the city moved to Recycle Coach, use `recyclecoach_com` (#8717)
- removed the `gelber_sack` argument of landkreis_helmstedt_de, which no longer returns dates; use `gelbe_tonne` with the PreZero area number. A saved value is ignored (thanks @shaguarger) (#8694)

### Added Sources

- added 27 Hungarian sources reading the providers' MOHU-template calendars, Hungary (thanks @adkulik) (#8750):
  - avarajkakft_hu, balkom_hu, bfhullkft_hu, collectviridis_hu, delkom_hu, eakhulladek_hu, geo_tapolca_hu, inno_szolnok_hu, khg_hu
  - kisalfoldikhk_hu, kozszolg_hu, lentihuke_hu, mirehu_hu, mohumiskolc_hu, nhszszolnok_hu, nhsztatabanya_hu, nhsztisza_hu, pelsokom_hu
  - szegedihulladek_hu, szova_hu, tappe_hu, vertikalgroup_hu, viridis_pannonia_hu, vknk_hu, zalaispa_hu, zkn_hu, zoldvolgy_hu
- added VERTIKAL Group (ugyfelszolgalat_vertikalgroup_hu), Hungary (thanks @varszegik) (#8670) <!-- codespell:ignore vertikal -->
- added KTS Ekologie (svozodpadu_eu), Czech Republic (thanks @kordys) (#8622)
- added Communauté d'Agglomération du Pays de Saint-Omer (ca_pso_fr), France (thanks @vincentDcmps) (#8678)
- added Knittel Entsorgung (knittel_entsorgung_de), Germany (#8741)
- added AIMAG (aimag_it), Italy, for the province of Modena (#8742)
- added AMA Roma (amaroma_it), Italy (thanks @ElDany90) (#8660)
- added COGESA (cogesa_it), Italy, for 51 municipalities in Abruzzo (thanks @ElDany90) (#8657)
- added Contarina (contarina_it), Italy, with a zone dropdown (thanks @ElDany90) (#8651)
- added GESPA (gespaspa_it), Italy, for the Verona Nord area (thanks @ElDany90) (#8659)
- added Idealservice Rifiuto Zero (idealservice_it), Italy (thanks @ElDany90) (#8653)
- added Alpine Shire Council (alpineshire_vic_gov_au), Australia (thanks @yuriireal) (#8685)
- added City of Charlotte, NC (charlotte_nc_us), USA (#8759)
- added Stadt Ansbach to the `ics` source, Germany (thanks @Philipp-X1) (#8705)
- added Peterborough, ON to recyclecoach_com, Canada (#8717)
- added municipality listings for irenambiente_it, apricaspa_it, etraspa_it, gruppoveritas_it and ilrifiutologo_it (Marche Multiservizi), Italy (thanks @ElDany90) (#8652, #8654, #8655, #8656, #8658)
- added green-waste schedules to toulouse_metropole_fr, with a map location and a choice of collection plan; this also separates streets that share a name (thanks @vincent-d) (#8625)
- added the put-out window and notes to the event description of satservizi_it, and a log warning when its published rules are about to expire (thanks @ElDany90) (#8646)
- added a waste-type overview to the initial setup and the options, with an enabled, disabled or customised state per type (thanks @ksandig) (#8633, #8740, #8754)
- added a colour picker and a per-field reset for waste-type customisations (thanks @ksandig) (#8730, #8734)
- added colour synchronisation for dedicated waste calendars created in the UI (Home Assistant 2026.2 or newer) (thanks @ksandig) (#8737, #8755)
- added a map picker for sources that take coordinates (#8642)
- added keeping the rest of the current year when a provider only offers next year's calendar, used by aw_harburg_de (thanks @TheNetherWatcher) (#8637)

### Fixed Sources

- fixed AchieveForms councils that answered 403 `missing_context_token`, including eastcambs_gov_uk (#8735)
- fixed the change of year in shared retrievers: try next year when the current year is no longer offered, without dropping this year's dates after a temporary error (thanks @iScabrous) (#8698, #8728)
- fixed hvcgroep_nl, moray_gov_uk, stadtservice_bruehl_de, gmrmatawinie_qc_ca and mrcjoliette_qc_ca: fetch next year's dates too (thanks @philogical) (#8724)
- fixed montreal_ca and phila_gov: keep listing weekly pickups past 31 December (thanks @philogical) (#8726)
- fixed plano_gov: January and February dates were placed in the past (thanks @philogical) (#8725)
- fixed mags_de: fetch next year's calendar (#8723)
- fixed kwu_de: fetch next year's calendar in December (thanks @ifi1234) (#8669)
- fixed zvo_com: read the provider's new calendar API, which has the 2027 dates (thanks @Tuhin-SnapD) (#8668)
- fixed ismaning_de: use the new 2027 calendar API and add an optional `bin_type` (#8722)
- fixed zva_wmk_de: add the 2027 calendar path (thanks @respecreload) (#8682)
- fixed barrie_ca: use the newer collection events file (#8713)
- fixed buende_de: use the new iCal export URL (#8639)
- fixed shawinigan_ca: use the city's new collection sectors and calendar; leaf and Christmas tree collections are no longer published (#8721)
- fixed nottingham_city_gov_uk: move to ReCollect (thanks @adam-blakey) (#8701)
- fixed portsmouth_gov_uk: use the council's new collection dashboard, which also lists food waste (#8715)
- fixed stavanger_no: send the municipality number the calendar now requires (thanks @sjabby) (#8692)
- fixed merri_bek_vic_gov_au: use the new ArcGIS service and calendar page (#8719)
- fixed msva_se: use the msva.se address register, as the old API now needs a token (#8716)
- fixed wm_com: support addresses with several accounts (#8718)
- fixed gfa_lueneburg_de: reject unknown city, street and house number (#8720)
- fixed recycleapp_be: map more fraction names to standard waste types (#8714)
- fixed regioentsorgung_de: complete the certificate chain and resolve all bin labels (#8749)
- fixed awb_bad_kreuznach_de: send the headers the provider now requires (thanks @frankfnord) (#8748)
- fixed gelbe_tonne_muenchen_ost_de: read the republished calendar file (thanks @mkverse) (#8691)
- fixed muellmax_de: report why Müllmax refused a request instead of blaming the address (#8739)
- fixed republicservices_com: pickups were skipped in holiday weeks (thanks @carefulcomputer) (#8732)
- fixed howard_county_md_us: street matching, duplicate suggestions and holiday shifts (thanks @sclutzo) (#8687, #8757)
- fixed anne_arundel_county_md_us: address matching for directional streets and mixed-service parcels (thanks @sclutzo) (#8686)
- fixed brighton_hove_gov_uk: an unsubscribed garden waste row without a date no longer fails the fetch (thanks @satu) (#8643)
- fixed laznebohdanec_cz: handle the website's new protection page and keep the available calendars on partial failure (thanks @djz88) (#8736, #8746)
- fixed memotri_agglo_pau_fr: apply the holiday, winter and 53-week-year rules (thanks @vchatela) (#8634)
- fixed gaf_fricktal_ch: drop cancelled holiday dates and merge duplicate garden waste (#8690)
- fixed gmina_sroda_slaska_pl: follow the renamed municipality page (thanks @bglowacki) (#8661)
- fixed baden_umweltverbaende_at: read calendars that are listed once per year (thanks @aliassar) (#8671)
- fixed umweltverbaende_at and baden_umweltverbaende_at: two entries fetching at the same time could receive each other's calendar (thanks @aliassar) (#8672)
- fixed waste-type labels of awigo_de, a_region_ch and jumomind_de (#8663)

### Other

- added Hungarian as a display language, and Hungarian setup instructions for the Hungarian sources (thanks @adkulik) (#8753, #8761, #8762, #8763)
- completed the French customisation translations and the German calendar help text (thanks @ksandig) (#8760)
- improved the handling of provider rate limits (HTTP 429 and 503 with `Retry-After`) (#8641, #8711)
- improved the speed of reading calendar PDFs (#8743)
- docs: added an address example for Anne Arundel County (thanks @sclutzo) (#8688), listed Faaborg-Midtfyn under affaldonline_dk (#8712) and added Junker test cases (thanks @ElDany90) (#8650)
- tests, CI and maintenance: re-recorded test fixtures (#8644, #8662, #8664, #8665, #8666), faster CI replay (#8744), documentation generation and codespell fixes (#8709, #8710), and internal cleanup (#8640, #8696)

## [3.0.0-beta.15] - 2026-12-21

> **This beta is the release candidate for 3.0.0.** The final 3.0.0 is planned for **31 December 2026**. Please test this version now and report problems as [GitHub issues](https://github.com/mampfes/hacs_waste_collection_schedule/issues). Include the integration version, the source name and the relevant logs, and remove addresses and other personal data first.
>
> **Changed waste-type names are intended and are not a bug.** Please do not open an issue for them, see "Breaking changes when coming from 2.x" under beta.14 below.

This is a pre-release (beta) following beta.14. It adds 8 new sources and 2 further additions to existing sources, fixes a number of sources, adds Basque and Spanish translations, and raises a repair issue in Home Assistant when a source keeps failing. There are no new breaking changes and nothing is removed or deprecated; the breaking changes listed under beta.14 still apply. Stable installs are unaffected until 3.0.0 ships; to try the beta, opt in via HACS' "show beta versions" toggle.

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@army113, @AxaliaN, @Dennis90BW, @echopro-create, @ElDany90, @jokinzengotita, @oh-supra, @satu, @sclutzo and @tiefflieger666. 🎉
Thanks as well to our returning contributors (@bbr111, @bernif68, @bloodscript, @chaudis, @CodeBrauer, @flohzirkus666, @iScabrous, @ksandig, @mhelff) for the fixes and additions below.

### Added Sources

- added EKM Mittelsachsen (ekm_mittelsachsen_de), Germany (thanks @ksandig) (#8619)
- added Gelbe Tonne München-West (gelbe_tonne_muenchen_west_de), Germany (thanks @mhelff) (#8574)
- added SAT Servizi Ambientali Territoriali (satservizi_it), Italy, for the province of Savona (thanks @ElDany90) (#8586)
- added Sopdag (sopdag_se), Sweden (thanks @echopro-create) (#8525)
- added JKP Grosuplje (jkpg_si), Slovenia, for Grosuplje, Ivančna Gorica and Dobrepolje (thanks @army113) (#8601, follow-up #8609)
- added OKP Rogaška Slatina (okp_si), Slovenia (thanks @tiefflieger666) (#8589)
- added Anne Arundel County, MD (anne_arundel_county_md_us), USA (thanks @sclutzo) (#8555)
- added Howard County, MD (howard_county_md_us), USA (thanks @sclutzo) (#8603)
- added a `garden_waste` option to brighton_hove_gov_uk to show garden waste without a subscription (thanks @satu) (#8617)
- added the labelled municipalities of openerz_metaodi_ch as regions (thanks @flohzirkus666) (#8580)

### Fixed Sources

- fixed buergerportal_de: match street names case-insensitively (thanks @AxaliaN) (#8620), classify Kleve's bookable Wertstoffe round correctly (thanks @AxaliaN) (#8621), and refresh the region registry (#8608)
- fixed the AWIDO Rems-Murr-Kreis (rmk) waste-type labels (thanks @Dennis90BW) (#8614)
- fixed the waste-type labels that were still unresolved across several sources (#8627)
- fixed crawley_gov_uk: roll year-less dates into the next year in December (#8629)
- fixed flintshire_gov_uk: complete the missing intermediate certificate via tls.AIA (#8628)
- fixed westoxon_gov_uk and cotswold_gov_uk: use tls.AIA for an incomplete certificate chain (thanks @iScabrous) (#8592)
- fixed mpo_krakow_pl: use the new harmonogram.mpo.krakow.pl JSON API (#8610)
- fixed kositeast_sk: support 2027 calendars (#8596)
- fixed kvatg_ch: correct holiday and weekly collections in the 2027 plans (thanks @flohzirkus666) (#8581)
- fixed amberg_de: support the renamed 2027 calendar files and fetch the current and next year (#8583)
- fixed app_abfallplus_de: map the Bonn waste types, merge "(verlegt)" and add a Bonn test recording (#8584)
- fixed vattenmiljoresurs_se: match the right address and suggest alternatives (thanks @chaudis) (#8578)
- fixed umweltprofis: send the parent id of the lookups by POST (thanks @bernif68) (#8599), and point the URL and HOWTO at www.ooe-umweltverbaende.at (thanks @bernif68) (#8600)
- fixed feuerthalen: read every current calendar PDF and ignore the hidden old grid (thanks @oh-supra) (#8591)
- fixed the Mainhausen ICS instructions and feeds for all four districts (thanks @bloodscript) (#8575)

### Other

- added a repair issue in Home Assistant when a source keeps failing (thanks @CodeBrauer) (#8597)
- added Basque translations (thanks @jokinzengotita) (#8420, #8630) and Spanish translations (thanks @jokinzengotita) (#8418)
- fixed the config flow: show readable provider names after selection (thanks @sclutzo) (#8605) and name the difference between identically titled providers (#8607)
- fixed the schedule cache: preserve schedules when exact customization rules are reordered (thanks @ksandig) (#8618)
- fixed the `holidays` requirement: allow 0.111 and exclude only 0.110 (#8606)
- tests and docs: Petawawa holiday-shift check (#8611), codespell handling for satservizi_it (#8594), and 2.x is now frozen, all PRs target `release/3.0.0` (#8576)

## [3.0.0-beta.14] - 2026-12-17

> **This beta is the release candidate for 3.0.0.** The final 3.0.0 is planned for **31 December 2026**. Please test this version now and report problems as [GitHub issues](https://github.com/mampfes/hacs_waste_collection_schedule/issues). Include the integration version, the source name and the relevant logs, and remove addresses and other personal data first.
>
> **Changed waste-type names are intended and are not a bug.** Please do not open an issue for them, see "Breaking changes" below.

This is a pre-release (beta) following beta.13. It adds 3 new sources and 3 further additions to existing sources, ports eight fixes from master, and fixes several problems in the setup and reconfigure forms, YAML loading, sensors and the calendar. All fixes from the stable v2.37.1 release that apply to 3.0.0 are included. Stable installs are unaffected until 3.0.0 ships; to try the beta, opt in via HACS' "show beta versions" toggle.

### Breaking changes when coming from 2.x

**1. Waste types now have uniform names**

In 2.x every source passed on the provider's own wording. In 3.0.0 almost all sources use the same standard names, shown in your Home Assistant language where a translation exists. For example, `Restavfall`, `Domestic refuse` and `Black bin` are all "General Waste" in English and "Restmüll" in German.

- **This is intended, not an error.** A changed name does not need an issue.
- **What you need to do:** check automations, templates, customisations, type filters and dashboard cards that compare an exact waste-type name, and switch them to the new name.
- Combined rounds can now appear as one entry per waste type, so a day can show more entries than before.
- Please do report it if a collection is **missing**, has the **wrong date** or is assigned to the **wrong waste type** (for example paper shown as glass).

**2. Sources that need new settings**

- **nuernberger_land_de**: now takes `city`, `street` and `house_number`. The 2.x `id` cannot be converted, so an existing configuration fails with "city: this argument is required" until you set it up again (changed in beta.13, not called out there).
- **gastrikeatervinnare_se**: needs the customer number and password for the provider's Mina sidor portal.
- **subiaco_wa_gov_au**: needs an `address` instead of `area` / `day_of_week`.
- **gotland_se**: `uprn` is now `building_id`.
- **hvcgroep_nl**: the `reinis` service is gone; use the `ics` source with the link from https://reinis.nl/kalender.
- **abfallwirtschaft_sonneberg_de, openerz_metaodi_ch, gigu_de, laval_ca, abfall_hdh_de**: no longer presets of the `ics` source; add the source of the same name.
- **doncaster_gov_uk** (`uprn`), **cheshire_east_gov_uk** (`verify`) and **mamirolle_info** (`_`): remove these arguments from your configuration.

**3. Removed sources**

- **newcastle_gov_uk**: use the ReCollect calendar via the `ics` source
- **merton_gov_uk**: use the "London Borough of Merton (New)" calendar via the `ics` source
- **allerdale_gov_uk**: use `cumberland_gov_uk`
- **dillingen_saar_de**: use `muellmax_de` with `service: Evs`
- **lrasha_de**: use `app_abfallplus_de`

**4. No direct way back**

Existing UI configurations are converted to a new format that 2.x cannot load. Create a backup before updating; you need it to downgrade.

### New since beta.13

- **mid_devon_gov_uk** now also reports residual and garden waste, not only food waste and recycling. Set `garden_waste` to false if you do not subscribe to garden waste collections.

**Upgrade guidance:** back up Home Assistant before updating a beta. Entries migrated to entry version 4 in beta.9 cannot be loaded by older integration versions, so restore a backup before downgrading.

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@adamerose, @jpgneves, @moell1987, @newb23, @rsaadrrtx, @Switthle, @timw1977, @tonisch and @wongy123. 🎉
Thanks as well to our returning contributors (@5ila5, @bbr111, @edwade3, @flohzirkus666, @Jopinder) for the fixes and additions below.

### Added Sources

- added Stadt Waldeck (waldeck_stadt_de), Germany (thanks @moell1987) (#8549)
- added Mauerkirchen (mauerkirchen_ooe_gv_at), Austria (thanks @Switthle) (#8544)
- added Gomisuke (ゴミスケ) (gomisuke_jp), Japan (thanks @newb23) (#8550)
- added Tyresö to avfallsapp_se, Sweden (thanks @jpgneves) (#8551)
- added Oberlunkhofen to localcities_ch, Switzerland (thanks @flohzirkus666) (#8540)
- added the Vogtlandkreis, Bodenseekreis and Südbrandenburg (SBAZV) apps to app_abfallplus_de, Germany (thanks @5ila5) (#8557)

### Fixed Sources

- fixed brisbane_qld_gov_au: use the council's open data (port of #8351, thanks @wongy123) (#8562)
- fixed roundrocktexas_gov: use the new data feed location (port of #8353, thanks @rsaadrrtx) (#8560)
- fixed sunderland_gov_uk: apply the council's Christmas and New Year collection moves (port of #8426, thanks @timw1977) (#8565)
- fixed toronto_ca: keep holiday-shifted pickups off the holiday (port of #8433, thanks @adamerose) (#8568)
- fixed mid_devon_gov_uk: report all waste types, with an optional `garden_waste` argument (port of #8300, thanks @edwade3) (#8548)
- fixed ajl_mbh_de: fetch next year's calendar in December (port of #8564) (#8566)
- fixed republicservices_com: keep all pickup days of services collected more than once a week (port of #8567) (#8569)
- fixed muttenz_ch: stop dropping paper, scrap metal and Christmas tree dates (3.0.0 counterpart of #8559) (#8563)
- fixed rfd_no: fall back to the website search when the address lookup returns no results (thanks @Jopinder) (#8542), and accept shared and named addresses as listed on rfd.no (#8558)
- fixed erlangen_hoechstadt_de: match city and street regardless of accents (thanks @tonisch) (#8546)

### Other

- fixed the config flow: keep the entered input and show errors when a form is shown again (thanks @flohzirkus666) (#8534)
- fixed the config flow: keep the entry title and show a message on reconfigure (thanks @flohzirkus666) (#8531)
- fixed the config flow: pre-fill the arguments of the region that was selected (thanks @flohzirkus666) (#8529)
- fixed YAML configuration: keep `source_index` stable when a source fails to load (thanks @flohzirkus666) (#8527)
- fixed sensors: render states in Polish, Slovak and Croatian (thanks @flohzirkus666) (#8526)
- fixed the calendar: return the event uid as a string (thanks @flohzirkus666) (#8523)

## [3.0.0-beta.13] - 2026-12-15

This is a pre-release (beta) following beta.12. It adds 16 new sources and 7 further additions to existing sources, retires the Reinis service and the legacy AVR Kommunal entries, fixes about 60 sources and shared services whose providers changed their sites or APIs, and brings the integration up to date with Home Assistant 2026.12. It includes all fixes from the stable v2.37.0 release (ported to the pipeline, see #8520). If you tried an earlier beta, please update; if you haven't yet, opt in via HACS' "show beta versions" toggle. Please help us test it and report problems as regular GitHub issues. Stable installs are unaffected until 3.0.0 ships. Users skipping earlier betas should also read the migration/breaking-change notes of beta.9 and beta.12.

**This is a pre-release of a major version with breaking changes.** Sources migrated to the BaseSource pipeline report canonical, localised waste-type labels instead of the labels of earlier versions, so exact label strings in automations, templates, customisations and cards may need updating. In this beta the following also need your attention:

- **awv_ot_de** requires a personal `api_key` (request it at https://awv-ot.de/api-zugang), as in v2.37.0.
- **hvcgroep_nl**: the `reinis` service is gone (see "Removed").
- **abfall_io**: the AVR Kommunal entries are gone; use `abfall_io_graphql` (see "Removed").
- Waste-type labels change for awista_kommunal_de ("Wertstoff" is now Recyclables), boston_gov_uk (food waste caddy) and abfall_io_graphql (ZAOE Gelbe Tonne is now Recyclables).

**Upgrade guidance:** back up Home Assistant before updating a beta. Entries migrated to entry version 4 in beta.9 cannot be loaded by older integration versions, so restore a backup before downgrading.

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@adamszalapski, @adkulik, @AndiLoh81, @anubhavlal07, @bernif68, @danielLutziger, @diksm8, @hoizi89, @jmichelsen, @Jopinder, @joshua-dessol, @JRK0469, @kornelijusp, @LukaszC86, @marcotisi, @OnSerious, @richclev, @Schnillonski, @sebastianmarschall, @smuteau, @synogen and @Till890. 🎉
Thanks as well to our returning contributors (@5ila5, @alehofde, @aliassar, @awv-ot, @bexem, @cebor, @CodeBrauer, @costajohnt, @dirtyvanity, @dtpazz, @eatoff8, @EveningProgger, @flohzirkus666, @Fr1arSK, @frostaholic, @HoneyBearTech, @iScabrous, @kamaradclimber, @kirill-morozov-n, @m1ckyb, @nisori, @ruaan-deysel, @shaguarger, @sh00t2kill, @Skalar06, @snbd, @thomasgregg, @timocov, @Zaunei, @zivagolee) for the fixes, sources and migrations below.

### Removed

- removed the `reinis` service from hvcgroep_nl: Reinis moved to a new website and its address API answers 404 for every address. Use the generic `ics` source with the per-address subscription link from https://reinis.nl/kalender (#8483)
- removed the "AVR Kommunal" and "Rhein-Neckar-Kreis" entries (shared dead key) from abfall_io, because AVR Kommunal's legacy abfall.io key returns HTTP 401. **Action needed:** re-add AVR Kommunal with the `abfall_io_graphql` source, which now includes it with resolved bin labels (thanks @CodeBrauer) (#8349)

### Added Sources

- added GAF Fricktal (gaf_fricktal_ch), Switzerland (#8500)
- added Wetzikon ZH (wetzikon_zh_ch), Switzerland (thanks @danielLutziger) (#8223)
- added AWB Landkreis Neu-Ulm (awb_neu_ulm_de), Germany (thanks @flohzirkus666) (#8431)
- added Chiemgau Recycling - Stadt Rosenheim (chiemgau_recycling_rosenheim), Germany (thanks @cebor) (#8423)
- added Gelbe Tonne München-Ost (Knettenbrech + Gurdulic) (gelbe_tonne_muenchen_ost_de), Germany (thanks @OnSerious) (#8249)
- added Aurolzmünster (aurolzmuenster_at), Austria (thanks @sebastianmarschall) (#8272)
- added Kirchham (kirchham_at), Austria (thanks @hoizi89) (#8370)
- added St. Georgen bei Salzburg (gem_georgen_salzburg_at), Austria (thanks @richclev) (#8461)
- added Communauté de Communes du Kochersberg et de l'Ackerland (kochersberg_fr), France (thanks @smuteau) (#8348)
- added Lorient Agglomération (lorient_agglo_bzh), France (thanks @flohzirkus666) (#8491)
- added Vännäs (vannas_se), Sweden (thanks @synogen) (#8295)
- added Szelektív Nonprofit Kft. (szelektivkft_hu), Hungary (thanks @adkulik) (#8361)
- added ZGK Zielona Góra (zgk_net_pl), Poland (thanks @LukaszC86) (#8216)
- added Donnersbergkreis to the ICS providers, Germany (thanks @Till890) (#8488)
- added Gmina Górno to the ICS providers, Poland (thanks @adamszalapski) (#8507)
- added atliekos.uk1s.lt to the ICS providers, Lithuania (thanks @kornelijusp) (#8279)
- added Stadt Mannheim (regio iT) to abfallnavi_de, Germany (#8512)
- added Zweckverband Abfallwirtschaft Oberes Elbtal (ZAOE) to abfall_io_graphql, Germany (thanks @AndiLoh81) (#8319)
- added Hallein to citiesapps_com, Austria (port of #8505) (#8508)
- added Bromölla to vmab_se, Sweden (#8487)
- added TEMAB (Tierp) to avfallsapp_se, Sweden (thanks @diksm8) (#8515)
- added food waste collection to ambervalley_gov_uk (thanks @nisori) (#8421)
- added the event description (for example stops and times) to jumomind_de collections (#8484)

### Fixed Sources

- ported the remaining v2.37.0 fixes to the pipeline, so this beta includes every fix of the stable v2.37.0 release: the privacy-consent page and UTF-8 User-Agent in the shared AppAbfallplusDe service (thanks @Skalar06, #8286, #8285), a clear Cloudflare-challenge error for every source using the shared `Request` retriever such as westberks_gov_uk (#8123), woollahra_nsw_gov_au scheduled clean-up dates via the shared OpenCities parser (thanks @sh00t2kill, #8220), the awista_kommunal_de action-id scan and rotation handling against HTTP 429 (thanks @Zaunei, #8506) and the geoport_nwm_de file-name variants (#8005) (#8520)
- fixed awv_ot_de: use the new domain awv-ot.de (thanks @alehofde) (#8463)
- fixed awv_ot_de: migrated to the official AWV Ostthüringen API. **Action needed:** the source now requires a personal `api_key` (thanks @awv-ot) (#8492)
- fixed abfall_io_graphql: classify the ZAOE Gelbe Tonne bins as recyclables, and point the zaoe_de ICS entry to it (thanks @AndiLoh81) (#8495)
- fixed abfall_lro_de, landkreis_verden_de, gfa_lueneburg_de: fetch next year too (thanks @flohzirkus666) (#8502)
- fixed rsag_de: request the calendar by month index, so it includes next year (thanks @aliassar) (#8469)
- fixed awb_oldenburg_de: also fetch next year's calendar (thanks @Schnillonski) (#8371)
- fixed kriftel_de: merge the calendars of all published years (thanks @flohzirkus666) (#8496)
- fixed rv_de: fetch every offered Zeitraum year (#8481)
- fixed abfall_wiener_neustadt_at: use the site's per-year schedule pages (#8482)
- fixed scheibbs_umweltverbaende_at: read the 2027 calendars (thanks @jmichelsen) (#8364)
- fixed umweltverbaende_at: don't fetch ICS links twice in December (thanks @aliassar) (#8345)
- fixed landkreis_helmstedt_de: support 2027 calendars, add Gelbe Tonne via PreZero (thanks @shaguarger) (#8373)
- fixed chartres_metropole_fr: support the 2027 collection changes (thanks @kamaradclimber) (#8511)
- fixed nuernberger_land_de: migrate to the new Athos WasteManagementServlet portal (thanks @iScabrous) (#8480)
- fixed awg_wuppertal_de: follow the exact street when the search lists similar ones (thanks @flohzirkus666) (#8493)
- fixed awista_kommunal_de: classify the renamed "Wertstoff" label as recyclables (#8509)
- fixed bodenseekreis_de: fetch the calendar through the site's signed links (thanks @joshua-dessol) (#8289)
- fixed erlangen_hoechstadt_de: follow the provider's change (thanks @EveningProgger) (#8308)
- fixed potsdam_de: keep schedules available when a rescheduling date is invalid (thanks @thomasgregg) (#8309)
- fixed karlsruhe_de: use the new calendar address without the year (thanks @HoneyBearTech) (#8334)
- fixed kaw_mainz_bingen_de: follow KAW Mainz-Bingen's move to Müllmax (thanks @dirtyvanity) (#8417)
- fixed landkreis_kusel_de: follow the iCal link of the search result page (thanks @snbd) (#8414)
- fixed stadtreinigung_giessen_de: update the endpoint URL to akal.php (thanks @iScabrous) (#8453)
- fixed abfallwirtschaft_germersheim_de: send the Origin header on the form POST (thanks @iScabrous) (#8307)
- fixed zakb_de, ceb_coburg_de, abfallwirtschaft_vechta_de: iterate the offered calendar periods, resolve streets listed once per year, use the new Joomla calendar endpoints (thanks @costajohnt) (#8323, #8325, #8326)
- fixed bsr_de: map commercial and public BSR waste categories (thanks @costajohnt) (#8324)
- fixed ashford_gov_uk: use the shared session now the host speaks TLS 1.3 (thanks @costajohnt) (#8322)
- fixed awido_de: keep GTS/PG collections for azv-hef-rof (thanks @kirill-morozov-n) (#8329)
- fixed stadtreinigung_hamburg: resolve 'Abfuhr Weihnachtsbäume' (thanks @dirtyvanity) (#8365)
- fixed gronau_de: add the four-weekly residual waste type (thanks @dirtyvanity) (#8382)
- fixed waste types: resolve 'Papiertonne 1100' to Paper (thanks @JRK0469) (#8434)
- fixed umweltprofis (OÖ Umweltverbände): follow the move to www.ooe-umweltverbaende.at (thanks @bernif68) (#8390)
- fixed kvatg_ch: follow the moved KVA Thurgau plan overview page (thanks @flohzirkus666) (#8363)
- fixed Publica/Aura sources (West Oxfordshire, Cotswold, Forest of Dean): start the collection flow with the UPRN (thanks @dirtyvanity) (#8377)
- fixed fcc_environment: don't require the fcc_session_cookie (South Hams no longer sets it) (thanks @dirtyvanity) (#8378)
- fixed montri_fr: request the Particulier calendar when a contract has profile tags (thanks @dirtyvanity) (#8376)
- fixed isontinambiente_it: find the calendar header and legend around the new scroll wrapper (thanks @dirtyvanity) (#8379)
- fixed fredrikstad_no: use the MinRenovasjon service's new folder (thanks @dirtyvanity) (#8385)
- fixed oslokommune_no: map frequency factor 2500 (every 4 weeks) (#8477)
- fixed rfd_no: fall back to the website search when addressLookup answers 5xx (thanks @Jopinder) (#8416)
- fixed olo_sk: adapt the GraphQL query to the Strapi v5 response format (thanks @Fr1arSK) (#8437)
- fixed rosknroll_fi: migrate to the new oma.rosknroll.fi API (#8475)
- fixed etraspa_it: use ETRA's per-address calendar endpoint for all ETRA municipalities (thanks @marcotisi) (#8299)
- fixed ostprignitz_ruppin_de (SiteparkIES): look up full "Street (Place)" labels (HTTP 403) (#8517)
- fixed shropshire_gov_uk: use the new council API with postcode lookup (#8514)
- fixed boston_gov_uk: classify the food waste caddy (#8516)
- fixed blackburn_gov_uk: read the council's iCalendar feed (thanks @bexem) (#8413)
- fixed cherwell_gov_uk: use the new forms.cherwell.gov.uk bin lookup URL (thanks @frostaholic) (#8311)
- fixed e_lindsey_gov_uk: include green and food waste (thanks @dtpazz) (#8312)
- fixed havering_gov_uk: use tls.AIA for the incomplete certificate chain (thanks @iScabrous) (#8474)
- fixed royalgreenwich_gov_uk: handle "No change" and year rollover in bank holiday dates (thanks @timocov) (#8448)
- fixed iapp_itouchvision_com: use iTouchVision's rotated AES key and portal guest token (#8462)
- fixed wm_com: derive holiday shifts from the structured fields (thanks @zivagolee) (#8313)
- fixed hastingsdc_govt_nz: use the real collection weekday instead of Monday (thanks @HoneyBearTech) (#8333)
- fixed stirling_wa_gov_au: adopt the council's new apikeylookup header value (thanks @eatoff8) (#8422)
- fixed wingecarribee_nsw_gov_au: update the ArcGIS BinDayZones endpoint and UTC date parsing (thanks @m1ckyb) (#8415)
- fixed whittlesea_vic_gov_au: strip the postcode before the address search (#8476)
- fixed bundaberg_qld_gov_au: read the council's new bin day CSV (#8478)
- fixed apps_ci_minneapolis_mn_us: report the Cloudflare block clearly (#8479)
- fixed chiemgau_recycling_lk_rosenheim: reject an unknown district with suggestions (thanks @cebor) (#8430)
- fixed beachwood_oh_us: parse the street table with pypdf 7.2 (#8293)

### Other

- migrated the UI config entries of kaw_mainz_bingen_de and awb_mainz_bingen_de (Mainz-Bingen) to muellmax_de (service Mzb); the entry and its entities stay the same. The two modules remain deprecated shims for YAML users (#8485)
- updated the integration for Home Assistant 2026.12 and the Home Assistant Marketplace best practices (thanks @ruaan-deysel) (#8442)
- avoid the deprecated device registry lookup in the v2 entry migration (thanks @anubhavlal07) (#8253)
- hvcgroep_nl: silenced a codespell false positive on a Dutch word in the HOWTO (#8510)
- pinned `holidays` to <0.110 for pip 25 compatibility (#8306)
- pre-commit: switched to google/yamlfmt and removed useless line breaks from the ICS yaml descriptions (thanks @5ila5) (#8267)
- fixed the PR target-branch hints for new sources on release/3.0.0 in the docs (#8467)
- quoted the FUNDING.yaml custom URL so yamlfmt passes (#8470)
- LICENSE: use the plain MIT text so GitHub and HACS detect it (#8472)

## [3.0.0-beta.12] - 2026-11-15

This is a pre-release (beta) following beta.11. It retires five named ICS presets in favour of dedicated pipeline sources, migrates `lerum_se` to the BaseSource pipeline, adds one new source, per-waste-type `day_offset`, three new display languages (Slovak, Polish, Croatian) and a number of source fixes. If you tried an earlier beta, please update; if you haven't yet, opt in via HACS' "show beta versions" toggle. Report problems as regular GitHub issues. Stable installs are unaffected until 3.0.0 ships. Users skipping earlier betas should also read the migration/breaking-change notes of beta.9.

**Breaking changes: please read before updating.**

- **Five named ICS presets are retired** and replaced by dedicated sources of the same id with labelled dropdowns: `abfallwirtschaft_sonneberg_de`, `openerz_metaodi_ch`, `gigu_de`, `laval_ca` and `abfall_hdh_de`. If you used one of them through the `ics` source, add the new source of the same name; the old preset page is gone.
- **Waste-type labels change** for these five migrated sources and for `lerum_se` (for example `Matavfall` / `Restavfall` become Food Waste / General Waste). Labels are now the canonical, localised waste-type names. Check any automation, template, customisation or card that compares an exact label string. Further label corrections: `tendring_gov_uk` (red/green recycling boxes) and `olo_sk` (plastic/metal/cartons round is now Recyclables).
- `waste_types.set_display_language()` (only ever shipped in 3.0.0 pre-releases) is removed; the display language is now passed explicitly. `display_name(waste_type)` keeps working and returns English. This only affects custom code, not configurations.

**Upgrade guidance:** back up Home Assistant before updating a beta. Entries migrated to entry version 4 in beta.9 cannot be loaded by older integration versions, so restore a backup before downgrading. After updating, review sensors, automations and dashboards that use the labels of the sources listed above.

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@Zedas030, @hynd, @jlssmt and @orohde. 🎉
Thanks as well to our returning contributors (@bbr111, @jan-tdy) for the fixes, sources and migrations below.

### Removed

- removed the named ICS presets abfallwirtschaft_sonneberg_de, openerz_metaodi_ch, gigu_de, laval_ca and abfall_hdh_de (their YAML presets and generated pages are deleted); use the dedicated BaseSource sources of the same ids, which offer labelled dropdowns instead of a raw `params` object and canonical waste-type labels (#8197, #8198, #8199, #8200, #8201)
- removed `waste_types.set_display_language()` (never shipped in a stable release); the display language is passed explicitly via `display_name(waste_type, language)`, `Collection` and `SourceShell` (#8203)

### Added Sources

- added Gemeindewerke Pfäffikon ZH (gwpzh_ch), Switzerland (#8208)
- added Appignano (COSMARI) to junker_app, Italy (#8204)
- added per-region commune dropdowns (commune, locality, street) to luxembourg_lu, now titled "Luxembourg (all communes)" (#8173)
- added Slovak (sk) translations (thanks @jan-tdy) (#8168, #8167)
- added Polish (pl) and Croatian (hr) as display languages: UI templates, canonical waste-type names and common field labels (#8191, #8192)
- added per-waste-type `day_offset` to `customize` (YAML `customize[].day_offset`, optional field in the UI): it replaces the source-level offset for the matched type; `0` keeps the provider date (#8196)
- added an opt-in `keep_today` option for AchieveForms sources; eastherts_gov_uk now uses it (#8176)

### Fixed Sources

- fixed stadtreinigung_leipzig_de: use the new odata street lookup (port of #8162) (thanks @Zedas030) (#8163)
- fixed awb_bad_kreuznach_de: add Schadstoffmobil dates from the Blupassion stations and re-record cassettes (thanks @orohde) (#8165, #8181)
- fixed tendring_gov_uk: correct red/green recycling box labels (port of #8171) (thanks @hynd) (#8172)
- fixed stadt_bamberg_de: iterate the offered years (thanks @jlssmt) (#8212)
- fixed e_lindsey_gov_uk: accept the month suffix on the GOSS form name (#8170)
- fixed awido_de: skip calendar fraction codes missing from fracts (#8184)
- fixed wanneroo_wa_gov_au: use the council spatial lookup APIs (#8185)
- fixed abfall_io: refresh the AVR Adlerstr. street ID and clarify export errors (#8186)
- fixed mulhouse_alsace_fr: drop green-waste dates outside the collection season (port of #8175) (#8188)
- fixed olo_sk: map the plastic/metal/cartons round to Recyclables (#8190)
- fixed montreal_ca: biweekly winter household waste in Mercier-Hochelaga-Maisonneuve (#8195)
- fixed stockholmvattenochavfall_se: accept unspaced Swedish postcodes (#8206)
- fixed msva_se: look up the schedule without the city parameter (#8213)
- fixed pendle_gov_uk: skip the Green Collection during the winter suspension (port of #8211) (#8214)

### Other

- migrated lerum_se to the shared EdpFutureWeb pipeline. **Breaking:** waste-type labels change to the canonical names (#8194)
- added Neunkirchen Siegerland provider bin-lid colours (#8158)
- kolding_dk, kalundborg_dk: updated the Infovision address-search HOWTO (#8187)
- added a source owner for kositeast_sk (thanks @jan-tdy) (#8167)
- the display language is now threaded explicitly instead of held in a process-global, which fixes a thread-safety issue between the event loop and executor threads (#8203)
- CI: generated files are now marked `linguist-generated` and hand-edits are rejected in PRs; the check compares against the PR head and allows paired ICS yaml+md deletions (#8174, #8189, #8202)
- issue templates: dropped the outdated "Redownload, select master" hint (#8183)

## [3.0.0-beta.11] - 2026-11-09

Small follow-up to beta.10: one new source, one new municipality, a dashboard card fix and a new `show_colors` card option. There are no breaking changes, removals or deprecations compared with beta.10. Users skipping earlier betas should also read the migration/breaking-change notes of beta.9.

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@otakon87 and @5zym3k. 🎉

### Added Sources

- added Comune Smart platform (comunesmart_it), Italy, starting with Capri Leone (thanks @otakon87) (#8137)
- added Gmina Kórnik to kiedyodpady_pl, PL (thanks @5zym3k) (#8154)

### Fixed

- fixed dashboard cards: calendars with no live Home Assistant state (unavailable, unknown or leftover registry entries such as old "Static Source" entities) are no longer auto-selected when a card is created. The calendar entity now publishes the effective waste-type color, which cards use when `types[].color` is not set (a color set on the card still wins). The visual editor entity picker only lists this integration's calendars. (#8153)

### Other

- added `show_colors` option for dashboard cards (default on): set `show_colors: false` to keep tiles neutral and ignore both card `types[].color` and the calendar-published waste-type colors (#8156)

## [3.0.0-beta.10] - 2026-11-09

Packaging-only follow-up to beta.9. Provider logic and integration configuration are unchanged; users skipping beta.9 should also read its migration/breaking-change notes.

### Fixed

- HACS and Home Assistant Marketplace use a dedicated slim `waste_collection_schedule.zip` release asset instead of downloading the entire repository archive (including large test cassettes). The ZIP retains all runtime packages, translations, bundled dashboard assets and license notices. (#8151)

### Other

- Release packaging builds the exact tagged commit, checks archive layout/size and uploads without replacing existing different content.
- ZIP-mode installer support is release-only; developer branch installs do not have a missing-asset fallback. GitHub's automatic source archives and older release tags are unchanged.
- This removes the oversized-archive fallback path; it does not establish the cause of the separately reported HTTP 501. Beta.9 remains unchanged.

## [3.0.0-beta.9] - 2026-11-09

This is a pre-release (beta) that migrates 40 more legacy sources to the BaseSource pipeline since beta.8, adds 35 new sources and regions, removes three dead sources, deprecates `hygea_be`, and brings the bundled dashboard cards and a reworked sensor configuration with stable identities. If you tried an earlier beta, please update; if you haven't yet, opt in via HACS' "show beta versions" toggle. Report problems as regular GitHub issues. Stable installs are unaffected until 3.0.0 ships. Fixes marked "port of" shipped earlier in a stable v2.x release.

**Breaking changes: please read before updating.**

- **Removed sources:** `newcastle_gov_uk`, `merton_gov_uk` and `lrasha_de` are gone (see "Removed" below for the replacements).
- **Waste-type labels have changed for every source migrated in this beta** (see "Other" below), as in the earlier betas: labels are now the canonical, localised waste-type names. Pointe-Claire (`Feuilles` is now Garden Waste) and A-Region, Köniz, ZAB Bazenheid and Winterthur (labelled by tour instead of district title) change as well. Check any automation, template, customisation or card that compares an exact label string.
- **Existing UI configurations migrate to entry version 4.** Older integration versions cannot load migrated entries; restore a backup before downgrading. Negative legacy lead times and pickup indexes normalize to zero (with a warning); review those sensors after upgrading.
- `hygea_be` is deprecated in favour of `recycleapp_be` and will be removed in the next major release.

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@Tom-Neverwinter, @BobrLab, @chaudis, @jonandel, @jorinkl, @n42net, @nevembalint, @ruaan-deysel, @spaklius, @vBrolin, @wagnst, @willtho89 and @wit3. 🎉
Thanks as well to our returning contributors (@bbr111, @Olen, @PrzemyslawKlys, @yeaaaaaahh) for the fixes, sources and migrations below.

### Removed

- removed newcastle_gov_uk: Newcastle City Council retired the `community.newcastle.gov.uk` bin lookup, which now answers "The details are not currently available" for every address. Deprecated since 2.30.0; use the shared ReCollect ICS source (area `NewcastleUponTyneUK`, see `doc/ics/recollect.md`) (#8102)
- removed merton_gov_uk ("London Borough of Merton (Old)"): the `myneighbourhood.merton.gov.uk` waste services page answers HTTP 404. Use the ICS source with the "London Borough of Merton (New)" calendar link from fixmystreet.merton.gov.uk. It was not deprecated first because it could no longer return data (#8102)
- removed lrasha_de: since August 2025 (#4449) the source has only raised an error pointing to app_abfallplus_de (Kreis Schwäbisch-Hall). It was not deprecated first because it could no longer return data (#8102)

### Deprecated

- deprecated hygea_be in favour of recycleapp_be (Recycle!, `postcode`, `street`, `house_number`): Hygea's relaunched site no longer serves the calendar the source reads. Removal is scheduled for the next major release (#8085)
- `add_days_to` is accepted and ignored in YAML; `daysTo` is always exposed. Removal is scheduled for the next major release.

### Added Sources

- added Dunanett Nonprofit Kft. (dunanett_hu), Hungary (thanks @nevembalint) (#7827)
- added Ljusdal Energi (ljusdalenergi_se), Sweden (thanks @vBrolin) (#7846)
- added Nemėžio komunalininkas (nkom_lt), Lithuania (thanks @BobrLab) (#7989)
- added Stockholm Vatten och Avfall (stockholmvattenochavfall_se), Sweden (thanks @chaudis) (#8061, #8095)
- added Muellkalender Landkreis Uelzen (muellkalender_uelzen_de), Germany, as an ICS source (thanks @jorinkl) (#8096)
- added Homewood Disposal Service (NuWay) (mydisposal_com), US (thanks @Tom-Neverwinter) (#8129)
- added Makarski komunalac (makarski_komunalac_hr), Croatia (thanks @wagnst) (#8141)
- added Econet (econetsrl_eu), Italy, covering Acqui Terme and Ovada (#7998)
- added PortAPPorta (portapporta_it), CBBO (cbbo_it), Castelnovetto and neighbouring comuni (castelnovetto_pv_it), Lozzolo and Roasio (lozzolo_roasio_it) and Selargius Sostenibile (selargiusostenibile_it), Italy (#8015, #8016, #8017, #8018, #8073)
- added SYVALORM (syvalorm_fr) and Grand Lieu (grandlieu_fr), France (#8033)
- added Town of Huntington, NY (huntington_ny_us), US (#8044)
- added Kretslopp Sydost (kretsloppsydost_se) and Krokom (krokom_se), Sweden (#8048, #8144)
- added Landkreis Neuwied (abfall-nr.de) to abfall_io_graphql, Germany (#8055)
- added Ray Whelan (raywhelan_ie), Ireland (#8072)
- added Newry, Mourne and Down District Council (newrymournedown_org) and City of Edinburgh Council (edinburgh_gov_uk), UK (#8074, #8077)
- added Ottawa Valley Waste Recovery Centre (ovwrc_com), Petawawa, Canada, with a new shared `PdfIconCalendar` (#8075)
- added EKO-REGION (eko_region_pl) for Gmina Szczerców, Poland (#8076)
- added TAMAX household calendars (tamax_net_pl and related modules), Poland: Gmina Radziemice, Janów, Szczekociny, Imielno, Lelów, Włodowice, Sędziszów, Koniusza, Książ Wielki, Bochnia and Wieliczka (#8071, #8078, #8079, #8080, #8081, #8082, #8093)
- added Norwegian Bokmål (nb) language support: UI templates, canonical waste-type names and common field labels (thanks @Olen) (#8006)
- added bundled Next collection, Schedule and Bins dashboard cards with configurable waste-type styles, localized dates and visual editors (thanks @ruaan-deysel). Automatic card registration requires Home Assistant 2025.5 or newer; the visual editor requires 2026.6 or newer. Older supported Home Assistant versions retain their existing schedules and skip card registration; the integration minimum remains 2024.4.0 (#8008)
- added a persistent schedule cache: the last fetched schedule is kept across restarts and reloads, so sensors and calendars stay available when the provider is down, and a hung provider no longer holds Home Assistant in "Completing startup" (thanks @willtho89) (#8035)

### Fixed Sources

- fixed pointe_claire_qc_ca: classify the official ICS feed by UID with accent-insensitive title fallback, reject empty feeds, and update sector guidance (port of #8133; official URLs already adopted in #7713). **Breaking label correction:** leaf pickups previously exposed as unresolved `Feuilles` now use canonical Garden Waste; filters/templates comparing the displayed `Feuilles` label may need updating. Existing canonical categories and `sector: A|B` configurations remain unchanged (#8143)
- fixed a_region_ch, koeniz_ch, zab_ch and winterthur_ch: **Breaking:** collections are labeled by their tour (General Waste, Paper & Cardboard, Organic Waste, Plastic, Garden Waste, Recycling, Hazardous Waste, Textiles, Other) instead of raw district titles such as "Kehrichtsammlung Eschlikon"; titles naming a known tour plus a place ("Schredderdienst Liebefeld", "Metall Wil Nord") map to that tour. Customizations keyed to the old district titles must be updated. `district` also accepts several names separated by `;` or as a YAML list, one per tour, so households spread across several district tours (e.g. Wil) can be configured; a multi-district tour matching none of the requested names is skipped with a warning listing its districts (#8121)
- fixed eastherts_gov_uk: update the AchieveService lookup package ID, preserve collection-day entries (thanks @jonandel) and support the November 2026 calendar colours (port of #8117) (#8042, #8111, #8120)
- fixed grafikai_svara_lt: read the Kauno švara open-data CSV instead of the Turnstile-protected site (thanks @spaklius) (#8066)
- fixed irenambiente_it: map the combined plastic-and-cans round to Recyclables (thanks @wit3) (#8032)
- fixed cmcitymedia_de: disable the remaining six providers (thanks @n42net) (#8011)
- fixed yarracity_vic_gov_au: align collection colours with the council bin lids (thanks @yeaaaaaahh) (#8034)
- fixed tendring_gov_uk: adapt to renamed API response fields (#8056)
- fixed sims_pl: map the green and bulky waste bin names (#8054)
- fixed abfall_io_graphql: the KELL config flow no longer fails because the Origin header was derived from build-time-only REGIONS (#8043)
- fixed app_abfallplus_de: accept house numbers saved as raw IDs before #6662 (port of #8062) (#8065)
- fixed awg_wuppertal_de: accept `action=list` house-number links (#8025)
- fixed e_lindsey_gov_uk: read food-waste collections (port of #8024) (#8026)
- fixed sholland_gov_uk: add the paper/card and food rounds (port of #8115) (#8118)
- fixed zke_sb_de: fetch every offered year (port of #8098) (#8099)
- fixed muellmax_de: ignore surrounding spaces and case in the service id (port) (#8149)
- fixed ccc_tas_gov_au: skip services without a collection (#8142)
- fixed paczkow_pl: handle wrapped day lists with pypdf older than 6.20; pypdf>=6.20.0 is now required (#8022)
- fixed tamax sources: look calendars up on the municipality pages instead of the stale overview (#8105)
- fixed tr_qld_gov_au: label the suburb field "Suburb" (#7999)
- fixed awg_de, chesterfield_gov_uk, fccenvironment_co_uk and mole_valley_gov_uk: use the new TLS fallback that fetches a missing intermediate certificate instead of `verify=False` or pinned intermediates (#8069)
- fixed the calendar entity treating the end of a requested time range as inclusive; it is now exclusive (port of #8124) (#8147)

### Other

- migrated 40 more legacy sources to the BaseSource pipeline, each with recorded cassettes and canonical waste-type labels (breaking for type-based filters, see above):
  - Australia and New Zealand: Port Adelaide Enfield, WasteNet, Dardanup, Victoria Park, Sunshine Coast, CBCity, Strathfield, Fairfield City, Glen Eira, Auckland Council, Casey, Christchurch, Warrnambool (#8000, #8014, #8021, #8029, #8067, #8086)
  - United States and Canada: Los Angeles, Stamford, Vogel Disposal, RITL, Airdrie (#8014, #8021, #8067, #8013, #8101)
  - UK: Antrim and Newtownabbey, Wolverhampton, New Forest, Hastings, plus nine more (Dover on the new Veolia portal API, East Renfrewshire, Gateshead, Great Yarmouth, Ipswich, Mid Sussex, Powys, Preston, Swansea) (#8012, #8029, #8067, #8068, #8083)
  - Europe and Latin America: Ciudad de la Costa, Grosswangen, GPSEA (Sud Est Avenir), Mainz-Bingen, Wieliczka, Würzburg, Komunala Kranj, Ecoservice (Lithuania), Tkeliai (#8013, #8021, #8029, #8086, #8103)
- rebuilt scheibbs_umweltverbaende_at on its yearly PDFs (#8085)
- new shared building blocks: a TLS AIA fallback for hosts that omit their intermediate certificate (#8068), and `KmlZones`, `MarkedPdfCalendar`, `PdfIconCalendar`, `ColourWeekCalendar` and other calendar components used by the migrations above
- the v3 core can be packaged for standalone use, with documented ICS export (#8030)
- the integration ships its existing icon as a local brand asset (#8028)
- internal: faster PR validation, review tooling bound to the reviewed SHA, inline codespell ignores, fixture tools no longer shadow the standard library, refreshed legacy classification notes (#8087, #8088, #8092, #8094, #8100, #8104, #8145)
- Dedicated calendars retain their category or provider-bin membership when types share a display alias, including description keys and trimmed legacy labels. The general calendar keeps non-dedicated collections and remains available when only part of the dedicated schedule is present; saved keys and calendar identities remain unchanged (thanks @PrzemyslawKlys) (#8089).
- UI sensors use stable internal IDs, retain entity IDs and history through edits, and can be disabled without deleting their configuration. Configure separates source settings, sensors, and waste-type customization (thanks @PrzemyslawKlys) (#8084).
- Built-in state/date formats support English, German, French, Italian, Dutch, Slovenian, Danish, Finnish, Swedish, and Norwegian Bokmål without writing templates. YAML supports the same formatting and filtering options, optional `unique_id`, and `kind: days_to` / `last_update`.
- Optional native device pages edit the same sensor records. Sensor-only changes do not fetch the provider again. **Next collection** remains the combined overview sensor.
- Type filters accept canonical IDs and retained provider labels before duplicate merging. `unique_types` keeps the next collection of each retained provider bin, or each category when labels are not retained. `exclude_types` is available in UI and YAML.
- Structured collection records retain provider labels and resolved colors even when labels are hidden. Waste-type colors can be edited in the UI. Generic detail lists honor the pickup index.
- Existing UI configurations migrate to entry version 4, preserving identities and custom templates. Older integration versions cannot load migrated entries; restore a backup before downgrading. Repairs lists legacy sensors left behind by earlier renames for explicit cleanup.
- Migration retains dedicated calendar identities and preserves conflicting customization keys instead of discarding their settings. Negative legacy lead time and pickup indexes normalize to zero with a per-sensor warning; negative indexes previously selected from the end, so review those sensors after upgrading.
- Invalid stored templates make only the affected sensor unavailable. Generic `upcoming` retains its date-object and `daysTo` interface for local templates. Rich `upcoming` and `collections` lists stay available live but are excluded from new recorder history rows, including generic details; date and day attributes remain recorded.
- Raw provider labels participate in customization matching even on sources without `carry_raw_label`; existing glob customizations can therefore match more events. Combined rounds retain all categories of the selected bin's earliest pickup.
- Options saves preserve concurrent native-control edits and discovered sensors. Reloads of an unchanged source keep its cached schedule available and retry a due fetch in the background; failure leaves the cache in place. Manual Reload and `fetch_data` skip fetching inside `fetch_interval_days`. Native text controls follow HA's 255-character limit; longer saved values remain intact and can be edited in integration options.
- Generic `upcoming` retains `Collection` objects for local Jinja access. As before, Jinja's `to_json` filter cannot serialize these objects directly; the REST API serializes their rich records.
- The `fetch_data` action skips disabled integration entries. Provider fetches taking longer than two minutes log a warning; later requests for that source continue waiting for the running fetch to finish.

## [3.0.0-beta.8] - 2026-10-26

This is a pre-release (beta) that migrates 202 more legacy sources to the BaseSource pipeline since beta.7, so that 1005 of 1087 source modules now run on it, and adds 62 new sources and a number of new regions, many of them PDF-based and built on new shared PDF building blocks. If you tried an earlier beta, please update; if you haven't yet, opt in via HACS' "show beta versions" toggle. Report problems as regular GitHub issues. Stable installs are unaffected until 3.0.0 ships. Fixes marked "port of" shipped earlier in the stable v2.36.0.

**Breaking changes: please read before updating.**

- **Waste-type labels have changed for every migrated source** (all sources listed under "Other" below, plus those migrated in the earlier betas). Labels are now the canonical, localised waste-type names instead of the provider's own strings. Several sources now also report combined rounds as one collection per waste type, so entry counts per day can grow. Check any automation, template, customisation or card that compares an exact label string.
- `subiaco_wa_gov_au` now needs an `address` (IntraMaps address lookup); old `area` / `day_of_week` configs must be reconfigured (#7797).
- `gastrikeatervinnare_se` now logs in to the provider's Mina sidor portal with customer number and password (`address` is only needed if the account has several addresses), because the public search was removed. Existing entries must be reconfigured (#7972).
- `doncaster_gov_uk` no longer accepts the old `uprn` argument, which had already been ignored (#7787). `awsh_de` and `awr_de` gained an optional `waste_types` selection and now report resolved container-size labels (#7878).
- Parameter changes from earlier betas still apply (`gotland_se`, `mamirolle_info`, `cheshire_east_gov_uk`, `affaldonline_dk`, see beta.6).

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@andevste and @maureis. 🎉
Thanks as well to our returning contributors (@bbr111, @capreolusaux, @emiltorp, @matteolel, @stickx) for the fixes, sources and migrations below.

### Removed

- removed allerdale_gov_uk: the source was dead and the area is covered by cumberland_gov_uk. It was not deprecated first because it could no longer return data (#7783)
- removed Giussano from siunet_it; it moved to the new gelsiambiente_it source (#7984)

### Added Sources

- added Mantova Ambiente (mantovaambiente_it), Italy (thanks @matteolel) (#7845)
- added Komunala Slovenska Bistrica (komunala_slb_si), Slovenia (thanks @capreolusaux) (#7841)
- added Vakin (vakin_se), Sweden (thanks @andevste) (#7821)
- added Gliwice (segreguj_gliwice_eu), Poland (thanks @maureis) (#7925)
- added Pays de Craon (paysdecraon_fr), France (#7795)
- added REMONDIS harmonogram (res_remondis_pl), Poland, starting with Sosnowiec (#7802)
- added Bassano del Grappa and Vigonza to etraspa_it, Italy, with a fallback to last year's PDF (#7883, #7919, #7978)
- added Gemeinde Arlesheim (arlesheim_ch), Switzerland (#7884)
- added Stadt Ansbach (stadt_ansbach_de), Germany (#7885)
- added Ekoland Polska, Kraśnik area (ekolandpolska_com_pl), Poland, later extended to read every yearly PDF and to cover Strzyżewice and Urzędów (#7886, #7920, #7921)
- added Gmina Paczków (paczkow_pl), Gmina Nawojowa (nawojowa_pl), Gmina Radłów (gmina_radlow_pl), Gmina Osielsko (osielsko_pl), Gmina Jaktorów (jaktorow_pl) and Miasto Żywiec (zywiec_pl), Poland (#7887, #7890, #7891, #7893, #7895, #7898)
- added Nemenčinės komunalininkas (nemenkom_lt) and ŠRATC Šiauliai city (sratc_lt), Lithuania (#7888, #7896)
- added MPO Toruń (mpo_torun_pl), Poland (#7894)
- added DTKH Kiskunfélegyháza (dtkh_hu), Hungary, later extended to all DTKH settlements (#7897, #7977)
- added Trollhättan Energi (trollhattanenergi_se), Sweden (#7900)
- added Perfect Waste (perfectwaste_dk) and Frederikshavn Forsyning (forsyningen_dk), Denmark (#7902, #7908)
- added Nestelbach bei Graz (nestelbach_graz_gv_at) and GVA Tulln (gvatulln_at), Austria, with a new shared `parsers.XlsxParser` (#7904, #7905)
- added Staffelbach (staffelbach_ch), Switzerland; `PdfMonthColumns` now reads two header bands per page (#7906)
- added Circular City (circularcity_world), France (#7907)
- added Rossendale Borough Council (rossendale_gov_uk) and Brighton & Hove City Council (brighton_hove_gov_uk), UK (#7909, #7928)
- added Latrobe City Council (latrobe_vic_gov_au), Australia (#7910)
- added Rupperswil, Seegräben and Solothurn to localcities_ch, Switzerland (#7911)
- added 17 PDF-based sources, with new shared `PdfMarkerCalendar`, `TextMonthColumns` and `TextNamedBlocks` preprocessors:
  - France: Pays de Mormal (cc_paysdemormal_fr), Val ès Dunes (valesdunes_fr), SIRTOM de Courville-sur-Eure (sirtom_courville_fr), Grand Bourg Agglomération (grandbourg_fr), SIVOM du Louhannais (sivom_louhannais_fr), Douaisis Agglo (douaisis_agglo_com), Grand Belfort (grandbelfort_fr), Golfe du Morbihan - Vannes agglomération (gmvagglo_bzh), Pays des Sources (cc_pays_sources_fr), Select'om (select_om_com) (#7929-#7935, #7939-#7941)
  - Canada: Ville de Blainville (blainville_ca), Ville de Chambly (chambly_ca), MRC de La Vallée-du-Richelieu (mrcvr_ca) (#7936-#7938)
  - UK: Causeway Coast and Glens (causewaycoastandglens_gov_uk) (#7942)
  - Australia and New Zealand: Bass Coast (basscoast_vic_gov_au), City of Marion (marion_sa_gov_au), Carterton District Council (cdc_govt_nz) (#7943, #7944, #7947)
  - US: McNamara Waste Services (mcwaste_com), Lakeshore Recycling Systems (lrsrecycles_com) (#7945, #7946)
  - Poland and Italy: PROWOD (prowod_pl), CoABSeR (coabser_it), Savno Servizi (savnoservizi_it), Gmina Pisz (pisz_pl) (#7948-#7951)
- added Stadt Bad Wildungen (bad_wildungen_de), Germany (#7966)
- added Toowoomba Regional Council (tr_qld_gov_au) and Waverley Council (waverley_nsw_gov_au), Australia (#7967, #7981)
- added City of Saint Paul, MN (stpaul_gov), US (#7979)
- added Legionowo (legionowo_pl), Gmina Żukowo (elwozeco_pl), Gmina Oświęcim (gmina_oswiecim_pl) and Gmina Kołbaskowo (kolbaskowo_pl), Poland (#7969, #7970, #7971, #7973)
- added Saubermacher - Komunala (saubermacher_komunala_si), Slovenia (#7980)
- added Gelsia Ambiente Giussano (gelsiambiente_it), Italy (#7983)
- added Newmarket (ON) to recyclecoach_com, Canada (port of #7876) (#7882)
- added Finnish (fi) and Swedish (sv) language support: UI templates, canonical waste-type names and common field labels (thanks @emiltorp for Swedish) (#7804, #7987)

### Fixed Sources

- fixed belmont_wa_gov_au, manningham_vic_gov_au, stirling_gov_uk and him_as: an exact address match or a picked suggestion no longer comes back ambiguous or unresolved (port of #7823, #7824, #7825, #7849) (#7867)
- fixed api_golemio_cz, portenf_sa_gov_au, swansea_gov_uk (new GOSS-based search, optional `uprn`) and casey_vic_gov_au (port of #7860, #7848, #7830, #7822) (#7866)
- fixed stuttgart_de: added a source owner (port of #7856) (#7868)
- fixed swan_wa_gov_au: read weekly FOGO collections (port of #7862) (#7869)
- fixed sidec_lu: read the yearly collection JSON of the new SIDEC website (port of #7864) (#7870)
- fixed irenambiente_it: read fortnightly week parity from the notes (port of #7840) (#7871)
- fixed rir_no: fill months the monthly endpoint leaves empty from the calendar page (port of #7836) (#7872)
- fixed phila_gov: cancel secondary pickup in holiday weeks (port of #7831), and use Chrome impersonation to pass the CloudFront block (port of #7988) (#7873, #7990)
- fixed wyndham_vic_gov_au: use the council's public ArcGIS bin collection layer (port of #7863) (#7874)
- fixed sector27_de: read the provider's new Livewire calendar (port of #7857) (#7875)
- fixed mags_de: set RAISE_ON_EMPTY (port of #7879) (#7880)
- fixed awsh_de and awr_de: optional waste_types selection and resolved container-size labels (#7878)
- fixed sevenoaks_gov_uk: follow the council's new collection day page (port of #7889) (#7892)
- fixed poriruacity_govt_nz: follow the moved calendar script (port of #7916) (#7917)
- fixed rv_de: follow the move of the API to port 8080 (port of #7922) (#7923)
- fixed kolding_dk and kalundborg_dk: parse the new Infovision `chainDetails*` response (port of #7954) (#7955)
- fixed awista_kommunal_de: the shared retriever accepts Next.js chunks under `/_next/static/` (thanks @Zaunei for the original fix, port of #7962) (#7963)
- fixed great_yarmouth_gov_uk: send the address record so the UPRN is applied (port of #7994) (#7995)
- fixed rfd_no: keep residual and food waste as separate types (port of #7793) (#7794)
- fixed random_fetch_time_offset = 0 raising ValueError (port of #7796) (#7798)
- fixed wastetrack_net: accept abbreviated street types and state/postcode in the address (thanks @stickx) (#7789)
- fixed sepan_remondis_pl: follow the new report flow (#7785)
- fixed e_lindsey_gov_uk: read garden collection dates from the published calendar (#7808)
- fixed ecoharmonogram_pl: offer the Legnica app and provider in the GUI (#7805)
- fixed gastrikeatervinnare_se: switch to the Mina sidor login after the public search was removed, with a new shared CgiMinaSidor component; no cassette is recorded because it would contain the account holder's data (thanks @emiltorp) (#7972)
- fixed the unresolved waste-type labels left on release/3.0.0 (affaldonline_dk, kiedysmieci_info and others) (#7810)

### Other

- migrated 202 more legacy sources to the BaseSource pipeline, each with recorded cassettes and canonical waste-type labels (breaking for type-based filters, see above):
  - 49 sources on shared platforms (Jadu, GOSS, Verint, Aura, ISL Fusion, Infovision, OctoberCMS, Jolioo, Sammelkalender, Publidata, Recycle Coach, Umweltverbände and more), and the rest of the legacy sources classified (#7787)
  - 13 PDF-based sources: Brimbank, East Hants, Feuerthalen, Hornsby, KVA Thurgau, Rennes, SICTOM VDS, Depónia, Siókom, Smolo, Rybnik, Montesquieu, Sutherland Shire (#7788)
  - 7 small sources (#7800), 10 small sources (#7806), 20 NL, IT, PL, CZ, SE, LU and DE sources (#7814)
  - 20 UK council sources (#7809, #7812), 10 French and German sources (#7813), 19 UK and European sources (#7815)
  - 33 global calendar sources (#7816, #7818)
  - subiaco_wa_gov_au (#7797)
  - awido_de, awb_bad_kreuznach_de, montreal_ca, delight_system_com, teignbridge_gov_uk, chichester_gov_uk, geovest_it, iapp_itouchvision_com (#7918, #7924, #7927, #7953, #7956-#7959)
  - Blackpool, Geelong, Croydon, Porirua, Gosport, Stockton and five more (#7965, #7982, #7975, #7992)
- new shared building blocks: `parsers.XlsxParser`, `preprocessors.PdfRoundMonthGrid`, `PdfMarkerCalendar`, `TextMonthColumns`, `TextNamedBlocks`, Roman numerals and locale-scoped abbreviations in `recurrence`, and reuse of shared month names, accent folding and `PdfLinkRetriever` in recent sources (#7903, #7913, #7914, #7921, #7929, #7949, #7951)
- recorded offline cassettes for shawinigan_ca and the US pipeline sources (#7784, #7786)
- sped up the offline PDF tests and cancel superseded CI runs (#7819)
- docs: how municipalities can publish collection schedules (#7803); login-required sources are allowed with a code owner or test account (#7899); codespell ignores for the Intradel docs (#7799)

## [3.0.0-beta.7] - 2026-10-11

This is a pre-release (beta) that migrates 12 more legacy sources to the BaseSource pipeline since beta.6, and adds about 20 new sources and regions, including a generic Swiss i-web source and several PDF-based sources built on new shared building blocks. If you tried an earlier beta, please update and let us know what breaks; if you haven't yet, opt in via HACS' "show beta versions" toggle and report anything you hit on #6561. Stable installs are unaffected until 3.0.0 ships.

**Breaking changes: please read before updating.**

- **Waste-type labels have changed for every migrated source** (all sources listed under "Other" below, plus those migrated in the earlier betas). Labels are now the canonical, localised waste-type names instead of the provider's own strings. Check any automation, template, customisation or card that compares an exact label string.
- Parameter changes from earlier betas still apply: `gotland_se` uses `building_id` instead of `uprn`; `mamirolle_info` no longer takes the dummy `_` parameter; `cheshire_east_gov_uk` no longer takes `verify`; `affaldonline_dk` uses a city, street and house-number cascade (see the beta.6 entry below).

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@BjornWill, @halfbuilthq, @JakobVinje, @Krohler06, @skruje and @stickx. 🎉
Thanks as well to our returning contributors (@bbr111, @developerjillur, @jan-tdy) for the fixes, sources and migrations below.

### Deprecated

- deprecated east_ayrshire_gov_uk in favour of the shared recollect_net source (`place_id`, `service_id: waste`, `locale: en-GB`); the council retired the page the old source scraped. The old source keeps working, logs a one-time warning, and is tracked in `DEPRECATIONS.md` (#7738)

### Added Sources

- added Métropole Nice Côte d'Azur (nice_cotedazur_fr), France (thanks @Krohler06) (#7697)
- added CleanProfs (cleanprofs_nl), Netherlands (thanks @BjornWill) (#7681)
- added WasteTrack (3Logix) (wastetrack_net), Australia, starting with Georges River Council NSW (thanks @stickx) (#7714)
- added Upper Lachlan Shire Council (upperlachlan_nsw_gov_au), Australia, with selectable Crookwell recycling routes (thanks @halfbuilthq) (#7770)
- added City of Wodonga (wodonga_vic_gov_au), Australia (#7756)
- added ETRA S.p.A. (etraspa_it), Italy, for San Martino di Lupari (thanks @jan-tdy) (#7721)
- added North East Derbyshire District Council (ne_derbyshire_gov_uk), UK (#7761)
- added Nuneaton and Bedworth Borough Council (nuneatonandbedworth_gov_uk), UK (#7776)
- added Noble Environmental (nobleenviro_com), US (#7775)
- added Cyclad (cyclad_org), Charente-Maritime, France (#7762)
- added i-web (iweb_ch), one generic source for Swiss municipalities running the i-web CMS; municipalities are listed in `doc/regions/iweb_ch.yaml` (#7766)
- added 5 PDF-based sources: Kainbach bei Graz (kainbach_gv_at), Austria; Communauté de Communes de la Plaine de l'Ain (cc_plainedelain_fr), France; Gmina Masłów (maslow_pl) and PGK Koszalin (pgkkoszalin_pl), Poland; KSP Ljutomer (ksp_ljutomer_si), Slovenia; with new shared PDF building blocks such as `PdfMonthRows` (#7769)
- added Consorzio Area Vasta Medio Novarese (consorziomedionovarese_it), Italy, covering 55 municipality and zone calendars, with a new shared `PdfMonthBlocks` preprocessor (#7771)
- added Westmorland and Furness Council ICS configuration (westmorlandandfurness_gov_uk), UK, replacing the dead Barrow and South Lakeland ICS docs; existing ICS entries are unaffected (#7743)
- added Odense Renovation iCal configuration (odense_renovation_dk), Denmark, since the JSON API behind odenserenovation_dk now requires a reCAPTCHA token (#7730)
- added Intradel (province of Liège) community ICS calendars (intradel_be), Belgium (#7759)
- added RWM (Sittard-Geleen, Beek, Stein) to hvcgroep_nl, Netherlands (#7768)
- added Capannori (Ascit) to junker_app, Italy (#7751)
- added Matzendorf-Hölles to citiesapps_com, Austria (#7720)
- added East Ayrshire Council to recollect_net, UK (#7738)
- added Nidau to localcities_ch, and Frederick County and Palm Beach County to recyclecoach_com, as listed supported regions (#7753)
- added Pointe-Claire's official ICS calendar URLs, Canada (thanks @skruje) (#7713)
- added the `multifamily` property type (blocks of flats) to rybnik_pl, with a new `street` argument (#7765)
- listed Nagykovácsi for deponia_hu and Boulder for Western Disposal so they can be found (#7767)

### Fixed Sources

- fixed doncaster_gov_uk: use the council's new bin lookup (thanks @developerjillur) (port of #7715) (#7734)
- fixed rfd_no: fall back to the rfd.no schedule page when the API returns no days (thanks @JakobVinje) (port of #7717) (#7729)
- fixed rfd_no: accept the postcode/post-place spelling of addresses (port of #7727) (#7733)
- fixed folkestone_hythe_gov_uk: read collections from the new `api_collections.php` endpoint (port of #7707) (#7710)
- fixed teignbridge_gov_uk: use the new bin collection endpoint (port of #7726) (#7732)
- fixed rctcbc_gov_uk: use the new collection-day page URL (port of #7735) (#7737)
- fixed adur_worthing_gov_uk: parse the new multi-date "Next collection dates" layout and add Food waste (port of #7728) (#7731)
- fixed smiecioplan_pl: include green waste and ash types in the ICS export (port of #7708) (#7709)
- fixed renoweb_dk: include shared containers so apartment and estate addresses get dates (#7746)
- fixed recyclecoach_com: reject unsupported placeholder cities on multi-match (port of #7740) (#7744)
- fixed recyclecoach_com: raise a clear error when an address has no service zone (port of #7754) (#7755)
- fixed eaw_wastebox_gemos_de: refresh the test links for the 2026 tour plan, add the Landkreis Mansfeld-Südharz region and rewrite the howto (#7749)
- fixed eastdunbarton_gov_uk, rbwm_gov_uk and runnymede_gov_uk: avoid complex selectors inside `:has()`, which soupsieve 3.0 rejects (#7741)
- fixed the shared PDF sources: `yearly_links` patterns without a year group and an unknown `ksp_ljutomer_si` calendar now raise clear errors, and cc_plainedelain_fr accepts file names with no year suffix (#7779)
- fixed the config flow: added common German and Italian field labels to the default translations (#7778)

### Other

- migrated 12 more legacy sources to the BaseSource pipeline, each with recorded cassettes and canonical waste-type labels (breaking for type-based filters, see above):
  - Block 8, 5 sources: east_northamptonshire_gov_uk, binzone_uk, richmond_gov_uk, telge_se, muswellbrook_nsw_gov_au (#7745)
  - Block 9, 4 sources: villesblg_ca, armaghbanbridgecraigavon_gov_uk, muenchenstein_ch, bad_eisenkappel_info (#7747)
  - derby_gov_uk (#7739)
  - awb_bir_de, with a new shared `JsVarParser` (#7748)
  - sica_lu, with record-time cassette trimming for large responses (#7760)
- recorded cassettes for stadt_kerpen_de (#7752)
- fixed the README listing rh_entsorgung_de, stadt_kerpen_de, nsr_se and magdeburg_de twice (#7763, #7764)

## [3.0.0-beta.6] - 2026-10-06

This is a pre-release (beta) that adds about 190 more legacy sources migrated to the BaseSource pipeline since beta.5, bringing roughly 70% of all sources (about 713 of 1009) onto it. If you tried an earlier beta, please update and let us know what breaks; if you haven't yet, opt in via HACS' "show beta versions" toggle and report anything you hit on #6561. Stable installs are unaffected until 3.0.0 ships.

**Breaking changes: please read before updating.**

- **Waste-type labels have changed for every migrated source** (all sources listed under "Other" below, plus those migrated in the betas). Labels are now the canonical, localised waste-type names instead of the provider's own strings. Check any automation, template, customisation or card that compares an exact label string.
- `gotland_se`: the `uprn` parameter is now `building_id`. YAML configs must switch the key; existing UI entries need to be reconfigured (#7619).
- `mamirolle_info`: the dummy `_` parameter is gone, and `cheshire_east_gov_uk`: the `verify` parameter is gone; configs that still pass them may fail (#7650, #7670).
- `affaldonline_dk` now uses a city, street and house-number cascade in the config flow (the house-number parameter is still called `values`); see the entry below (#7519).

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@alaneurich, @barrelcollector, @chmsant, @developerjillur, @fanfounet, @kamaradclimber, @MissStabby, @oneandonlydean, @rbiddulph and @tkgalk. 🎉
Thanks as well to our returning contributors (@AtomBrake, @bbr111, @dmkjr, @shaguarger, @superrob) for the fixes, sources and migrations below.

### Deprecated

- deprecated byron_nsw_gov_au in favour of the shared recyclecoach_com source (`project_id: 592`, `district_id: BYSC`); the old source keeps working, logs a one-time warning, and is tracked in `DEPRECATIONS.md` (#7669)

### Added Sources

- added Three Rivers District Council (threerivers_gov_uk), UK (#7644)
- added Miami-Dade County (miamidade_gov), US, ported to the pipeline from the original contribution (thanks @barrelcollector) (#7646)
- added Hanahan, SC (cityofhanahan_com), US (thanks @dmkjr) (#7638)
- added Kostak (kostak_si), Krško, Slovenia (#7666)
- added Trafford Council (trafford_gov_uk), UK, with a new reusable PDF layout parser (thanks @rbiddulph) (#7676)
- added Chartres Métropole (chartres_metropole_fr), France (thanks @kamaradclimber) (#7684)
- added La Rochelle agglomeration (larochelle_fr), France (thanks @fanfounet) (#7677)
- added Kurstadt Bad Orb (stadt_bad_orb_de), Germany (thanks @alaneurich) (#7700)
- added Lincoln, CA (lincoln_ca_us), US (thanks @chmsant) (#7691)
- added CA Sophia Antipolis (CASA) to publidata_fr, France (#7622)
- added Sigtuna (Sivab) to avfallsapp_se, Sweden (#7649)
- added 11 more providers to avfallsapp_se: Åtvidaberg, Borås, Finspång, Håbo, Kil, Kinda, Knivsta, Kungsbacka, Vallentuna, Dala Vatten och Avfall and Vafab Miljö (#7655)
- added Byron Shire Council to recyclecoach_com, Australia (#7669)
- added the waste types Metal, Plastic and Food and drink cartons, with translations (thanks @superrob) (#7604)
- finalized the Dutch (`nl`) translations (thanks @shaguarger) (#7633)

### Fixed Sources

- fixed gotland_se: renamed the `uprn` parameter to `building_id` so the config flow no longer shows the UK UPRN help text (breaking: see above) (#7619)
- fixed app_abfallplus_de: look for the house number in every street entry of that name (thanks @developerjillur) (port of #7686) (#7688)
- fixed delight_system_com: resolve areas level by level on multi-level area lists (thanks @developerjillur) (port of #7692) (#7704)
- fixed glasgow_gov_uk: fetch two future months of collections (thanks @tkgalk) (port of #7701) (#7703)
- fixed avfallsapp_se: correct the API host for Sigtuna (thanks @MissStabby) (port of #7694) (#7699)
- fixed rotorua_lakes_council_nz: read the new FOGO schedule from layer 160 (thanks @oneandonlydean) (#7639)
- fixed lismore_city_nsw_gov_au: use the council's WhatBinDay website widget instead of the app API, which returned the wrong days for every address (#7625)
- fixed abfall_io_graphql: parse the comma-separated `wasteTypes` string sent by the UI (port of #7653) (#7654)
- fixed ab_peine_de: make `strasse` optional again so `ort` alone works (#7665)
- fixed iapp_itouchvision_com: skip rows with an unparsable date instead of failing the whole fetch (port of #7636) (#7637)
- fixed waste-type labels left unresolved for 9 pipeline sources (awn_de, regioentsorgung_de, frankenberg_de, rh_entsorgung_de, data_bs_ch, muellmax_de, ecoharmonogram_pl, awg_wuppertal_de, app_abfallplus_de), added German label aliases, and fixed nuernberger_land_de to emit one hazardous-waste event per Giftmobil stop (#7668)
- fixed the config flow: supply the `{url_*}` placeholders for pipeline sources, so help texts (for example the UPRN hint on 134 UK sources) render in the Home Assistant frontend (thanks @AtomBrake) (#7614)

### Other

- migrated 193 more legacy sources to the BaseSource pipeline, each with recorded cassettes and canonical waste-type labels (breaking for type-based filters, see above):
  - 16 simple sources: ambervalley_gov_uk, wsz_moosburg_at, glor_no, sysav_se, minrenovasjon_no, myutility_winnipeg_ca, repentigny_ca, vasyd_se, bury_gov_uk, thanet_gov_uk, greater_cambridge_waste_org, basildon_gov_uk, dundeecity_gov_uk, recycleapp_be, siunet_it, prezero_bielsko_pl (#7632)
  - 2 SOAP round-calendar sources on a new shared WebAspxCollections platform: midulstercouncil_org, midandeastantrim_gov_uk; their dates were one day early and are now correct (#7647)
  - 14 sources, including a new shared Environz platform for dunedin_govt_nz and codc_govt_nz (#7650)
  - 10 sources: carmarthenshire_gov_wales, murray_wa_gov_au, moray_gov_uk, westsuffolk_gov_uk, west_lindsey_gov_uk, horsham_gov_uk, circulus_nl, renfrewshire_gov_uk, haringey_gov_uk, basingstoke_gov_uk (#7656)
  - 20 sources (#7663), 18 sources including the new shared TribeEvents, IWebRegular and FccEnvironment platforms (#7667), 19 sources (#7669), 15 sources (#7670), 16 sources (#7671)
  - ahe_de (#7672), monheim_de (#7673), and 5 German sources: heimat_info_de, ajl_mbh_de, zvo_com, geilenkirchen_de, muellmann_app_de (#7674)
  - 30 sources in one batch (#7687) and 5 more: koma_pl, him_as, gojer_at, asm_pv_it, muellabfuhr_de (#7689)
  - 10 sources: gargzdusvara_eu, westlancs_gov_uk, frwa_com_au, lodz_pl, hassleholm_miljo_se, ashfield_gov_uk, dacorum_gov_uk, avfallsor_no, was_wolfsburg_de, oslokommune_no (#7696)
  - roundlookup_uk and its deprecated wrapper wychavon_gov_uk, on a new shared RoundLookup platform; the runtime deprecation warning of wychavon_gov_uk is gone (#7698)
  - 9 sources: hra_no, fev_se, inverclyde_gov_uk, cairns_qld_gov_au, isontinambiente_it, maur_ch, straatbeeld_online, kopavogur_is, oadby_wigston_gov_uk (#7702)
- reworked affaldonline_dk on the BaseSource pipeline with a shared AffaldOnlineDk service and a city, street, house-number cascade; collections keep the provider's per-bin naming, with an optional `split_bins` (thanks @superrob) (#7519)
- changed gemeinde24_at and cmcitymedia_de to use `cascading_select` in the config flow; config keys are unchanged (#7626, #7627)
- removed Pillow from the manifest requirements, since Home Assistant provides it (#7664)
- docs: new sources must use the BaseSource pipeline (#7642)
- chore: devcontainer Node.js update and quoting fixes in the Claude agent descriptions (#7630, #7631)

## [3.0.0-beta.5] - 2026-09-27

This is the biggest BaseSource/pipeline batch yet: 25 PRs migrate roughly 235 more legacy sources, and the project has now crossed the halfway mark — 514 of 1000 sources (51.4%) run on the pipeline. If you tried an earlier beta, please update and let us know what breaks; if you haven't yet, opt in via HACS' "show beta versions" toggle and report anything you hit on #6561. This is still an opt-in pre-release; stable installs are unaffected until 3.0.0 ships. **Every migration below changes that source's waste-type labels to the canonical, localised names** — check any automation, template or customisation that matches an exact label string.

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@dominikhellweg, @muditguptacode and @tayuki. 🎉
Thanks as well to our returning contributors (@AtomBrake, @bbr111, @costajohnt, @crazyboy89, @figpom-solutions, @giertzd, @micvppl, @stalar, @superrob) for the fixes, sources and migrations below.

### Added Sources

- added AKSD Debrecen (aksd_hu), Hungary (#7501)
- added Treviglio (BG) to municipium_it, Italy (#7508)
- added Gemeinde Flirsch, Tyrol (flirsch_gv_at), Austria (#7532)
- added Phoenix, AZ trash and recycling (phoenix_gov), US (#7539)
- added HRA (Hadeland og Ringerike Avfallsselskap) (hra_no), Norway (#7546)
- added Palmerston North City Council (pncc_govt_nz), NZ, on the OpenCities/MyArea platform (#7547)
- added Bad Nauheim to the Mein-Abfallkalender.online ICS regions (#7553)
- added Merthyr Tydfil County Borough Council (merthyr_gov_uk), UK (#7554)
- added Fort Lauderdale, FL (fort_lauderdale_fl_us), US (#7558)
- added ReCollect (recollect_net), any municipality on the ReCollect/Routeware JSON events API, plus shared service/ReCollect.py (thanks @muditguptacode) (#7537)
- added Landkreis Südwestpfalz (suedwestpfalz_de), Germany, on the Athos servlet platform (#7565)
- added Osaka City (city_osaka_lg_jp), Japan — the first Japanese source (thanks @tayuki) (#7589)
- added Gemeinde Hiddenhausen ICS source, Germany (thanks @dominikhellweg) (#7603)
- added Danish (`da`) to the translation generation pipeline (thanks @superrob) (#7549)
- added Danderyds kommun to edpevent_se, SE (thanks @stalar) (port of #7566) (#7578)
- added an address cascade (city, district, street, house number) to the abfall_io_graphql config flow, replacing the free-text house-number field (thanks @costajohnt) (#7498)

### Fixed Sources

- fixed stadt_kerpen_de: empty street dropdown, add missing f_id_bezirk cascade level (#7499)
- fixed lacity_gov: apply LASAN one-day holiday collection delays (#7506)
- fixed coventry_gov_uk: use the new Find my bin day service (UPRN) (#7507)
- fixed ALBA Berlin: move from abfall_io to abfall_io_graphql after the legacy key started returning 401 (#7512)
- fixed AWG Calw: move from abfall_io to abfall_io_graphql after the legacy key started returning an empty form (#7513)
- fixed abfall_io: migrate 6 providers to their v3 GraphQL keys and drop 7 dead legacy registry entries that already returned 401 (#7514)
- fixed abfall_io: drop the form's placeholder option ("Bitte auswählen...") from list_choices (#7522)
- fixed bir_no: address lookup for addresses with a house letter (thanks @giertzd) (port of #7523) (#7524)
- fixed data_umweltprofis_at: rebuild on the provider's new web module, ship cassettes (#7525)
- fixed toronto_ca: import Collection through the package factory instead of the raw class, which raised a TypeError on every fetch (#7526)
- fixed awg_wuppertal_de: handle streets with multiple waste calendars (#7527)
- fixed publidata_fr: guard against null waste types and fall back to per-hit grouping when no "single"-sectorization hit exists (#7530)
- fixed publidata_fr: restore test coverage for Métropole Européenne de Lille (MEL) (port of #7529) (#7531)
- fixed renoweb_dk: use RenoWeb's public app API instead of the MitID-gated legacy endpoint (#7538)
- fixed abfalltransport_li: adapt to the new EZV website (ezv.li) (#7544)
- fixed waste_types: classify 'Laubsäcke' / 'Abfuhr Laubsäcke' as garden waste (#7545)
- fixed ecoharmonogram_pl: add optional region parameter to disambiguate streets shared across collection areas (thanks @micvppl) (port of #7550) (#7551)
- fixed innerwest_nsw_gov_au: exact street matching (port of #7560) (#7561)
- fixed hedemora_energi_se: map Papper, Plast and Restavfall icons instead of falling back to the default (thanks @crazyboy89) (port of #7568) (#7569)
- fixed abfall_io: resolve AVR Kommunal (Rhein-Neckar-Kreis) waste types instead of leaving them unresolved (#7572)
- fixed publidata_fr: exclude every day of bare closure ranges (thanks @figpom-solutions) (port of #7580) (#7581)
- fixed nemaffaldsservice_kk_dk: map Tekstil to TEXTILES instead of generic recycling (#7607)

### Other

- migrated the OpenCities/MyArea platform and its 36 council sources to BaseSource (#7548)
- migrated 10 ICS-service sources to BaseSource: aarberg_ch, bern_ch, clackmannanshire_gov_uk, deafvalapp_nl, gronau_de, hasselroth_de, kriftel_de, millvalleyrefuse_com, sperrmuell_erlensee_de, team_orange_de (#7552)
- migrated buergerportal_de (c-trace Bürgerportal, 5 operators: cochem_zell, alb_donau, biedenkopf, bedburg, klevestadt) to BaseSource (#7570)
- migrated 6 tier-0 legacy platforms to BaseSource: tonnenticker_pro_de, mils_tirol_at, kempsey_nsw_gov_au, mount_alexander_vic_gov_au, portphillip_vic_gov_au, meinawb_de (#7575)
- migrated the EDP Future SimpleWastePickup platform and 10 Swedish sources to BaseSource: edpevent_se, gotland_se, juneavfall_se, kungalv_se, lund_se, molndal_se, partille_se, ssam_se, uppsalavatten_se, vivab_se (#7576)
- migrated exeter_gov_uk to the BaseSource pipeline, carrying over the WAF-block and misaligned-bin-dates fix (thanks @AtomBrake) (port of #7574) (#7577)
- migrated the AchieveForms (UK) platform and 12 council sources to BaseSource: angus_gov_uk, coventry_gov_uk, dudley_gov_uk, eastherts_gov_uk, eastsuffolk_gov_uk, hartlepool_gov_uk, maidstone_gov_uk, midlothian_gov_uk, milton_keynes_gov_uk, pkc_gov_uk, rochdale_gov_uk, torridge_gov_uk (#7579)
- migrated 12 ArcGIS sources to BaseSource: cardinia_vic_gov_au, charleston_sc_gov, charlestoncounty_org, cityofparramatta_nsw_gov_au, kansas_city_mo_us, marysville_wa_us, moretonbay_qld_gov_au, north_ayrshire_gov_uk, prince_georges_county_md_us, taupodc_govt_nz, teatreegully_sa_gov_au, wingecarribee_nsw_gov_au (#7582)
- migrated the remaining 3 AchieveForms (UK) sources to BaseSource: gloucester_gov_uk, reigatebanstead_gov_uk, tower_hamlets_gov_uk (#7583)
- migrated the remaining 2 ArcGIS sources to BaseSource: rotorua_lakes_council_nz, timra_se (#7584)
- migrated the waste-info.com.au (Impact Apps) platform and 9 council sources to BaseSource: brisbane_qld_gov_au, canadabay_nsw_gov_au, cumberland_nsw_gov_au, hobsonsbay_vic_gov_au, innerwest_nsw_gov_au, maribyrnong_vic_gov_au, portstephens_nsw_gov_au, redland_qld_gov_au, wollongongwaste_com_au (#7587)
- migrated 7 legacy sources to BaseSource: esch_lu, mansfield_gov_uk, harlow_gov_uk, phoenix_gov, belmont_wa_gov_au, stirling_gov_uk, blackburn_gov_uk (#7588)
- migrated the North Yorkshire bin calendar platform and its 7 former-district sources to BaseSource: northyorks_craven_gov_uk, northyorks_hambleton_gov_uk, northyorks_harrogate_gov_uk, northyorks_ryedale_gov_uk, northyorks_scarborough_gov_uk, northyorks_selby_gov_uk, richmondshire_gov_uk (#7590)
- migrated the Bartec Public Dashboard platform and 6 sources to BaseSource: bedford_gov_uk, durham_gov_uk, highpeak_gov_uk, scotborders_gov_uk, southlanarkshire_gov_uk, staffsmoorlands_gov_uk (#7591)
- migrated nerdbridge_de (Landkreis Northeim, 191 towns) to BaseSource, moving its town registry to doc/regions/nerdbridge_de.yaml (#7593)
- migrated the Jadu XFP form platform and 6 UK council sources to BaseSource: broxbourne_gov_uk, chorley_gov_uk, oxford_gov_uk, southribble_gov_uk, tmbc_gov_uk, welhat_gov_uk (#7594)
- migrated the SISMS/BLISKO platform (sims_pl, 110 Polish gminas) to BaseSource (#7596)
- migrated the 3C waste calendar and i-web /abfalldaten platforms and 5 sources to BaseSource: alchenstorf_ch, cambridge_gov_uk, huntingdonshire_gov_uk, lindau_ch, scambs_gov_uk (#7598)
- migrated 10 single-request UK JSON sources to BaseSource: camden_gov_uk, ealing_gov_uk, erewash_gov_uk, harrow_gov_uk, hart_gov_uk, hull_gov_uk, lbbd_gov_uk, nottingham_city_gov_uk, southglos_gov_uk, westnorthants_gov_uk (#7599)
- migrated 13 single-request JSON sources to BaseSource: betzdorf_lu, chiemgau_recycling_lk_rosenheim, ead_darmstadt_de, gmina_miekinia_pl, hcc_govt_nz, hudiksvall_se, lsr_nu, nyc_gov, renosyd_dk, simbio_si, srvatervinning_se, stadtwerke_roesrath_de, townsville_qld_gov_au (#7600)
- migrated the LocalGov Drupal waste collection platform and 11 UK sources to BaseSource: centralbedfordshire_gov_uk, cumberland_gov_uk, dartford_gov_uk, eastdunbarton_gov_uk, eastleigh_gov_uk, liverpool_gov_uk, newcastle_staffs_gov_uk, rbwm_gov_uk, runnymede_gov_uk, wirral_gov_uk, wyre_gov_uk (#7605)
- migrated 17 single-page UK HTML sources to BaseSource: barnet_gov_uk, bridgend_gov_uk, cherwell_gov_uk, darlington_gov_uk, flintshire_gov_uk, gwynedd_gov_uk, lichfielddc_gov_uk, maldon_gov_uk, melton_gov_uk, nelincs_gov_uk, north_kesteven_org_uk, salford_gov_uk, shropshire_gov_uk, southwark_gov_uk, stoke_gov_uk, swindon_gov_uk, warwickdc_gov_uk (#7606)
- migrated 16 single-request JSON sources to BaseSource: ballarat_vic_gov_au, havering_gov_uk, heinz_entsorgung_de, innherredrenovasjon_no, mitchellshire_vic_gov_au, mosman_nsw_gov_au, northlincs_gov_uk, okrab_se, ozoostrava_cz, pgh_st, rushmoor_gov_uk, sheffield_gov_uk, stalbans_gov_uk, tewkesbury_gov_uk, wealden_gov_uk, york_gov_uk (#7608)
- migrated 11 single-page HTML sources to BaseSource: conwy_gov_uk, hausmannstaetten_gv_at, northlanarkshire_gov_uk, nsomerset_gov_uk, nwleics_gov_uk, predmerice_nad_labem_cz, sandiego_gov, sandnes_no, sstaffs_gov_uk, stavanger_no, wakefield_gov_uk (#7610)
- migrated 18 small JSON sources to BaseSource: act_gov_au, biffaleicester_co_uk, bracknell_forest_gov_uk, canning_wa_gov_au, denbighshire_gov_uk, eastriding_gov_uk, fosenrenovasjon_no, guildford_gov_uk, gyhg_hu, info_collectes_ca, mzvhegau_de, northnorthants_gov_uk, rambo_se, rd4_nl, remidt_no, renhallningen_kristianstad_se, warrington_gov_uk, wollondilly_nsw_gov_au (#7611)
- shipped cassettes and declared WASTE_TYPES for awn_de, regioentsorgung_de, bielefeld_de, stadt_bamberg_de, erlangen_hoechstadt_de and nuernberger_land_de, and recorded fredrikstad_no's cassette, closing out the remaining #6935/#7051 test-coverage backlog (#7505, #7515, #7516, #7517, #7518)
- declared HTTP lookups instead of hand-rolling them in 24 already-migrated sources, closing out the #7139 architecture-compliance backlog (#7601)
- fixed tools/arch_coverage.py to count sources that reach BaseSource via another source (offenbach_de, rh_entsorgung_de, stadt_kerpen_de) as migrated (#7586)
- fixed pipeline doc generation to keep a hand-written service-section instead of overwriting it when a source becomes a BaseSource (#7585)
- sped up release-branch CI: a separate lint job, slowest-test reporting, and a single-pass WASTE_TYPES check during cassette replay (#7562)
- made update_docu_links independent of the working directory (#7500)
- added the missing cascade_confirm translation key for Slovenian (sl) and covered it in the language-completeness tests (#7503)
- cleaned up .codespellignore, removing entries that no longer suppressed any finding (#7573)

## [3.0.0-beta.4] - 2026-09-21

This is another call for testers of the BaseSource/pipeline rewrite: if you tried an earlier beta, please update and let us know what breaks; if you haven't yet, opt in via HACS' "show beta versions" toggle and report anything you hit on #6561. This is still an opt-in pre-release; stable installs are unaffected until 3.0.0 ships.

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@bineyamtsegaye1-cyber, @gvasilakiss, @ppslim and @smoki3. 🎉
Thanks as well to our returning contributors (@kjanas, @Darkslayer3324j, @klsx0, @trvrnrth, @costajohnt) for the fixes, sources and features below.

### Added Sources

- added TrashDayNow (trashdaynow_com), US/CA, via the generic ICS source (thanks @bineyamtsegaye1-cyber) (#7479)
- added Slovenian (`sl`) to the translation generation pipeline (thanks @costajohnt) (#7455)
- added 3 default cities to publidata_fr (thanks @klsx0) (#7487)
- added a language-neutral "Overview sensors" default set (next collection, days until collection, last update) and a choice of which default sensor sets to create, in the config flow and options flow; every sensor with an upcoming collection now always exposes `daysTo`, `date` and `next_types` attributes next to `color` (#7484, #7496)
- added a `color` attribute on schedule sensors, plus `value.color` in value templates, so cards can follow the waste color (#7485)
- added an "original provider labels" list to the config-flow and options-flow customize selection, so labels carried via `carry_raw_label` can be aliased or hidden (#7477)
- added a one-level-per-view config flow for `cascading_select` sources, so each dropdown is populated from the previous choice instead of free-text boxes; kiedysmieci_info and abfall_neunkirchen_siegerland_de now use it (thanks @kjanas) (#7448, #7495)

### Fixed Sources

- fixed awb_emsland_de: show collections across multiple years (#7463)
- fixed adur_worthing_gov_uk: variable reuse broke the legacy collector when the loop ran more than once (thanks @ppslim) (#7472)
- fixed kiedysmieci_info: keep the HTTP status when the response envelope reports a failure (thanks @kjanas) (#7494)
- fixed umweltverbaende_at: scope Korneuburg's ICS list to the requested municipality and support the GVA Mödling calendar (port of #7436, #7478) (#7481)
- fixed lindau_ch: read plain date/name fields now that the `*-sort` fields are obfuscated (thanks @Darkslayer3324j) (port of #7469) (#7481)
- fixed sjobo_se: read the day from its own div when the cell carries a week label (thanks @Darkslayer3324j) (port of #7468) (#7481)
- fixed publidata_fr: merge schedules per garbage type instead of overwriting them (thanks @klsx0) (port of #7465) (#7481)
- fixed cidiu_it: read schedules from the Junker app now that `cidiu-processer.php` is gone (thanks @Darkslayer3324j) (port of #7471) (#7482)
- fixed sunderland_gov_uk: updated form scraper (thanks @gvasilakiss) (port of #7466; not live-verified, the site returned 403 to the porter) (#7483)

### Other

- migrated bathnes_gov_uk (Bath and North East Somerset) to the BaseSource pipeline, adding a shared `SplitByFields` preprocessor (thanks @trvrnrth) (#7474). As a pipeline migration, its waste-type labels are now the canonical, localised ones; check any filters or templates that match an exact label.
- fixed the config flow to reuse existing unique IDs on reconfigure instead of creating new ones (thanks @smoki3) (#7462)
- docs: documented the sensor color attribute (card-mod example), the default sensors, and the `si`/`sl` country versus language namespaces; pinned `LANGUAGES` to `SUPPORTED_LANGUAGES` in a test (#7486, #7475)

## [3.0.0-beta.3] - 2026-09-16

This is a renewed call for testers of the BaseSource/pipeline rewrite: if you tried beta.1 or beta.2, please update and let us know what breaks; if you haven't yet, now's a good time to opt in via HACS' "show beta versions" toggle. We're aiming to ship at least one 3.0.0 beta per week from here on, so expect frequent, small updates rather than one big drop. Two things we could really use a hand with: migrating more of the existing legacy sources over to the new BaseSource architecture, and triaging/working through the open issues on this pre-release track. Thanks for testing!

### Other

- fixed CI: extend the `Update Documentation` workflow to run on `release/**` branches and add `workflow_dispatch`, so `sources.json` and `source_metadata.json` are regenerated after source merges on the release branch (#7446)

## [3.0.0-beta.2] - 2026-09-16

This is a renewed call for testers of the BaseSource/pipeline rewrite: if you tried beta.1, please update and let us know what breaks; if you haven't yet, now's a good time to opt in via HACS' "show beta versions" toggle. We're aiming to ship at least one 3.0.0 beta per week from here on, so expect frequent, small updates rather than one big drop. Two things we could really use a hand with: migrating more of the existing legacy sources over to the new BaseSource architecture, and triaging/working through the open issues on this pre-release track. Thanks for testing!

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@capreolusaux, @CozyRocket, @Plarkass, @rr62wghzwp-blip and @superrob. 🎉
Thanks as well to our returning contributor @GreenDavidA for the fix below.

### Added Sources

- added Čisto mesto (cistomesto_si), SI (thanks @capreolusaux) (#7430)
- added Stadt Kufstein (stadt_kufstein_at), AT (thanks @CozyRocket) (#7434)
- added Rennes Métropole (metropole_rennes_fr), FR (thanks @Plarkass) (#7427)
- added Gemeinde Ebbs, Tyrol (ebbs_gv_at), AT (thanks @rr62wghzwp-blip) (#7423)
- added Wagga Wagga City Council (wagga_nsw_gov_au), AU (thanks @CozyRocket) (#7418)
- added a `carry_raw_label`/`show_original_label` mechanism to preserve a provider's original waste-type label (e.g. bin-size or rhythm variants collapsed onto one canonical `WasteType`) as the Collection's description instead of discarding it; dedup now keys on the canonical type instead of the displayed label, and both options are configurable via the UI and YAML. Wired into abfall_neunkirchen_siegerland_de and koppl_at (#7426)

### Fixed Sources

- fixed abfall_io: accept `f_abfallarten` from the UI config flow (#7441)
- fixed kiedysmieci_info: moved to the kiedysmieci.info proxy API (#7440)
- fixed eastleigh_gov_uk: refreshed a stale Cloudflare impersonation fingerprint (#7439)
- fixed ipswich_qld_gov_au: skip Google's shared/quota-limited key when a post code is given (#7438)
- fixed affaldonline_dk: rewrote against the provider's new API flow (thanks @superrob) (#7414)

### Other

- added support for recording an expected-exception cassette for pipeline sources, so a source's failure path (e.g. `ArgumentGuard` rejections) can be pinned and replayed offline like a normal fixture (thanks @CozyRocket) (#7431)
- fixed a flaky voluptuous/probatio import-order race in the test suite (thanks @GreenDavidA) (#7415)

## [3.0.0-beta.1] - 2026-09-14

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@danielcompton, @GreenDavidA and @Sanjays2402. 🎉
Thanks as well to our returning contributors (@PrzemyslawKlys, @chrisns, @dmkjr, @alexcroox,
@1mckenna, @RedPandaDoge, @JDickson835, @Sairento-92, @JeyMuller, @sadjad1, @jameswgm87,
@stradaconsulting, @Hyperion5088, @BlythMeister, @rahulp7801, @bglowacki, @EthemKD) for the
fixes and new sources below.

> ⚠️ **Breaking: waste-type labels have changed.** This pre-release promotes the 3.0.0
> migration from alpha to beta. It carries forward alpha.1's breaking change (hard-coded
> waste-type strings replaced by canonical, localised `WasteType` labels) and adds one more:
> `abfallwirtschaft_vechta_de` and `berdorf_lu` now label their clothing round `Textiles`
> (`Altkleider` in German) instead of passing the source text through verbatim or mislabelling
> it `Recycling`. If you filter or template on an exact waste-type string, check it still
> matches. Combined rounds that bundle textiles with electricals or batteries
> (`elmbridge_gov_uk`, `tandridge_gov_uk`, `jointwastesolutions_org`) are unchanged; tracked
> separately in #7030.
>
> This is still an **opt-in pre-release** for HACS "show beta versions" users. Stable installs
> are unaffected until 3.0.0 ships. The legacy `fetch()` contract stays fully supported, so any
> individual source can revert if a problem is found. Please report any label change that
> breaks your setup on #6561.
>
> This release also brings the branch's source coverage in sync with everything added or fixed
> on `master` through v2.32.0–v2.34.1, ported into the pipeline architecture. See those release
> sections below for the full per-source list and original contributor credit; new source PRs
> should now target `release/3.0.0` directly (#7399).

### Removed Sources

- removed dillingen_saar_de: backend decommissioned (`service-dillingen-saar.fbo.de` is dead and serves an unrelated certificate); Dillingen/Saar and the wider Saarland are already covered by `muellmax_de` with `service: Evs` (#7058)

### Added Sources

- `TEXTILES`, a canonical waste type for clothing and textile rounds (`mdi:hanger`), with names and aliases in en, de, fr, it and nl. The legacy icon catalogue has had the concept since #2813 and 23 sources emit a textile label, so the pipeline was dropping a category it already had rather than lacking one. (#7097, #7149)
- added preserved provider display colors on individual collections: a source can pass `color` to `Collection` or configure a transformer with `color_key`, so a provider whose color differs from the canonical waste-type palette (e.g. `ecoharmonogram_pl`) keeps its own color instead of the type default. An explicit YAML `customize.color` still takes precedence. (thanks @PrzemyslawKlys) (#7340)
- added Matamata-Piako District Council (mpdc_govt_nz), NZ (thanks @danielcompton) (#7311)
- added City of Beachwood, OH (beachwood_oh_us), US (thanks @GreenDavidA) (#7276)
- added Charleston, SC (charleston_sc_gov) and Charleston County, SC (charlestoncounty_org), US (thanks @dmkjr) (#7218, #7261)
- added East Hampshire District Council (easthants_gov_uk), UK, including UPRN lookup and separate glass collection (thanks @alexcroox) (#7244, #7258, #7262)
- added Bloomington, IL to RecycleCoach, and removed a dead api-city.recyclecoach.com endpoint from the request fallback chain, US (thanks @1mckenna) (#7175, #7264)
- added City of Greater Shepparton (greatershepparton_com_au), AU (thanks @RedPandaDoge) (#7208, #7265)
- added support for additional waste types to lisburn_castlereagh_gov_uk, UK (thanks @JDickson835) (#7059, #7266)
- added Gmina Bochnia (bochnia_gmina_pl), PL (thanks @Sairento-92) (#7214, #7267)
- added Clisson Sèvre et Maine Agglo (clissonsevremaine_fr), FR (thanks @JeyMuller) (#7128, #7269)
- added Partille kommun (partille_se), SE (thanks @sadjad1) (#7190, #7270)
- plus every other source added on `master` in v2.32.0–v2.34.1 (dozens of new providers across DE, US, AU, CH, PL, FR, UK and more) — ported wholesale into the pipeline architecture; see those release sections below for the full per-provider list and contributor credit (#7089, #7372, #7373, #7401)

### Fixed Sources

- fixed eastdevon_gov_uk: migrated to the shared Cloud9 API client, rebuilt for the pipeline architecture (port of #7151, #7292) (#7376)
- fixed broxtowe_gov_uk: migrated to the shared Firmstep addresslookup flow, rebuilt for the pipeline architecture (port of #7211) (#7377)
- fixed ipswich_qld_gov_au: migrated to the shared WhatBinDay API, rebuilt for the pipeline architecture (port of #7185, #7226) (#7378)
- fixed bsr_de: added HOWTO instructions for finding the schedule_id (#7379)
- fixed moonee_valley_vic_gov_au: updated a dead link in HOWTO (#7380)
- fixed plymouth_gov_uk: rebuilt against new AchieveForms lookup chain (#7381)
- fixed rir_no: retry on transient empty responses from RIR's endpoint (#7382)
- fixed landkreis_helmstedt_de: skip council splash page (thanks @rahulp7801) (#7405)
- fixed gmina_sroda_slaska_pl: separate COM-D dwelling-type schedules (thanks @bglowacki) (#7410)
- fixed muellmax_de: detect and clearly report site's 24h rate limit (#7392, #7402)
- fixed integer config parameters: coerce the NumberSelector's float output to `int` before source construction (thanks @Sanjays2402) (#7000)
- fixed riskommunal: read the waste calendar, and make an unresolved label loud instead of silent (#7145)
- fixed westlothian_gov_uk: expand a date-only RRULE UNTIL to a floating date-time (#7048)
- fixed sjshire_wa_gov_au: migrated to t1cloud IntraMaps session flow (#7050)
- fixed ics: tolerate broken CREATED/LAST-MODIFIED timestamps (#7049)
- fixed ics: preserve event-local collection dates (thanks @phoenixaus) (#7173, #7356)
- fixed swale_gov_uk: preserve form state during lookup, plus validation fixes and tests (thanks @jameswgm87) (#7129, #7263)
- fixed montreal_ca: seasonal ranges dropping dates and biweekly seasons parsing as weekly; fetch via curl_cffi and add COUNTRY; keep the last date in an Oxford-comma day list; stop expanding a whole year of weekdays over an explicit date list (thanks @stradaconsulting) (#7243, #7255, #7256, #7274, #7268)
- fixed pendle_gov_uk: Opus4 collection request viewport size and query parameters (thanks @Hyperion5088) (#7271, #7273)
- fixed environmentfirst_co_uk: updated URLs to remove 'www' prefix (thanks @BlythMeister) (#7259, #7260)
- plus every other source fix shipped on `master` in v2.32.0–v2.34.1 — ported wholesale into the pipeline architecture; see those release sections below for the full per-source list and contributor credit (#7089, #7372, #7373, #7401)

### Other

- a pipeline source that classifies purely through the shared waste-type vocabulary no longer claims every canonical type. The `ALL_TYPES` fallback behind `WASTE_TYPES` is gone, so such a source declares nothing rather than everything. The list only widens the waste-type dropdown offered during setup, so the sole visible effect is a shorter, more accurate list for `awn_de`, `data_umweltprofis_at`, `erlangen_hoechstadt_de` and `regioentsorgung_de`. Existing sensors are unaffected. (#7028, #6935, #7149, #7150)
- v3 beta-feedback fixes: `WASTE_TYPES` now render in the UI language, per-type customisation applies to pipeline sources, the reconfigure flow reads the class `TITLE`, sensors auto-create only for fetched types, options-flow state resets per flow instead of sharing a class dict, `alternatives()` group members render their own widgets, options-flow sensor-type gathering no longer calls a dead form, `preserved()` labels are deterministic and verbatim, `RAISE_ON_EMPTY` applies to address/UPRN pipeline sources, pipeline `Collection` identity is locale-independent, pipeline membership is decided by base class rather than truthy `PARAMS`, and the new-style source picker no longer duplicates entries (#6893, #6927, #6929, #6947, #6948, #6949, #6950, #6980, #7019, #7020, #7021, #7022, #7027, #7146)
- aligned the minimum supported Home Assistant/Python floor, retried config-entry setup after a transient source fetch failure, and handled BOM-prefixed Ecoharmonogram responses (thanks @PrzemyslawKlys) (#6988, #7017, #7023, #6984)
- refactored woollahra_nsw_gov_au onto the shared OpenCities.py client, no behaviour change intended (thanks @EthemKD) (#7404, #7408)
- finished the v3 architecture cleanup campaign: moved the remaining source-specific retrieval/parsing logic (ArcGIS, IntraMaps, ICS, AchieveForms, Athos, c-trace, hausmuell.info and more) into shared, reusable pipeline components, declared explicit `WASTE_TYPES` for the rest of the pipeline sources, mapped bmv_at and muellmax_de labels to real waste types, and hardened the cassette-based test suite so every `TEST_CASE` is pinned to a recording. No behaviour change intended. (#7093, #7098, #7101, #7103, #7105, #7107, #7108, #7109, #7110, #7111, #7112, #7115, #7116, #7118, #7119, #7121, #7123, #7124, #7125, #7135, #7141, #7143, #6956, #6958, #6977, #6978, #7045, #7047, #7094)
- stabilized the config-flow alternatives-group test across current HA/probatio builds, and cleaned up coordinator timers on shutdown (#7353, #7355)
- test(redbridge_gov_uk): added a food waste TEST_CASE with its cassette (thanks @chrisns) (#7395)
- devcontainer/tooling: matched the CI minimum lane, installed Node for Claude Code, and added a lines-of-Python-per-layer counter (#7090, #7091, #7113, #7092)
- docs: tracked the v3 cleanup campaign brief, and clarified that the ICS yaml key is `regions:` (#7096, #7104, #7120, #7122)

## [3.0.0-alpha.1] - 2026-07-18

> ⚠️ **Breaking: waste-type labels have changed.** This pre-release migrates a large set of
> sources to the new BaseSource pipeline, which replaces each source's hard-coded waste-type
> strings with canonical, localised `WasteType` labels (the displayed label now follows your
> Home Assistant UI language). Automations, templates, dashboard cards and customisations that
> compare the exact waste-type string may need updating.
>
> This is an **opt-in pre-release** for HACS "show beta versions" users. Stable installs are
> unaffected until 3.0.0 ships. The legacy `fetch()` contract stays fully supported, so any
> individual source can revert if a problem is found. Please report any label change that
> breaks your setup on #6561.

### Added

- new BaseSource pipeline architecture: sources compose typed `retrieve → parse → preprocess → transform` steps with canonical `WasteType`s, typed `PARAMS`, `REGIONS`, and runtime response-shape validation (#6562, RFC #6561)

### Changed

- migrated 261 source and shared-platform modules to the pipeline, including the ICS, AbfallIO, Jumomind, Müllmax and Abfallnavi/regio iT platforms (which each cover many more provider listings). Their waste-type labels are now canonical and language-aware. Full list in #6562. (#6562)

## [2.32.0] - 2026-08-02

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@AlexSartori, @AlpenGlowNW, @Artixskillz, @ArzykDev, @AveCaesarAve, @carefulcomputer,
@CpuID, @deal0f49-21, @delight-f, @djcode, @dlinsin, @edo2313, @grapple18,
@jameswgm87, @jtbnz, @Liam-Whiteside, @patrickjmcd, @PrzemyslawKlys, @Smn-hns,
@snowyukitty and @yeaaaaaahh. 🎉
Thanks as well to our returning contributors (@bbr111, @CRZTFR, @framesfree,
@igor-vovk, @Jab2870, @morotsgurka, @Troon) for the fixes and new sources below.

The 3.0.0 architecture pre-release remains under active development on the
`release/3.0.0` branch. Every source fix and addition landing on `master` in this
release will be migrated to the new pipeline format as part of that stream. If
you're able, install the 3.0.0 pre-release through HACS, try it against your own
providers, and let us know what breaks.

### Added Sources

- added Coteau-du-Lac to generic ICS provider list, CA (thanks @grapple18) (#7081)
- added Thannhausen to Geminfo.app ICS provider, AT (thanks @AveCaesarAve) (#7040)
- added S.E.S.A. (sesaeste_it), IT (thanks @AlexSartori) (#6982)
- added garden waste collection to herefordshire_gov_uk, UK (thanks @Jab2870) (#7073)
- added Carleton Place, ON to RecycleCoach EXTRA_INFO, CA (thanks @djcode) (#7062)
- added KVA Thurgau (kvatg_ch) covering 70 Thurgau communities, CH (thanks @Smn-hns) (#6952)
- added sludge (Slam) week-number pickup parsing to edpevent_se, SE (thanks @morotsgurka) (#2355)
- added siunet_it, IT (thanks @edo2313) (#7039)
- added Kansas City, MO (kansas_city_mo_us), US (thanks @patrickjmcd) (#7043)
- added Marktgemeinde Pernitz (pernitz_gv_at), AT (#7037)
- added Nantes Métropole (data_nantesmetropole_fr), FR (#7036)
- added San Giovanni Teatino to Junker APP source, IT (#7035)
- added City of Stamford, CT (stamford_ct_us), US (#7033)
- added Schwarzwald-Baar-Kreis (Königsfeld) to Abfall.IO / AbfallPlus GraphQL source, DE (#7031)
- added millvalleyrefuse_com, US (thanks @Artixskillz) (#7018)
- added Senden to MyMuell (Jumomind) source, DE (#7016)
- added Gemeinde Kirchlengern (kirchlengern_de), DE (#7015)
- added Gronau to regio iT Abfallkalender source, DE (#7014)
- added Gemeinde Rödinghausen to Abfall Export (vCal) ICS provider, DE (#7013)
- added Gemeinde Mils (mils_tirol_at), AT (#7012)
- added Czysty Region (Opole/Silesia region) (czystyregion_pl), PL (#7010)
- added RIR / Romsdalshalvøya Interkommunale Renovasjonsselskap (rir_no), NO (#7009)
- added Landkreis Böblingen to abfall.io GraphQL service map, DE (#7007)
- added Epsom and Ewell Borough Council to iTouchVision source, UK (#7006)
- added West Kelowna, BC to recyclecoach_com source, CA (#7003)
- added AWB Birkenfeld (awb_bir_de), DE (#7001)
- added Landkreis Göttingen to abfall.io GraphQL service map, DE (#6998)
- added City of Raleigh, NC to ReCollect shared platform, US (#6997)
- added Stadtwerke Aschaffenburg to Gipsprojekt ICS platform; removed stale MyMuell listing, DE (#6996)
- added SIAVED (Valenciennes Métropole) to Publidata source, FR (#6995)
- added Gargždų švara (Klaipėda district) (gargzdusvara_eu), LT (#6994)
- added GLØR (glor_no) for Innlandet, NO (#6993)
- added Sud Sainte Baume (Saint-Cyr-sur-Mer) to Publidata source, FR (#6990)
- added Peoria, IL to RecycleCoach EXTRA_INFO, US (#6989)
- added Älvsbyns Energi (alvsbyns_energi_se), SE (#6976)
- added Uddevalla Energi (uddevallaenergi_se), SE (#6974)
- added Irado (irado_nl), NL (#6973)
- added Popůvky (popuvky_cz), CZ (#6972)
- added Kelkheim (Taunus) to generic ICS provider list, DE (#6971)
- added KELL GmbH (Landkreis Leipzig) to abfall.io GraphQL service map, DE (#6969)
- added Wirtschaftsbetriebe Duisburg (WBD) to abfall.io GraphQL source, DE (#6968)
- added Clackmannanshire Council (clackmannanshire_gov_uk), UK (#6967)
- added Montri (montri_fr), FR (#6965)
- added Seuzach (seuzach_ch), CH (#6963)
- added Abfallwirtschaft Altenburger Land to AWIDO service map, DE (#6962)
- added extra cities to RegioEntsorgung source, DE (#6945)
- added Perth and Kinross Council (pkc_gov_uk), UK (#6933)
- added Stadt Kerpen via abfall_io, DE (thanks @dlinsin) (#6930)
- added Le Cotentin (Cherbourg-en-Cotentin) to publidata_fr source, FR (#6928)
- added Gemeinde Kriftel (kriftel_de), DE (#6923)
- added City of Tallahassee (talgov_com), US (#6919)
- added Gemeinde Muttenz (muttenz_ch), CH (#6918)
- added Surf Coast Shire, VIC (surf_coast_vic_gov_au), AU (#6917)
- added Southend-on-Sea City Council (southend_gov_uk), UK (#6916)
- added Fermanagh and Omagh District Council (fermanaghomagh_gov_uk), UK (#6915)
- added Omrin (omrin_nl), NL (thanks @igor-vovk) (#6914)
- added GOAP Poznań (goap_poznan_pl), PL (#6913)
- added East Suffolk Council (eastsuffolk_gov_uk), UK (#6910)
- added De Afvalapp (deafvalapp_nl), NL (#6909)
- added Předměřice nad Labem (predmerice_nad_labem_cz), CZ (thanks @ArzykDev) (#6907)
- added Aarberg (aarberg_ch), CH (#6906)
- added SUIBR (Nidwalden) (suibr_ch), CH (thanks @AlpenGlowNW) (#6905)
- added Gemeinde Hille to generic ICS provider list, DE (#6904)
- added Stadt Tengen to generic ICS provider list, DE (#6903)
- added Haugaland Interkommunale Miljøverk / HIM (him_as), NO (#6902)
- added Gemeinde Neuberg to generic ICS provider list, DE (#6901)
- added City of Port Phillip, VIC (portphillip_vic_gov_au), AU (#6900)
- added Gloucester City Council (gloucester_gov_uk), UK (#6899)
- added Waikato District Council (waikato_district_council_govt_nz), NZ (#6898)
- added Timrå kommun (timra_se), SE (#6894)
- added City of Yarra, VIC (yarracity_vic_gov_au), AU (thanks @yeaaaaaahh) (#6888)
- added Prince George's County, MD (prince_georges_county_md_us), US (#6887)
- generalized isontinambiente_it to cover all Isontina Ambiente municipalities, IT (#6885)
- added CEM Ambiente (cem_ambiente_it), IT (#6884)
- added Viborg (Revas) to Affaldonline source, DK (#6883)

### Fixed Sources

- fixed swale_gov_uk: update form field IDs (thanks @jameswgm87) (#7071)
- fixed sudestavenir_fr: parse mixed green-waste schedules (thanks @snowyukitty) (#7079)
- fixed aucklandcouncil_govt_nz: bypass WAF 406 and fail loudly on empty results (thanks @jtbnz) (#7078)
- fixed esch_lu: request identity encoding to avoid a malformed compressed response (thanks @framesfree) (#7075)
- fixed centralbedfordshire_gov_uk: adapt to the council's new site (thanks @Liam-Whiteside) (#7063)
- fixed kvatg_ch: drop URLs from PARAM_DESCRIPTIONS to avoid config-form placeholders (#7061)
- fixed app_abfallplus_de: stop leaking other municipalities' Giftmobil dates for Landkreis München (#7034)
- fixed north_kesteven_org_uk: use curl_cffi to avoid Cloudflare blocks (#7032)
- fixed abfallnavi_de: don't abort fetch when a street name resolves to multiple split segments (#7011)
- fixed abfall_io: migrate ASG Nordsachsen to v3 GraphQL API (#7005)
- fixed carmarthenshire_gov_wales: handle UPRNs with no collection data (#6992)
- fixed montreal_ca: fall back to Green schedule when the Food message has no weekday (#6991)
- fixed lichfielddc_gov_uk: adapt to new web layout, added weekly food caddy collections (thanks @Troon) (#6986)
- fixed: removed rotherham_gov_uk source (backend no longer provides structured data) (#6966)
- fixed republicservices_com: holiday schedule adjustments (thanks @carefulcomputer) (#6964)
- fixed abfall_io: migrate Entsorgungsbetriebe Essen to v3 GraphQL API (#6961)
- fixed ecoharmonogram_pl: disambiguate single/multi-family schedules for multi-id streets (#6924)
- fixed impactapps_com_au: corrected 7 wrong council website domains (thanks @deal0f49-21) (#6921)
- fixed logan_qld_gov_au: migrated to the OpenCities API (thanks @CpuID) (#6920)
- fixed mijnafvalwijzer_nl: scope date/type lookup to each year's own div (#6912)
- fixed communitywastedisposal_com: honour call-to-schedule flag and week-of-month ordinals (#6911)
- fixed abfallkalender_prezero_network: removed Willich, no longer served by PreZero (#6897)
- fixed sutherlandshire_nsw_gov_au: council replaced its lookup form; now queries the public GIS layer (thanks @CRZTFR) (#6890)

### Other

- config flow: render the sensor and customise selectors as a scrollable list instead of a dropdown overlay (thanks @delight-f) (#6627)
- retry config entry setup after a transient source fetch failure instead of loading sensors as unknown (thanks @PrzemyslawKlys) (#6983)
- CI: test against the minimum and current supported Home Assistant versions (thanks @PrzemyslawKlys) (#6999)
- CI: align validation with the supported Home Assistant version floor (thanks @PrzemyslawKlys) (#6987)
- fixed master CI: update-docs workflow Python version, kvatg_ch translation placeholders (#7060)
- a stale or renamed source argument no longer crashes the whole integration; surfaces a clear setup error instead (#7038)
- added maintainer tooling: agents and skills for cleanup, new-source, release, issue-review and PR-review workflows (#6975)
- refactored 32 AU/NZ councils onto a shared OpenCities.py service client, no behaviour change intended (#6934, #6946, #6951, #6953, #6955, #6957, #6960)
- docs: announced the 3.0.0 architecture pre-release on the README/info preambles (#6892)
- docs: warn that fetch_time/day_switch_time must be quoted in YAML (#6891)

## [2.31.1] - 2026-07-18

### Other

- README/info: announce the 3.0.0 architecture pre-release and how to opt in via HACS "show beta versions" (#6561)

## [2.31.0] - 2026-07-17

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@biggiebytes, @blueciii, @camrun91, @CanadianEngineer, @chris-clearvue, @crazyboy89,
@cycsmail, @FlareLine, @gmenard, @ItsMly, @JeanPascalDC, @m1ckyb, @namtonthat,
@rhubarbgarden, @robtesch and @Wolfieeewolf. 🎉
Thanks as well to our returning contributors (@bbr111, @Coderzz69, @CRZTFR, @danzel,
@jamesonuk, @marcjay, @vchatela) for the fixes and new sources below.

### Added Sources

- added Landkreis Reutlingen (Wannweil) to abfall.io GraphQL source, DE (#6881)
- added Marysville, WA (marysville_wa_us), US (#6879)
- added Mildura Rural City Council (mildura_vic_gov_au), AU (#6875)
- added City of Moreton Bay (moretonbay_qld_gov_au), AU (thanks @CRZTFR) (#6869)
- added Grand Paris Sud Est Avenir / GPSEA (sudestavenir_fr), FR (#6868)
- added Marktgemeinde Kaltenleutgeben (kaltenleutgeben_gv_at), AT (#6855)
- added Illertissen to Knittel Entsorgung ICS platform, DE (#6854)
- added Inverclyde Council (inverclyde_gov_uk), UK (#6851)
- added Stadtwerke Singen (stadtwerke_singen_de), DE (#6850)
- added Gemeinde Hasselroth (hasselroth_de), DE (#6849)
- added City of Apopka, FL to ReCollect shared platform, US (#6846)
- added Cairns Regional Council (cairns_qld_gov_au), AU (#6845)
- added Straatbeeld Online (straatbeeld_online), NL (Gemeente Drimmelen and others) (#6835)
- added Falu Energi & Vatten (fev_se), SE (#6834)
- added Scalea to Junker APP source, IT (#6833)
- added Mid Ulster District Council (midulstercouncil_org), UK (#6831)
- added EcoSzczecin (ecoszczecin_pl), PL (#6830)
- added Homburg (Saarpfalzkreis) to Mein-Abfallkalender.online, DE (#6829)
- added Tandridge District Council (tandridge_gov_uk), UK (#6827)
- added City of Sydney (cityofsydney_nsw_gov_au), AU (#6824)
- added Cassowary Coast Regional Council (cassowarycoast_qld_gov_au), AU (#6823)
- added calendar: expose collection description and location on calendar events (thanks @ItsMly) (#6819)
- added myWasteWatcher / WasteWatcher.NET (mywastewatcher_de), DE (thanks @ItsMly) (#6818)
- added Wingecarribee Shire Council (wingecarribee_nsw_gov_au), AU (thanks @m1ckyb) (#6812)
- added Stadt Bünde to generic ICS provider list, DE (#6811)
- added Coeur d'Yvelines (coeur_yvelines_fr), FR (#6810)
- added Nem Affaldsservice for Københavns Kommune (nemaffaldsservice_kk_dk), DK (#6809)
- added Ciudad de la Costa, Canelones (ciudad_de_la_costa_uy), UY (#6808)
- added Kópavogsbær / Kópavogur (kopavogur_is), IS (thanks @rhubarbgarden) (#6806)
- added Gemeinde Hüllhorst to generic ICS provider list, DE (#6804)
- added Östersunds kommun (ostersund_se), SE (#6794)
- added Bathurst Regional Council (bathurst_nsw_gov_au), AU (thanks @Wolfieeewolf) (#6792)
- added eThekwini Municipality / Durban (durban_gov_za), ZA (thanks @robtesch) (#6791)
- added Abfallwirtschaft Kyffhäuserkreis (abfall_kyffhaeuser_de), DE (#6786)
- added Müllmann-App (muellmann_app_de), DE (Radolfzell, Konstanz and 13 other Bodensee-area municipalities) (#6783)
- added Jacksonville, FL (jacksonville_fl_us), US (thanks @biggiebytes) (#6781)
- added Hedemora Energi (hedemora_energi_se), SE (thanks @crazyboy89) (#6779)
- added RITL / Régie intermunicipale des Trois-Lacs (ritl_ca), CA (thanks @JeanPascalDC) (#6774)
- added New Rochelle, NY to RecycleCoach EXTRA_INFO, US (thanks @gmenard) (#6769)
- added KOMA (koma_pl), PL (thanks @cycsmail) (#6718)

### Fixed Sources

- fixed rd4_nl: add house_number_extension parameter support (#6878)
- fixed hausmuell_info: correctly detect "no match" search responses (#6877)
- fixed wanneroo_wa_gov_au: improve address matching for human-formatted input (thanks @chris-clearvue) (#6873)
- fixed schweinfurt_de: correctly coerce showmobile string values ("False" was always truthy) (#6866)
- fixed abfallnavi_de: match SourceArgumentNotFoundWithSuggestions argument names so the Norderstedt GUI wizard no longer silently fails (#6865)
- fixed okc_gov: fix data source and improve docs (thanks @camrun91) (#6864)
- fixed haringey_gov_uk: replace web-scraping with API calls (thanks @marcjay) (#6862)
- fixed 1coast_com_au: don't fail on collection entries with a blank description (thanks @blueciii) (#6860)
- fixed umweltverbaende_at: scope Baden ICS lookup to municipality, fix Roman-numeral collision (#6858)
- fixed herefordshire_gov_uk: accept UPRN and house name for properties without a number (#6857)
- fixed smiecioplan_pl: add optional building_type param for Gdynia dual-schedule addresses (#6853)
- fixed shellharbourwaste_com_au: bypass Cloudflare block and fix renamed waste-type labels (#6852)
- fixed ardsandnorthdown_gov_uk: migrate to new calendarhtml REST endpoint (#6848)
- fixed logan_qld_gov_au: fall through to fallback API when the primary ArcGIS endpoint errors (#6843)
- fixed montecospa_it: remove note-only and duplicate calendar entries (#6838)
- fixed awigo_de: request all waste types together to work around AWIGO API bug (#6837)
- fixed umweltverbaende_at: skip zones with missing collection dates (#6836)
- fixed moorabool_vic_gov_au: use curl_cffi to bypass Akamai edge block (#6832)
- fixed awido_de: add EBU Ulm (ebu) customer after dedicated ebu_ulm_de source went dark (#6828)
- fixed sutherlandshire_nsw_gov_au: adapt to new services-map address-search widget (#6825)
- fixed staffsmoorlands_gov_uk: follow council migration to Bartec Public Dashboard (#6821)
- fixed maroondah_vic_gov_au: use curl_cffi to bypass Akamai bot protection (thanks @namtonthat) (#6820)
- fixed publidata_fr: add Métropole du Grand Nancy (Laxou) (#6807)
- fixed SiteparkIES: correctly decode street names containing umlauts or "ß" (#6803)
- fixed kingston_vic_gov_au: geocode address instead of using a fixed coordinate (#6801)
- fixed blacktown_nsw_gov_au: use curl_cffi to bypass Akamai bot protection (#6799, #6800)
- fixed waverley_gov_uk: match both `<ul>` and malformed `<u1>` tags in WhitespaceWRP (#6798)
- fixed uk_cloud9_apps: fix HTTP/2 header violation breaking sources on this platform (#6797)
- fixed ryde_nsw_gov_au: use curl_cffi to bypass Akamai 403 on City of Ryde API (#6796)
- fixed burgerportaal_nl: add Gemeente Breda organisation now that BurgerPortaal has activated its data (#6784)
- fixed hcc_govt_nz: API endpoint moved to a new domain (thanks @danzel) (#6771)
- fixed memotri_agglo_pau_fr: replace BunkerWeb PoW with CSRF POST flow and curl_cffi (thanks @vchatela) (#6770)
- fixed birmingham_gov_uk: restore working collection lookup (thanks @jamesonuk) (#6754)
- fixed sunderland_gov_uk: update scraper for new portal (thanks @Coderzz69) (#6735)
- fixed recyclecoach_com: remove invalid prompt=undefined query param that broke zone-ID lookup (thanks @CanadianEngineer) (#6724)

### Other

- added missing hvcgroep_nl (Spaarnelanden) test case for regression coverage (#6847)
- clarified that the static source's weekdays dict supports multiple days for WEEKLY recurrence (#6844)
- fixed typo in the Whitehorse City Council doc header (thanks @FlareLine) (#6814)
- expanded ruff to UP, ISC and RET rule sets; dropped the redundant pyupgrade hook (#6802)
- refactored SepanClient with a /years+token flow and migrated ichisystem_eu onto it (#6795)
- expanded ruff lint scope to source/, enabling bugbear/comprehensions/pie/ruf rules (#6787)
- consolidated SEPAN-platform sources (sepan_remondis_pl, zys_harmonogram_pl, alba_com_pl) into a shared service (#6762)

## [2.30.0] - 2026-07-06

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@Coderzz69, @igor-vovk, @kamilos-dev, @listiges-kaenguru, @lpukatch, @parmymansam,
@rbusquet and @SA7BNT. 🎉
Thanks as well to our returning contributors (@amildenhall, @anuj-dangi, @bbr111,
@danielcolquitt, @marsdeat, @Zaunei) for the fixes and new sources below.

### Deprecated

- deprecated newcastle_gov_uk: community.newcastle.gov.uk bin lookup retired by the council; migrate to the shared ReCollect ICS source (area `NewcastleUponTyneUK`) (#6753)

### Added Sources

- added Aneby Miljö & Vatten (aen_minasidor_se), SE (thanks @SA7BNT) (#6721)
- added Terres Touloises (terrestouloises_com), FR (#6766)
- added Orange County, FL (ocarcims_ocfl_net), US (thanks @rbusquet) (#6760)
- added Westminster City Council (westminster_gov_uk), UK (thanks @parmymansam) (#6744)
- added AWISTA Kommunal GmbH (Düsseldorf) (awista_kommunal_de), DE (thanks @Zaunei) (#6722)
- added Alexandria, VA (alexandria_va_us), US (thanks @lpukatch) (#6720)
- added ALBA Swarzędz (alba_com_pl), PL (thanks @kamilos-dev) (#6736)

### Fixed Sources

- fixed app_abfallplus_de: don't append empty subtitle to waste-type names (#6767)
- fixed braintree_gov_uk: normalise new bin-type labels and restore icon mapping (thanks @amildenhall) (#6765)
- fixed lismore_city_nsw_gov_au: refactored onto shared WhatBinDay service, added metadata and a second test case (thanks @anuj-dangi) (#6759)
- fixed st_helens_gov_uk: make waste-type matching case-insensitive so garden waste isn't silently skipped (thanks @danielcolquitt) (#6764)
- fixed highpeak_gov_uk: update source for new Bartec bin-day portal (#6757)
- fixed burgerportaal_nl: add afvalbeheer organisation, fix address_id typo (thanks @igor-vovk) (#6756)
- fixed westsuffolk_gov_uk: correct year rollover around New Year and update ICON_MAP for new bin labels (thanks @Coderzz69) (#6734)
- fixed hvcgroep_nl: migrate per-municipality icon dicts to canonical Icons enum (#6752)
- fixed hvcgroep_nl: add Sliedrecht to supported organizations (thanks @igor-vovk) (#6748)
- fixed ahk_heidekreis_de: update for changed provider API (thanks @listiges-kaenguru) (#6746)
- fixed awb_oldenburg_de: update for new URL and TYPO3 form flow (#6742)
- fixed ahe_de: rebuilt on abfallplus platform after atino.net shutdown; breaking change: `plz` parameter replaced by `city` (#6741)

### Other

- renamed south_norfolk_and_broadland_gov_uk test cases for clarity (thanks @marsdeat) (#6758)

## [2.29.0] - 2026-06-22

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@adbsmith, @fangedhex, @hrubymar10, @jcarr, @jjsmackay, @KingKemar, @Zaunei and @zenhas. 🎉
Thanks as well to our returning contributors (@bbr111, @j-webb) for the fixes and new sources below.

### Added Sources

- added Hochfelden, CH (Mondstaub ICS platform) (#6711)
- added North West Resource Recovery & Recycling, TAS, AU (nwrrr_com_au) (#6634)
- added Toulouse Métropole (toulouse_metropole_fr), FR (thanks @fangedhex) (#6637)
- added SICTOM du Val de Saône (sictomvds_com), FR (thanks @KingKemar) (#6642)
- added VEVG Vorpommern-Greifswald (vevg_karlsburg_de), DE (#6643)
- added UBZ Umwelt- und Servicebetrieb Zweibrücken, DE (#6659)
- added Mühlenkreis / Kreis Minden-Lübbecke (muehlenkreis_de), DE (#6638)
- added Stadt Vlotho to abfall_export_vcal, DE (#6657)
- added Lysa nad Labem (lysa_nad_labem_cz), CZ (thanks @zenhas) (#6648)
- added kiedyodpady.pl universal source for Polish municipalities (kiedyodpady_pl), PL (#6650)
- added Cotswold District Council (cotswold_gov_uk), UK (#6673)
- added Vogel Disposal Service, US (thanks @jcarr) (#6669)
- added Piberbach (piberbach_ooe_gv_at), AT (#6632)
- added Koppl (koppl_at), AT (#6667)
- added St. Kanzian am Klopeiner See (kanzian_at), AT (#6670)
- added Schärding (schaerding_ooe_gv_at), AT (#6670)
- added Fritzens (fritzens_gv_at), AT (#6672)
- added Ort im Innkreis, AT (#6674)
- added Angern an der March, AT (#6675)
- added Herzogsdorf, AT (#6676)
- added Micheldorf in Oberösterreich (micheldorf_at), AT (#6677)
- added Schlierbach, AT (#6678)
- added Enns (enns_at), AT (#6679)
- added Kronstorf (kronstorf_at), AT (#6680)
- added Felixdorf (felixdorf_gv_at), AT (#6681)
- added Hart bei Graz (hartbeigraz_at), AT (#6682)
- added Baumkirchen (baumkirchen_gv_at), AT (#6683)
- added Jochberg (jochberg_gv_at), AT (#6684)
- added Kirchberg am Wechsel, AT (#6685)
- added Elsbethen (elsbethen_at), AT (#6686)
- added St. Margarethen im Lungau (st_margarethen_salzburg_at), AT (#6687)
- added Puch bei Hallein, AT (#6688)
- added Bürmoos (buermoos_at), AT (#6689)
- added Stadtgemeinde Berndorf (berndorf_gv_at), AT (#6691)
- added Steyr (steyr_at), AT (#6692)
- added Oberndorf bei Schwanenstadt (oberndorf_schwanenstadt_at), AT (#6693)
- added Imst (imst_at), AT (#6695)
- added Sollenau, AT (#6696)
- added Zillingdorf (zillingdorf_at), AT (#6698)
- added Gemeinde Passail, AT (#6699)
- added Torre de' Passeri to Junker APP, IT (#6664)
- added ab_peine_de, gross_gerau_de, ilm_kreis_de, kreis_ploen_de — converted from ICS YAML to full Python sources with street autocomplete (SiteparkIES) (#6638)

### Fixed Sources

- fixed kiedyodpady_pl: add lookahead_days parameter (default 365) (#6714)
- fixed wokingham_gov_uk: update for redesigned council website (#6713)
- fixed muellmax: remove unusable Düsseldorf service (thanks @Zaunei) (#6707)
- fixed api_golemio_cz: handle containers with int or str type (thanks @hrubymar10) (#6704)
- fixed waste_management (wmlink): add retry handling for transient API gateway errors (thanks @adbsmith) (#6705)
- fixed thurrock_gov_uk: A-streets URL, date-range separators, bin-text separators, NBSP in town names, and street-name comma split (#6658)
- fixed app_abfallplus_de: URL-decode HNR IDs before extracting display name (#6662)
- fixed ecoharmonogram_pl: add Wodzisław Śląski via communityId 23 (#6656)
- fixed vivab_se: handle week-based date format for infrequent services (e.g. Slam/septic tank) (#6635)
- fixed mpo_krakow_pl: fix TypeError when API returns dict instead of list (#6633)
- fixed fylde_gov_uk: changed integration parameter (thanks @j-webb) (#6640)
- fixed abfall_neunkirchen_siegerland_de: add Cloudflare bypass, metadata, icon fix (#6636)
- fixed awb_mechernich_de: expand coverage to full Kreis Euskirchen (#6668)
- fixed umweltverbaende_at: remove duplicate PARAM_TRANSLATIONS (#6697)
- fixed gemeinde24_at: add St. Marien (GemeindeID 83) test cases (#6694)
- fixed citiesapps: add Breitenau (AT) to provider list (#6690)
- fixed abfall_neunkirchen_siegerland_de, hilchenbach_de, kwb_goslar_de, landkreis_wittmund_de, lk_mecklenburgische_seenplatte_de, ostprignitz_ruppin_de: harmonised onto SiteparkIES shared service (#6638)

### Other

- feat(ics): add optional impersonate parameter to pass TLS-fingerprinting WAFs (thanks @jjsmackay) (#6646)
- feat(customize): support fnmatch wildcards in the customize type key (#6630)
- migrated lint and format tooling from black/flake8/isort to Ruff (#6639)
- ci: migrate GitHub Actions off the deprecated Node 20 runtime (#6706)
- docs: fix typos in documentation and codespellignore (#6653)

## [2.28.0] - 2026-06-13

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@asdfgasfhsn, @Brookterrace, @Dag0d, @havok2063, @iuginP, @jasonjhofmann, @obynio,
@PersistentDabbler, @phpsystems and @ZeetLex. 🎉
Thanks as well to our returning contributors (@anuj-dangi, @bbr111, @jan-tdy, @lit-af, @marsdeat)
for the fixes and new sources below.

### Added Sources

- added Japan and ~248 municipalities (delight_system_com), JP (thanks @obynio) (#6612)
- added KAW Mainz und Mainz-Bingen AöR (kaw_mainz_bingen_de), DE (thanks @Dag0d) (#6616)
- added Baltimore County, MD, US (thanks @havok2063) (#6595)
- added Selwyn District Council (selwyn_govt_nz), NZ (thanks @asdfgasfhsn) (#6591)
- added RfD (Drammensregionen), NO (thanks @ZeetLex) (#6564)
- added Boston Borough Council (boston_gov_uk), UK (#6594)
- added Repentigny, QC, CA (thanks @lit-af) (#6603)
- added Notre-Dame-du-Bon-Conseil, QC, CA (thanks @lit-af) (#6579)
- added Geovest, IT (thanks @iuginP) (#6582)
- added KOSIT EAST (kositeast_sk), SK (thanks @jan-tdy) (#6555)
- added Liechtenstein Abfalltransport, LI (#6585)
- added Ostprignitz-Ruppin, DE (thanks @anuj-dangi) (#6578)
- added Landkreis Prignitz, DE (thanks @jan-tdy) (#6601)
- added Gemünden (Wohra), DE (thanks @jan-tdy) (#6600)
- added Red Bank, TN, US (thanks @PersistentDabbler) (#6567)

### Fixed Sources

- fixed okc_gov: restore every-other-week recycling via recycle_reference_date (#6621)
- fixed stockport_gov_uk: send browser User-Agent to avoid 403 (thanks @phpsystems) (#6620)
- fixed republicservices_com: weekly recurrence projection ('W' vs 'week') and bulk-waste icon (thanks @jasonjhofmann) (#6617)
- fixed npdc_govt_nz: correct SSL certificate chain (#6613)
- fixed data_montpellier3m_fr: complete TLS chain to fix SSL verification (#6610)
- fixed northumberland_gov_uk: correct table column mapping and add yearless date parsing (#6609)
- fixed northumberland_gov_uk: add required postcode step to fix CSRF flow (#6593)
- fixed preston_gov_uk: require street for UPRN lookup; clarify parameter docs (#6605)
- fixed publidata_fr: add CC Pévèle Carembault to EXTRA_INFO (#6604)
- fixed edpevent_se: remove nodra provider (endpoint now login-protected) (#6592)
- fixed wanneroo_wa_gov_au: handle "Week AFTER NEXT" rhythm and update test cases (#6589)
- fixed gastrikeatervinnare_se: add icons for new plastic, paper and garden bins (#6588)
- fixed south_norfolk_and_broadland_gov_uk: correct SOAP calendar day offset (#6587)
- fixed opendata_bordeauxmetropole_fr: skip records with broken geometry (#6586)
- fixed bracknell_forest_gov_uk: handle null firstDate (thanks @jan-tdy) (#6571)
- fixed bedford_gov_uk: update data parsing (thanks @jan-tdy) (#6566)
- fixed darlington_gov_uk: improve parsing (thanks @Brookterrace) (#6584)

### Deprecated

- deprecated muellmax_de RSAG Rhein-Sieg-Kreis entry in favour of rsag_de (#6614)
- deprecated awb_mainz_bingen_de in favour of kaw_mainz_bingen_de (kept as a compatibility shim) (#6616)

### Other

- fixed config flow: allow editing a sensor value_template after a preset was previously set (#6623)
- added generation of the source-owner mapping (SOURCE_CODEOWNERS) from source module metadata (thanks @bbr111) (#5577)
- added a GitHub Actions workflow for automatic issue assignment (thanks @jan-tdy) (#6565)
- docs: Norfolk councils and Dartford Council, UK (thanks @marsdeat) (#6577)
- docs: Local Government Reorganisation notes for various England, UK sources (thanks @marsdeat) (#6596)

## [2.27.0] - 2026-06-07

A warm welcome and huge thank-you to our **first-time contributors** in this release —
@anuj-dangi, @lurimax-north, @Moulbi, @thenoakes and @zaolin. 🎉
Thanks as well to our returning contributors (@bbr111, @Canis-L-Sapien, @jan-tdy, @smaurer3, @totallydifferent)
for the fixes and improvements below.

### Added Sources

- added SIVOM, FR (thanks @Moulbi) (#6533)
- added Comune.Digital municipalities, IT (#6559)
- added RSAG Rhein-Sieg Abfallwirtschaftsgesellschaft, DE (#6553)
- added New Plymouth District Council, NZ (#6552)
- added City of Abilene, TX, US (#6548)
- added Dienten am Hochkönig, AT (thanks @anuj-dangi) (#6538)
- added Babergh and Mid Suffolk District Councils, UK (#6532)
- added Torbay Council, UK (#6530)
- added AJL Abfallwirtschaftsgesellschaft Jerichower Land mbH, DE (#6529)

### Fixed Sources

- fixed darlington_gov_uk: improve data parsing and accuracy (thanks @bbr111) (#6540)
- fixed colchester_gov_uk: add postcode lookup (thanks @Canis-L-Sapien) (#6514)
- fixed plymouth_gov_uk: fix 403 by updating form URI (thanks @thenoakes) (#6537)
- fixed okc: migrate to new ArcGIS REST API (thanks @totallydifferent) (#6421)
- fixed golden_plains_shire: fix HTTP 403 (thanks @smaurer3) (#6459)
- fixed sector27_de: resolve streets whose distinctive word is not the first token (thanks @zaolin) (#6524)
- fixed bedford_gov_uk: updated API endpoint (thanks @anuj-dangi) (#6525)
- fixed wigan_gov_uk: update data parsing (thanks @lurimax-north) (#6527)
- fixed uk_cloud9_apps: add domain failover for Rugby source SSL hostname mismatch (#6542)
- fixed innerwest_nsw_gov_au: preserve weekday alignment when recurring start_date is in the past (#6544)
- fixed muellapp_com: add Schwechat and 20 other missing Austrian municipalities (#6551)
- fixed awido_de: add Gotha test cases for new OT city naming format (#6550)
- fixed abfall_io_graphql: add Holding Graz (Austria) to service map (#6549)
- fixed abfall_io: add AWG Abfallwirtschaft Landkreis Calw (#6547)
- fixed abfallnavi_de: add Porta Westfalica (#6546)
- fixed tonnenticker_pro_de: casefold for ß/ss city and street matching, fix icon fallback (#6531)
- fixed avfallsapp_se: add Teknik i Väst (Arvika/Eda) provider (#6528)

### Other

- added Dutch (`nl`) to the translation/howto generation pipeline (#6519)
- added `CODE_OF_CONDUCT.md`, `SECURITY.md`, and `PULL_REQUEST_TEMPLATE.md`; moved `CONTRIBUTING.md` to repo root (thanks @jan-tdy) (#6557)

## [2.26.0] - 2026-06-01

A warm welcome and huge thank-you to our **first-time contributors** in this release —
@adbsmith, @ben-willis, @Cikkajes, @danielcolquitt, @frantisektalapka-create, @iSpartak,
@jordanbrock, @Matt-Hadley, @MikevanBreePXL, @nnams and @rafiksheikh. 🎉
Thanks as well to our returning contributors (@Canis-L-Sapien, @CRZTFR, @marsdeat, @oskarannas, @sanis)
for the fixes and new sources below.

### Added Sources

- added Berdorf, LU (thanks @rafiksheikh) (#6503)
- added Waste Management (wm.com), US (thanks @adbsmith) (#6504)
- added Castle Point Borough Council, UK (thanks @nnams) (#6480)
- added London Borough of Hillingdon, UK (thanks @Matt-Hadley) (#6428)
- added Aberdeen City Council, UK (thanks @CRZTFR) (#6433)
- added Gemeente Venray (ICS), NL (thanks @MikevanBreePXL) (#4122)
- added Gruppo Veritas, IT (thanks @Cikkajes) (#6456)
- added Odvoz odpadu (odvoz-odpadu.sk) ICS provider, SK (thanks @frantisektalapka-create) (#6446)
- added Town of Cambridge, WA, AU (thanks @jordanbrock) (#6423)
- added Forest of Dean District Council, UK (#6507)
- added Rochford District Council, UK (#6501)
- added City of Albany, WA, AU (#6511)
- added Stadt Verl, DE (#6509)
- added ZAW-SR (Straubing Stadt und Land), DE (#6512)
- added Monteco Spa (26 municipalities in Puglia), IT (#6510)
- added Monheim am Rhein, DE (#6449)
- added Kungsbacka kommun, SE (#6476)
- added Vatten och Miljöresurs (Bräcke, Berg, Härjedalen), SE (#6475)
- added ZAB Bazenheid (zab_ch), CH (#6445)
- added Fairfield City Council, NSW, AU (#6493)
- added Atlantic Waste Services, GA, US (ReCollect) (#6494)
- added Abfallverband Schwechat to the infeo_at source, AT (#6502)
- added Novara to the junker_app source, IT (#6508)

### Fixed Sources

- fixed camden_gov_uk: migrate to the live getCalendarData API (thanks @ben-willis) (#6498)
- fixed sevenoaks_gov_uk: rewrite to use the live OnCreate API (thanks @iSpartak) (#6429)
- fixed colchester_gov_uk: handle renamed waste types in the calendar feed (thanks @Canis-L-Sapien) (#6467)
- fixed south_norfolk_and_broadland_gov_uk: add food collections and adjust entries (thanks @marsdeat) (#6460)
- fixed st_helens_gov_uk: update collection parsing (thanks @danielcolquitt) (#6424)
- fixed grafikai_svara_lt: send Sec-Fetch-Site header (thanks @sanis) (#6437)
- fixed gotland_se: add 'Fyrfack 1' and 'Fyrfack 2' bin types (thanks @oskarannas) (#6438)
- fixed ecoharmonogram_pl: guard against invalid collection dates (#6500)
- fixed solihull_gov_uk: correct typo in display URL (#6499)
- fixed nerdbridge_de: replace broken ICS entry with a dedicated JSON source (#6497)
- fixed c_trace_de: extend default abfall ID range from 99 to 300 (#6496)
- fixed stadtreinigung_dresden_de: improve UI metadata and error handling (#6495)
- fixed republicservices_com: apply holiday delay to all service types (#6492)
- fixed avfallsor_no: accept addresses entered without a city suffix (#6491)
- fixed newcastle_gov_uk: pick the rescheduled date on bank-holiday substitutions (#6490)
- fixed abfalltermine_forchheim_de: use the HTTPS endpoint directly (#6485)
- fixed jumomind_de: add Glashütten to the mymuell service list (#6484)
- fixed wastenet_org_nz: rewrite for the new WasteNet API (#6483)
- fixed south_norfolk_and_broadland_gov_uk: use the SOAP calendar for South Norfolk addresses (#6478)
- fixed eastcambs_gov_uk: migrate to the new AchieveForms API (#6477)
- fixed kiertokapula_fi: switch to curl_cffi to bypass the Azure WAF (#6474)
- fixed recollect: add Coquitlam, BC (#6473)
- fixed valeofglamorgan_gov_uk: switch to curl_cffi to bypass the WAF (#6471)
- fixed app_abfallplus_de: send client/app_id as HTTP headers (#6469)
- fixed northumberland_gov_uk: switch to curl_cffi to bypass the Barracuda WAF (#6454)
- fixed great_yarmouth_gov_uk: switch to curl_cffi to bypass the Cloudflare WAF (#6453)
- fixed cheltenham_gov_uk: single GET and narrower row selector (#6450)
- fixed swale_gov_uk: switch to curl_cffi to bypass the Cloudflare WAF (#6448)
- fixed opendata_bordeauxmetropole_fr: correct lon/lat coordinate swap (#6447)

### Other Changes

- fixed YAML setup: await the initial fetch before calendar platform setup, so dedicated-calendar configs no longer come up with missing entities (#6470)
- bumped icalevents minimum to >=0.2.1 to resolve the icalendar v6 `windows_to_olson` import error (#6486)
- fixed the ICS service: switch to curl_cffi to handle stricter Python 3.14 SSL validation (#6444)
- fixed sensor `day_switch_time` timezone handling (#6489)
- changed config flow: list the Generic country first in the dropdown (#6488)
- changed config flow: skip the unique_id collision check during reconfigure (#6472)
- removed the deprecated abfallkalender_gifhorn_de source (#6487)
- docs: removed the outdated "Known Issues" section from the README (#6481)

## [2.25.0] - 2026-05-24

### Added Sources

- added Northumberland County Council, UK (#6418)
- added Derbyshire Dales, UK (thanks @moonthug) (#6415)
- added Great Yarmouth Borough Council, UK (#6414)
- added Cheltenham Borough Council, UK (#6413)
- added New Forest District Council, UK (#6411)
- added Tendring District Council, UK (#6379)
- added South Lanarkshire Council, UK (thanks @campbellcopeland) (#6375)
- added Hilchenbach, DE (#6407)
- added Eilenburg, DE (#6382)
- added Heimat-Info (heimat-info.de), DE (#6381)
- added Amberg, DE (#6363)
- added Landkreis Mecklenburgische Seenplatte, DE (#6361)
- added Aspang Markt (ICS), AT (#6372)
- added Rova (rova.nl), NL (#6360)
- added Aprica S.p.A. (apricaspa.it), IT (thanks @nu00) (#6357)
- added Airdrie, AB, CA (thanks @lit-af) (#6406)
- added Mid-Western Regional Council (OpenCities), NSW, AU (thanks @rodgrech) (#6350)
- added City of Mandurah, WA, AU (thanks @Pheoxy) (#6370)
- added Taupō District Council, NZ (#6380)

### Fixed Sources

- fixed colchester_gov_uk: drop textiles and combine recycling streams (thanks @Canis-L-Sapien) (#6420)
- fixed preston_gov_uk: WAF bypass + two-step address flow (#6419)
- fixed AppAbfallplusDe: append subtitle to disambiguate same-named waste types (#6412)
- fixed kiertokapula_fi: update for Vingo 2.0 portal migration (#6408)
- fixed staffsmoorlands_gov_uk: disable SSL certificate verification (#6376)
- fixed innerwest_nsw_gov_au: expand recurring weekly collections (#6373)
- fixed uk_cloud9_apps service: switch to curl_cffi to resolve SSL hostname verification failure (#6371)
- fixed boroondara_vic_gov_au: FOGO is weekly with Recycling, not fortnightly with General Waste (#6364)
- fixed mzvhegau_de: switch to admin-post text endpoint (#6362)
- fixed localcities_ch: make zone optional to support zoneless municipalities (#6358)
- fixed south_tyneside_gov_uk: UPRN lookup (thanks @CartesianJohn) (#6356)

### Added Features

- added canonical Icons enum + migrated all sources (#6384)
- added "Ignore Duplicate Entries per Day" option to UI (thanks @christianh87) (#6368)
- added date-range support to static `excludes` parameter (#6377)
- skip creating default calendar if all of them are dedicated (thanks @nurtext) (#6387)

### Added Provider to existing source

- added Upplands-Bro to avfallsapp_se (thanks @ragonline) (#6388)
- added ROAF (Romerike Avfallsforedling) to minrenovasjon_no (#6366)
- added Lakeshore, ON to recyclecoach_com (#6359)

## [2.24.0] - 2026-05-17

### Added Sources

- added Schwalbach am Taunus, DE (#6342)
- added Hemar / ichisystem.eu, EU (#6339)
- added Reinach BL, CH (#6338)
- added SEAB Biella, IT (#6334)
- added Chesapeake, VA, US (#6321)
- added Palm Coast, FL, US (#6307)
- added Slough Borough Council, UK (#6308)
- added Powys County Council, UK (#6299)
- added Staffordshire Moorlands District Council, UK (#6298)
- added Montpellier Méditerranée Métropole, FR (#6309)
- added Brossard, QC, CA (#6304)
- added MRC Matawinie, QC, CA (#6305)
- added RMR Lac-Saint-Jean, QC, CA (#6306)
- added NVOA (Nacka Vatten och Avfall), SE (#6297)

### Fixed Sources

- fixed southderbyshire_gov_uk: switch to curl_cffi to bypass User-Agent block (#6346)
- fixed buergerportal_de: show_volume reads correct VolumenObj key (#6345)
- fixed recyclecoach_com: add request timeouts to prevent hanging on unreachable subdomain (#6340)
- fixed junker_app: add Stradella, San Cipriano Po, Broni service providers (#6331)
- fixed campbelltown_nsw_gov_au: switch to curl_cffi to resolve 403 (#6330)
- fixed impactapps_com_au: correct Clarence Valley Council URL typo (#6329)
- fixed eastlothian_gov_uk: rewrite for new ICS-based website (#6319)
- fixed recyclecoach_com: fix US Recycle Coach URL (#6322)
- fixed rybnik_pl: Zebrzydowice sub_district parsing and Gabaryty support (#6318)
- fixed cannock_chase_dc_gov_uk: add Food Waste mapping (#6317)
- fixed eth_erd_hu: rewrite for redesigned provider website (#6312)
- fixed nwleics_gov_uk: handle "Today"/"Tomorrow" date strings (#6311)

## [2.23.0] - 2026-05-11

### Added Sources

- added Hässleholm Miljö, SE (#6292)
- added Gänserndorf City, AT (#6290)
- added City of Melbourne, VIC, AU (#6281)
- added Mulhouse Alsace Agglomération, FR (#6273)
- added Câmara Municipal de Lisboa, PT (#6266)
- added Kom-Lub, PL (#6255)
- added South Ribble Council, UK (#6256)
- added Pendle Borough Council, UK (#6252)
- added Shire of Dardanup, WA, AU (#6250)
- added Ville de Saint-Basile-le-Grand, QC, CA (#6246)
- added Gemeinde Weinitzen, AT (#6244)
- added Fredrikstad kommune, NO (#6248)
- added Shire of Harvey, WA, AU (#6239)
- added Orange City Council, NSW, AU (#6229)
- added Ville de Shawinigan, QC, CA (#6235)
- added Västblekinge Miljö AB (VMAB), SE (#6238)
- added Mount Alexander Shire Council, VIC, AU (#6231)
- added Ipswich Borough Council, UK (#6220)
- added Ville de Sherbrooke, QC, CA (#6221)
- added Ville de Saguenay, QC, CA (#6224)
- added Communauté de Communes du Montesquieu, FR (#3594)

### Fixed Sources

- fixed recyclecoach_com: replace dead us-api-city host with api-city for collection definitions (#6291)
- fixed durham_gov_uk: switch from HTML scraping to JSON-RPC API (#6288)
- fixed abfall_io wizard: handle HTTP 401 for providers migrated to v3 GraphQL API (#6287)
- fixed ICS: apply truncated DTSTART/DTEND fix to convert_events() (#6286)
- fixed republicservices_com: project full recurring schedule from period fields (#6280)
- fixed republicservices_com: raise SourceArgumentNotFound for unsupported addresses (#6279)
- fixed a_region_ch: add svgIconImg class to waste type selector (#6278)
- fixed recollect: add Oxford County, ON to provider list (#6277)
- fixed fredrikstad_no: add waste type fallback mapping and proper exception (#6275)
- fixed sheffield_gov_uk: update to new site API (#6272)
- fixed harrow_gov_uk: add User-Agent header to bypass AWS ELB block, improve error handling (#6274, #6249)
- fixed midsussex_gov_uk: harden address selector and URL construction (#6268)
- fixed stockport_gov_uk: fix parsing issues (#6260)
- fixed lancaster_gov_uk: preserve distinct recycling stream names (#6267)
- fixed binzone_uk: migrate to new BinDay API (#6264)
- fixed winterthur_ch: share HTTP session across all A_region_ch requests (#6242)
- fixed boroondara_vic_gov_au: swap collection types — Recycling weekly, General Waste/FOGO fortnightly (#6240)
- fixed cityofparramatta: make FOGO/Garden Organics weekly instead of fortnightly (#6233)
- fixed jumomind: add Gelnhausen (#6232)
- fixed tower_hamlets_gov_uk: dynamically fetch URIs (#6218)

### Added Features

- added configurable fetch_interval_days to control fetch frequency (#6234)

## [2.22.0] - 2026-05-02

### Added Sources

- added South Ayrshire Council, UK (#6212)
- added Rueil-Malmaison, FR (#6213)
- added SICTOM Lons-le-Saunier, FR (#6203)
- added Sutherland Shire Council, NSW, AU (#6202)
- added Strathfield Council, NSW, AU (thanks @emak) (#6199)
- added Ekonovus, LT (thanks @sanis) (#6196)
- added MRC Joliette, QC, CA (thanks @lit-af)
- added Baton Rouge, LA, US (thanks @KlfJoat) (#6177)
- added Hackney, London, UK (thanks @jimmym101) (#6152)
- added Maitland City Council, NSW, AU (thanks @muxlowd) (#6153)
- added Parramatta, NSW, AU (thanks @PiexlPuck) (#6168)
- added Laval, QC, CA (thanks @lit-af) (#6175)

### Fixed Sources

- fixed ICS: strip TZID from VALUE=DATE properties to prevent naive/aware datetime comparison error (#6207)
- fixed umweltverbaende_at: URL base extraction, Horn ort lookup, Schwechat migration (#6205)
- fixed awido_de: update stale Daaden-Herdorf test case and fix ad-as-list handling (#6204)
- fixed grafikai_svara_lt: rewrite for TanStack server-fn API (thanks @sanis) (#6198)
- fixed elmbridge_gov_uk: handle rows_data as list when API returns no results - Fixes #6187 (#6195)
- fixed fareham_gov_uk: work around malformed JSON from API - Fixes #6186 (#6194)
- fixed a_region_ch: add retry-with-backoff for 429 responses - Fixes #6182 (#6192)
- fixed irenambiente_it: align fortnightly schedules to ISO week numbers - Fixes #6173 (#6191)
- fixed srvatervinning_se: raise SourceArgumentNotFound when address returns no results - Fixes #4960 (#6190)
- fixed kirklees_gov_uk: rewrite for new my.kirklees.gov.uk API (thanks @elyobelyob) (#6167)
- fixed richmond_gov_uk: address matching fix (thanks @jimmym101) (#6165)
- fixed avfallsapp_se: accept localities within Varberg/Falkenberg municipalities (thanks @nnajko) (#6170)
- fixed mid_sussex_district_council: URL change (thanks @nickmit-1957)
- fixed enfield_gov_uk: address matching (thanks @armaneshaghi) (#6149)
- fixed vafab_miljo: handle missing bin type info (thanks @gjohansson-ST) (#6164)

### Documentation

- added Le Havre Seine Métropole to publidata_fr (#6214)
- added City of Beaumont AB and Bassetlaw District Council to ReCollect (#6211)
- added Karben to mein_abfallkalender_online (#6210)
- added Circular Materials Ontario municipalities to Recycle Coach (#6209)

## [2.21.0] - 2026-04-26

### New Services

- added `abfall_io_graphql` for the abfall.io v3 GraphQL API (thanks @miggi92) (#3788)
- added `AchieveForms` service helper (7 UK council sources refactored to use it)
- added `WhitespaceWRP` service helper (3 UK council sources refactored to use it)
- added `FirmstepSelfService` service helper (2 UK council sources refactored to use it)

### Added Sources

- added Saver, Roosendaal / Halderberge / Bergen op Zoom / Rucphen / Zundert / Steenbergen / Woensdrecht, NL (#6137)
- added ASM Pavia, IT (#6138)
- added Saalfelden am Steinernen Meer, AT (#6136)
- added Gemeinde Würenlos, CH (ICS) (#6140)
- added Wieliczka, PL (thanks @uberberben) (#6132)
- added Willoughby City Council, NSW, AU (thanks @happygray) (#6130)
- added Richmond upon Thames, UK (thanks @jimmym101) (#6128)
- added Spelthorne Borough Council, UK (#6125)
- added Community Waste Disposal (CWD), North Texas, US (thanks @ppritcha) (#4913)
- added Bundaberg Regional Council, QLD, AU (#6124)
- added Hinckley & Bosworth, UK (thanks @JackMottershaw) (#6115)
- added Brandenburg an der Havel (ICS), DE (thanks @dt215git) (#6109)
- added Tower Hamlets, UK (thanks @jimmym101) (#6107)
- added Havant Borough Council, UK (thanks @stegzilla) (#6092)
- added Golden Plains Shire Council, VIC, AU (thanks @smaurer3) (#6085)
- added City of Boroondara, VIC, AU (#6079)
- added East Staffs, UK (thanks @dt215git) (#6074)
- added Glenorchy City Council, TAS, AU to Recycle Coach (#6126)
- added Woerden / Oudewater to ximmio_nl (#6103)
- added Bischofshofen and Bruck an der Mur to CitiesApps (#6098)
- added Büren an der Aare, Liestal, and Therwil to localcities_ch
- added Vänersborg (token auth) to avfallsapp_se (thanks @zer0coo) (#6070)

### Fixed Sources

- fixed potsdam_de: exception chain order, added type 7, JSON safety (thanks @johannesvedder) (#6134)
- updated Wermelskirchen to its new domain and ICS schedule (thanks @crosserSniper) (#6131)
- fixed exeter_gov_uk: handle dates without comma and `<img>` in `<h3>` (#6127)
- fixed sector27_de: use first word of street as search prefix (#6123)
- fixed innherredrenovasjon_no: use curl_cffi to bypass Cloudflare (#6122)
- fixed winterthur_ch: update street lookup to new API endpoint (#6121)
- fixed geelongaustralia_com_au: follow domain redirect for POST request (#6120)
- fixed avfallsapp_se: typo Vänerborg → Vänersborg, removed unsupported `sv` language (#6119)
- fixed iris_salten_no (thanks @p-t-e-r) (#6102)
- fixed arun_gov_uk: ICON_MAP order (thanks @whi-tw) (#6099)
- fixed tewkesbury_gov_uk: handle API response without status field (thanks @davewins) (#6094)
- fixed toogoodtowaste_co_nz: Cloudflare-aware session flow and explicit API error paths (#6075)
- fixed barrie_ca: form submit (thanks @mroote) (#6095)
- fixed Overath: migrated from c_trace_de to abfallnavi_de (bav) (#6086)
- fixed abfall_io: removed migrated test cases, improved 401 error message (#6084)
- fixed junker_app: removed Veritas Spa (no longer served) (#6082)
- fixed e_lindsey_gov_uk: updated for changed form API (#6081)
- fixed kiedysmieci_info: validate district/municipality via streets endpoint (#6066)
- removed Ortenaukreis from abfall_io listings (now use app_abfallplus_de) (#6139)

### Removed Sources

- removed Białogard from ecoharmonogram_pl (no longer uses the platform) (thanks @kfulko) (#6089)

### Documentation

- listed Upper Austria municipalities for gem2go (#6101)
- listed Vorarlberg municipalities for Umweltv (zerowaste.io) (#6100)
- added Grey Highlands ON and Spruce Grove AB to ReCollect (#6104)
- added Community Recycling (Lunenburg, NS) and Colchester, NS to ReCollect (#6097)
- added Vafab Miljö to provider list (thanks @progtologist) (#6093)
- documented all burgerportaal_nl supported operators (#6096)
- migrated docs/examples to non-deprecated `waste_collection_schedule.sensors` YAML structure (#6064)

### Improvements

- exposed ICS `LOCATION` and `DESCRIPTION` on `Collection` (thanks @sneumeister) (#5930)
- expanded French (`fr`) defaults in `DEFAULT_PARAM_TRANSLATIONS` for common params (thanks @costajohnt) (#6087)
- added Lillehammer test case to minrenovasjon_no (#6106)
- added Tarnowskie Góry test case to ecoharmonogram_pl (#6105)
- added "Aare" to codespell ignore list (#6080)

### Tooling

- auto-generate documentation via CI on merge instead of requiring contributors to run `update_docu_links.py` themselves (#5901)

## [2.20.0] - 2026-04-19

### Added Sources

- added Epping Forest District Council, Essex, UK (#6058)
- added Muswellbrook Shire Council, NSW, AU (#6056)
- added City of South Perth, WA, AU (thanks @dt215git) (#6043)
- added London Borough of Lambeth, UK (thanks @jimmym101) (#6054)
- added East Lindsey District Council, UK (#6049)
- added Tonnenticker Pro (RegioIT) for Kreis Warendorf / Kreis Gütersloh, DE (#6047)
- added MSVA.se, SE (thanks @Cheezi747) (#6044)
- added Mijnafvalzaken.nl, NL (thanks @kay1010100) (#6011)
- added Clarence Valley Council, NSW, AU (thanks @dt215git) (#6029)
- added London Borough of Southwark, UK (thanks @cunners) (#6027)
- added Gosport Borough Council, UK (#6028)
- added Stadtgemeinde Klosterneuburg, AT (#6025)
- added Ecolan Lanciano (ICS), IT (#6019)
- added City of Barrie, Ontario, CA (#6015)
- added Enfield Council, UK (thanks @armaneshaghi) (#6013)
- added Sunbury, OH, US (thanks @dt215git) (#6012)
- added Marktgemeinde Eggelsberg, AT (#5984)
- added London Borough of Barnet, UK (thanks @cunners) (#5981)
- added 123abfallkalender.de for Ebsdorfergrund, DE (thanks @Erik-Donath) (#6034)
- added LaSalle, ON to Recycle Coach (#6024)
- added Plainville, CT to Recycle Coach (#6023)
- added Kelowna, BC to Recycle Coach (#6022)
- added NET SpA Udine to Junker APP (#5987)
- added Rogue Disposal & Recycling, Medford OR to ReCollect (#6048)

### Fixed Sources

- fixed ccc_govt_nz: overrides and loop limit (thanks @camcamnz) (#6045)
- fixed ICS: handle truncated DTSTART/DTEND with missing time after 'T' (#6046)
- fixed Sammelkalender, CH: after website update (thanks @JonasArnold) (#5213)
- fixed avfallsor_no: updated to new collection JSON API (thanks @Wuerger) (#6037)
- fixed Ressourceindsamling.dk: wrong schedule date (thanks @mbendtsen) (#6038)
- fixed ZKE Saarbrücken, DE: type filtering broken by trailing whitespace (#6018)
- fixed Thanet District Council, UK: bypass Cloudflare (#6017)
- fixed irenambiente_it: fortnightly schedule not being applied (#6016)
- fixed RegioEntsorgung, DE: street matching for whitespace variants (thanks @taker218) (#6004)
- fixed hvcgroep, NL: house_letter matching, added Hoorn test case (#5998)
- fixed North Norfolk, UK: website journey flow change (#5996)
- fixed Northern Beaches, NSW, AU: fortnightly alternation using ISO week number (#5995)
- fixed Newham, UK: date parsing after website format change (#5988)
- fixed Hastings Borough Council, UK: updated API URL (thanks @Demarcation) (#6006)
- fixed Richmondshire, UK: updated source (thanks @wozza999) (#6003)
- fixed Teignbridge, UK: switched to curl_cffi to bypass TLS fingerprinting (thanks @davewins) (#6000)
- fixed Stirling, UK: added address geocoding support (#5982)

### Removed Sources

- removed Linköping - Tekniska Verken, SE: provider removed public access (#6057)

### Improvements

- fixed bare Exception raises to use SourceArgument* exceptions (#6042)
- removed duplicate collection dates for Wakefield, UK (thanks @aboillat) (#6009)
- fixed CRLF line endings in update_docu_links.py output on Windows (#6014)
- enforced LF line endings across all platforms via .gitattributes (#5983)
- improved issue templates, added auto-labelling workflow (#5991)

## [2.19.0] - 2026-04-13

### New Services

- added ArcGIS REST API service for spatial queries and geocoding (#5954)
- added IntraMaps service for Australian council spatial queries (#5936)
- added Pozi GIS service for GeoJSON zone lookups and WFS spatial queries (#5980)

### Added Sources

- added Ballina Shire Council, NSW, AU (thanks @thazza) (#5869)
- added Byron Shire Council, NSW, AU (thanks @thazza) (#5869)
- added Mole Valley District Council, UK (thanks @elyobelyob) (#5889)
- added Métropole de Lyon, FR (thanks @babatoko) (#5887)
- added Grand Besançon Métropole, FR (thanks @babatoko) (#5903)
- added NSR (Nordvästra Skånes Renhållnings AB), SE (thanks @dt215git) (#5910)
- added SUM Avfall (Sunnfjord og Ytre Sogn Miljøverk IKS), NO (thanks @Ziggiz) (#5907)
- added ZVO Ostholstein, DE (thanks @dt215git) (#5913)
- added SAB Magdeburg, DE (thanks @Habile2019) (#5915)
- added Lane Cove Council, NSW, AU (#5922)
- added City of Tea Tree Gully, SA, AU (#5923)
- added City of Melville, WA, AU (#5924)
- added City of Swan, WA, AU (#5925)
- added Rohrbach an der Lafnitz, AT (thanks @textbookcal) (#5927)
- added Fraser Coast Regional Council, QLD, AU (#5936)
- added City of Kwinana, WA, AU (#5938)
- added Brimbank City Council, VIC, AU (thanks @dt215git) (#5950)
- added Rybnik, PL (thanks @matfiz) (#5948)
- added Warrnambool City Council, VIC, AU (#5952)
- added City of Bayswater, WA, AU (#5953)
- added Town of Bassendean, WA, AU (#5954)
- added Northville Township, MI, US (#5955)
- added Hoover, AL, US (#5956)
- added Launceston City Council, TAS, AU (#5957)
- added Rochester, NY, US (#5959)
- added City of Newcastle, NSW, AU (#5975)
- added City of Vincent, WA, AU (#5980)

### Fixed Sources

- fixed Hounslow, UK: new website (thanks @kiranbhakre) (#5879)
- fixed Blaby, UK: Food waste icon casing (thanks @dt215git) (#5880)
- fixed publidata_fr: IndexError on empty geocoder results (#5896)
- fixed Northern Beaches, AU: A/B zone fortnightly alternation (#5897)
- fixed Banyule, VIC, AU: bypass Incapsula bot protection via curl_cffi (#5905)
- fixed irenambiente_it: holidays with no replacement date (#5911)
- fixed portenf_sa_gov_au: crash on single-month calendar (#5918)
- fixed cardinia_vic_gov_au: crash on empty geocoder results (#5919)
- fixed moorabool_vic_gov_au: API blocking, wrong test cases, missing icon (#5920)
- fixed ecoharmonogram_pl: crash on mixed street sides with no matchers (thanks @czeslavo) (#5934)
- fixed wyreforestdc_gov_uk: value on current collection day (thanks @MeltonCG) (#5947)
- fixed westsuffolk_gov_uk: 404 (#5942)
- fixed config flow: wrong docs for ICS sources (#5965)
- fixed Armadale, WA, AU: updated to new API (#5940)

### Expanded Existing Sources

- updated FES Frankfurt to new frankfurtplus.de URL and format (#5899)
- added generic localcities.ch source, deprecates grenchen_ch (#5902)
- updated telge_se: distinguish kärl 1/kärl 2 as separate waste types (thanks @krissen) (#5871)
- added Pointe-Claire, QC Sector A and B (thanks @jordanconway) (#5891)
- added SIVOM Rive Droite to publidata_fr (#5921)
- added Wangen bei Olten to localcities_ch (#5942)
- migrated Reinis from Ximmio to Opzet/hvcgroep_nl (#5941)
- updated hvcgroep_nl (thanks @kay1010100) (#5971)
- updated EGLZ URLs (#5966)
- updated Stirling Council, UK (#5976)
- added jumomind_de warning when street spans multiple collection zones (#5949)

### ICS Additions

- added Erkelenz waste collection calendar (#5967)
- added WBL Lünen (DE) and Georgina, ON (CA) (#5900)
- added City of Lowell, MA to ReCollect (#5904)
- added Medicine Hat, AB, CA (#5970)

### Refactored

- refactored Bayside and Waipa to use IntraMaps service (#5937, #5939)
- refactored Frankston and Bendigo to use Pozi service (#5980)

### Removed

- removed regioentsorgung_de: backend dead (#5945)
- removed Gütersloh (Stadt) gt2 from AbfallNavi: dead (#5895)

### Documentation

- fixed mitchellshire_vic_gov_au parameter name (#5873)
- removed outdated Known Issues section from README (#5898)

## [2.18.0] - 2026-04-08

### Added Sources

- added Grenchen (CH) via localcities.ch (#5868)
- added Teignbridge District Council, UK (thanks @mediastreet for API investigation) (#5865)
- added Greater Dandenong City Council, VIC, AU (#5864)
- added Telge Återvinning (telge.se), SE (#5866)
- added Medway Council, UK (thanks @TecharyJames) (#5829)
- added Manningham City Council, VIC, AU (thanks @paul256) (#5823)
- added Mitchell Shire Council, VIC, AU (#5828)

### Fixed Sources

- fixed Dudley Council, UK: rewrite for new Granicus/AchieveForms platform (thanks @ribz for finding the API) (#5859)
- fixed Victoria Park, WA, AU: rewrite for new FOGO calendar system (#5860)
- fixed West Berkshire Council, UK: date parsing bug when SubText non-empty (#5856)
- fixed Sutton Council, UK: switch to curl_cffi to bypass bot protection (#5855)
- fixed Newham, UK: disable SSL verification for broken certificate chain (#5854)
- fixed AppAbfallplusDe: fall back to "Alle Hausnummern" when house number not found (#5858)
- fixed Blackpool Council, UK: add Food Caddy support for new collection type (#5863)
- fixed Landkreis Rostock: add Güstrow street support (#5867)
- fixed calendar: compare dates instead of datetimes so today's all-day events are not dropped (#5853)

### Expanded Existing Sources

- added Orillia (ON) to Recycle Coach, replacing old orillia_ca source (#5857)
- added Faaborg (FFV) to Affaldonline (thanks @nicolaibvm) (#5862)
- added Buchegg (SO) waste paper (Altpapier) collection (#5830)

### Documentation

- fixed regex in Landkreis Amberg-Sulzbach ICS doc examples (#5861)

## [2.17.0] - 2026-04-07

### Added Sources

- added Chorley Council, UK (thanks @jordanbruce1991-afk for investigation) (#5846)
- added MZV Hegau, DE (#5847)
- added Lismore City Council, NSW, AU (thanks @thazza) (#5827)
- added Luxembourg / Mäin Offall (thanks @fuatakgun) (#5826)
- added Bolsover District Council, UK (#5818)

### Fixed Sources

- fixed Wirral Council, UK: rewrite for new website (thanks @SolutechUK for investigation) (#5843)
- fixed Müllmax: auto-detect and match house number selection (thanks @SheepHead1988 for repro details) (#5838)
- fixed AbfallNavi: use shared domain for services with dead per-service subdomains (#5841)
- fixed Blackpool Council, UK: crash on unrecognised job names (#5844)
- fixed publidata_fr: instance_id type handling in config flow (#5845)
- fixed Oxford City Council: broken by seasonal banner (thanks @rbrunt) (#5837)
- fixed Torridge: handle parenthetical annotations in date strings (#5816)
- fixed Blackpool: regex fails on 'Paper & Card' job names (#5817)
- fixed EVV Völklingen: duplicated paper collection dates (thanks @Synthenses) (#5831)

### New ICS Sources

- added ENNI Energie & Umwelt Niederrhein (Moers), DE (thanks @nszkl29 for finding ICS endpoint) (#5842)
- added Gossau ZH, CH (#5848)

### Expanded Existing Sources

- added Landkreis Oldenburg to Abfall.IO source (#5849)

### Other

- improved ICS source GUI defaults and howto text (#5819)

## [2.16.0] - 2026-04-06

### Added Sources

- added Entsorgungsverband Völklingen (EVV), Saarland, DE (thanks @Synthenses) (#5812)
- added SmiecioPlan.pl (Szczecin, Gdańsk, Gdynia, Sopot), PL (#5813)
- added North Yorkshire Council - Craven, UK (thanks @Jakmg) (#5810)
- added Basel-Stadt (data.bs.ch), CH (#5807)
- added Gemeinde24, AT (thanks @svenbla) (#5799)
- added Buchegg (Solothurn), CH (thanks @CRZTFR) (#5791)

### Fixed Sources

- fixed frwa_com_au: use regex for ajax_nonce after website redesign (#5800)
- fixed ximmio/mijnblink: use correct Service URL (#5795)
- fixed publidata_fr: add optional public_type parameter for housing type filtering (#5814)

### New ICS Sources

- added Vlotho, DE (#5811)
- added Eupen (Oberstadt, Unterstadt, Kettenis), BE (#5804)

### Expanded Existing Sources

- added Landkreis Lichtenfels to AWIDO source (#5801)
- added CA Saint Germain Boucles de Seine to Publidata source (#5809)
- added Wöllersdorf-Steinabrückl to CITIES App source (#5806)
- added BAT Tilburg, Groningen, and Utrecht to BurgerPortaal source (#5805)

## [2.15.0] - 2026-04-05

### Core Changes

- Fix reconfigure wiping existing sensor and customization options (#5772)
- Fix ICS recurrence exceptions showing "None" as waste type (#5783)

### Added Sources

- added Kolding Kommune, DK (thanks @kongsted) (#5763)
- added Canterbury-Bankstown Council, NSW, AU (thanks @mmarquar) (#4974)
- added Québec city, QC, CA (thanks @louim) (#4038)
- added Kungälvs kommun, SE (thanks @MattiasC) (#5291)
- added Roslagsvatten (Österåker, Vaxholm, Ekerö), SE (thanks @taxx) (#5323)
- added Lipizzanerheimat App (15 Styrian municipalities), AT (thanks @wehrmannit) (#3411)
- added Gössendorf, Styria, AT (thanks @DaHofa02) (#4707)
- added Värmdo kommun, SE (thanks @fatuuse) (#4369)

### Fixed Sources

- fixed Oklahoma City: major rewrite supporting official and unofficial APIs (thanks @totallydifferent) (#5507)
- fixed Fylde, UK: migrated to new authenticated waste portal (thanks @j-webb) (#5300)
- fixed publidata_fr: handle malformed multi-date opening_hours (thanks @icarius) (#5758)
- fixed ecoharmonogram_pl: add Rzeszów support, improve house number matching (thanks @wszybisty) (#5757)
- fixed Hornsby Shire Council, AU: parse dates from HTML, update PDF URL patterns (#5779)
- fixed South Staffordshire Council, UK: website redesign (#5773)

### New ICS Sources

- added Dětmarovice (part Glembovec), CZ (thanks @aleswita) (#5231)
- added Abfallwirtschaft Ortenaukreis, DE (#5786)
- added Publicus d.o.o. (Kamnik, Komenda, Pivka, Postojna), SI (#5789)
- added Sacramento County, CA to ReCollect (#5780)
- added Markham, ON; Muskoka District, ON; St Clair Township, ON; Castlegar, BC to ReCollect (#5788)
- added Durham Region, ON; City of Kingston, ON; City of Guelph, ON to ReCollect (#5790)

### Documentation

- fixed Valorlux docs: parameter is `commune`, not `city` (#5785)
- fixed Müllmax docs: clarify street name only, no house numbers (#5784)
- documented Hume City Council waste type name changes (#5781)
- updated AWP Pfaffenhofen URL (#5787)

## [2.14.0] - 2026-04-04

### Core Changes

- Add sensor discovery support and deprecate legacy sensor platform (#5746)
- Fix generated translation placeholder mismatches across locales (#5751)

### Added Sources

- added Northern Beaches Council, NSW, AU (thanks @CRZTFR) (#5708)
- added Kempsey Shire Council, NSW, AU (thanks @MtnDrew94) (#5622)
- added Western Bay of Plenty District Council, NZ (thanks @samwalshnz) (#5612)
- added OZO Ostrava, CZ (thanks @viki-vavrik) (#5220)
- added Obdach, Styria, AT (thanks @DaHofa02) (#4706)
- added Wolverhampton City Council, UK (thanks @ed-tt) (#3907)

### Fixed Sources

- fixed Wanneroo, WA, AU: updated URLs, session handling, and parsing for API changes (thanks @BrunoCQ) (#5611)
- fixed aw_harburg_de, DE: normalize "Gelber Sack" to "Gelbe Tonne" and harden district matching (thanks @strausmann) (#5569)
- fixed Arun District Council, UK: migrated to shared Cloud9 API service (thanks @whi-tw) (#5548)
- fixed Philadelphia, US: cancel secondary pickup in holiday week (thanks @mseltzer94) (#5511)
- fixed Blaby District Council, UK: updated to new endpoint, switched to curl_cffi (thanks @textbookcal) (#5424)
- fixed Ards and North Down, UK: switched to SVG fill color parsing (thanks @dansollok) (#4605)
- fixed Bisamberg calendar example in umweltverbaende_at docs (#5755)

### New ICS Sources

- added Gemeente Venray, NL
- added VUE Waltrop, DE
- added abfall_export.php (vCal) municipalities, DE
- added EAW Sangerhausen (Gemos), DE
- added gem2go (Abfallverband), AT
- added EAW Rheingau-Taunus-Kreis, DE
- added Ginsheim-Gustavsburg (gigu.de), DE
- added mopage.ch (Wiedlisbach), CH
- added Ranstadt (AMBnet), DE
- added Rivière-Beaudette, CA
- added City of Windsor, CA
- added Gemeente Borsele, NL
- added Neuenrade, DE
- added Stallhofen, AT
- added Stadtwerke Bergheim, DE
- added Abfall Lippe, DE
- added Knittel Entsorgung Nersingen, DE
- added Landkreis Holzminden (Abfall App), DE
- added Bruchsal (Schlaue Blaue Tonne), DE
- added Denver (ReCollect), US
- added Saint-Nicolas (Ville de Lévis), CA
- added EVA Abfallentsorgung (Hohenpeissenberg, Peissenberg), DE
- added Burnaby, BC, CA (RecycleCoach)

## [2.13.0] - 2026-04-03

## Core Changes

- **Replace cloudscraper with curl_cffi**: Switched anti-bot scraping library from cloudscraper to curl_cffi with Chrome impersonation across 10+ sources for improved reliability (#5720)
- Fixed AttributeError on startup when YAML_CONFIG is absent from hass.data (#5701)
- Fixed translation placeholder mismatch causing HA startup errors for Bridgend, Cumberland, and Dartford sources (#5700)
- Replaced PyMuPDF with pdfminer.six/pypdf for PDF extraction to fix aarch64 installation failures (#5710)

## Added Sources

- added City of Kalamunda, WA, AU (thanks @Brodiemm) (#5566)
- added Watford Borough Council, UK (thanks @Cironni) (#5629)
- added City of Moonee Valley, VIC, AU (thanks @mvandersteen) (#5285)
- added Midlothian Council, Scotland, UK (thanks @vivekxp) (#5640)
- added Memotri - Agglomeration Pau Bearn Pyrenees, FR (thanks @vchatela) (#5620)

## Fixed Sources

- fixed Muellmax, DE: restored two-step street search, fixed session handling and duplicate key issues (#5702)
- fixed Rushcliffe, UK: handle address list format change and POST_ARGS mutation (#5672, #5717)
- fixed Gateshead, UK: 403 error resolved by switching to curl_cffi (#5706)
- fixed South Kesteven, UK: updated to use current selfservice endpoint (thanks @CraigBell) (#5505)
- fixed Christchurch (ccc_govt_nz), NZ: stale API dates causing missing collections (#5645)
- fixed Grafikai Svara, LT: GUI config returning empty response (#5646)
- fixed AHK Heidekreis, DE: handle API field name changes robustly (#5692)
- fixed Tauranga, NZ: updated API URLs and improved form field discovery (thanks @samwalshnz) (#5610)
- fixed Melton, VIC, AU: refactored date parsing and validation (thanks @viperaus) (#5715)
- fixed Umweltverbände (Gänserndorf), AT: fix street filtering and centralize filter keys (thanks @zaubara) (#5689)
- fixed Lumire, SE: API fix (thanks @chex7) (#5332)

## Improved Sources

- improved AWIDO, DE: added location and time attributes for Schadstoffmobil events (#5685)
- improved EcoHarmonogram, PL: added configurable language parameter (#5649)
- improved Wealden, UK: added food waste collections (thanks @ryanbdclark) (#5688)
- improved mijnblink/HVCGroep, NL: moved to Ximmio service (thanks @xesxen) (#5707)

## New Contributors

Welcome to the following first-time contributors! :tada:

@Brodiemm, @chex7, @Cironni, @CraigBell, @mvandersteen, @ryanbdclark, @samwalshnz, @vchatela, @vivekxp, @viperaus, @xesxen, @zaubara




## [2.12.1] - 2026-04-01

## Fixed

- **Remove PyMuPDF from global manifest requirements** — PyMuPDF failed to install on aarch64 platforms, which caused the entire integration to fail to load even for users who don't use the Hornsby Shire source. It is now lazily imported only when needed. (#5686)
- **Horsham District Council, UK**: Updated parser for website changes and added support for new food waste bins (thanks @mystcb) (#5683)

## New Contributors

Welcome to the following first-time contributor! :tada:

@mystcb




## [2.12.0] - 2026-04-01

## Breaking Changes

- **alw_wf_de removed**: GUI configurations will be automatically migrated to `jumomind_de`. YAML configurations need to manually migrate to `jumomind_de` with `service_id: wol`, renaming `ort` → `city` and `strasse` → `street`.
- **afvalstoffendienst_nl**: The `region` argument has been removed. GUI configurations will be migrated automatically. YAML users should remove the `region` parameter.

## Core Changes

- Fix blocking call to `import_module` in event loop for Python 3.14 / HA 2026.x compatibility
- Pre-import platforms in parallel to avoid blocking I/O in the event loop
- Config flow now pre-loads `sources.json` and `source_metadata.json` at module level for improved performance
- Add description placeholders for hassfest compliance (thanks @bbr111)
- Add CADDY BIN to ICON_MAP (thanks @aaroncurrington)
- Config minor version bumped to 13

## Added Sources

- added AWB Ammerland, DE (thanks @sascha-hemi)
- added Abfallwirtschaft Wiener Neustadt, AT (thanks @mindestens)
- added Bad Aussee, AT (thanks @Grisly00)
- added Bayside Council, Victoria, AU (thanks @StephenGoodall)
- added Belfast City Council, UK (thanks @Leeoc)
- added Borlänge Energi, SE (thanks @bbr111)
- added City of San Antonio, TX, USA (thanks @joshrmcdaniel)
- added City of Subiaco, WA, AU (thanks @elSpike)
- added FRWA (Victor Harbor), AU (thanks @dt215git)
- added GYHG, HU (thanks @soosp)
- added Heinz Entsorgung, DE (thanks @tsgoff)
- added Lázně Bohdaneč, CZ (thanks @djz88)
- added Liverpool City Council, NSW, AU (thanks @qkevinto)
- added City of Łódź, PL (thanks @Krecikkko)
- added Mid Devon, UK (thanks @niallrobinson)
- added MidCoast Council, NSW, AU (thanks @sh00t2kill)
- added Monmouthshire, UK (thanks @Dukeicon)
- added Mornington Peninsula Shire Council, VIC, AU (thanks @tbham)
- added Murray (Shire of), WA, AU (thanks @mattaustin)
- added Mustankorkea, FI (thanks @vhtkrk)
- added Oak Bay, BC, CA (thanks @MartyTremblay)
- added PreZero Bad Oeynhausen, DE (thanks @deankannenberg)
- added RessourceIndsamling, DK (thanks @mbendtsen)
- added Rockingham, WA, AU (thanks @Haych)
- added Sandwell Metropolitan Borough Council, UK (thanks @MrLyallCSIT)
- added St Helens, UK (thanks @gary-dickenson)
- added Stadtreinigung Gießen, DE (thanks @stanislavhannes)
- added Wandsworth Council, UK (thanks @Dukeicon)
- added Woollahra, NSW, AU (thanks @sh00t2kill)
- added Gemeinde Kranenburg to AbfallNavi, DE (thanks @bbr111)
- added LK Ebersberg municipalities to AWIDO, DE (thanks @FaserF)
- added Lancaster (UK) food waste collection (thanks @WillFantom)
- added Southampton food waste, UK (thanks @Wardy930)
- added Huntingdon food service, UK (thanks @johnnieblows)
- added BSR Christmas trees waste category, DE (thanks @tr4nt0r)
- added Valcobreizh to Publidata, FR (thanks @vinzd)
- added West Lindsey orange food waste, UK (thanks @bencope)

## Fixed Sources

- fixed afvalstoffendienst_nl: now uses correct API (thanks @nnielzz)
- fixed AHA Region, DE: special collection date naming (thanks @CiptaK)
- fixed Bath & North East Somerset (BANES), UK: updated to new API (thanks @trvrnrth)
- fixed Bedford Borough Council (formerly Ashfield), UK (thanks @ConfusedTA, @aaroncurrington)
- fixed Bendigo, AU: updated for API changes (thanks @iSnackTwoPointOh)
- fixed Binzone, UK: 403 error (thanks @matejkramny)
- fixed Bolton, UK: switched to verintcloudservices.com API (thanks @chartionic)
- fixed Calgary, CA: datetime parsing (thanks @D-Jeffrey)
- fixed Chichester, UK (thanks @5ila5)
- fixed Coburg (CEB), DE: parse dates from new ICS calendar (thanks @bbr111)
- fixed Coventry, UK (thanks @tymscar, @JustinWingChungHui)
- fixed Croydon, UK (thanks @dt215git)
- fixed Cumberland, UK (thanks @dt215git)
- fixed Dacorum, UK (thanks @dt215git)
- fixed Gateshead, UK (thanks @06benste)
- fixed Gmina Zgierz, PL: updated API URL for 2026 (thanks @Krecikkko)
- fixed Greenwich, UK: holidays parsing (thanks @timocov)
- fixed Hornsby Shire, NSW, AU (thanks @jourdant)
- fixed Hume City Council, VIC, AU (thanks @seedzero)
- fixed Jumomind, DE: improved street matching and accept encoding (thanks @5ila5, @Borderlane-HA)
- fixed Maidstone, UK: holiday duplicates and inactive service filtering (thanks @ArronTay)
- fixed MAGS, DE: updated API URL (thanks @chris3600410)
- fixed Mid Sussex, UK (thanks @Gdkkauowj33)
- fixed MZV Rotenburg/Bebra, DE: route filtering and ICS parsing (thanks @bbr111)
- fixed Neath Port Talbot, UK: updated base URL (thanks @ashkjc)
- fixed Norwich City Council, UK: new data provider (thanks @carrgilson)
- fixed OLO, SK: 4-week cycle pattern calculation (thanks @vaind)
- fixed Oslo Kommune, NO: updated to new API endpoint (thanks @Olen)
- fixed Örebro, SE: updated address search URL (thanks @joshua2a)
- fixed Philadelphia, US: recycling and holiday logic (thanks @flyingsubs)
- fixed Publidata, FR: missing 'bio' waste type mapping (thanks @klsx0)
- fixed Redbridge, UK: new PDF format parser and empty collection handling (thanks @bbodien, @ryanwr)
- fixed Renfrewshire Council, UK (thanks @JamiePhonic)
- fixed Rochdale Council, UK (thanks @tmwrrn)
- fixed Rudna, CZ: new service provider (thanks @danoh)
- fixed Rushcliffe, UK: handle multiple collection dates per bin row (thanks @ribz)
- fixed Rushmoor Borough Council, UK: 403 error from blocked User-Agent (thanks @SavageCore, @markvp)
- fixed Ryde, NSW, AU: updated headers to bypass bot protection (thanks @andrewkriley)
- fixed Silea, IT: updated for new API (thanks @achelius, @mvimercati)
- fixed Staedteservice Raunheim Rüsselsheim, DE: API call method (thanks @cgomm, @bbr111)
- fixed Stockton Borough Council, UK (thanks @06benste)
- fixed Swale Council, UK: refactored source (thanks @dolce08)
- fixed TBV Velbert, DE: updated API URL (thanks @ndt)
- fixed Toronto, CA: robust CSV parsing and waste type filtering (thanks @bbr111)
- fixed Umweltverbaende, AT: new URLs for Hollabrunn and Zwettl (thanks @thargor)
- fixed WAS Wolfsburg, DE (thanks @kenodai)
- fixed Wroclaw (Ekosystem), PL: Python 3.14 compatibility (thanks @c-soft)
- fixed Wyre Forest, UK: date parsing (thanks @matty)
- fixed ZYS Harmonogram, PL: 2026 support (thanks @sematuszewski)
- fixed awb_es_de: SSL error, switched to cloudscraper (thanks @5ila5, @meilon)
- fixed Ekosystem Wroclaw calendar URL HTML-encoded ampersand (thanks @piogas)
- fixed Gotland, SE: only handle valid waste types (thanks @oskarannas)
- fixed Alchenstorf, CH (thanks @1337hium)
- fixed Blacktown, NSW, AU (thanks @dt215git)

## Improved Sources

- improved EcoHarmonogram, PL: added configurable language parameter
- improved AbfallnaviDe service: optimized requests handling and simplified data processing (thanks @bbr111)
- improved BANES, UK: refactored API calls, dropped legacy session, added request timeouts (thanks @trvrnrth)
- improved FormStateParser: handle omitted optional HTML end tags (thanks @taker218)
- improved Neunkirchen Siegerland, DE: error handling and address fetching (thanks @bbr111)
- improved Regioentsorgung, DE: address validation (thanks @taker218)
- improved Seon, CH: updated calendar URL (thanks @starwarsfan)
- improved MidCoast Council, AU: refactored source URLs and error handling (thanks @sh00t2kill, @AkimboDadz)
- improved config flow: pre-fill city param for Ebersberg municipalities (thanks @FaserF)

## Removed Sources

- removed alw_wf_de: migrated to `jumomind_de` (GUI configurations auto-migrate, thanks @5ila5)
- removed legacy lra_ebersberg_de duplicate entries (thanks @FaserF)

## Other

- README: Add HACS install button (thanks @reedy)
- Fixed ICS documentation typo for Google Calendar example (thanks @kiat-huang)
- Updated contributing documentation for source argument retrieval (thanks @theGoodPotato)
- Clarified YAML vs UI support in documentation (thanks @Leeoc)

## New Contributors

Welcome to the following first-time contributors! :tada:

@achelius, @ashkjc, @chartionic, @chris3600410, @djz88, @knumskull, @markusdlugi, @MartyTremblay, @matejkramny, @mattaustin, @matty, @mvimercati, @niallrobinson, @nnielzz, @Olen, @piogas, @reedy, @ryanwr, @sematuszewski, @stanislavhannes, @theGoodPotato, @tmwrrn, @tsgoff, @vhtkrk, and @Wardy930




## [2.11.0] - 2025-12-26

## Breaking Changes

- deleted source for Ku-Ring-Gai: GUI configuration should be migrated automatically while YAML configuration need to configure the impactapps_com_au source
- derby_gov_uk no longer support Post code + house number lookup you may need to reconfigure the source
- Peterborough, UK probably needs to be reconfigured
- Königstein, DE: You need to reconfigure to the AWIDO source
- cambridge_gov_uk and scambs_gov_uk are deprecated GUI configurations will automatically be migrated to the new greater_cambridge_waste_org source YAML configuration should migrate (the old sources still work for now)
- Lippe, Germany: removed, use `abfallnavi_de` instead. GUI configurations will be migrated into a broken `abfallnavi_de` configuration and need to reconfigure (3 dots next to source -> reconfigure) and add a street here. Yaml configurations need to manually migrate to abfallnavi_de.

## Added sources

- added ICS documentation for Chicago and Flagstaff, USA (thanks @cdiaz2799, @5ila5)
- added Fuquay Varina, NC, USA (thanks @RyanJamesCaldwell)
- added Canning, WA, AUS (thanks @dt215git)
- added Waltham Forest, UK (thanks @bwemao99)
- added Pireva, Sweden (thanks @alu-)
- added Gmina Zgierz (thanks @Krecikkko)
- added Monash, AU (thanks @spexiono)
- added AMSA, IT (Thanks @francinze)
- added Komunala Kranj, Slovenia (thanks @TKosir)
- added Wrexham County Borough Council, UK (thanks @harrymilnes)
- added ICS documentation for Speyer, Germany (thanks @DerDreschner)
- added Lille metropole to Publidata, France (thanks @orandin)
- added Neath Port Talbot, UK (thanks @AledWatkins)
- added ICS documentation for North Tyneside, UK
- added Venlo, NL to ximmio_nl (thanks @ruudvanstrijp)
- added Betzdorf, LU (thanks @defuuss)
- added London Borough of Havering, UK (thanks @SamirHafez)
- added Stadtwerke Rösrath, DE (thanks @bbr111)
- added Calderdale, UK (thanks @BenWolstencroft)
- added Scottish Borders Council, UK (thanks @gaza1994)
- adding Plymouth City Council, UK (thanks @duffyboyo)
- added Angus Council, UK (thanks @gaza1994)
- added Greater Cambridge Waste, UK (thanks @dt215git)
- added MRC de Roussillon (QC), CA (thanks @cszou)
- added ICS documentation for Longueuil (QC), CA (thanks @ggzica)
- added Lippe to abfallnavi_de (@5ila5)

## Fixed sources

- fixed fix_midandeastantrim_gov_uk (thanks @dansollok)
- fixed Hume City Council, AU (thanks @seedzero)
- fixed cardinia_vic_gov_au (thanks @zachdekoning)
- fixed bolton_gov_uk (thanks @XargsUK)
- fixed north_norfolk_gov_uk failing for some addresses (thanks @dt215git)
- fixed edlitz.at (thanks @DaHofa02)
- fixed Sholland, UK (thanks @dansollok, @5ila5)
- fixed hvcgroep_nl for ZRD (thanks @dansollok)
- fixed Wokingham failing in some cases (thanks @Rujith)
- fixed ZKE Saarbrücken, Germany (thanks @YanKon)
- fixed Southglos, UK may break on expired garden waste subscription (thanks @AlexCPU)
- fixed Auckland Council, NZ (thanks @notf0und)
- fixed eko_tom_pl (thanks @kielich89)
- fixed stockton, UK (thanks @deanlongstaff)
- fixed Mid Sussex District Council, UK (thanks @olliebennett)
- fixed Peterborough, UK by reverting the "fix" of the last release (@5ila5)
- fixed samiljo_se (thanks @dansollok)
- fixed Waipa District Council, NZ (thanks @dansollok)
- fixed Auckland, NZ (thanks @fpayapaya)
- fixed Wellington, NZ (thanks @jbergler)
- fixed Derby, UK (thanks @Azelphur)
- fixed sammelkalender, CH sometimes returning data for wrong region (thanks @JonasArnold)
- fixed Valorlux, LU (thanks @Valorlux)
- fixed Armagh City Banbridge & Craigavon, UK (thanks @bmines67)
- fixed Muenchenstein, CH (thanks @r3turnNull)
- fixed Sutton, UK (thanks @dansollok)
- fixed Arun, UK sometimes not showing rubbish collections (thanks @whi-tw)
- fixed Westoxon, UK (thanks @jamesweale)
- fixed Fareham, UK: Now uses new API with correct collection dates (thanks @sam-kayg)
- fixed Herefordshire, UK (thanks @greytuk)
- fixed Buergerportal, Germany not working for some regions (thanks @jlai79)
- fixed North Hertfordshire, UK (thanks @Zepheus)
- fixed East Renfrewshire, UK (thanks @ianders)
- fixed Fife Council (thanks @MaxJW)
- fixed iapp_itouchvision_com (thanks @gwjbarton)
- fixed Birmingham City, UK (thanks @jamesonuk)
- fixed Stirling, AU (thanks @markvp)
- fixed Helmstedt, Germany (thanks @shaguarger)
- fixed Peterborough, UK (thanks @skipishere)
- fixed gfa_lueneburg_de did not return dates for 2025 anymore (thanks @CommSter)
- fixed Abfall.IO (thanks @TheDuffman85)
- fixed publidata_ca (thanks @jensenc)
- fixed Royal Borough Of Greenwich, UK (thanks @timocov)
- fixed Hobart City, AU (thanks @hobartcity)
- fixed Königstein moved to awido (thanks @AlexJacu)
- fixed olo_sk (thanks @vaind)
- fixed Sholland, UK (thanks @Lewis1352)
- fixed Umweltverbaende, AT (thanks @mindestens)
- fixed Stirling, AU (thanks @T1MB0-ZG)
- fixed Coventry, UK (thanks @JustinWingChungHui)


## Removed sources

- removed Ku-Ring-Gai (thanks @dt215git): users will automatically be migrated to the impactapps_com_au source if it was configured in the GUI (Not YAML)


## Improved sources

- plano_gov: improved config flow default arguments (thanks @GingerSnap-xx)
- renoweb_dk improved error logs (thanks @runejuhl)
- update Bodenseekreis, Germany ICS documentation (thanks @snowstoked)
- Frankenberg, Germany: actually apply street filter (thanks @hnrmrl)
- minor update to merri_bek_vic_gov_au (thanks @flythecoop10)
- Werra-Meißner-Kreis, Germany add 2026 support (thanks @Demel75)
- improved Newark & Sherwood, UK now get more collection dates in advance (thanks @Hatton920)
- CitiesAppsV2 now supports better search (thanks @tst-Me)
- Rushcliffe, UK improve bin name + icon for glass (thanks @ribz)
- Logan City Council, AU move to new API endpoint (thanks @KuzonCode)




## [2.10.0] - 2025-08-30

# Breaking changes

- Landkreis Schwäbisch Hall: move to the app_abfallplus_de source as lrasha_de does not work anymore due to changes by the service provider
- BSR (Berliner Stadtreinigungsbetriebe): changed configuration variables. GUI configuration should be migrated automatically, but there is no guarantee, and it might need manual reconfiguration.
- removed iweb_itouchvision_com uses who configured the source through the GUI should be automatically migrated to iapp_itouchvision_com, but users using a YAML configuration need to modify the configuration.

## fixed sources

- fixed Herefordshire, UK (thanks @dt215git)
- fixed kingston, Australia (thanks @LF2b2w)
- fixed Fix: Tauranga, NZ (thanks @conork123)
- fixed Blacktown, AU (@5ila5)
- fixed 1coast, AU (thanks @dt215git)
- fixed Blaby, UK (thanks @dt215git)
- fixed Chesterfield, UK (thanks @dt215git)
- fixed Afvalstoffendienst, NL (thanks @dt215git)
- fixed Solihull0, UK garden waste handling (thanks @dt215git)
- fixed Wyre, UK (thanks @dt215git)
- fixed Wiltshire, UK (thanks @dt215git)
- fixed Swale, UK (thanks @dt215git)
- fixed Fix Broxbourne, UK (thanks @SimonLeigh)
- fixed Blacktown, AU (thanks @dt215git)
- fixed Cardinia, AU (thanks @zachdekoning)
- fixed Peterborough, UK (thanks @dt215git)
- fixed Wokingham, UK (thanks @dt215git)
- fixed Fix Publidata, FR not working is some cases (thanks @GilDev)
- fixed Ashford, UK (thanks @dt215git)
- fixed TBV Velbert, DE (thanks @pl4st3, @5ila5)
- fixed East Herts, UK (thanks @dt215git)
- fixed Royalgreenwich, UK (thanks @timocov)
- fixed Horsham, UK (thanks @dt215git)
- fixed BCP Council, UK (thanks @iMiMx)
- fixed Mijnafvalwijze, NL (thanks @jankees0212)
- fixed Fix North Hertfordshire, UK (thanks @Zepheus)
- fixed AWN, DE (thanks @scoop)
- fixed BSR (Berliner Stadtreinigungsbetriebe), DE (thanks @mpw96)
- fixed kingston_vic_gov_au (thanks @andykelk)
- fixed Armadale, AU (thanks @stevene1919)
- fixed Umweltverbaende, AT (thanks @xmirakulix)
- fixed renodjurs_dk failing in some cases (thanks @dansollok)
- fixed Rushmoor, UK (thanks @JamieBriers)
- fixed Recyclecoach (thanks @dansollok)
- fixed Darlington, UK (thanks @dansollok)
- fixed South Glos, UK (thanks @dt215git)
- fixed Unley SA, AU (thanks @dansollok)
- fixed iweb_itouchvision_com now migrated to iapp_itouchvision_com (thanks @dt215git)
- fixed Darebin VIC, AU (thanks @jdndm)
- fixed skaraborg_se (thanks @Tjindarr)
- fixed Lancaster, UK (thanks @WillFantom)
- fixed KAEV Niederlausitz, DE (thanks @aschobba)
- fixed Campbelltown, AU (thanks @dansollok)
- fixed Update cardinia_vic_gov_au for now (thanks @seedzero)

## added sources

- added Kiama Municipal Council, NSW, Australia (thanks @daffster)
- added Moorabool Shire Council, AU (@5ila5)
- added North East Lincolnshire Council, UK (@5ila5)
- added Clarence City Council, AU (thanks @Clarence City Council)
- added ICS docuemntaiton for Wiesbaden, Germany (thanks @tomraithel)
- added West Lancashire Council, UK (thanks @nathanmarlor)
- added Landkreis Helmstedt, DE (thanks @shaguarger)
- added Kalundborg, Denmark (thanks @dansollok)
- added Assen + RMN, NL (thanks @staticdev)
- added Plano (TX), USA (thanks @GingerSnap-xx)
- added opole app to ecoharmonogram source (thanks @bogdal)
- added City Of Glen Eira, AU (thanks @jdgordon)
- added Greyhound Recycling, Ireland (thanks @JosyBan)
- added Hyndburn Borough Council to iapp_itouchvision_com (thanks @dt215git)
- added Murrindindi, Australia to impactapps_com_au (thanks @dt215git)
- added Nårab, SE (thanks @victordiges)
- added documentation for unofficial ICS source Bettembourg, LU (thanks @knuewelek)
- added SIDEC, LU (thanks @koosoli)
- added Valorlux, LU (thanks @koosoli)




## [2.9.0] - 2025-07-05

## Breaking changes

- aylesburyvaledc_gov_uk moved to iapp_itouchvision YAML configuration need to change. Configuration through the GUI should be migrated automatically (but not tested very well)
- awm_muenchen_de my need to be reconfigured for some regions
- ecoharmonogram_pl now requires house_number and depending on the region other parameters too, So you might need to reconfigure ecoharmonogram_pl

## fixed sources

- fixed awigo_de not working sometimes (thanks @Malfed)
- fixed westsuffolk_gov_uk (thanks @dt215git)
- fixed Lumire, Sweden (thanks @alu-)
- moved aylesburyvaledc_gov_uk to iapp_itouchvision (thanks @dt215git)
- fixed Blackpool, UK not working for some areas (thanks @puralpha, @5ila5)
- fixed nvaa_se (thanks @alu-)
- fixed East Riding, UK not working for some regions (thanks @dt215git)
- fixed Knowsley, UK (thanks @dt215git)
- fixed Highpeak, UK (thanks @drsgoodall)
- fixed GFA Lueneburg, Germany (@5ila5)
- fixed awm_muenchen_de not working for some regions (thanks @nouser2013)
- fixed ecoharmonogram_pl showing wrong collection dates (@5ila5)
- fixed Wigan Council, UK (thanks @PropaneDragon)
- fixed East Herts, UK (thanks @dt215git)
- fixed Chesterfield, UK failing in some cases (thanks @dt215git)
- fixed IlRifiutologo, IT (thanks @matteolel)
- fixed hvcgroep_nl not working for Cyclus (thanks @millmakerjm)
- fixed Lichfield DC, UK (thanks @Troon)
- fixed royalgreenwich, UK (thanks @timocov)
- fixed Central Bedfordshire Council, UK (thanks @chrisf4lc0n)
- fixed Swindon, UK (thanks @joshwillcock)
- fixed rbwm_gov_uk (thanks @geozza123)
- fixed Hull CIty Council, UK (thanks @MattThePandah)
- fixed Rotherham, UK (thanks @dt215git)
- fixed Runnymede, UK (thanks @dt215git)
- fixed Oxford City Council, UK (thanks @dt215git)
- fixed armadale_wa_gov_au (thanks @stevene1919)
- fixed welhat_gov_uk (thanks @pmharris77)


## added sources

- added Nodra/Norrköping, Sweden (thanks @alu-)
- added Ljungby kommun, Sweden (thanks @alu-)
- added more regions to edpevent, Sweden (thanks @alu-)
- added Örebro to edbevent, Sweden (thanks @joshua2a)
- added source for Hudiksvall, Sweden (thanks @alu-)
- added City of Greater Bendigo VIC, Australia (thanks @iSnackTwoPointOh)
- added Sjöbo, Sweden (thanks @alu-)
- added Skaraborg, Sweden (thanks @alu-)
- added ABC Council Northern Ireland (@5ila5)
- adddd ICS source Allenbach, Germany (@5ila5)
- added City of Philadelphia, PA, USA (thanks @dt215git)
- added City of Gosnells, AUS (thanks @dt215git)
- added Shoalhaven City Council, AU (thanks @nicespoon)
- added City of Casey, AU (thanks @mrvelic)
- added Herrljunga/Vårgårda, Sweden to edpevent (thanks @radhus)
- add ICS documentation for Recology San Francisco (thanks @lxfschr)
- added ecoservice.lt in Lithuania (thanks @paulius2k)
- added Hartlepool, UK (thanks @dt215git)

## Improvements

- added house number options to data_angers_fr (thanks @EnzDev)




## [2.8.0] - 2025-05-11

## Breaking changes:

The Royal Borough of Kingston Council: Source removed you need to move to the ICS source as the old source did not work anymore

## Fixed Sources

- fixed torridge_gov_uk (thanks @tigattack)
- fixed umweltverbaende_at not working for some regions (thanks @AustrianBarrel, @5ila5)
- fixed oxford_gov_uk (thanks @cunners)
- fixed Montreal, Canada shows wrong collections days (thanks @mfortin)
- The Royal Borough of Kingston Council: moved to ICS source (thanks @elyobelyob)
- fixed fkf_bo_hu (@5ila5)
- fixed North Kesteven, UK (thanks @dt215git)
- fixed North Ayrshire, UK not working for some addresses (thanks @dt215git)
- fixed Frankston, VIC, AU (thanks @dt215git)
- fixed Oxford, UK (thanks @rbrunt)
- fixed: Bexley, UK (thanks @chris-read896)
- fixed Bracknell Forest not working when using house names (thanks @tombotch)
- fixed AHA Zweckverband Region Hannover (thanks @Zappdidappdi)
- fixed Merri-bek, AU (thanks @dt215git)
- fixed Swale Council when return non-calendar dates (thanks @rmdtech)
- fixed Armadale, AU (thanks @dt215git)
- fixed Norht Somester, UK to fail when next collection is not supplied (@5ila5)
- fixed poriruacity_govt_nz (thanks @Nduva-Hey, @dt215git)
- fixed Adur & Worthing, UK (thanks @dt215git)
- fixed East Renfrewshire (thanks @ianders)
- fixed ccc_govt_nz (thanks @jonocairns)
- fixed canterbury_gov_uk (thanks @arphillips06)

## Added Sources

- added Marks, Sweden (thanks @alu-)
- added Komorniki and Kostrzyn, Poland (thanks @sematuszewski)
- added Preston, UK (thanks @RickSeymour)
- added West Lindsey, UK (thanks @dt215git)
- added sunshinecoast, Australia (thanks @soulvice)
- added Blaby, UK (thanks @dt215git)
- added Motala, Sweden to avfallsapp_se (thanks @calleel)
- added Rural City of Wangaratta VIC Australia (thanks @bprc)
- added Erewash Borough Council, UK (thanks @dt215git)
- added San Diego, CA, USA (thanks @dt215git)
- added Umweltbetriebe USK Kleve, Germany (thanks @nl2rma)
- added Hastings DC, NZ (thanks @dt215git)
- added East Dunbartonshire, UK (thanks @dt215git)
- added Chatham-Kent, CA (thanks @schovanec)

## Improved sources

- citiesapps_com updated documentation to add more regions (thanks @FilipHoertner, @5ila5)
- oslokommune_no now supports filtering on pickup point ID (thanks @lersveen)
- Updated service for Impact Apps, AU (thanks @dt215git)
- Buckinghamshire, UK does not show different bin name on Bank Holiday (thanks @dt215git)
- royalgreenwich_gov_uk added support for bank holiday overrides (thanks @timocov)




## [2.7.0] - 2025-03-05

## Breaking changes:

- source `fkf_bp_hu` is now `mohu_bp_hu`: GUI configuration will be automatically migrated but YAML based configurations need to be changed

## General Improvements

- added French translation to the configuration GUI (thanks @mfortin)

## Added Sources

- added Kiedy śmieci, Poland (thanks @d4m)
- added Ökrab, Sweden (thanks @ZynThaX)
- added Add Norwich City Council, UK (thanks @nathforge)
- added Simbio, Slovenia (thanks @archon-dev)
- added Bolton Council, UK (thanks @XargsUK)
- added Angers Loire, France (thanks @Aguay-val)
- added Gleisdorf to citiesapps_com (thanks @lbloder)
- added ICS Stadt Delmenhorst, Germany (thanks @nsd0tklostermann)
- added RosknRoll, Finland (thanks @timbba80)
- added ICS source Stadt Enger, Germany (thanks @DarthMoe)
- added Panda Waste, Ireland (thanks @gcacace)
- added ICS source Kreis Kaiserslautern (thanks @n-vent)
- added ICS source Landkreis Nordhausen (thanks @kyndadumb)
- added Kraków, Poland (thanks @dawidborek)
- added PreZero Bielsko-Biała, Poland (thanks @bladowski)
- added gardenbags.co.nz source (thanks @notf0und)
- added tsceskybrod_cz (thanks @moneytoo)
- added Innherred Renovasjon, Norway (thanks @cunners)
- added Torridge District Council UK (thanks @tigattack)
- added Prodnik, Slovenia (thanks @Alex9premium)


## Improved Sources

- montreal_ca now supports different waste collection sectors
- Republic Services better bin names (thanks @evanhsu)
- update tbr_reutlingen_de ICS documentation (thanks @srempfer)
- Cheshire East, UK allow to disable ssl verification as it fails for some HA installs (thanks @greghesp)
- Poznan, Poland shows more collection dates (thanks @czyzniek)


## Fixed Sources

- fixed citiesapps_com moving to a new API (thanks @lbloder)
- fixed kingston.gov.uk date parsing (thanks @cmsj)
- fixed swale_gov_uk (thanks @dt215git)
- fixed awn_de (thanks @GyroGearl00se)
- fixed opendata_bordeauxmetropole_fr not working for all supported regions (thanks @Chuckame)
- fixed zva_wmk_de (thanks @Demel75)
- fixed AWB Bad Kreuznach not working for all locations (thanks @alex-voigt)
- fkf_bp_hu renamed to mohu_bp_hu + add option to disable SSL verification (thanks @greghesp)
- fixed coventry_gov_uk (thanks @cunners)
- fixed ecoharmonogram_pl, sides_matcher behavior (thanks @amozeo)
- fixed recyclecoach (thanks @Icexist)




## [2.6.0] - 2025-01-08

## General Fixes

- Fixed issue by removing dependency recurring_ical_events
- Removed ICS_v1, ICS sources will use the newer parser

## Breaking Changes

- Mijnafvalwijzer does not offer ICS files anymore if you use Mijnafvalwijzer with the ICS source, please move to the new dedicated source
- Now fixed configurations using umwelverbaende_at might need reconfiguring
- Heidelberg, Germany now requires the use of the new dedicated source as the ICS source stopped working.


## Added sources

- Added City of Hobart, Australia (@5ila5)
- Added ICS documentation for Abfallwirtschaft Rems-Murr (thanks @fabyte)
- Added Hausmannstaetten, Austria (thanks @riger23)
- Added city of Los Angeles, CA, USA (thanks @cdiaz2799)
- Added Saarbrücken, Germany (thanks @phauch)
- Added Boise, USA to the recollect ICS documentation (thanks @dt215git)
- Added Ppendata Bordeaux, France (thanks @AthAshino)
- Added Minneapolis, MN, USA (thanks @jimternet)
- Added Scenic Rim, QLD, Australia (thanks @dt215git)
- Added ICS documentation for Delmenhorst, Germany (thanks @jay-eff)
- Added North Norfolk, UK (thanks @dt215git)
- Added Taranto, Italy (@5ila5)
- Added LK Verden, Germany (@5ila5)
- Added Kristiansand, Norway (@5ila5)
- Added Royal Borough Of Greenwich, UK (thanks @timocov)
- Added Mijnafvalwijzer, Netherlands (thanks @gilaberticus)
- Added Knowsley Council, UK (@5ila5)
- Added Joondalup, Australia (thanks @dt215git)
- Added Coventry City Council, UK (thanks @dt215git)
- Added sims.pl / Blisco, Poland (@5ila5)
- Added Publidata.ca, Canada (thanks @MrNunu)
- Added Melton District, UK (thanks @dt215git)
- Added Thurrock, UK (@5ila5)
- added Add Rother District Council, UK (thanks @sarumait)
- Added Cumberland Council, UK (thanks @dt215git)
- Added Bridgend, Wales (thanks @dt215git)
- Added Dartford, UK (thanks @dt215git)
- Added South Staffordshire, UK (thanks @dt215git)
- Added dedicated source for Heidelberg, Germany (thanks @DerDreschner)
- Added ICS Documentation for Litovel, Czech Republic (thanks @honza-kasik)
- Added Bremerhaven, Germany (@5ila5)
- Added Gmina Środa Śląska, Poland (thanks @ksciana)
- Added OLO, Bratislava, Slovakia (thanks @mniejo)
- Added BEP-Environnement, Belgium (thanks @amof)

## Fixed Sources

- fixed: AWB Emsland only showed next year's collection if this and next year's collections were available  (thanks @niklasdoerfler)
- fixed republicservices not working if holiday response is None (thanks @Jinra)
- fixed zva_wmk_de fetching correct ULR for specific yeards (thanks @Demel75)
- fixed wakefield_gov_uk (@5ila5)
- fixed carmarthenshire_gov_wales (@5ila5)
- fixed Rushcliffe, UK (thanks @ribz)
- fixed lrasha_de (thanks @toXel)
- fixed poznan_pl (thanks @czyzniek)
- fixed salford_gov_uk (thanks @FilHarr)
- fixed awm_muenchen_de not fetching next year if available (thanks @mhelff)
- fixed egn_abfallkalender_de failing for some addresses (@5ila5)
- fixed Dundee City returning wrong dates (thanks @dt215git)
- fixed stirling_wa_gov_au (thanks @dt215git)
- fixed recycleapp_be failing for a limited amount of addresses (@5ila5)
- fixed darebin_vic_gov_au (thanks @dt215git)
- fixed lewisham_gov_uk (@5ila5)
- fixed umwelverbaende_at not working for a lot of addresses (@5ila5)
- fixed Conwy County, UK (thanks @tomusher)
- fixed cederbaum_de (thanks @pogross)
- fixed lichfielddc_gov_uk date parsing in December for January collections (thanks @Troon)
- fixed abfall_havelland_de (thanks @arnonuem)
- fixed walsall_gov_uk (thanks @dt215git)
- fixed ALW-WF returning duplicate entries (thanks @envy)
- fixed Wokingham Council wrong collection schedule around Christmas (thanks @dt215git)
- fixed Nottingham City returning garbage dates (thanks @TurnrDev)




## [2.5.0] - 2024-12-02

# Breaking Changes for

- islington_gov_uk now requires a postcode and must be reconfigured

# Deprecating

- wuerzburg_de please move to the ICS source. The wuerzburg_de still works for now but will not get fixed if it breaks

## General Fixes

- fixed `day_offset` not working with YAML configuration (thanks @ReneNulschDE)
- fixed Blocking call in config_flow (thanks @ReneNulschDE)

# Sources

## Breaking

- Replaced sbazv_de with an ICS source, as the original source stopped working (thanks @Maddimax)

## Added Sources

- added Thanet, UK (thanks @northerngeek)
- added Wakefield, UK (thanks @northerngeek)
- added ICS Documentation for Wetzlar, Germany (thanks @arbue)
- added ICS Documentation for Castrop-Rauxel (thanks @Blitzbat)
- added Shire of Serpentine Jarrahdale, Australia  (thanks @michaelroper)
- added dedicated source for Neu-Ulm, Germany (thanks @ReneNulschDE)
- added Swale Borough Council (thanks @jamesonuk)
- added Moyne Shire Council, Australia (thanks @sunburntandblonde)
- added ICS Documentation for Valleyfield, Canada (@5ila5)
- added Central Coast, Australia (@5ila5)
- added Silea, Italy (thanks @mvimercati)
- added Kumberg, Austria (@5ila5)
- added AWV Ostthüringen, Germany (@5ila5)
- added MZV Rotenburg Bebra, Germany (@5ila5)
- added ICS Documentation for Bottrop, Germany (@5ila5)
- added ICS Documentation for Würzburg, Germany (thanks @rikroe)

## Fixed Sources

- fixed warszawa19115_pl (thanks @tomek-sienicki)
- fixed Yarra Ranges Council (thanks @ReneNulschDE)
- fixed nottingham_city_gov_uk (thanks @TurnrDev)
- fixed static source GUI configuration parameter validation failing if using dictionary weekdays (thanks @zolakt)
- fixed Bracknell Forest general waste not showing up (thanks @BenRutlandWeb)
- fixed Junaavfall_se failing for some addresses (thanks @ReneNulschDE)
- fixed hasting_gov_uk (@5ila5)
- fixed islington_gov_uk (thanks @ReneNulschDE)
- fixed landkreis_rhoen_grabfeld (thanks @Finghin)
- fixed awg_de (thanks @ReneNulschDE)
- fixed abfallwirtschaft_pforzheim_de (thanks @Jushav)
- fixed Warwickdc_gov_uk (thanks @ReneNulschDE)
- fixed landkreis_kusel_de (thanks @ReneNulschDE)
- fixed kingston_gov_uk (thanks @ilbarone87)
- fixed crawley_gov_uk (@5ila5)
- fixed tekniskaverken_se (@5ila5)

## Improves Sources

- improved publidata_fr (thanks @vinzd)




## [2.4.0] - 2024-10-30

# General Fixes

- better define dependencies: fixes an issue where icalendar 6 was installed which caused sources, that require ICS parsing to stop working
- improved error message if source has an import error.

## Added Sources

- Added Gojer, Austria (@5ila5)
- Added ICS documentation for Rhein-Lahn Kreis (@5ila5)
- Added City of Schwabach, Germany (@5ila5)
- Added Eisenkappel-Vellach, Austria (@5ila5)
- Added Midandeastantrim, UK (thanks @AHARVEY99)
- Added West Lothian, UK (thanks @alitheg)
- Added ICS documentation for Seon, Switzerland (thanks @starwarsfan)
- Added Sefton Council, UK (thanks @northerngeek)


## Fixed Sources

- fixed hvcgroep_nl could not be configured through the GUI (@5ila5)
- fixed southtyneside_gov_uk (thanks @CartesianJohn)
- fixed Stirling, UK (thanks @nagug)
- fixed Fix: GFA Lüneburg, house number was not set correctly correctly (thanks @ReneNulschDE)




## [2.3.0] - 2024-10-18

## Breaking changes

- removed sicaapp_lu, that was added in the last release, as there is already a (now even updated) sica_lu source. GUI confiugraiont should be migrated automatically

## General Improvements

- added forgotten option `day_offset` to the GUI customize section.

## Added Sources

- added Dorset, UK (thanks @J-shw)
- added Carmarthenshire, wales (thanks @dt215git)
- added Dundee, UK (thanks @dt215git)
- added Wyre, UK (thanks @tschofield)
- added Blaenau Gwent, UK (thanks @dt215git)
- added Richmond Hill, Ca to recyclecoach (thanks @gregprosser)
- added LK Rostock, Germany (@5ila5)
- added Eko tom, Poland (thanks @szyszkowink)
- added LK Neumarkt, Germany (@5ila5)
- added Norfolk County to RecycleCoach  (thanks @dt215git)
- added Malta (@5ila5)
- added Folkestone & Hythe, UK (thanks @dt215git)
- added Iren Ambiente, Italy (@5ila5)
- added Lüneburg, Germany (@5ila5)
- added Chelmsford, UK (thanks @jonware)
- added Renhållningen Kristianstad, Sweden (thanks @hansbacklund42)
- added AWG Wuppertal (@5ila5)
- added Rochdale, UK (@5ila5)
- added multiple services to impactapps_com_au (thanks @dt215git)
- added North Lanarkshire, UK (thanks @dt215git)
- added Communauté de Communes de Montesquieu, France (thanks @melankh)
- added ICS Source Edam-Volendam, Netherlands (thanks @Roohn)
- added Hastings Borough Council, UK (thanks @dt215git)
- added FCC, Slovakia (@5ila5)
- added Cuxhaven to abfallnavi_de (@5ila5)
- added Sunderland City Council (thanks @dt215git)
- added Söderköping, Sweden (thanks @dala318)
- added Junker.app, Italy (@5ila5)
- added Publidata supporting multiple French areas (thanks @vinzd)
- added city of Bamberg, Germany (@5ila5)
- added Frankenthal, Germany (@5ila5)
- added Ittre, Belgium (@5ila5)
- added Cannock Chase, UK (thanks @marcjay)
- added Shire of Mundaring, Australia (thanks @dt215git)


## Fixed Sources 

- fixed Impactapps_com_au not working for Blue Mountains (@5ila5) 
- fixed zakb_de not working for some addresses (@5ila5)
- fixed victoriapark_wa_gov_au failing for some addresses (thanks @dt215git)
- fixed herefordshire_gov_uk (thanks @Jab2870)
- fixed elmbridge_gov_uk (@5ila5)
- fixed recyclecoach_com (@5ila5)
- fixed kuringgai_nsw_gov_au (thanks @dt215git)
- fix app_my_localca_services_au may fail for some addresses (@5ila5)

## Improved Sources

- ambervalley_gov_uk can now predict collections further in the future. (@5ila5)
- Dunedin_govt_nz now showns the new bin types, moved to the API used by the APP (@5ila5)
- sica_lu now uses the API of the new App (thanks @Foxi352)
- adur_worthing_gov_uk can be configured using a UPRN now (thanks @dt215git)




## [2.2.0] - 2024-09-10

## FIX

- Fixed ICS sources or source relying on ICS praising to fail as a faulty version of icalevents may be installed

## Config Flow Improvements (@5ila5)

- Sources may show instructions directly in the configuration GUI
- Sources may show alternative values if your arguments result in errors 
- Errors may show at the faulty argument instead of always on the top of the configuration window
- Source arguments may be better translated
- Source arguments may have a description below the input field

## General improvements

- Customize setting random_fetch_time_offset now uses DurationSelector instead of just Integer selector (@5ila5)

## Added Sources

- added Winterthur, Switzerland (@5ila5)
- added ZAW Donau-Wald, Germany (@5ila5)
- added iapp_itouchvision_com, UK (@5ila5, thanks @craigsblackie)
- added MPGK Katowice, Poland (@5ila5)
- added Bassens France (@5ila5)
- added Napier City, NZ (thanks @redjungle)
- added ICS documentation for Siegen, Germany (@5ila5)
- added ICS documentation for Flörsheim, Germany (@5ila5)
- added Backend of My Local Services App serving multiple municipalities, Australia (@5ila5)
- added SICA, Luxembourg (@5ila5)
- added Dover District Council, UK (@5ila5)
- added Köniz, Swizerland (thanks @Hiekkan)
- added City of Ryde, Australia (thanks @harrytheeskimo)
- added Alia Servizi Ambientali S.p.A., Italy (@5ila5)
- added Ronchi dei legionari, Italy (@5ila5)
- added City of Wanneroo, Australia (@5ila5)
- added Rapperswil Bern, Switzerland (@5ila5)
- added Oadby and Wigston Council, UK (@5ila5)
- added New York City, USA (Thanks @domdomegg)
- added Islington Council, UK (Thanks @domdomegg)

## Fixed sources

- fixed chiltern_gov_uk: please move to iapp_itouchvision_com (thanks @craigsblackie)
- fixed Oxford city, Failing for some addresses (thanks @tboby)
- fixed okc_gov by using an inoffical server by @sanctas
- fixed real_luzer_ch (@5ila5)
- fixed kirlees_gov_uk not working for some addresses (@5ila5)

## Modified Sources

- a_region_ch some backend changes, bin types might be renamed
- renfrewshire_gov_uk shows correct dates if multiple waste  types are collected at one day (thanks @JamiePhonic)
- umweltverbaende_at allows to define multiple calendars in GUI configuration (@5ila5)




## [2.1.0] - 2024-08-18

# General improvements

- config_flow now asks whether to show the quite complicated sensor & customize window (@5ila5)
- fixed a bug where config_flow sensor configuration would suggest invalid waste_types if they contain whitespace at the start or end of the string.
- (re) added the fetch_data service, not present for GUI configurations
- fixed a bug where GUI senosors would just ignore details_format and not show future collections after a HA restart

# Sources

## Added Sources

- added ICS documentation for Brent Council, UK (thanks @johnnieblows)
- added St. Albans, UK (@5ila5)
- added Apss by imactivate serving Leads/Rotherham/Luton/Fenland , UK (@5ila5)
- added Mölndal, Sweden (thanks @bratanon)
- added Borås, Sweden to edpevent (thanks @morotsgurka)
- added Fosen, Norway (@5ila5)
- added Rotorua lakes. NZ (thanks @PMKA)
- added Reno Djurs, Denmark (thanks @MTrab)
- added App Moje Odpady, Poland (@5ila5)
- added Stirling, Australia (@5ila5)
- added Västervik, Sweden (@5ila5)
- added Arun, UK (thanks @whi-tw)
- added Whitehorse, Australia (@5ila5)
- added Rd4, Netherlands (@5ila5)
- added Highpeak, UK (@5ila5)
- added Charnwood, UK (@5ila5)
- added Frankenberg, Germany (@5ila5)
- added Lobbe App, Germany (@5ila5)
- added Odense, Denmark (thanks @frederikrosenberg)
- added Gifhorn, Germany (@5ila5)
- added Antrim and Newtownabbey, UK (@5ila5)
- added Luleå, Sweden (@5ila5)
- added West Oxfordshire, UK (@5ila5)
- added CIDIU S.p.A., Italy (thanks @glaaze)
- added Il Rifiutologo, Italy (thanks @fabio-garavini)
- added ICS documentation for Jena, Germany (thanks @c-mellueh)
- added Malvern Hills + Worcester City, UK (@5ila5)
- added ICS documentation for Chemnitzer Land (@shering1988)
- added Orillia, Canada (@5ila5)
- added ICS documentation for GDA Amstetten, Austria (thanks @tsparber)
- added Roslagsvatten, Sweden to edpevent_se (@5ila5)
- added City of Coburg, Germany (@5ila5)

## Fixed Sources

- fixed whittlesea_vic_gov_au (thanks @EthanBezz)
- fixed aha_region_de (@5ila5)
- fixed vivab_se not working with addresses in Falkenberg (@5ila5)
- fixed a_region_ch failing for some regions (@5ila5)
- Workingham, Australia, moved to new collection schedule (thanks @badguy99)
- fixed republicservices_com (@5ila5)
- fixed wokingham_gov_uk failing if collection day is Today (thanks @badguy99)
- fixed bielefeld_de only getting collections from next season (@5ila5)
- fixed South Kesteven, UK hardcoded address_id (thanks @inconspicuous-name)
- fixed muellmax_de not working for some regions (@5ila5)


## Improved Sources

- c_trace_de support of abfall keyword to filter out specific waste types, not filterable by customize because they have the same name (thanks @funknerGER)




## [2.0.1] - 2024-07-18

This is a minor release which will replace the 2.0.0 release as this one specifies a minimum HA version

# Release notes of 2.0.0
# Big News

We now support GUI configuration, it could not be tested with every source, so please report any issues on GitHub

added by @dan-r,  @mampfes, @5ila5

## Breaking Changes

- Removed vejle_dk and favrskovforsyning_dk (introduced 1.49.0) in favor of affaldonline_dk
- highland_gov_uk parameter changed from recod_id to uprn (take a look into the new documentation)

## Added Sources

- added Frankston, Australia (thanks @b-goold)
- added affaldonline_dk, Denmakr (thanks @danielklejnstrup)
- added Southkesteven, UK (@5ila5)
- added monaloga.de, Germany (@5ila5)
- added Hull, UK (@5ila5)
- added Pronatura Bydgoszcz, Poland (thanks @jestempablo)
- added Wychavon, UK (@5ila5)
- added Ards and North Down Borough Council (@5ila5)
- added ICS documentation for AWG Bassum / LK Diepholz, Germany (thanks @engels0n)
- added ICS documentation for Steinburg, Germany (@5ila5)
- added ICS documentation for Noardeast-Fryslân & Dantumadiel, Netherlands (thanks @ HA community user: htahta)
- added Townsville, Australia (@5ila5)
- added Solihull, UK (@5ila5)
- added Darlington, UK (@5ila5)
- moved Poznań from sepan_remondis_pl to its own source (thanks @Tom61680, @5ila5)
- added City of Darebin, Australia (thanks @joshuapmorgan)
- added Vale Of Glamorgan Council, Wales, UK (@5ila5)
- added Impactapps, Australia (thanks @morganpollock)
- moved abfall_havelland_de from ICS to a dedicated source as ICS source did not work properly (@5ila5)
- added Cockburn, Australia (thanks @jbyway)
- added  NVAA, Sweden (thanks @williamhogman)
- added ICS documentation for Kredsløb, Denmark (@5ila5)
- added Vestforbrænding, Denmark (thanks @mbendtsen)
- added Added Newark & Sherwood, UK (thanks @calvind80)
- added ICS documentation for Landkreis Amberg-Sulzbach, Germany (@5ila5)

## Improved Sources

- denbigshire_gov_uk moved to new API (@5ila5)
- awido_de address search is now case-insensitive (@5ila5)
- ecoharmonogram_pl now supports more municipalities by supporting it's android app API (@5ila5)

## Fixed Sources

- fixed lewisham_gov_uk (@5ila5)
- fixed highland_gov_uk (@5ila5)
- fixed stevenage_gov_uk (thanks @adam-prickett)
- fixed portenf_sa_gov_au (@5ila5)
- fixed ashfield_gov_uk with a complete rewrite (@5ila5)
- fixed wyreforestdc_gov_uk (requires new configuration) (@5ila5)
- fixed Hawkesbury NSW, Australia (thanks @zzznz27)
- fixed broxbourne_gov_uk (thanks @SimonLeigh)
- fixed App_AbfallPlus_de (thanks @ReneNulschDE)

# New fixes after 2.0.0

## Breaking changes

- Removed Newport City, UK source, please move to iweb_itouchvision_com
- Removed Middlesbrough, UK, please move to recollect with ical source

## Deprecated

- SSAM and UPSALLA, Sweden should move to the new edpevent_se source but the old configs still work for now.

## Added sources

- added East Lothian, UK (@5ila5)
- added Stroud District Council, UK (@5ila5)
- added AHK Heidekreis (thanks @ReneNulschDE)
- added edpevent and merge SSAM and Uppsalavatten (thanks @morotsgurka)

## Fixed source

- fixed bug in broxtowe_gov_uk only affecting a few addresses (@5ila5)
- fixed circulus_nl (@5ila5)
- fixed app_abfall_plus failing if a street contains a tab (@5ila5)
- fixed api_golemio_cz could not be configured in GUI (@5ila5)
- fixed ICS GUI configuration would not work with params argument (@5ila5)
- added RESO GMBH, Germany (@5ila5)
- fixed kwu_de may match wrong address (@5ila5)
- fixed was_wolfsburg_de (@5ila5)
- fixed Newport by moving to iweb_itouchvision_com (thanks @ReneNulschDE)
- fixed Manchester_UK (thanks @ReneNulschDE)

## Improves sources

- alw_wf_de matches case-insensitive and `str.` as `straße` and the other way around (@5ila5)




## [2.0.0] - 2024-07-13

# Big News

We now support GUI configuration, it could not be tested with every source, so please report any issues on GitHub

added by @dan-r,  @mampfes, @5ila5

## Breaking Changes

- Removed vejle_dk and favrskovforsyning_dk (introduced 1.49.0) in favor of affaldonline_dk
- highland_gov_uk parameter changed from recod_id to uprn (take a look into the new documentation)

## Added Sources

- added Frankston, Australia (thanks @b-goold)
- added affaldonline_dk, Denmakr (thanks @danielklejnstrup)
- added Southkesteven, UK (@5ila5)
- added monaloga.de, Germany (@5ila5)
- added Hull, UK (@5ila5)
- added Pronatura Bydgoszcz, Poland (thanks @jestempablo)
- added Wychavon, UK (@5ila5)
- added Ards and North Down Borough Council (@5ila5)
- added ICS documentation for AWG Bassum / LK Diepholz, Germany (thanks @engels0n)
- added ICS documentation for Steinburg, Germany (@5ila5)
- added ICS documentation for Noardeast-Fryslân & Dantumadiel, Netherlands (thanks @ HA community user: htahta)
- added Townsville, Australia (@5ila5)
- added Solihull, UK (@5ila5)
- added Darlington, UK (@5ila5)
- moved Poznań from sepan_remondis_pl to its own source (thanks @Tom61680, @5ila5)
- added City of Darebin, Australia (thanks @joshuapmorgan)
- added Vale Of Glamorgan Council, Wales, UK (@5ila5)
- added Impactapps, Australia (thanks @morganpollock)
- moved abfall_havelland_de from ICS to a dedicated source as ICS source did not work properly (@5ila5)
- added Cockburn, Australia (thanks @jbyway)
- added  NVAA, Sweden (thanks @williamhogman)
- added ICS documentation for Kredsløb, Denmark (@5ila5)
- added Vestforbrænding, Denmark (thanks @mbendtsen)
- added Added Newark & Sherwood, UK (thanks @calvind80)
- added ICS documentation for Landkreis Amberg-Sulzbach, Germany (@5ila5)

## Improved Sources

- denbigshire_gov_uk moved to new API (@5ila5)
- awido_de address search is now case-insensitive (@5ila5)
- ecoharmonogram_pl now supports more municipalities by supporting it's android app API (@5ila5)

## Fixed Sources

- fixed lewisham_gov_uk (@5ila5)
- fixed highland_gov_uk (@5ila5)
- fixed stevenage_gov_uk (thanks @adam-prickett)
- fixed portenf_sa_gov_au (@5ila5)
- fixed ashfield_gov_uk with a complete rewrite (@5ila5)
- fixed wyreforestdc_gov_uk (requires new configuration) (@5ila5)
- fixed Hawkesbury NSW, Australia (thanks @zzznz27)
- fixed broxbourne_gov_uk (thanks @SimonLeigh)
- fixed App_AbfallPlus_de (thanks @ReneNulschDE)




## [1.49.0] - 2024-06-15

## General improvements

- removed deprecated HA function call (@5ila5)
- removed warning for blocking call by: Importing from thread instead event loop (thanks @larena1)
- fixed bug where `random_fetch_time_offset: 0` would not work (@5ila5)
- add day_offset parameter to source configuration (@5ila5)
- improve error message if source_index is out of range (@5ila5)

## Added sources

- added Birmingham City Council, UK (thanks @dannya)
- added ICS documentation for Herten, Germany (@5ila5)
- added Austin, US to recollect documentation (thanks @dhicock)
- added Renfrewshire council, UK (thanks @ScottMcGready)
- added East Ayrshire, UK (thanks @ScottMcGready)
- added North Ayrshire, UK (thanks @ScottMcGready)
- added Kiertokapula, FInland (thanks @developerfromjokela)
- added Borough of Broxbourne Council, UK (thanks @SimonLeigh)
- added city of Bromsgrove, UK (thanks @MrMaxP)
- added ICS documentation for Gedling Borough Council, UK (unofficial) (thanks @jamesmacwhite)
- added Victoria Park, Australia (thanks @jedimonkey)
- added Favrskovforsyning, Denmark (thanks @danielklejnstrup)
- add ICS documentation for awd_online_de (@5ila5)
- added Vejle, Denmark (thanks @danielklejnstrup)

## Fixed sources

- fixed glasgow_gov_uk (thanks @shinrath)
- fixed mansfield_vic_gov_au error for some addresses (thanks @tathamoddie)
- fixed bsr_de returns collection dates one day later (@5ila5)
- fixed maidstone_gov_uk (@5ial5)
- fixed app_abfallplus_de for apps that show a lot of collection types below a Sondermüll Headline
- fixed ecoharmonogram_pl not working correctly for all streets (thanks @pawelhulek)
- fixed awn_de may cause problems with ssl verification (thanks @scoop)

## Improved sources

- maldon_gov_uk should now include current day collections (@5ila5)
- ashford_gov_uk now shows collections that are due 'Today' (@5ila5)




## [1.48.0] - 2024-05-04

# General changes

- removed deprecated method call

# Breaking changes

- Zollernalbkreis moved service. The dedicated source is deleted. Please migrate to the [ICS version](https://github.com/mampfes/hacs_waste_collection_schedule/blob/master/doc/ics/abfall_io_ics.md) Or the [APP backend](https://github.com/mampfes/hacs_waste_collection_schedule/blob/master/doc/source/app_abfallplus_de.md)


# Improved Sources

- renoweb_dk now supports include_ordered_pickup_entries argument (thanks @syre)

# Fixed Sources

- fixed aucklandcouncil_govt_nz (thanks @nicwise)
- fixed recycleapp_be (@5ila5)
- fixed ecoharmonogram_pl selected wrong town if multiple towns matched search (@5ila5)
- fix harringey_gov_uk not working for addresses that list communal collections (@5ila5)
- **fixed AppAbfallPlusDE** (thanks @ReneNulschDE)
- fixed AWLNeuss_DE (thanks @ReneNulschDE)
- fixed gateshead_gov_uk (@5ila5)
- fixed sepan_remodis_pl returning wrong dates (@5ila5)
- fixed ashford_gov_uk (@5ila5)

# Added Sources

- added ICS documentation for ESG Soest, Germany (thanks @affeldt28)
- added ICS documentation for Stadt Mainhausen, Germany (thanks @bloodscript)
- added Flintshire, United Kingdom (@5ila5)
- added Landkreis Spree-Neiße, Germany (thanks @homeassist24)
- added Gmina Miekinia, Poland  (thanks @marczykm)
- added Hawkesbury NSW, Australia (thanks @zzznz27)
- added ICS documentation for AWP Pfaffenhofen an der Ilm, Germany (thanks @computeralex92)
- added North Yorkshire - Scarborough, UK (thanks @ReneNulschDE)
- added Eastleigh Borough, UK (@5ila5)
- adding ICS documentation for St. Pölten, Austria (thanks @AleXXw1)
- added Sutton Council, London, UK (@5ila5)
- added West Northamptonshire council, UK (@5ila5)




## [1.47.0] - 2024-04-07

# Fixed sources

- fixed stavanger_no (@5ila5)
- fixed Chichester District Council (thanks @pmuir)
- fixed barnsley_gov_uk failing if date is 'Today' (@5ila5)
- basingstoke_gov_uk now shows a warning instead of failing completely if one collection type does not show a valid date (@5ila5)
- app_abfallplus_de now shows all collection schedules if you can select multiple different rhythms in the app (@5ila5)
- fixed aha_region_de for some addresses (@5ila5)
- fixed braintree_gov_uk only worked once (thanks @amildenhall)
- fixed rctcbc_gov_uk showing a lot of wrong collection events (@5ila5)
- fixed braintree_gov_uk breaking for some addresses (thanks @S33G)
- fixed merri_bek_vic_gov_au (@5ila5, thanks @superdeadguy)
- fixed static weekdays not working correctly (@5ila5)

# Added sources

- added Falkenberg and Varberg, Sweden (thanks @pid00)
- added Mosman Council, Australia (thanks @cemilbrowne)
- added Hornsby Shire Council, UK (thanks @sh00t2kill)
- added Tkeliai, Lithuania (thanks @elijusgust)
- added Port Stephens Council, Australia (thanks @sh00t2kill)
- added Knox City Council, Australia (thanks @DavidSpackman)
- added BCP Council, UK (thanks @jeromehettich)
- Added hubert schmid gmbh, Germany (thanks @MichaelAlt)
- Added staffordbc, UK (thanks @bicciess)

# Improved sources

- bradford_gov_uk now supports integer UPRNs (@5ila5)
- westberks_gov_uk now supports food waste (thanks @Jonnobrow)
- jumind_de uses a "new" API for getting collection Dates, which fixed a bug where entries appeared multiple times for some addresses (@5ila5)




## [1.46.0] - 2024-03-04

# General improvements

- wrong source names now lead to only one instead of two errors in the logs (thanks @ReneNulschDE)
- added `multiple` wrapper source to include multiple sources as one calendar entity

# Beaking changes

- renosyd_dk uses new API and breaks existing configurations using renosyd_dk (thanks @carlreid)

# Deprecated Sources

- art_trier_de fixed issue for some regions, marked as deprecated.  Please move to the [ICS source](https://github.com/mampfes/hacs_waste_collection_schedule/blob/master/doc/ics/art_trier_de.md) (@5ila5)

# Added Sources

- Insert-IT replaces Mannheim & Offenbach, Germany (thanks @derDeno)
- added Hounslow Council, UK (@5ila5, thanks @kiranbhakre)
- added ICS documentation for Bamberg, Germany (@5ila5)
- added North Northamptonshire, UK (@5ila5)
- added Barnsley Council, UK (@5ila5)
- added Shropshire Council, UK (@5ila5)
- added Bürgerportal AWL Neuss (thanks @kueps)
- added ICS documentation for canton of Zürich (@5ila5)
- added Denbighshire, UK (thanks @cimeson)
- added ICS documentation for LK Freising, Germany (thanks @rgaida)
- added Northyorks Selby, UK (@5ila5)
- added Tauranga City Council, NZ (thanks @Kronoc123)
- added Tunbridge Wells, UK (@5ila5)
- added AWM München, Germany (thanks @ReneNulschDE)
- added tonnenleerung_de, Germany (@5ila5)
- added ICS documentation for Unstrut-Hainich-Kreis, Germany (thanks @rine77)
- added Stirling, UK (thanks @nagug)
- added Nwleics, UK (thanks @heyiamluke)
- added ICS documentation for Emden, Germany (@5ila5)
- added ICS documentation for Erftstadt, Germany
- added Rudna u Prahy, Czechia (thanks @danoh)
- added RenoWeb, supporting multiple municipalities, Denmark (thanks @r-poulsen)
- added api.golemio.cz, Prague (thanks @sairon)
- added ICS documentation for AZV Hof (@5ila5)
- added ICS documentation for Vogtland (@5ila5)
- added East Devon District Council, UK (thanks @SimonRice)
- added Fylde Council, UK (thanks @j-webb)
- added London Borough of Newham (thanks @richkershaw)


# Fixed Sources

- fixed recycleapp_be (thanks @janholbrouck)
- fixed portenf_sa_gov_au (@5ila5)
- fixed mamirolle_info (thanks @AghilasMessara)
- fixed oxford_gov_uk (thanks @ReneNulschDE)
- fixed fix wastenet_org_nz (@5ila5)
- fixed awido_de which was broken for at least one region (@5ila5)
- fixed moray_gov_uk (thanks @dewet22)
- fixed heilbronn_de (@5ila5, thanks @hubelbubel)
- fixed miljoteknik_se (@5ila5)
- fixed ICS breaking on February 29th in a leap year (@5ila5)

# Improved Sources

- removed unnecessary web request from muellmax_de (@5ila5)
- fixed end of year/next year logic for uttlesford_gov_uk logic (thanks @dearlove)
- added city argument to srvatervinning_se (thanks @clind922)




## [1.45.1] - 2024-01-26

# Quick Fix

- remove dependency shaply (numpy) as it conflicted with some unofficial HA installations

# Others


## Fixed sources

- Fix buergerportal_de bedburg (thanks @shelker)
- Updated AWHas ICS Documentation (thanks @auenkind)
- Fixed lrasha_de (thanks @steffenrapp)
- fixed blacktown_nsw_au_gov (thanks @ReneNulschDE)
- fixed exeter_gov_uk (thanks @ReneNulschDE)

## Added sources

- added London Borough of Barking and Dagenham (thanks @MrGench)
- added ICS source Stadtwerke Hürth
- added Hutt City Council, NZ (thanks @meringu)

## Improved Sources

- Fix Cheshire East Garden Waste naming (thanks @greghesp)




## [1.45.0] - 2024-01-15

## Sensor Improvements

- details_format now supports value "hidden" (thanks @swoga)

## Added sources

- added source rambo_se (@5ila5)
- added proper ICS documentation for Muensingen, Bern, Switzerland (thanks @splattner)
- added ICS documentation for Vancouver, Canada
- added source Lunds renhållningsverk, Sweden (thanks @VermiumSifell)
- added source Blackpool Council, UK (thanks @incognitojam)
- added documentation for multiple regions supported by jumomind_de (@5ila5)
- added Yarra Ranges Victoria, Australia (thanks @bdog720)
- added Swansea Council, UK (thanks @pe5er)
- added ICS documentation for ekm mittelsachsen (thanks @ksandig)
- added ICS documentation for Contarina, Treviso, Italy (thanks @CremaLuca)
- added ICS documentation for Kreis Plön (thanks @benjaminangerer)
- added ICS documentation for Gipsprojekt/Heidelberg (@5ila5)
- added ICS documentation for multiple Austrian areas: muellapp.com (thanks @fprokop)
- added Kreis Unna to AbfallnaviDe (thanks @maxirnilian)
- added City of Ballarat, Australia (thanks @jamhos)
- added ICS documentation for worms_de (thanks @omphteliba)
- added source Hobsons Bay City Council in VIC, Australia (thanks @MrBretticus)
- added source Redland City Council Australia
- added Lichfield District, UK (thanks @Troon)
- added  Merri-bek City Council in VIC, Australia (thanks @actuallydamo)
- added London Borough of Harrow, UK (thanks @AitorDB)
- added Winnipeg MB, Canada (thanks @coreyjansen)
- added Moray Council, UK (thanks @dewet22)
- added Montreal, UK (thanks @julienboriasse)
- added Gästrikland, Sweden (thanks @emiltorp)
- added Bedburg, Germany to buergerportal_de (@5ila5)

## Fixed sources

- fixed mojiodpadki.si (thanks @akomelj)
- fixed hausmuell_info for Erfurt (@5ila5, thanks @panteLx and @SavageCore) 
- fix rushmoor_gov_uk (@5ila5, thanks @panteLx)
- fixed minrenovasjon_no (@5ila5)
- fixed offenbach_de (thanks @deese)
- fixed renosyd_dk (thanks @lexitus)
- fixed geelongaustralia_com (thanks @dtbell91)
- fixed zva_wmk_de (@5ila5, thanks @Demel75) 
- fixed wirral_gov_uk (thanks @mikestir)
- fixed sysav_se ( @5ila5)
- fixed abfallnavi_de did not work for some regions like Unna (@5ila5)
- fixed stavanger_no (@5ila5)
- fixed Tonbridge & Malling, UK not showing next year collections (@5ila5)
- fixed Westberks, not showing next year collections (@5ila5)
- fixed fix_was_wolfsburg_de (@5ila5)
- fixed abfallwirtschaft_pforzheim_de properly collect next years data (@5ila5)
- fixed ccc_govt_nz not respecting holiday overwrites (thanks @georgenell)
- fixed movar_no (thanks @seedzero)
- fixed awb_bad_kreuznach_de (@5ila5)
- fixed karlsruhe_de (thanks @alu-ka / @5ila5)  
- fix fccenvirounment_co_uk for harbourough region (@5ila5)

## Source improvements

- sbazv_de does not show every event twice now
- muellabfuhr_de now supports district and street parameter (thanks @MedicusOne)
- dudley_gov_uk now respects xmas holidays
- app_abfallplus_de added corner case fix (thanks @neffs)
- cornwall_gov_uk now supports garden waste collections
- abfall_zolleralbkreis_de now supports city/street NAMES, removed types argument (@5ila5)
- abfall_lippe_de now fetches next year in December (@5ila5)
- abfallwirtschaft_vechta_de now fetches next year in December (thanks @snow2k9) 
- bsr_de now fetches next year in November & December and Christmas tree collections (thanks @tr4nt0r)
- basildon_gov_uk, now uses new API, Allows to use UPRN (thanks @Eyeanman)
- updated nuernberger_land_de documentation for new address id format (thanks @flushbug)
- update tewkesbury_gov_uk to use the new API switching to UPRN instead of postcode is recommended (thanks @tribey2)
- geoport_nwm_de now returns all collections (@5ila5)




## [1.44.0] - 2023-12-02

# General Improvements

- Allow to use other fields than summary in ical source for event title

# Sources 

## Added sources

- added source Warwick District Council, UK (thanks @dt215git)
- added source Erd, Hungary (thanks @TMShader)
- added source TBV Velbert, DE (thanks @ndt)
- added source Adur & Worthing Councils (thanks @kdavis)
- added Recycle Coach documentation for Aurora, ON, Canada (thanks @EthanGe77)
- added source cederbaum_de, Braunschweig paper collection (thanks @pogross)
- added source Edlitz, Austria  (thanks @dt215git)
- added source Blacktown City Council, Australia (thanks @rayoz12)
- added ICS documentation for abikw_de (@5ila5)
- added ICS documentation for Anglesey, UK (@5ila5)
- added ICS documentation for Moreton Bay, Australia (@5ila5)
- added source BIR, Norway (thanks @odin-h)
- added source haringey_gov_uk (thanks @marcjay)
- added ICS documentation for Frechen, Germany (thanks @panteLx)
- added source to read in json files created by [UKBinCollectionData](https://github.com/robbrad/UKBinCollectionData) (thanks @dt215git)
- added source Lancaster City Council, UK (thanks @WillFantom)
- add source County Borough Council (thanks @tomusher)
- add source Alchenstorf, CH (thanks @1337hium)

## Fixed sources

- fixed northlincs_gov_uk (thanks @dt215git)
- fixed source pgh.st (thanks @gazpachoking)
- fixed bristol_gov_uk failing on some collections (thanks @johnbutton1200)
- fixed mamirolle info (thanks @AghilasMessara)
- fixed stockton_gov_uk for some addresses (thanks @deanlongstaff)
- fixed newcastle_staffs_gov_uk (thanks @dt215git)
- fixed redbridge_gov_uk (thanks @chrisns)
- fixed bristol_gov_uk (thanks @M21B8)
- fixed staedteservice_de (@5ila5)
- fixed zva_sek_de (thanks @HolliDolli)
- fixed wokingham_gov_uk (thanks @badguy99)
- fixed waverley_gov_uk and northherts_gov_uk not properly checking house number any more (@5ila5)
- fixed portsmouth_gov_uk (@5ila5)
- fixed cardinia_vic_gov_au (thanks @Zachoz)
- fixed citiesapps, now requires authentication (@5ila5) 
- fixed midsussex_gov_uk (@5ila5)
- fixed rh_entsorgugn_de (@5ila5)

## Improved sources

- updated dudley_gov_uk (thanks @dt215git)
- improved Republic Services (thanks @dt215git)
- ICS source fixed a issue with reoccuring and excluded events (@5ila5)
- abfallnavi_de fixed a bug where only events in the next calendar year where returned for some very limited addresses (@5ila5)
- karlsruhe_de now supports the ladeort argument (thanks @acn128)
- nsomester_gov_uk now shows the next two collections of each type (@5ila5)
- southampton_gov_uk removed duplicate entries (thanks @paulschmeida)
- app_abfallplus_de now supports the bezirk parameter (@5ila5)




## [1.43.0] - 2023-10-17

# added sources

- awigo_de Landkreis Osnabrück, Germany (@5ila5)
- Yorkshire Council - Hambleton, UK (@5ila5)
- Allerdale, UK (thanks @dt215git)
- FKF Budaörs, HU (thanks @TMShader)
- Wokingham, UK (thankgs @dt215git)
- West and Chester, UK (thanks @bbrks)
- GVA Baden, Austria (thanks @dt215git)
- Enzkreis, Germany ICS documentation (@5ila5)
- Tameside, UK (thanks @dt215git)
- FKF Budapest, HU (thanks @TMShader)
- Lincoln, UK (@5ila5)
- Mansfield, UK (thanks @dt215git)
- Mamirolle, France (thanks @AghilasMessara)
- AHE, Germany (@5ila5)
- ICS source abfall_app_net (@5ila5)
- add source umweltverbaende.at  serving multiple municipalities (thanks @dt215git)
- ICS source eva_abfallentsurgung_de (thanks @benidiet)
- ICS source ALBA Braunschweig (@5ila5)
- add source mansfield.vic.gov.au (thanks @tathamoddie)
- add source app_abfallplus_de which supports a lot of apps provided by abfallplus, Germany (@5ila5)
- add source for Hart District Council (thanks @iangregory)
- add source Shellharbour Waste, AU (thanks @daffster) 

# source fixes

- fixed cities_apps_com (@5ila5))
- fixed recyclecoach_com does not display canceled events anymore
- fixed minor bug in Croydon, UK (thanks @dt215git)
- fixed bielefeld_de (@5ila5)
- fixed SRV återvinning (thanks @FedericoKlappenbach)
- fix Inner West AU displaying wrong collection dates (@5ila5)
- fixed okc_gov requests being blocked (@5ila5)
- minor fix for whittlesea_vic_gov_au (thanks @mikz-t)

# sources flagged deprecated

- source `scheibbs_umweltverbaende_at` and `baden_umweltverbaende_at` are deprecated and may be removed in the future please migrate to the new `umweltverbaende_at` source


# minor source improvements/fixes 

- renosyd_dk now shows all collection (previously missing "240 L") (thanks @LasseLegarth)
- Maroondah VIC AU use new system (old configurations should still work) (thanks @DanAE111)
- add Morris, MB, Canada to recollect documentation (thanks @JamesGiesbrecht)
- fixed issue with c_trace_de, added `gemeinde` parameter (@5ila5) 
- fixed not listed collections for southglos_gov_uk (thanks @AlexCPU)




## [1.42.0] - 2023-08-30

# General improvements

Added `event_index` as sensor parameter (@5ila5)

# Sources:

## new sources

- add source Renosyd, Denmark (thanks @lexitus)
- add source Dunedin, Otago, NZ (thanks @dt215git)
- add source Windsor & Maidenhead, UK (@5ila5)
- add source KIng's Lynn & West Norfolk, UK (thanks @dt215git)
- add source Landkreis Kusel, Germany (@5ila5)
- add source Stratford DC, UK (thanks @12pt)
- add source Burnley, UK (thanks @dt215git)
- add _unofficial_ source Chiemgau Recycling (thanks @cebor)
- add ICS source documentation Kreisstadt Groß-Gerau (thanks @thebub)
- add source Hamilton City, NZ (thanks @danzel)
- add source iTouchVision (Somerset + Test Valley), UK (thanks @dt215git)
- add source Woking Borough Council / Joint Waste Solutions, UK (thanks @dt215git)
- add source Kreis Lippe, Germany (@5ila5)
- add source Kreis Emsland, Germany (@5ila5)
- add source Cardiff, UK (thanks @sgsabbage)
- add source Aylesbury Vale District Council, UK (thanks @dt215git)
- add source GVU Scheibbs, Austria (thanks @dt215git)
- add source Calgary, AB, Canada (thanks @adechant)
- add source Stoke, UK (thanks @bbr111)
- added support for 'subcouncils' of innerwest.nsw.gov.au 
- added source Crawley, UK (@5ila5)
- added source East Renfrewshire, UK (thanks @EuanFH)
- added source Rhondda Cynon Taf, UK (thanks @dt215git)
- add source London Borough of Camden (@5ila5)
- add source Dudley, UK (thanks @dt215git)
- add source Gwynedd Council, UK (@5ila5)
- add source Durham County Council, UK (thanks @dt215git)
- add source Sandnes, Norway (@5ila5)
- add source iris-salten, Norway serving multiple municipalities (@5ila5)

## Fixes:

- fixed ssl error of CmCityMedia (thanks @Newspicel)
- fixed bug with recyclecoach_com when using not all capitalized district_id (thanks @smffraser (fixed by @5ila5))
- fixed Norfolk and Broadland
- now verifying SSL for kwu_de 
- fixed source eastriding_gov_uk (thanks @dt215git)
- fixed source cherwell_gov_uk (thanks @dt215git)
- fixed source basingstoke_gov_uk (@5ila5)
- fixed source hausmuell_info, that did not work correctly for some `subdomain` with `ortsteil` containing special characters (@5ila5)
- fixed source samilio_se (@5ila5)
- fixed source nottingham_city_gov_uk (thanks @jwhitbread)
- fixed source exeter_gov_uk (thanks @dt215git)
- fixed source maroondah_vic_gov_au (thanks @lyonzy)
- fixed source lakemac_nsw_gov_au (thanks @lachlan-stevens)
- fixed source Exeter, UK (thanks @AtomBrake)
- fixed source midsussex_gov_uk (@5ila5)

## minor improvements:

- Update warszawa19115_pl to use new API (thanks @FliesWithWind)
- bristol_gov_uk now shows collections that are due "today" (@5ila5)




## [1.41.0] - 2023-07-14

BREAKING CHANGES
- removed stadt_willich_de (not working anymore) Please migrate to the abfallnavi source
- Norfolk and Broadland Does not work for this release if you use the `Norfolk and Broadland` source skip this update or install the master version

ADDED
- add source North Kesteven, UK (thanks @dt215git )
- add source East Riding, UK (thanks @dt215git) 
- add source Bath & North East Somerset, UK (thanks @trvrnrth)
- add source Maidstone, UK (thanks @CalamityJames)
- add source Wealden County Council, UK (thanks @ryanbdclark)
- add ICS source HWS Halle, Germany (thanks @pomeloy)
- add source Redbridge, UK (thanks @chrisns)
- add ICS source Reutlingen, Germany (thanks @QWellCOD)
- add ICS source Trondheim, Norway (@5ila5)
- add source my waste mobi, USA (thanks @expl0ratory)
- add source mags Mönchengladbach, Germany (thanks @fr34kyn01535)
- add source Ashford, UK (@5ila5)
- add source Australian Capital Territory, Australia (thanks @eddster2309)
- add source Logan City Council, Australia (thanks @sh-nguyen)
- add source Broxtowe County, UK (@5ila5)
- add source Armadale WA, Australia (@5ila5)
- add source South Holland District Council, UK (@5ila5)
- add source Warrington, UK (thanks @PJnes)
- add source Highland, Scotland, UK (@5ila5)
- add documentation for Kulmbach to awido_de (thanks @raphaelheinz)

Fixes/improvements:
- fix aberdeenshire_gov_uk (thanks @dt215git)
- improve thehills_nsw_gov_au argument searching (@5ila5)
- eastherts_gov_uk Fixing variable names and add support for garden waste (thanks @WhimsySpoon)
- south_norfolk_and_broadland_gov_uk.py add better configuration options (@5ila5)
- awb_bad_kreuznach add support for the new App (@5ila5)
- fixed northlincs_gov_uk (thanks @dt215git)
- fixed documentation for `use_dedicated_calendar` and `dedicated_calendar_title` (thanks @pomeloy)
- fixed Republic Services sometimes showing wrong pickup dates near holydays 
- fixed bielefeld_de after an URL change (thanks @janpfischer)
- add Mühldorf to awido_de source (@mampfes)




## [1.40.0] - 2023-05-21

- fix source grafikai_svara_lt (thanks @justasmalinauskas)
- add source fareham.gov.uk (thanks @Sam-Killgallon)
- add source reigate gov uk (thanks @JonReed)
- improved source infeo_at (thanks @dm82m)
- add source South Tyneside Council, UK (thanks @dt215git)
- add source Portsmouth, UK (thanks @sailseaplymouth)
- add source South Gloucestershire, UK (thanks @mitchelldyer)
- add source Lisburn and Castlereagh, UK (thanks @benlyall)
- add source Exeter, UK (thanks @dt215git)
- add source Wirral, UK (thanks @dt215git)
- fix ReCollect docu (thanks @kaechele)
- add source Kirklees council, UK (thanks @SplinterHead)
- add source Aberdeenshire, UK (thanks @dt215git)
- add source City of Kingston, VIC, Australia (thanks @dt215git)
- add source Potsdam, Germany (@5ila5)
- add source Croydon, UK (thanks @dt215git)
- better display previously supported services by source jumomind_de (@5ila5)
- add source Welwyn Hatfield Borough Council, UK (thanks @tevers200)
- add source Port Adelaide Enfield, South Australia (@5ila5)
- add source real_luzern_ch (thanks @StefanHuettenmoser)




## [1.39.0] - 2023-04-20

- add source Wrocław, Poland (thanks @jbortkiewicz)
- improve HVCgroep, NL source (thanks @se-bastiaan)
- add source Stockton-on-Tees Borough Council, UK (thanks @5ila5)
- fix Stevenage, UK (thanks @dt215git)
- add source hausmuell.info (thanks @5ila5)
- update campbelltown_nsw_gov_au (thanks @dstreefkerk)
- add Buckinghamshire Waste Collection (thanks @kanthamohan)
- add a lot of examples for ICS source
- add source AWB Main-Bingen (thanks @5ila5)
- improve source SSAM.se (thanks @stefan-jonasson)
- add source Cherwell District Council, UK (thanks @dt215git)
- add source Region Hannover, Germany (thanks @5ila5)
- improve source C-Trace.de (thanks @5ila5)
- added source Kiel, Germany (thanks @5ila5)
- adding source Bexley, UK (thanks @dt215git)
- add source basildon, UK (thanks @Eyeanman)
- add source CITIES, for a lot of Austrian cities (@5ila5)
- some more fixes and new sources. Thanks to all contributors. I will not list every change here anymore, because this causes too much effort.




## [1.38.0] - 2023-04-01

- fix awido_de to work correctly if no street specified (thanks @5ila5)
- add source Wigan Council, UK (thanks @dt215git)
- add source North Lincolnshire Council, UK (thanks @5il5a)
- add source Esch-sur-Alzette, Luxembourg (thanks @framesfree)
- add source Leicester City Council, UK (thanks @lwward)
- add VIVO Landkreis Miesbach to abfall.io wizard (thanks @macrojames)
- add support for weekdays to status source (thanks @5ila5)
- add week support to sysav_se (thanks @5ila5)
- add source Heilbronn, Germany (thanks @5ila5)
- fix missing dates in meinawb_de (thanks @Andre0512)
- add source Uppsala Vatten och Avfall AB, Sweden (thanks @Lance0095)
- add source London Borough of Merton (thanks @ryck)
- add source West Dunbartonshire Council, UK (thanks @AndrewBarber)
- add source Fenland District Council, UK (thanks @michaeljones32)
- add source City of Doncaster Council, UK (thanks @dt215git)
- add source East Northamptonshire and Wellingborough, UK (thanks @5ila5)
- add source Gateshead Council, UK (thanks @elibretto)
- add source Runnymede Borough Council, UK (thanks @sjpickup)
- add source Tonbridge and Malling Borough Council, UK (thanks @5ila5)
- add source Rotherham Metropolitan Borough Council, UK (thanks @5ila5)
- add source ASR Stadt Chemnitz, Germany (thanks @5ila5)
- add source Zweckverband Abfallwirtschaft Kreis Bergstraße, Germany (thanks @5ila5)
- add source Bristol City Council, UK (thanks @5ila5)
- add source AWB Abfallwirtschaft Vechta, Germany (thanks @5ila5)
- fix Campbelltown NSW, AU (thanks @dstreefkerk)
- add source Fife Council, UK (thanks @5ila5)
- add source Abfallwirtschaft Pforzheim, Germany (thanks @5ila5)
- add source KS Börde, Germany (thanks @MeisterBob)




## [1.37.0] - 2023-03-18

- add Landkreis Fulda to awido_de (thanks @stbkde)
- fix source Oldenburg (thanks @dt215git)
- add example for ICS source ZAH Hildesheim (thanks @King3R)
- add source Mid-Sussex District Council, UK (thanks @dt215git)
- add source Uttlesford District Council (thanks @dearlove)
- add source Poznań/Koziegłowy/Objezierze/Oborniki, Poland (thanks @piotrmilcarz)
- add Landkreis Aschaffenburg to awido_de (thanks @Rodelkoenig)
- add source North Herts Council, UK (thanks @gingemonster)
- add source Southoxon, UK (thanks @andrew-schofield)
- add source Liverpool City Council, UK (thanks @dearlove)
- add source Swindon Borough Council, UK (thanks @joshwillcock)
- add source Offenburg, Germany (thanks @deese)
- workaround for KWU Entsorgung Landkreis Oder-Spree (thanks @paschdan)
- add source London Borough of Bromley, UK (thanks @dt215git)
- add source Zweckverband Abfallwirtschaft Schwalm-Eder-Kreis (thanks @5ila5)




## [1.36.0] - 2023-03-01

- add source Schweinfurt, Germany (thanks @bbr111)
- add source ZAW-online, Germany (thanks @5ila5)
- add source EAD Darmstadt, Germany (thanks @5ila5)
- add source EGST to abfall.io, Germany (thanks @5ila5)
- add source ReMidt, Norway (thanks @5ila5)
- add source Basingstoke and Deane Borough Council], UK (thanks @dt215git)
- add Landkreis Weißenburg-Gunzenhausen to abfall.io (thanks @ChLah)
- add source AWV Isar-Inn (thanks @m4c3)
- add source Blackburn with Darwen Borough Council, UK (thanks @5ila5)
- add source Abfallwirtschaft Germersheim, Germany (thanks @5ila5)
- add source Herefordshire City Council, UK (thanks @Jab2870)
- add source City of Onkaparinga Council, Australia (thanks @nathanhaigh)
- add source Whittlesea City Council, Australia (thanks @jezzaaa)
- fix fetch_data service call
- add source Hume City Council, Australia (thanks @seedzero)
- add support for cmcitymedia.de, Germany (thanks @Newspicel)
- fix TLS issue with fccenvironment.co.uk (thanks @cpressland)
- add source Cardinia Shire Council, Australia (thanks @seedzero)
- extend ctrace_de source (thanks @5ila5)
- add source Movar IKS, Norway (thanks @seedzero)




## [1.35.0] - 2023-02-07

- add source Chichester District Council, UK (thanks @mikenorgate)
- add Glasgow City Council, UK (thanks @gingemonster)
- ics source: handle files with UTF BOM correctly
- add source Linköping - Tekniska Verken, Sweden (thanks @juppe1969)
- add source Region Gotland, Sweden (thanks @oskarannas)
- add source Oxford City Council, UK (thanks@rbrunt)
- add source Jönköping - June Avfall & Miljö, Sweden (thanks @arvjos)
- add source Maldon District Council, UK (thanks @gingemonster)
- add source Amber Valley Borough Council, UK (thanks @dt215git)
- add source South Derbyshire District Council, UK (thanks @gingemonster)
- add source Moji odpadki, Ljubljana, Slovenia (thanks @akomelj)
- add source Lake Macquarie City Council, Australia (thanks @bbr111)
- add source Wollongong City Council, Australia (thanks @daffster)
- add source Stavanger, Norway (thanks @bbr111)




## [1.34.0] - 2023-01-19

- fix braintree_gov_uk (thanks @BenSuskins)
- add source Wyre Forest District Council, UK (thanks @ConfusedTA)
- add source Grosswangen, Switzerland (thanks @bbr111)
- add source Newcastle under lyme, UK (thanks @dt215git)
- fix stadtreinigung_leipzig_de
- add source Abfallwirtschaft Stadt Fürth, Germany (thanks @sir106)
- fix missing waste type for c_trace_de (WZV)
- add Regensburg to awido_de (thanks @Jaegerstefan)
- add source Central Bedfordshire Council, UK (thanks @gingemonster)
- add source Harlow Council, UK (thanks @ConfusedTA)
- add Abfallwirtschaftsbetrieb Ilm-Kreis to ICS docu (thanks @immenz)
- add source Waverley Borough Council, UK (thanks @gingemonster)
- add source Münchenstein, Switzerland (thanks @r3turnNull)
- add source East Herts Council, UK (thanks @gingemonster)
- add source East Cambs District Council, UK (thanks @ConfusedTA)
- add source Newport City Council, UK (thanks @ConfusedTA)
- add source Maribyrnong Council, Australia (thanks @dpeluso)
- add source Stockport Council, UK (thanks @MuddyRock)




## [1.33.0] - 2023-01-06

- add source Ashfield District Council, UK (thanks @ConfusedTA)
- add source City of Gold Coast Council, Australia (thanks @TheBlackMini)
- add source AWB Kreis Ahrweiler, Germany (thanks @Andre0512)
- improve buergerportal_de (thanks @mirkolenz)
- add service providers to c_trace_de docu (thanks @dabenzel)
- fix kwu_de (thanks @maverickme)
- add source Abfallwirtschaft Nürnberger Land, Germany (thanks @jodli)
- split waste types for stadtservice_bruehl_de
- add source Salford City Council, UK (thanks @FilHarr)
- add source SWD Dillingen Saar, Germany (thanks @rubenkr)
- add Circulus, Netherlands (thanks @erik-jan-p)
- fix awb_oldenburg_de (thanks @chbartsch)
- add source Horsham District Council, UK (thanks @mystcb)
- add source Landskrona - Svalövs Renhållning, Sweden (thanks @troed)
- add source Southampton City Council, UK (thanks @dt215git)
- add source Telford and Wrekin Council, UK (thanks @alistairclare)




## [1.32.0] - 2022-12-30

- add source ART Trier, Germany (thanks @mirkolenz)
- add source Stadtservice Brühl, Germany (thanks @bbr111)
- add source Bracknell Forest Council, UK (thanks @cpressland)
- add source Braintree District Council, UK (thanks @cpressland)
- add source Abfallwirtschaft Werra-Meißner-Kreis, Germany (thanks @Demel75)
- awb_es_de: fetch all available ICS files (thanks @meilon)
- enhance hvcgroup_nl to support further Dutch municipalities
- add avalex and westland to ximmio_nl source
- remove defect source muenchenstein_ch
- remove defect source avl_ludwigsburg_de
- fix year transition issue for erlangen_hoechstadt_de
- fix year transition issue for elmbridge_gov_uk
- add source Nillumbik VIC, Australia (thanks @DanAE111)
- add source for Bürgerportal, Germany (thanks @mirkolenz)
  **NOTE**: This replaces the existing source for Cochem-Zell because it will not work anymore in 2023. Please upgrade your configuration.
- add source SRV Atervinning, Sweden (thanks @bbr111)
- add support for South Hams and West Devon, UK via fccenvironment_co_uk (thanks @cpressland)
- add source Landkreis Nordwestmecklenburg, Germany (thanks @fwinn)
- **improve documentation** (thanks @dt215git)
- add source Breckland Council, UK (thanks @bbr111)




## [1.31.0] - 2022-12-18

- add community support for ecoharmonogram_pl (thanks @tiwek)
- add source Maroondah City Council, Australia (thanks @DanAE111)
- add source Kauno švara, Lithuania (thanks @justasmalinauskas)
- add source London Borough of Lewisham, UK (thanks @barcar)
- add source Erlangen-Höchstadt, Germany (thanks @fwinn)
- add source RecycleSmart, Australia (thanks @calvinbui)
- add source KWU Landkreis Oder-Spree, Germany (thanks @maverickme)
- add examples for Bogenschütz to infea_at (thanks @dm82m)
- fix canterbury_gov_uk (thanks @GigaByte4711)
- add source Tewkesbury Borough Council, UK (thanks @Rohaq)
- add source Horowhenua District, New Zealand (thanks @craSH)`
- add support for multiple links to aw_harburg_de
- remove logging output for abfall_io
- add support for XML to umweltprofis_at
- add source Städteservice Raunheim/Rüsselsheim, Germany (thanks @ubl8)
- support to link a sensor to multiple sources
- add source Wermelskirchen, Germany (thanks @lal12)
- expand result for wiltshire_gov_uk (thanks @mcbalston)
- retrieve data of 1 year for canadabay_nsw_gov_au (thanks @calvinbui)
- add source Middlesbrough Council, UK (thanks @ximon)
- add source Kingston Council, UK (thanks @ximon)
- add source Abfall Neunkirchen Siegerland, Germany (thanks @bbr111)
- add source Toronto, Canada (thanks @constvariable)
- add source Korneuburg, Austria (thanks @53RT)




## [1.30.0] - 2022-11-24

- add source Südbrandenburger Abfallzweckverband (SBAZV), Germany (thanks @tj551955)
- fix aucklandcouncil_govt_nz (thanks @dt215git)
- adds districts to ecoharmogram (thanks @pawelhulek)
- add support for Limburg-Weilburg, Germany again (thanks @greenishhhh)
- add source City of Canada Bay Council, Australia (thanks @calvinbui)
- add source infeo.at - bogenschuetz-entsorgung.de (thanks @dm82m)
- add source Walsall Council, UK (thanks @dt215git)
- add source Sheffield City Council, UK (thanks @NSF12345)
- add source Landkreis Forchheim, Germany (thanks @fwinn)




## [1.29.0] - 2022-11-06

- fix chesterfield_gov_uk (thanks @dt215git)
- add source Richmondshire, North Yorkshire, UK (thanks @theanorak-keith + @dt215git)
- fix Wiltshire, UK (thanks @rust84)
- add new cities to abfallnavi_de (thanks @Mammut-Felix)
- fix recycleapp_be (thanks @dt215git)
- fix ecoharmonogram_pl (thanks @pawelhulek)
- add source Elmbridge Borough Council, UK (thanks @dt215git)
- add Umweltbetrieb Stadt Bielefeld, Germany (thanks @MFlasskamp)
- (temporary) fix awb_es_de (thanks @meilon)




## [1.28.0] - 2022-10-20

- add source Muenchenstein, BL, Switzerland (thanks @r3turnNull)
- add source Wyndham City Council, Australia (thanks @mukundv)
- fix chesterfield_gov_uk (thanks @dt215git)
- fix Oslo, Norway (thanks @dagingaa)
- fix Wuerzburg, Germany (thanks @tschlueter)
- fix Wiltshire, UK (thanks @eli-randi)
- add "Ostallgäu" to abfall_io wizard (thanks @ShadNex)
- add source Waipa District, New Zealand (thanks @DevilasNZ)
- add source Newcastle-Upon-Tyne, UK (thanks @SplinterHead)
- fix warszawa19115_pl (thanks @FliesWithWind)
- add Landkreis Bayreuth, Germany to abfall_io wizard (thanks @sti0)
- add source Abfallwirtschaft Neckar-Odenwald-Kreis, Germany (thanks @sti0)
- add source Landkreis Rhön Grabfeld, Germany (thanks @Random-Cow)




## [1.27.0] - 2022-10-02

- add source Oslo Kommune, Norway (thanks @ccsalvesen)
- add source KAEV Niederlausitz (thanks @aschobba)
- add example for Märkisch-Oderland to ics.md (thanks @Rocka84)
- add LK Traunstein to abfall.io wizard (thanks @abbe79)
- add London Borough of Bromley to ics (thanks @geozza123)
- add source ECO Harmonogram, Poland (thanks @pawelhulek)
- fix ccc_govt_nz (thanks @codyc1515)
- add Lübeck Entsorgungsbetriebe to ics (thanks @LennardPlay)
- add source Stevenage Borough Council, UK (thanks @mehstg)
- add source Stadt Willich, Germany (thanks @p-rintz)




## [1.26.0] - 2022-08-27

- add source Ronneby Miljöteknik, Sweden (thanks @crazzy)
- add support for ASO OHZ to Abfall.IO (thanks @misery)
- fix waste types for SSAM.se (thanks @vasaru)
- fix recycleapp.be (thanks @algra4)
- add source Rushmoor Borough Council, UK (thanks @SavageCore)
- add source Manchester City Council, UK (thanks @thinkl33t)
- remove python 3.10 type hints (to re-enable python 3.9 support)




## [1.25.0] - 2022-08-12

- add source South Norfolk and Broadland Council, UK (thanks @issy)
- update RepublicServices.com with yard waste marker (thanks @johnsonnc)
- add source Landkreis Schwäbisch Hall, Germany (thanks @steffenrapp)
- add source Min Renovasjon, Norway (thanks @ccsalvesen)
- add source Inner West Council, Australia (thanks @aaronpowell)




## [1.24.0] - 2022-07-31

- add source Guildford Borough Council, UK (thanks @brewston)
- add support for dedicated calendars per waste type (thanks @ejjoman)
- add source Melton City Council, Melbourne (thanks @ankycooper)
- add source for Republic Services, USA (thanks @DeadEnded)
- add source Wiltshire Council, UK (thanks @rust84)
- add source for static schedules (thanks @ejjoman)
- fix upcoming events in calendar (thanks @ejjoman)
- fix blocking call in source warszawa19115_pl (thanks @bertmelis)
- add source Canterbury City Council, UK (thanks @sultanhq)
- add source SSAM.se (thanks @vasaru)
- add source West Berkshire Council, UK (thanks @hdurdle)




## [1.23.0] - 2022-07-12

- fix TLS issue for bradford_gov_uk (thanks @medains)
- add source for Huntingdonshire District Council, UK (thanks @johnnieblows)
- update api endpoint for recycleapp_be (thanks @PieterVerledens)
- add source for Derby City Council, UK (thanks @Azelphur)
- add source for Nottingham City Council, UK (thanks @AaronJackson)
- add source for Chesterfield, UK (thanks @dt215git)
- fix wuerzburg_de (thanks @rikroe)
- add source for Cochem-Zell, Germany (thanks @mirkolenz)
- refactor ICS parser (thanks @mirkolenz)
- add support for regex for ICS source




## [1.22.0] - 2022-06-26

- new source North Somerset Council, UK (thanks @andrewbeaton)
- add support for devcontainer (thanks @ejjoman)
- new source Cornwall Council, UK (thanks @jaffakke)
- new source ALW Wolfenbüttel, Germany (thanks @envy)
- now source Harborough District Council, UK (thanks @dt215git)




## [1.21.0] - 2022-06-04

- fix source nawma_sa_gov_au
- add source scambs_gov_uk (thanks @dt215git)
- add source peterborough_gov_uk (thanks @skipishere)
- add source kuringgai_nsw_gov_au (thanks @dt215git)
- add source environmentfirst_co_uk (thanks @dt215git)
- add source belmont_wa_gov_au (thanks @robbo600)
- return date instead of datetime for banyule_vic_gov_au (thanks @ravngr)
- test_sources.py: test if source returns invalid date format
- add source cheshire_east_gov_uk (thanks @greghesp)




## [1.20.0] - 2022-05-12

- add source campbelltown_nsw_gov_au (thanks @jameshirka)
- use new HA calendar data model
- add source c_trace_de, used by Bremer Stadtreinigung
- add source warszawa19115, Poland (thanks @FliesWithWind)
- fix source york_gov_uk (thanks @marcoaddario)
- fix source bmv_at
- fix source rh_entsorgung_de




## [1.19.1] - 2022-04-24

- fix missing data for source a_region_ch




## [1.19.0] - 2022-04-23

- add source for AWB Oldenburg, Germany (thanks @chbartsch)
- add source for AWB Esslingen, Germany
- ignore special events for brisbane.gld.gov.au (thanks @trstns)
- add unique_id to calendar
- add source for AWB Limburg-Weilburg, Germany (thanks @AtryFox)
- add source for VA Syd, Sweden (thanks @stefanodesjo)
- fix source Christchurch City Council, New Zealand (thanks @codyc1515)
- add source for WSZ Moosburg (thanks @dweinber)
- add source for Ipswich City Council, Australia (thanks @tonymyatt)
- add source for A-Region, Switzerland




## [1.18.0] - 2022-04-02

- disable ssl check for berlin_recycling_de
- add source bmv.at
- add Ortenaukreis to abfall_io wizard (thanks @danuvius92)
- add support to disable ssl certificate check for ICS source
- add source for Harburg, Germany (thanks @percidae)
- add source for Ludwigsburg, Germany (thanks @percidae)




## [1.17.0] - 2022-03-22

- add source for AWB Bad Kreuznach, Germany
- add source for Wellington City Council, New Zealand (thanks @catatonicChimp)
- support events for recycleapp_be
- improve documentation (thanks @kellyatkinson, @snowstoked)
- add source for umweltprofis.at (thanks @andyboeh)
- add source for Stadtreinigung Dresden, Germany (thanks @tschnilo)




## [1.16.0] - 2022-03-06

- add Ostalbkreis to abfall_io wizard (thanks @ranseyer)
- add limburg.net to ics source docu (thanks @d3claes)
- add source for KWB Goslar.de (thanks @haitec)
- add source for banyule.vic.gov.au (thanks @ravngr)
- add source for mrsc.vic.gov.au (thanks @tathamoddie)
- add source for cambridge_gov_uk (thanks @ciscoski)
- use icalevents instead of recurring_ical_events for ICS handling

NOTE: This releases substitutes the underlying ICS parser. Previously, `recurring_ical_events` was used. Due to some issues, this release switches the default to `icalevents`. If this change causes problems, add the following variable to your configuration:
```yaml
version: 1
```




## [1.16.0-pre2] - 2022-02-12

Prerelease to test icalevents.




## [1.15.0] - 2022-01-16

- add Heilbronn to abfall.io wizard (thanks @dergeberl)
- add source for NAWMA (thanks @TheNoctambulist)
- add source egn_abfallkalender_de (thanks @audacity363)
- remove source abfall_kreis_tuebingen_de (they switched to awido_de)
- improve city-only support for awido_de (no need to specify street for city-only sources)
- add eBe Essen to abfall_io wizard (thanks @Z0mbiel0ne)
- minor bugfixes (thanks @rikroe)
- add Ludwigshafen am Rhein to abfall_io wizard (thanks @FHeilmann)
- add source for Christchurch City Council, NZ (thanks @codyc1515)
- add source for York, UK (thanks @spamoom)
- add source for Würzburg, Germany (thanks @rikroe)




## [1.14.0] - 2021-12-26

- remove source oberhausen.de (thanks @buffcode)
- fix stadtreinigung.hamburg
- add source for lindau_ch (thanks @atrox06)
- add source for awr_de (thanks @abroooo)




## [1.13.1] - 2021-12-12

fix datetime conversion in recycleapp.be




## [1.13.0] - 2021-12-12

- add source for sysav.se (thanks @MHultman)
- add source for recycleapp.be
- fix issue in next year handling for ics




## [1.12.1] - 2021-12-04

- fix problem in ics source (thanks @jberrenberg)




## [1.12.0] - 2021-12-03

- add source for stonnington.vic.gov.au (thanks @tathamoddie)
- add support for prem_code to seattle.gov (thanks @buckbanzai)
- improve ics docu (thanks @ThomDietrich)
- fix next-year handling in ICS scraper




## [1.11.0] - 2021-11-05

- add source for hygea.be (thanks @xorob0)
- fix for source seattle_gov (thanks @atkulp)
- temporary fix for aucklandcouncil_govt_nz: disable cert check
- add support for Rhein-Neckar-Kreis to abfall_io wizard (thanks @martin3000)
- improve docu (thanks @martin3000, @matt8707)




## [1.10.0] - 2021-10-28

- add support for Alba Berlin in abfall_io wizard (thanks to @Jakob-Gliwa)
- add source awsh_de (thanks to @issue)
- add source oberhausen_de (thanks to @buffcode)
- add source landkreis_wittmund_de (thanks to @buffcode)




## [1.9.1] - 2021-09-20

bugfix release:
Fixes error introduced with split_at support for ICS data: If a waste type consists of more than 1 word, all words except the first have been changed to lower caps.




## [1.9.0] - 2021-09-19

- add source berlin-recycling.de
- allow local file path for pictures
- change shebang in wizards to respect venvs (thanks to @danielrheinbay)
- use regex for split_at in ics --> enables recollect.net (thanks to @cpw)




## [1.8.0] - 2021-09-12

add source for WAS Wolfsburg, Germany




## [1.7.0] - 2021-09-09

- add source for Rhein-Hunsrück Entsorgung (thanks to FelixGail)
- add source for Sector27.de (thanks to lubeda)
- add option to split waste collection types in ICS files




## [1.6.0] - 2021-07-20

- add source for Auckland Council, New Zealand
- add source for AWIDO, Germany




## [1.5.0] - 2021-07-04

- add source for hvcgroep, Netherlands
- add source for Lerum, Sweden
- improve error logging for ICS




## [1.4.1] - 2021-04-29

fix seattle_gov source - thanks to #gabosom

!!!Note!!!:  This is a breaking change because the source now returns the original waste type names.




## [1.4.0] - 2021-04-18

- add source for the hills council, Sydney, Australia
- add source for WasteNet, New Zealand
- add option to use post instead of get for ICS
  (thanks to coccyx00)




## [1.3.0] - 2021-04-03

- add support for MyMuell (provided by jumomind_de / Junker Digital)
- fix documentation




## [1.2.0] - 2021-04-01

- add calender
- add option `daysTo` which can be used to sort entities by days to next collection




## [1.1.0] - 2021-03-18

- fix abfall_io
- add source for brisbane, australia (thanks to trstns)
- confirm ICS for Abfallwirtschaft Kreis Böblingen
  (thanks to ChristophCaina)




## [1.0.2] - 2021-02-28

fix images in hacs docu




## [1.0.1] - 2021-02-28

- improve documentation (thanks to GLehnhoff)
- confirm Awista Starnberg ICS (thanks to Paddy0174)




## [1.0.0] - 2021-02-27

initial release




