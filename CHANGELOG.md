# Changelog

All notable changes to this project will be documented in this file.

Releases are listed in reverse chronological order.

## [2.37.2] - 2026-12-17

> **The release candidate for 3.0.0 is out, please help us test it!** This is one of the last 2.x releases. The release candidate is [v3.0.0-beta.14](https://github.com/mampfes/hacs_waste_collection_schedule/releases/tag/v3.0.0-beta.14). To try it via HACS: open Waste Collection Schedule in HACS, choose the three-dot menu, then "Redownload", enable "Show beta versions" and pick `v3.0.0-beta.14`. **Create a Home Assistant backup first.** Please report problems as [GitHub issues](https://github.com/mampfes/hacs_waste_collection_schedule/issues), with the integration version, the source name and the relevant logs, but without addresses or other personal data.
>
> **Schedule for the switch to 3.x**
>
> - 17 December 2026: release candidate v3.0.0-beta.14
> - 31 December 2026: final 3.0.0 (planned)
>
> 3.0.0 has breaking changes. Please read "Moving to 3.x" below before you switch. They do not affect v2.37.2.

This is a patch release with fixes to eight existing sources, several of them for the turn of the year. There are no breaking changes. Please check two sources after updating:

- **brisbane_qld_gov_au** now looks up addresses in the council's open data. If your address is no longer found, use the spelling from the council's [collection-days dataset](https://data.brisbane.qld.gov.au/explore/dataset/waste-collection-days-collection-days/) (for example `Park Rd`, or `8/1` for a unit).
- **muttenz_ch** can no longer check your weekday against the council's 2027 calendar. Please confirm the weekday for your address in the [official calendar](https://www.muttenz.ch/abfalldaten).

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@adamerose, @rsaadrrtx, @timw1977 and @wongy123. 🎉
Thanks as well to our returning contributor @bbr111 for the fixes below.

### Fixed Sources

- fixed brisbane_qld_gov_au: use the council's open data; arguments and waste-type names stay the same (thanks @wongy123) (#8351)
- fixed roundrocktexas_gov: use the new data feed location (thanks @rsaadrrtx) (#8353)
- fixed sunderland_gov_uk: apply the council's Christmas and New Year collection moves (thanks @timw1977) (#8426)
- fixed toronto_ca: keep holiday-shifted pickups off the holiday (thanks @adamerose) (#8433)
- fixed muttenz_ch: follow the new calendar link, and accept any German weekday name if the calendar does not list weekdays per zone (#8559)
- fixed ajl_mbh_de: fetch next year's calendar in December (#8564)
- fixed republicservices_com: keep all pickup days of services collected more than once a week (#8567)
- fixed awg_de: add a 30 s timeout to all requests, so an unreachable server no longer holds up the Home Assistant start for minutes (#8572)

### Other

- impactapps_com_au no longer offers Brisbane City Council for new setups; use brisbane_qld_gov_au instead. Existing configurations keep working (thanks @wongy123) (#8351)

### Moving to 3.x: breaking changes

This section is about the switch to 3.x only. Nothing here changes in v2.37.2. The [v3.0.0-beta.14 release notes](https://github.com/mampfes/hacs_waste_collection_schedule/releases/tag/v3.0.0-beta.14) have the details.

**1. Waste types get uniform names**

In 2.x every source passes on the provider's own wording. In 3.x almost all sources use the same standard names, shown in your Home Assistant language where a translation exists. For example, `Restavfall`, `Domestic refuse` and `Black bin` are all "General Waste" in English and "Restmüll" in German.

- **This is intended, not an error.** A changed name does not need an issue.
- **What you need to do:** check automations, templates, customisations, type filters and dashboard cards that compare an exact waste-type name, and switch them to the new name.
- Combined rounds can appear as one entry per waste type, so a day can show more entries than before.
- Please do report it if a collection is **missing**, has the **wrong date** or is assigned to the **wrong waste type** (for example paper shown as glass).

**2. Sources that need new settings**

- **nuernberger_land_de**: takes `city`, `street` and `house_number`. The 2.x `id` cannot be converted, so you have to set the source up again.
- **gastrikeatervinnare_se**: needs the customer number and password for the provider's Mina sidor portal.
- **subiaco_wa_gov_au**: needs an `address` instead of `area` / `day_of_week`.
- **gotland_se**: `uprn` becomes `building_id`.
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

3.x converts existing UI configurations to a new format that 2.x cannot load. Create a backup before switching; you need it to downgrade.

## [2.37.1] - 2026-12-16

This is a patch release with fixes only: one source fix and five fixes to the config flow, YAML loading and calendar. There are no breaking changes and no action is needed.

Thanks to our returning contributor @flohzirkus666 for all the fixes below.

### Fixed Sources

- fixed nuernberger_land_de: accept ids that already contain the tour group (thanks @flohzirkus666) (#8537)

### Other

- fixed the config flow: keep the entered input and show errors when a form is shown again (thanks @flohzirkus666) (#8535)
- fixed the config flow: keep the entry title and show a message on reconfigure (thanks @flohzirkus666) (#8532)
- fixed the config flow: pre-fill the arguments of the region that was selected (thanks @flohzirkus666) (#8530)
- fixed YAML configuration: keep `source_index` stable when a source fails to load (thanks @flohzirkus666) (#8528)
- fixed the calendar: return the event uid as a string (thanks @flohzirkus666) (#8524)

## [2.37.0] - 2026-12-15

> **3.0.0 beta is available, please help us test it!** The next major version is in public beta (latest: [v3.0.0-beta.12](https://github.com/mampfes/hacs_waste_collection_schedule/releases/tag/v3.0.0-beta.12)). Development is switching to the `release/3.0.0` branch soon, so new sources and breaking changes will land there. To try it via HACS: open Waste Collection Schedule in HACS, choose the three-dot menu, then "Redownload", enable "Show beta versions" and pick `v3.0.0-beta.12`. Please report anything odd in an issue. Thank you!

This release adds Landkreis Neuwied, Gmina Kórnik and Hallein to existing sources, adds several new bin types, and fixes about 60 sources whose providers changed their websites or APIs.

**Action needed** (three sources need a change on your side, details in the sections below):

- **awv_ot_de** now requires a personal `api_key` (request it at https://awv-ot.de/api-zugang).
- **northyorks_harrogate_gov_uk** and **northyorks_hambleton_gov_uk**: waste-type labels changed (`Refuse` is now `Household waste`, `Garden Waste` is now `Garden waste`). Update filters and customize rules.
- **abfall_io**: the "AVR Kommunal" entries were removed. Re-add AVR Kommunal with the `abfall_io_graphql` source.

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@3123marriott, @5zym3k, @alehofde, @aliassar, @awv-ot, @bexem, @bkflatekvaal, @chriswtoy, @CodeBrauer, @dajo, @dirtyvanity, @dtpazz, @eatoff8, @edwade3, @EveningProgger, @flohzirkus666, @florentin68, @Fr1arSK, @frostaholic, @harshvardhan60792, @HoneyBearTech, @hynd, @iScabrous, @jharris4, @JMatthewman, @jonandel, @josephdpearson, @kayaal34, @kirill-morozov-n, @nisori, @orohde, @paulgbrichardson, @ryan4224, @sclutzo, @sgiffhorn, @simowilso, @Skalar06, @snbd, @thomasgregg, @wollew, @Zedas030 and @zutto. 🎉
Thanks as well to our returning contributors (@costajohnt, @deanlongstaff, @Hyperion5088, @Lewis1352, @sh00t2kill, @SimonLeigh, @snowstoked, @timocov, @wit3, @zivagolee, @Zaunei) for the fixes below.

### Removed

- removed the "AVR Kommunal" and "Rhein-Neckar-Kreis" entries (shared dead key) from abfall_io, because AVR Kommunal's legacy abfall.io key returns HTTP 401. **Action needed:** AVR Kommunal now lives in `abfall_io_graphql`. Remove the old `abfall_io` entry (in the UI delete the integration entry, in YAML delete the block in `configuration.yaml`), then add a new source `abfall_io_graphql` and select "AVR Kommunal, Rhein-Neckar-Kreis", then enter your address again (thanks @CodeBrauer) (#8343)

### Added Sources

- added Landkreis Neuwied (abfall-nr.de) to abfall_io_graphql, Germany (#8053)
- added Gmina Kórnik to kiedyodpady_pl, Poland (thanks @5zym3k) (#8152)
- added Hallein to citiesapps_com, Austria (#8505)
- added the Schadstoffmobil station dates to awb_bad_kreuznach_de (thanks @orohde) (#8164)
- added food waste collection to ambervalley_gov_uk (thanks @nisori) (#8392)
- added paper/card and food bins to sholland_gov_uk (thanks @Lewis1352) (#8115)
- added food waste (and then green waste) collections to e_lindsey_gov_uk (thanks @josephdpearson, @dtpazz) (#8024, #8261)
- added all waste types, not only recycling, to mid_devon_gov_uk (thanks @edwade3) (#8300)

### Fixed Sources

- fixed awv_ot_de: use the new domain awv-ot.de (thanks @alehofde) (#8428)
- fixed awv_ot_de: migrated to the official AWV Ostthüringen API. **Action needed:** the source now requires a personal `api_key`. Request it at https://awv-ot.de/api-zugang and add `api_key: YOUR_API_KEY` to the source arguments (thanks @awv-ot) (#8498)
- fixed northyorks_harrogate_gov_uk: migrated to the council's new bin-calendar (invalid UPRNs now raise an error). **Action needed:** waste-type labels changed: `Refuse` is now `Household waste`, `Garden Waste` is now `Garden waste`, `Recycling` is unchanged and `Food Waste` is no longer reported. Update filters and customize rules (thanks @JMatthewman) (#8386)
- fixed northyorks_hambleton_gov_uk: migrated to the council's bin-calendar platform, with the full three-month schedule including garden waste. **Action needed:** `Refuse` is now `Household waste`. Update filters and customize rules (thanks @JMatthewman) (#8387)
- fixed nuernberger_land_de: use the new "<group>-<section>" ical id
- fixed gemuenden_wohra_de: parse the narrower 2026 PDF layout and match day entries by weekday
- fixed potsdam_de: report unknown ortsteil/street with suggestions, update the examples to the 2026 district names, and skip malformed rescheduling dates (thanks @thomasgregg) (#8298)
- fixed geoport_nwm_de: try all file name variants for the main district ICS
- fixed cmcitymedia_de: disable the remaining six communes
- fixed burgerportaal_nl: use curl_cffi browser impersonation
- fixed app_abfallplus_de: accept house numbers saved as raw IDs, and accept the privacy-consent page before location setup (thanks @Skalar06) (#8062, #8286)
- fixed eastherts_gov_uk: update the AchieveService lookup package ID, parse the new XML envelope response (thanks @paulgbrichardson), and include today's collection after the portal rolls forward (thanks @jonandel) (#8041, #8047, #8110)
- fixed tendring_gov_uk: adapt to renamed API fields, and correct the red/green recycling box labels (thanks @hynd) (#8052, #8171)
- fixed westberks_gov_uk: match the house number exactly when looking up the UPRN (thanks @simowilso), and report a Cloudflare block clearly (#8023, #8123)
- fixed zke_sb_de: request the year passed to get_data (thanks @sgiffhorn) (#8098)
- fixed kalundborg_dk: handle the new API response structure and fall back to collectCalendar dates (#8116, #8119)
- fixed easthants_gov_uk: support the Nov 2026 calendar colours (#8117)
- fixed ccc_tas_gov_au: update the source (thanks @ryan4224) (#8134)
- fixed pointe_claire_qc_ca: use the city's official iCal feed (thanks @jharris4) (#8133)
- fixed muellmax_de: ignore surrounding spaces and case in the service id (#8148)
- fixed stadtreinigung_leipzig_de: use the new odata street lookup (thanks @Zedas030) (#8162)
- fixed mulhouse_alsace_fr: respect the green waste season (thanks @florentin68) (#8175)
- fixed pendle_gov_uk: fix garden waste collections during the winter suspension (thanks @Hyperion5088) (#8211)
- fixed awido_de: skip waste type codes missing from the council's list, and keep GTS/PG collections for azv-hef-rof (thanks @HoneyBearTech, @kirill-morozov-n) (#8240, #8316)
- fixed wanneroo_wa_gov_au: use the council's new address and bin-day lookups (thanks @HoneyBearTech) (#8241)
- fixed woollahra_nsw_gov_au: parse scheduled clean-up dates (thanks @sh00t2kill) (#8220)
- fixed sandnes_no: fix the collection years (thanks @bkflatekvaal) (#8258)
- fixed wastecollection_mt: use curl_cffi to avoid HTTP 403, and add a missing placeholder to the flowtext parse warning (thanks @kirill-morozov-n, @kayaal34) (#8268, #8346)
- fixed abfallwirtschaft_germersheim_de: send the Origin header on the form POST (thanks @iScabrous) (#8224)
- fixed royalgreenwich_gov_uk: handle "No change" and year rollover in bank holiday dates (thanks @timocov) (#8396)
- fixed stadtreinigung_giessen_de: update the endpoint URL to akal.php (thanks @iScabrous) (#8452)
- fixed abfallwirtschaft_fuerth_eu: add Bioabfall to ICON_MAP (thanks @iScabrous) (#8454)
- fixed umweltverbaende_at: don't fetch ICS links twice in December (thanks @aliassar) (#8344)
- fixed iapp_itouchvision_com: update the AES key and add the portal guest token (thanks @3123marriott) (#8460)
- fixed erlangen_hoechstadt_de: follow the provider's change (thanks @EveningProgger) (#8242)
- fixed hastingsdc_govt_nz: use the real collection weekday instead of Monday (thanks @HoneyBearTech) (#8238)
- fixed karlsruhe_de: use the new calendar address without the year (thanks @HoneyBearTech) (#8239)
- fixed kaw_mainz_bingen_de: follow the move to Müllmax (Mzb) (thanks @dirtyvanity) (#8402)
- fixed blackburn_gov_uk: read the schedule from the new council website (thanks @bexem) (#8411)
- fixed stirling_wa_gov_au: adopt the council's new apikeylookup header value (thanks @eatoff8) (#8398)
- fixed zakb_de: request the calendar year explicitly (thanks @costajohnt) (#8252)
- fixed bsr_de: map commercial and public BSR waste categories (thanks @costajohnt) (#8301)
- fixed ashford_gov_uk: drop the legacy TLS adapter, the server now rejects AES256-SHA256 (thanks @costajohnt) (#8304)
- fixed cherwell_gov_uk: use the new forms.cherwell.gov.uk bin lookup URL (thanks @frostaholic) (#8290)
- fixed olo_sk: adapt the GraphQL query to the Strapi v5 response format (thanks @Fr1arSK) (#8436)
- fixed wm_com: apply holiday delays from WM's structured holiday fields (thanks @zivagolee) (#8275)
- fixed ceb_coburg_de: support per-year street pages (thanks @costajohnt) (#8302)
- fixed abfallplus: encode the User-Agent header as UTF-8 bytes (thanks @Skalar06) (#8285)
- fixed landkreis_kusel_de: follow the iCal link of the search result page (thanks @snbd) (#8412)
- fixed broxbourne_gov_uk: skip blank collection dates without a warning (thanks @SimonLeigh) (#8393)
- fixed lbbd_gov_uk: handle an empty futurecollections value (thanks @dirtyvanity) (#8357)
- fixed stockton_gov_uk: no longer fails after the garden waste season ends (thanks @deanlongstaff) (#8282)
- fixed wolverhampton_gov_uk: no collections returned after the council page change (thanks @chriswtoy) (#8237)
- fixed kvatg_ch: follow the moved KVA Thurgau plan overview page (thanks @flohzirkus666) (#8362)
- fixed abfallwirtschaft_vechta_de: use the new Joomla calendar endpoints (thanks @costajohnt) (#8247)
- fixed rosknroll_fi: adapt to the revamped web service (thanks @zutto) (#8274)
- fixed kriftel_de: merge the calendars of all published years (thanks @flohzirkus666) (#8497)
- fixed awg_wuppertal_de: follow the exact street match when the search returns a list (thanks @harshvardhan60792) (#8263)
- fixed abfall_wiener_neustadt_at: use the site's per-year schedule pages (#8503)
- fixed apps_ci_minneapolis_mn_us: report a Cloudflare block clearly (thanks @dajo) (#8246)
- fixed awista_kommunal_de: use curl_cffi and cache the validated action id to avoid HTTP 429 (thanks @Zaunei) (#8506)
- fixed rsag_de: request the calendar by month index, so it includes next year (thanks @aliassar) (#8468)
- fixed shropshire_gov_uk: use the new bins.shropshire.gov.uk API with postcode lookup (#8513)

### Other

- fixed the config flow: options no longer carry over between Waste Collection Schedule setups (thanks @sclutzo) (#8315)
- fixed the calendar: treat the end of the requested range as exclusive (thanks @wit3) (#8124)
- shipped the existing WCS icon as a local integration brand asset (#8027)
- docs: fixed a copy/paste issue in abfallwirtschaft_germersheim_de (thanks @wollew) (#8019)
- docs: updated bodenseekreis_de (thanks @snowstoked) (#8318)
- docs: point new-source contributions to `release/3.0.0` (#8466)
- chore: use plain MIT text in LICENSE so GitHub and HACS detect it (#8471)

## [2.36.0] - 2026-10-25

This release adds Sigtuna, RWM (Sittard-Geleen, Beek, Stein) and Newmarket (ON) to existing sources, and fixes about 45 sources whose providers changed their websites or APIs. No breaking changes and no deprecations; existing configurations keep working.

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@16Millbank, @CloCkWeRX, @D-creek, @JakobVinje, @MissStabby, @MyLittleGodziak, @Nordranei, @cbrugman, @developerjillur, @n42net, @oqfktm, @sailedev, @terjefl, @timboothby, @tkgalk and @wit3. 🎉
Thanks as well to our returning contributors (@bbr111, @CRZTFR, @PMKA, @Zaunei, @costajohnt, @emiltorp, @mbendtsen) for the fixes below.

### Added Sources

- added Sigtuna (Sivab) to avfallsapp_se, Sweden (#7648)
- added RWM (Sittard-Geleen, Beek, Stein) to hvcgroep_nl, Netherlands (thanks @D-creek) (#7834)
- added Newmarket (ON) to recyclecoach_com, Canada (thanks @cbrugman) (#7876)

### Fixed Sources

- fixed avfallsapp_se: correct API URL for Sigtuna (thanks @MissStabby) (#7694)
- fixed app_abfallplus_de: decode "+" as a space in house-number labels, and look for the house number in every street entry of that name (thanks @developerjillur) (#7620, #7686)
- fixed lismore_city_nsw_gov_au: use the council widget API again (#7624)
- fixed iapp_itouchvision_com: skip rows with unparsable dates, and add a User-Agent to prevent HTTP 403 (thanks @16Millbank) (#7636, #7772)
- fixed abfall_io_graphql: parse a comma-separated `wasteTypes` string (#7653)
- fixed rotorua_lakes_council_nz: support FOGO collections (thanks @PMKA) (#7658)
- fixed ressourceindsamling_dk: fix the timestamp format (thanks @mbendtsen) (#7661)
- fixed bochnia_gmina_pl: update the PDF URLs to wp-content/uploads (thanks @MyLittleGodziak) (#7680)
- fixed wirral_gov_uk: read the new bin collection dates page (thanks @developerjillur) (#7690)
- fixed glasgow_gov_uk: fetch two future months (thanks @tkgalk) (#7701)
- fixed delight_system_com: resolve areas level by level on multi-level area lists (thanks @developerjillur) (#7692)
- fixed folkestone_hythe_gov_uk: read collections from the new `api_collections.php` endpoint (#7707)
- fixed smiecioplan_pl: include green waste and ash types in the ICS export (#7708)
- fixed rfd_no: fall back to the rfd.no schedule page when the API returns no days (thanks @JakobVinje), accept the postcode/post-place spelling of addresses, and keep residual and food waste as separate types (thanks @terjefl) (#7717, #7727, #7793)
- fixed adur_worthing_gov_uk: parse the new multi-date layout and add Food waste (#7728)
- fixed teignbridge_gov_uk: use the new bin collection endpoint (#7726)
- fixed doncaster_gov_uk: use the council's new bin lookup (thanks @developerjillur) (#7715)
- fixed rctcbc_gov_uk: use the new collection-day page URL (#7735)
- fixed recyclecoach_com: reject unsupported placeholder cities on multi-match, and raise a clear error when an address has no service zone (#7740, #7754)
- fixed abfalltransport_li: follow the move to ezv.li and parse the new calendar markup (#7777)
- fixed sidec_lu: read the yearly collection JSON of the new SIDEC website (thanks @n42net) (#7864)
- fixed wyndham_vic_gov_au: use the council's public ArcGIS bin collection layer (thanks @n42net) (#7863)
- fixed swan_wa_gov_au: read weekly FOGO collections (thanks @n42net) (#7862)
- fixed api_golemio_cz: don't crash when a container has no `pick_days` (thanks @n42net) (#7860)
- fixed solihull_gov_uk: send a browser user agent and read the new frequency text (thanks @n42net) (#7858)
- fixed sector27_de: read the provider's new Livewire calendar (thanks @n42net) (#7857)
- fixed him_as: follow the exact match when several properties share an address (thanks @sailedev) (#7849)
- fixed portenf_sa_gov_au: handle calendars without a today marker (thanks @oqfktm) (#7848)
- fixed irenambiente_it: read fortnightly week parity from the notes, not FlagFreq (thanks @wit3) (#7840)
- fixed rir_no: fill months the monthly endpoint leaves empty (thanks @Nordranei) (#7836)
- fixed belmont_wa_gov_au, casey_vic_gov_au, stirling_gov_uk and manningham_vic_gov_au: an exact address match or a picked suggestion no longer comes back ambiguous or unresolved (thanks @CRZTFR) (#7822, #7823, #7824, #7825)
- fixed swansea_gov_uk: use the council's new GOSS-based recycling search, with a new optional `uprn` argument (thanks @timboothby) (#7830)
- fixed phila_gov: cancel the secondary pickup in holiday weeks (thanks @costajohnt), and use Chrome impersonation to pass the CloudFront block (#7831, #7988)
- fixed sandiego_gov: include the first collection block (Trash) (#7877)
- fixed mags_de: raise instead of silently returning an empty schedule (#7879)
- fixed sevenoaks_gov_uk: follow the council's new collection day page (#7889)
- fixed poriruacity_govt_nz: follow the moved calendar script (#7916)
- fixed rv_de: follow the move of the API to port 8080 (#7922)
- fixed kolding_dk: parse the new `chainDetails*` API response (#7954)
- fixed awista_kommunal_de: follow the move of Next.js chunks to `/_next/static/immutable/` (thanks @Zaunei) (#7962)
- fixed gastrikeatervinnare_se: explain that the public search was removed instead of failing silently (thanks @emiltorp) (#7974)
- fixed awb_bad_kreuznach_de: use curl_cffi to avoid a 403 (#7991)
- fixed great_yarmouth_gov_uk: send the address record so the UPRN is applied (#7994)
- fixed random_fetch_time_offset = 0 raising ValueError (#7796)

### Other

- docs(ics): replaced the dead Barrow and South Lakeland ICS docs with Westmorland & Furness (westmorlandandfurness_gov_uk); existing ICS entries are unaffected (#7742)
- stuttgart_de: added @n42net as source owner (thanks @n42net) (#7856)
- devcontainer: added the Node.js feature (thanks @CloCkWeRX) (#7838)
- docs: BaseSource pipeline rule in the PR template, and aligned the agent guidance with the new source requirements (#7645, #7993)

## [2.35.0] - 2026-09-27

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@figpom-solutions, @giertzd, @gvasilakiss, @micvppl, @perlchamp, @ppslim and @stalar. 🎉
Thanks as well to our returning contributors (@AtomBrake, @crazyboy89, @Darkslayer3324j,
@klsx0) for the fixes and new sources below.

📢 **Heads up:** a `3.0.0` beta pre-release is available on the `release/3.0.0` branch,
migrating a large batch of sources to the new BaseSource pipeline with canonical,
localised waste-type labels. Enable "Show beta versions" in HACS to opt in — **please test
it thoroughly** against your own setup and report anything you hit on #6561. New source PRs
should also target `release/3.0.0` rather than `master` (#7399).

### Added Sources

- added Danderyds kommun to edpevent_se, SE (thanks @stalar) (#7566)

### Fixed Sources

- fixed publidata_fr: merge schedules per garbage type instead of overwriting them (thanks @klsx0) (#7465)
- fixed sunderland_gov_uk: rebuild the scraper for the council's new BINCOLLECTIONCHECKERNEWV3 postcode/address lookup flow (thanks @gvasilakiss) (#7466)
- fixed adur_worthing_gov_uk: stop reusing a loop variable that mixed up collection dates and types (thanks @ppslim) (#7467)
- fixed sjobo_se: read day from its own div when the cell carries a week label (thanks @Darkslayer3324j) (#7468)
- fixed lindau_ch: read plain date and name fields now that *-sort fields are obfuscated (thanks @Darkslayer3324j) (#7469)
- fixed ICS: strip the duplicated time suffix some feeds add to timestamps, affecting reso_gmbh_de (thanks @Darkslayer3324j) (#7470)
- fixed cidiu_it: read schedules from the Junker app now that cidiu-processer.php is gone (thanks @Darkslayer3324j) (#7471)
- fixed umweltverbaende_at: support the GVA Mödling calendar at gvamoedling.at (#7478)
- fixed bir_no: address lookup for addresses with a house letter (thanks @giertzd) (#7523)
- fixed publidata_fr: restore test coverage for Métropole Européenne de Lille (MEL) (#7529)
- fixed ecoharmonogram_pl: add optional region parameter to disambiguate streets shared across collection areas (thanks @micvppl) (#7550)
- fixed innerwest_nsw_gov_au: exact street matching (#7560)
- fixed hedemora_energi_se: map Papper, Plast and Restavfall icons instead of falling back to the default (thanks @crazyboy89) (#7568)
- fixed exeter_gov_uk: WAF block and misaligned bin dates (thanks @AtomBrake) (#7574)
- fixed publidata_fr: exclude every day of bare closure ranges (thanks @figpom-solutions) (#7580)

### Other

- ci: run update-docs on release/** branches and add workflow_dispatch (#7446)
- docs: add German getting-started documentation with images (thanks @perlchamp) (#7461)
- docs: require a title in the source-request template and warn about PDF-only requests (#7541)
- docs: add Integration and Home Assistant version fields to the issue templates (#7571)

## [2.34.2] - 2026-09-16

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@CozyRocket, @kjanas and @thebino. 🎉
Thanks as well to our returning contributor @CRZTFR for the fix below.

📢 **Heads up:** a `3.0.0` beta pre-release is available on the `release/3.0.0` branch,
migrating a large batch of sources to the new BaseSource pipeline with canonical,
localised waste-type labels. Enable "Show beta versions" in HACS to opt in — **please test
it thoroughly** against your own setup and report anything you hit on #6561. New source PRs
should also target `release/3.0.0` rather than `master` (#7399).

### Fixed Sources

- fixed kiedysmieci_info: move to the kiedysmieci.info proxy API (thanks @kjanas) (#7419)
- fixed ipswich_qld_gov_au: stop reporting an exhausted Google geocoding quota as an unknown street (thanks @CRZTFR) (#7420)
- fixed abfall_io: accept f_abfallarten as a comma-separated string from the UI config flow (thanks @thebino) (#7425)
- fixed eastleigh_gov_uk: refresh stale Cloudflare impersonation fingerprint (thanks @CozyRocket) (#7433)
- fixed umweltverbaende_at: scope Korneuburg's flat ICS list to the requested municipality (#7436)

## [2.34.1] - 2026-09-14

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@bglowacki, @EthemKD and @rahulp7801. 🎉
Thanks as well to our returning contributor @bbr111 for the docs update below.

📢 **Heads up for contributors:** new source PRs should now target the `release/3.0.0`
branch, not `master` (see #7399). We're preparing to cut a new 3.0.0 release soon and
would love your help testing it — once it's out, we plan to concentrate future
development there. Please try it out and report any issues you hit!

### Fixed Sources

- fixed landkreis_helmstedt_de: skip council splash page (thanks @rahulp7801) (#7403)
- fixed gmina_sroda_slaska_pl: separate COM-D dwelling-type schedules (thanks @bglowacki) (#7407)

### Other

- refactored woollahra_nsw_gov_au onto the shared OpenCities.py service client, no behaviour change intended (thanks @EthemKD) (#7404)
- docs: point new-source PRs at release/3.0.0 branch (#7399)

## [2.34.0] - 2026-09-14

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@dstamen, @oh-supra, @segersvard, @SgtSeppel, @tdenolle and @zivagolee. 🎉
Thanks as well to our returning contributors (@chrisns, @sh00t2kill) for the fixes
and new sources below.

Note: We are now focusing development on the upcoming v3.0.0 release. New source
contributions should generally target the `release/3.0.0` branch rather than
`master`.

### Added Sources

- added Gemeinde Feuerthalen (feuerthalen_ch), CH (thanks @oh-supra) (#7391)
- added Erlensee (sperrmuell_erlensee_de), DE (thanks @SgtSeppel) (#7388)
- added City of Orlando, FL to ReCollect ICS provider, US (thanks @dstamen) (#7393)
- added Nodra (Norrköping) to avfallsapp_se, SE (thanks @segersvard) (#7384)

### Fixed Sources

- fixed muellmax_de: detect and clearly report site's 24h rate limit (#7392)
- fixed wm_com: handle explicit null values in WM API responses (thanks @zivagolee) (#7385)
- fixed woollahra_nsw_gov_au: stop fuzzy date parsing inventing a weekly "Recycle problem waste" event (thanks @sh00t2kill) (#7387)
- fixed montri_fr: skip address ids that expose no calendar (thanks @tdenolle) (#7396)
- fixed plymouth_gov_uk: rebuild against new AchieveForms lookup chain (#7375)
- fixed rir_no: retry on transient empty responses from RIR's endpoint (#7374)

### Other

- fixed config flow: options flow looping when a customization is deleted (thanks @chrisns) (#7390)
- test(redbridge_gov_uk): added coverage for the food waste collection type (thanks @chrisns) (#7389)

## [2.33.0] - 2026-09-13

A warm welcome and huge thank-you to our **first-time contributors** in this release:
@1mckenna, @aaron-rai, @ahstax, @alexcroox, @BlythMeister, @bossanova808, @ChrisKoh83,
@clovisd, @compiled-somehow, @danwooller, @Darkslayer3324j, @david81, @dmkjr,
@etamtlosz, @fedfus, @fjarvis, @guyvdn, @HallyAus, @Hyperion5088, @igprsy, @j4velin,
@JDickson835, @JeyMuller, @Kufi089, @livioavalle, @loungelizard2018, @maexbower,
@markedgeca-create, @MaticKonecnik, @Mike2541, @MThomas564, @mynameisdominik,
@nboivin, @parencik, @phoenixaus, @prapse, @RedPandaDoge, @riccardorossi92,
@ryanharkins, @sadjad1, @Sairento-92, @sbaerlocher, @SKGitknot, @soasmileynz,
@stradaconsulting, @stumiles86, @Superfluxus, @supermanchris4, @tengunmit,
@thfranke, @tothi, @Tymon3310, @Vummmi and @zvitkoczi. 🎉
Thanks as well to our returning contributors (@bbr111, @CRZTFR, @GigaByte4711,
@jameswgm87, @jan-tdy, @kanthamohan, @markvp, @mpw96, @nagug, @SimonRice,
@Smn-hns, @snowyukitty, @tathamoddie, @vchatela) for the fixes and new sources
below.

### Added Sources

- added Mirabel (QC) (mirabel_ca), CA (thanks @nboivin) (#7167)
- added Stadt Löhne to generic ICS provider list, DE (thanks @thfranke) (#7134)
- added City of Kamloops, BC to ReCollect ICS provider, CA (thanks @markedgeca-create) (#7192)
- added Lu e Cuccaro Monferrato to Junker APP source, IT (thanks @livioavalle) (#7224)
- added garden waste collection to waste_havant_gov_uk, UK (thanks @MThomas564) (#7136)
- added Stadt Geilenkirchen (geilenkirchen_de), DE (#7247)
- added Central Otago District Council (codc_govt_nz), NZ (thanks @soasmileynz) (#7187)
- added Municipium (municipium_it), IT (thanks @fedfus) (#7213)
- added East Hampshire District Council (easthants_gov_uk), UK (thanks @alexcroox) (#7244)
- added Gmina Trzebnica (SkyCMS) (gmina_trzebnica_pl), PL (thanks @Tymon3310) (#7166)
- added Siókom Nonprofit Kft. (siokom_hu), HU (thanks @tothi) (#7233)
- added Depónia Nonprofit Kft. (deponia_hu), HU (thanks @tothi) (#7234)
- added KOSIT WEST (kositwest_sk), SK (thanks @mynameisdominik) (#7241)
- added Stirling Council (stirling_gov_uk), UK (thanks @nagug) (#7229)
- added Clisson Sèvre et Maine Agglo (clissonsevremaine_fr), FR (thanks @JeyMuller) (#7128)
- added Partille kommun (partille_se), SE (thanks @sadjad1) (#7190)
- added STKH Sopron és Térsége Nonprofit Kft. (stkh_hu), HU (thanks @jan-tdy) (#7206)
- added Gmina Bochnia (bochnia_gmina_pl), PL (thanks @Sairento-92) (#7214)
- added support for additional waste types to lisburn_castlereagh_gov_uk, UK (thanks @JDickson835) (#7059)
- added City of Greater Shepparton (greatershepparton_com_au), AU (thanks @RedPandaDoge) (#7208)
- added Bloomington, IL to RecycleCoach EXTRA_INFO, US (thanks @1mckenna) (#7175)
- added UPRN lookup and separate glass collection to easthants_gov_uk, UK (thanks @alexcroox) (#7258)
- added Charleston, SC (charleston_sc_gov) and Charleston County, SC (charlestoncounty_org), US (thanks @dmkjr) (#7218)
- added City of Roseville, CA to ReCollect sources, US (thanks @aaron-rai) (#7286)
- added Monthey (VS) to localcities_ch, CH (thanks @clovisd) (#7322)
- added Gemeinde Ismaning (ismaning_de), DE (thanks @Kufi089) (#7295)
- added Entsorgung + Recycling Stadt Bern (bern_ch), CH (thanks @sbaerlocher) (#7290)
- added the service's own cadence note as the collection description on OpenCities sources (thanks @CRZTFR) (#7325)
- added street-address lookup to shoalhaven_nsw_gov_au, in addition to the Geolocation ID (thanks @CRZTFR) (#7324)
- added Mackay Regional Council (mackay_qld_gov_au), AU (thanks @HallyAus) (#7348)
- added food waste collection to breckland_gov_uk, UK (thanks @danwooller) (#7183)
- added Gemeinde Maur, Zurich (maur_ch), CH (thanks @Vummmi) (#7354)
- added Zofingen to localcities_ch, CH (#7362)
- added Redditch Borough Council to bromsgrove_gov_uk (shared platform), UK (#7364)
- added Landkreis Landshut to AbfallIO SERVICE_MAP, DE (#7369)
- added SMOLO a.s. (Třinec) (smolo_cz), CZ (thanks @jan-tdy) (#7367)
- added Team Orange (team_orange_de), DE (thanks @ChrisKoh83) (#7278)

### Fixed Sources

- fixed eastdevon_gov_uk: migrate to shared Cloud9 API (thanks @SimonRice) (#7151)
- fixed eastdevon_gov_uk: resolve postcode + address to a UPRN (thanks @CRZTFR) (#7292)
- fixed abfall_io: migrated ASO Abfall-Service Osterholz to the v3 GraphQL API (#7106)
- fixed mohu_bp_hu: adapt to new API response format (thanks @maexbower) (#7160)
- fixed mohu_bp_hu: accept old and new OctoberCMS partial keys (thanks @zvitkoczi) (#7242)
- fixed was_wolfsburg_de: adapt to new abfuhrtermine.waswob.de API (thanks @prapse) (#7155)
- fixed was_wolfsburg_de: adapt to the new WAS API (thanks @loungelizard2018) (#7130)
- fixed was_wolfsburg_de: handle new nested "behaelter" response format (thanks @prapse) (#7307)
- fixed recycleapp_be: switch to Fostplus /public/v1 endpoint (thanks @guyvdn) (#7157)
- fixed cem_ambiente_it: add browser-like headers to avoid 403 from CEM Facile API (thanks @riccardorossi92) (#7181)
- fixed impactapps_com_au: correct two misspelled council names (thanks @CRZTFR) (#7158)
- fixed hvcgroep_nl: waste icons for Cranendonck, NL (thanks @igprsy) (#7159)
- fixed eastleigh_gov_uk: strip whitespace before parsing collection dates (thanks @snowyukitty) (#7217)
- fixed schweinfurt_de: update API_URL to new city website structure (#7246)
- fixed yarracity_vic_gov_au: handle joined ArcGIS layer attribute names (thanks @tengunmit) (#7194)
- fixed castlepoint_gov_uk: stop returning the wrong street when a name is not unique (thanks @CRZTFR) (#7236)
- fixed gosnells_wa_gov_au: migrate to OpenCities MyArea platform (thanks @supermanchris4) (#7239)
- fixed mansfield_vic_gov_au: adapt to the council's new Drupal-based website (thanks @tathamoddie) (#7201)
- fixed kvatg_ch: restore Kreuzlingen Kehricht plan URL broken by #7061 (thanks @Smn-hns) (#7088)
- fixed coventry_gov_uk: table calendar parsing (thanks @CRZTFR) (#7235)
- fixed coventry_gov_uk, geelongaustralia_com_au: raise argument errors, not RuntimeError/Exception, for unresolvable addresses (thanks @CRZTFR) (#7331)
- fixed broxtowe_gov_uk: Firmstep workflow (thanks @Superfluxus) (#7211)
- fixed ipswich_qld_gov_au: migrate to the WhatBinDay V3 app API (thanks @compiled-somehow, @CRZTFR) (#7185, #7226)
- fixed borlange_energi_se: handle "Tömning idag" / "imorgon" (thanks @Darkslayer3324j) (#7248)
- fixed borlange_energi_se: resolve appresource endpoint dynamically (#7253)
- fixed borlange_energi_se: correct icon mappings (#7254)
- fixed montreal_ca: seasonal ranges drop dates, and biweekly seasons parse as weekly (thanks @stradaconsulting) (#7243)
- fixed montreal_ca: fetch via curl_cffi, and add COUNTRY (thanks @stradaconsulting) (#7255)
- fixed montreal_ca: keep the last date in an Oxford-comma day list (thanks @stradaconsulting) (#7256)
- fixed montreal_ca: do not expand a whole year of weekdays over an explicit date list (thanks @stradaconsulting) (#7274)
- fixed swale_gov_uk: preserve form state during lookup (thanks @jameswgm87) (#7129)
- fixed recyclecoach_com: removed a dead api-city.recyclecoach.com endpoint from the request fallback chain (thanks @1mckenna) (#7175)
- fixed environmentfirst_co_uk: update URLs to remove 'www' prefix (thanks @BlythMeister) (#7259)
- fixed pendle_gov_uk: Opus4 collection request (viewport size and query parameters) (thanks @Hyperion5088) (#7271)
- fixed canterbury_gov_uk: use the new Production API instead of the non-functional Beta API (thanks @GigaByte4711) (#7316)
- fixed thurrock_gov_uk: update API URL (thanks @stumiles86) (#7313)
- fixed calderdale_gov_uk: say when the council's own finder is down (thanks @CRZTFR) (#7300)
- fixed melton_vic_gov_au, ballina_nsw_gov_au, hornsby_nsw_gov_au: pass Akamai's bot check with curl_cffi (thanks @CRZTFR) (#7298)
- fixed eastlothian_gov_uk: update collection URL to www.eastlothian.gov.uk (thanks @fjarvis) (#7315)
- fixed memotri_agglo_pau_fr: post address search to /recherche-adresse/ (thanks @vchatela) (#7320)
- fixed abfall_hdh_de (Landkreis Heidenheim): updated calendar URL (thanks @j4velin) (#7335)
- fixed gleneira_vic_gov_au: resolve the address through the council autocomplete (thanks @CRZTFR) (#7299)
- fixed darebin_vic_gov_au: resolve the address, and stop crashing on no match (thanks @CRZTFR) (#7301)
- fixed joondalup_wa_gov_au: report an unresolved address instead of crashing (thanks @CRZTFR) (#7302)
- fixed cockburn_wa_gov_au: accept a postcode with no state, and stop crashing (thanks @CRZTFR) (#7303)
- fixed cbcity_nsw_gov_au: match the address on a normalised form (thanks @CRZTFR) (#7304)
- fixed gmina_sroda_slaska_pl: adapt to the provider's changed site (thanks @parencik) (#7308)
- fixed wm_com: weekday holiday delay parsing (thanks @Mike2541) (#7289)
- fixed folkestone_hythe_gov_uk: report an unknown UPRN instead of crashing (thanks @CRZTFR) (#7305)
- fixed newham_gov_uk: correct day/month date parsing, and pick up previously-skipped food waste collections (thanks @ryanharkins) (#7285)
- fixed casey_vic_gov_au: the council writes "Previous", so four bins came out as "iousGarbage" (thanks @CRZTFR) (#7329)
- fixed iapp_itouchvision_com: fetch Buckinghamshire from the council portal (thanks @kanthamohan) (#7323)
- fixed pup_si: PUP Saubermacher schedule endpoint (thanks @MaticKonecnik) (#7337)
- fixed fairfieldcity_nsw_gov_au: resolve street against the council autocomplete (thanks @CRZTFR) (#7294)
- fixed scenicrim_qld_gov_au: raise a proper error for unknown addresses (thanks @CRZTFR) (#7293)
- fixed sunshinecoast_qld_gov_au: accept the address as the council shows it (thanks @HallyAus) (#7347)
- fixed arun_gov_uk, southend_gov_uk: attach the address suggestions to the address argument (thanks @CRZTFR) (#7345)
- fixed republicservices_com: dedupe holidays to avoid double-applying delays (thanks @david81) (#7342)
- fixed muellmax_de: keep session on unique street match, heal stale house numbers (thanks @HallyAus) (#7343)
- fixed sutherlandshire_nsw_gov_au: recycling and garden waste were the wrong way round (thanks @CRZTFR) (#7339)
- fixed a_region_ch: stop fetching PDF leaflets as calendar pages (#7352)
- fixed ab_peine_de: resolve municipality before querying streets (#7351)
- fixed vincent_wa_gov_au: query the council's current Pozi dataset proxy (thanks @HallyAus) (#7346)
- fixed hobsonsbay_vic_gov_au: follow the council to Impact Apps (thanks @HallyAus) (#7344)
- fixed ics: preserve event-local collection dates (thanks @phoenixaus) (#7173)
- fixed canadabay_nsw_gov_au, cumberland_nsw_gov_au, innerwest_nsw_gov_au: match the waste-info register, and say when it does not (thanks @CRZTFR) (#7330)
- fixed southampton_gov_uk: retry with curl_cffi to work around Incapsula WAF (#7357)
- fixed zaw_sr_de: honor house number suffix (addition) parameter (#7360)
- fixed kungalv_se: handle month-only NextWastePickup dates (#7363)
- fixed zakb_de: validate ort/strasse against site's own value list (#7365)
- fixed sjshire_wa_gov_au: migrate to t1cloud IntraMaps API (#7366)
- fixed codc_govt_nz, stirling_gov_uk: add missing COUNTRY field so they are listed in README/sources.json (#7370)

### Other

- fixed CHANGELOG.md: restore reverse-chronological section order (thanks @markvp) (#7087)
- fixed update-docs CI job: only run for this repository, not forks (#7251)
- fixed wcs_coordinator: cancel coordinator timers on shutdown (thanks @Superfluxus) (#7212)
- fixed config flow: available collection types in the options flow (thanks @ahstax) (#7163)
- docs(ics): updated the Moreton Bay test case to the calendar the council now issues (thanks @phoenixaus) (#7178)
- docs(irenambiente_it): added the list of supported municipalities (thanks @SKGitknot) (#7318)
- docs(moonee_valley_vic_gov_au): updated links to City of Moonee Valley resources (thanks @bossanova808) (#7297)
- docs(bsr_de): updated instructions for downloading the calendar (thanks @mpw96) (#7282)
- docs(eastlothian_gov_uk): fixed a stale collectiondates.eastlothian.gov.uk link (#7359)
- docs: discourage default per-source tests/test_<source>.py files (#7341)
- wastenet_org_nz: added ICC test cases, parameter metadata, and codeowners (thanks @etamtlosz) (#7338)
- test(app_abfallplus_de): added a regression test case for Kreis Freudenstadt (fds) (#7358)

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
- add source Australian Captial Territory, Australia (thanks @eddster2309)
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




