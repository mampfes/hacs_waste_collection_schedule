# Wrocław SZOT / SZOP (Ekosystem)

Support for the stops of the mobile collection vehicles operated by [Ekosystem Wrocław](https://ekosystem.wroc.pl), Poland:

- **SZOT** – *Samochód Zbierający Odzież i Tekstylia* (clothes and textiles), schedule: <https://ekosystem.wroc.pl/szot/>
- **SZOP** – *Samochodowy Punkt Selektywnego Zbierania Odpadów Komunalnych* (problem waste), schedule: <https://ekosystem.wroc.pl/segregacja-odpadow/szop1/>

The schedules are only published as PDF files whose names change every month. The source reads the links on the two pages above, downloads the current PDFs and returns the stops of the selected district (osiedle) and street.

For regular household waste collection in Wrocław, use [ekosystem_wroc_pl](/doc/source/ekosystem_wroc_pl.md).

## Configuration via configuration.yaml

```yaml
waste_collection_schedule:
  sources:
    - name: ekosystem_wroc_pl_szot_szop
      args:
        osiedle: OSIEDLE
        street: STREET
        services:
          - SZOT
          - SZOP
```

### Configuration Variables

**osiedle**  
*(String) (required)*  
District (osiedle) as written in the schedule PDFs. A characteristic part of the name is enough, e.g. `Biskupin` or `Kozanów`. Case and Polish diacritics are ignored.

**street**  
*(String) (optional)*  
Street, or a part of the stop address, to keep a single stop, e.g. `Sławka`. If omitted, all stops in the district are returned.

**services**  
*(List) (optional)*  
`SZOT`, `SZOP` or both (default). In the UI this is a multi-select field.

The source returns two waste types:

| Type | Meaning |
|------|---------|
| `SZOT` | Textile collection vehicle stop |
| `SZOP` | Problem waste collection vehicle stop |

The stop address and hours (e.g. `16:00-17:00`) are stored as the event location and description.

## Examples

```yaml
waste_collection_schedule:
  sources:
    - name: ekosystem_wroc_pl_szot_szop
      args:
        osiedle: Biskupin
        street: Sławka
```

```yaml
waste_collection_schedule:
  sources:
    - name: ekosystem_wroc_pl_szot_szop
      args:
        osiedle: Szczepin
```

```yaml
waste_collection_schedule:
  sources:
    - name: ekosystem_wroc_pl_szot_szop
      args:
        osiedle: Ołbin
        street: Żeromskiego
        services:
          - SZOP
```

### Separate calendars for SZOT and SZOP

In the UI: after entering the arguments, enable *show customize config*, select `SZOT` and `SZOP` and tick *use dedicated calendar* for each. Later this can be changed in the integration's options. In YAML:

```yaml
waste_collection_schedule:
  sources:
    - name: ekosystem_wroc_pl_szot_szop
      args:
        osiedle: Kozanów
        street: Sielska
      customize:
        - type: SZOT
          use_dedicated_calendar: true
          dedicated_calendar_title: SZOT - odzież i tekstylia
        - type: SZOP
          use_dedicated_calendar: true
          dedicated_calendar_title: SZOP - odpady problemowe
```

## How to get the source arguments

Open the [SZOT](https://ekosystem.wroc.pl/szot/) or [SZOP](https://ekosystem.wroc.pl/segregacja-odpadow/szop1/) page, open a schedule PDF and look up your district (*Osiedle*) and the stop address (*Dokładna lokalizacja*). The district names in the PDFs differ slightly between SZOT and SZOP (e.g. `Gądów -Popowice Pd` and `Gądów – Popowice Południe`), so use a short characteristic part of the name (`Gądów`). If the district or street is not found, the error message lists the known districts or the stops in the district.
