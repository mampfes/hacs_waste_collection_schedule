# Mauerkirchen

Support for schedules provided by [Mauerkirchen](https://www.mauerkirchen.ooe.gv.at).

Source for Mauerkirchen, Austria.

## Configuration via configuration.yaml

```yaml
waste_collection_schedule:
  sources:
    - name: mauerkirchen_ooe_gv_at
      args:
        restabfall: RESTABFALL
```

### Configuration Variables

**restabfall**  
*(string) (required)*

## Example

```yaml
waste_collection_schedule:
  sources:
    - name: mauerkirchen_ooe_gv_at
      args:
        restabfall: 2-wöchentlich
```

## How to get the source arguments

Mauerkirchen publishes one town-wide waste calendar: every address follows the same schedule, so there is nothing to look up. Residual waste (Restabfall) is the one choice you have to make: it is collected either every two weeks or every four weeks, depending on which service your household subscribes to (i.e. pays for) — it is not a property of your address. Select `2-wöchentlich` (fortnightly) or `4-wöchentlich` (every four weeks) for the Restabfall service you pay for. All other waste types (Gelber Sack, Altpapier, Bioabfall) apply to every household.
