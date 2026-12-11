# Sunderland City Council

Support for schedules provided by [Sunderland City Council](https://www.sunderland.gov.uk/bindays), UK.

## Configuration via configuration.yaml

```yaml
waste_collection_schedule:
    sources:
    - name: sunderland_gov_uk
      args:
        postcode: POSTCODE
        address: ADDRESS
```

### Configuration Variables

**postcode**
*(string) (required)*

**address**
*(string) (required)*

## Example

```yaml
waste_collection_schedule:
    sources:
    - name: sunderland_gov_uk
      args:
        postcode: "SR4 8RJ"
        address: "17 Sutherland Drive"
```

## Christmas and New Year

The council's collection schedule keeps the normal pattern over the festive period and publishes the revised days separately on its [Christmas bin days](https://www.sunderland.gov.uk/christmas-bins) page. The source reads that page and moves any collection listed there (for example Friday 25 December 2026 to Monday 28 December 2026). If the page can't be read, the normal dates are returned unchanged.
