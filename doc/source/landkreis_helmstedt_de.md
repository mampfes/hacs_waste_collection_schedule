# Landkreis Helmstedt

Support for schedules provided by [Landkreis Helmstedt](https://www.landkreis-helmstedt.de/portal/seiten/abfuhrkalender-900000002-34150.html), Germany.

Restabfall, Bioabfall and Altpapier dates come from the county's ICS calendars. Since 2027, the Gelbe Tonne (which replaces the Gelber Sack) is emptied by PreZero. Its dates are read from the PDF calendars published on [prezero.com/de/landkreis-helmstedt](https://prezero.com/de/landkreis-helmstedt).

## Configuration via configuration.yaml

```yaml
waste_collection_schedule:
  sources:
    - name: landkreis_helmstedt_de
      args:
        municipal: GEMEINDE
        restabfall: RESTABFALL_ABFUHR_GEBIET
        bioabfall: BIOABFALL_ABFUHR_GEBIET
        altpapier: ALTPAPIER_ABFUHR_GEBIET
        gelbe_tonne: GELBE_TONNE_GEBIET  # optional
```

### Configuration Variables

**municipal**  
*(String) (required)* - Name of the ICS calendar on the calendar website, without year and `.ics` extension. Currently, the following values (without quotes) are valid:
- `"Grasleben + Velpke"`
- `"Schöningen + Heeseberg"`
- `"Nord-Elm + Königslutter OT"`
- `"Lehre"`
- `"Königslutter Stadtgebiet"`
- `"Helmstedt + OT"`

The older names (e.g. `"Helmstedt und Ortsteile"`, `"Nord-Elm und Königslutter Ortsteile"`) are still accepted.

**restabfall**  
_(int) (required)_: Number of the collection area from the county's PDF calendar for your municipality

**bioabfall**  
_(int) (required)_: Number of the collection area from the county's PDF calendar for your municipality

**altpapier**  
_(int) (required)_: Number of the collection area from the county's PDF calendar for your municipality

**gelbe_tonne**  
_(int) (optional)_: Gelbe Tonne area ("Gebiet") from PreZero. Open your municipality's calendar on [prezero.com/de/landkreis-helmstedt](https://prezero.com/de/landkreis-helmstedt) and look up your town or street in the list on the last page. **These area numbers differ from the old Gelber Sack areas.**

**gelber_sack**  
_(int) (optional, legacy)_: Gelber Sack area from the county's PDF calendar. It is only used if the county's ICS calendar contains Gelber Sack dates, which the 2027 calendars don't. Use `gelbe_tonne` instead.

## Example for Rhode 2027

```yaml
waste_collection_schedule:
  sources:
    - name: landkreis_helmstedt_de
      args:
        municipal: "Nord-Elm + Königslutter OT"
        restabfall: 2
        bioabfall: 2
        altpapier: 2
        gelbe_tonne: 2
```
