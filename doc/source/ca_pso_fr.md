# Capso Saint-Omer

Support for schedules provided by[ca-pso.fr](https://www.ca-pso.fr)

## Configuration via configuration.yaml

```yaml
waste_collection_schedule:
    sources:
    - name: cap_so_fr
      args:
        city: CAMPAGNE-LES-W_WARDRECQUES
        year: 2027
```

### Configuration Variables

**city**<br>
*(string) (required)*


**year**<br>
*(int) (required)*

## Collection Types

The source returns one collection per service printed 

| Type | Icon |
|-|-|
| `Recycling` | `mdi:recycle` |
| `GENERAL_WASTE` | `mdi:GENERAL_WASTE` |



#### How to find your `city`

city code can be found in the URL of the PDF calendar for your city. For example, the code for the calendar of Campagne-les-Wardrecques is: CAMPAGNE-LES-W_WARDRECQUES




