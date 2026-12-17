# Gemeinde Muttenz

Support for waste collection schedules provided by [Gemeinde Muttenz](https://www.muttenz.ch/abfalldaten), Switzerland.

The source combines two kinds of data, both fetched live from the official website on every update — nothing about the actual schedule is hardcoded:

- **Regular refuse collection** ("Haus- und Gewerbekehrichtabfuhr"): this is not published as a list of dates. It runs once a week, on a German weekday (e.g. `Dienstag`/Tuesday or `Mittwoch`/Wednesday) that depends on where in Muttenz an address is. You tell the source which weekday applies to your address via the `zone` parameter, and the weekly dates are projected from that weekday. On every run the source tries to resolve the *current* "Abfallkalender" PDF from a stable info page (`https://www.muttenz.ch/_rte/regelmaessigeranlass/855`) and, only if that calendar lists weekdays per zone, checks your weekday against it. The 2027 calendar does not list weekdays per zone, so with it any weekday is accepted and **you must confirm the weekday for your address in the official calendar yourself**.
- **Town-wide special collections** (Papiersammlung, Grünabfuhr, Kunststoffsammlung, Altmetallabfuhr, Häckseltag, Sonderabfallsammlung, Weihnachtsbaumabfuhr, Umwelttag): these dates are the same for the whole municipality and are fetched live from `https://www.muttenz.ch/abfalldaten`.

## Configuration via configuration.yaml

```yaml
waste_collection_schedule:
  sources:
    - name: muttenz_ch
      args:
        zone: ZONE
```

### Configuration Variables

**zone**
*(string) (required)*

The German weekday name of your regular refuse collection day (e.g. `Dienstag` or `Mittwoch`). Weekly dates are projected from it. It is only checked against the official Abfallkalender if that calendar lists weekdays per zone (the 2027 one does not), so please confirm the weekday for your address in the official calendar.

## How to find your `zone`

Open the official ["Abfuhrdaten"](https://www.muttenz.ch/abfalldaten) page and follow the "Aktueller Abfallkalender" link to the current calendar PDF. Earlier calendars listed the valid weekday(s) for "Haus- und Gewerbekehricht" and which part of Muttenz each one covers (a simple split around Prattelerstrasse/St.-Jakob-Strasse); always check the current document, as the 2027 calendar no longer lists them per zone. Enter the weekday that matches your address as the `zone` value.

## Example

```yaml
waste_collection_schedule:
  sources:
    - name: muttenz_ch
      args:
        zone: "Dienstag"
```

## Bin types returned

| Provider description  | Returned type          | Icon                    |
|------------------------|-------------------------|--------------------------|
| Haus-/Gewerbekehrichtabfuhr | Kehrichtabfuhr    | `mdi:trash-can`          |
| Papiersammlung          | Papiersammlung          | `mdi:package-variant`    |
| Grünabfuhr              | Grünabfuhr               | `mdi:flower`             |
| Kunststoffsammlung      | Kunststoffsammlung      | `mdi:recycle-variant`    |
| Altmetallabfuhr         | Altmetallabfuhr         | `mdi:nail`               |
| Häckseltag              | Häckseltag               | `mdi:flower`             |
| Sonderabfallsammlung    | Sonderabfallsammlung    | `mdi:biohazard`          |
| Weihnachtsbaumabfuhr    | Weihnachtsbaumabfuhr    | `mdi:pine-tree`          |
| Umwelttag               | Umwelttag                | `mdi:calendar`           |

Note: `Kehrichtabfuhr` entries include a `description` field with the area description for the selected weekday, but only if the official Abfallkalender lists it.
