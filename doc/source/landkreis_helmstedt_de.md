# Landkreis Helmstedt

Support for schedules provided by [Landkreis Helmstedt](https://www.landkreis-helmstedt.de/portal/seiten/abfuhrkalender-900000002-34150.html), Germany.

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
        gelber_sack: GELBER_SACK_ABFUHR_GEBIET  # optional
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
_(int) (required)_: Number of the collection area from the PDF calendar for your municipality

**bioabfall**  
_(int) (required)_: Number of the collection area from the PDF calendar for your municipality

**altpapier**  
_(int) (required)_: Number of the collection area from the PDF calendar for your municipality

**gelber_sack**  
_(int) (optional)_: Number of the collection area from the PDF calendar for your municipality.

Since 2027, the Gelbe Tonne replaces the Gelber Sack and is collected by PreZero. The county's 2027 calendars contain no dates for it yet. This argument is only used if the calendar contains Gelber Sack/Gelbe Tonne dates.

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
```
