# Brisbane City Council

Support for regular residential collections provided by [Brisbane City Council](https://www.brisbane.qld.gov.au/bins-waste-and-recycling/waste-and-recycling-bins/bin-collections), using its public open-data service. No API key is required.

## Configuration via configuration.yaml

```yaml
waste_collection_schedule:
  sources:
    - name: brisbane_qld_gov_au
      args:
        suburb: SUBURB
        street_name: STREET_NAME
        street_number: STREET_NUMBER
```

### Configuration Variables

**suburb**  
*(string) (required)*

**street_name**  
*(string) (required)*

**street_number**  
*(string) (required)*

## Example

```yaml
waste_collection_schedule:
  sources:
    - name: brisbane_qld_gov_au
      args:
        suburb: Milton
        street_name: Park Rd
        street_number: 8/1
```

## How to get the source arguments

Find your address in the council's [collection-days dataset](https://data.brisbane.qld.gov.au/explore/dataset/waste-collection-days-collection-days/). Use the published suburb and street name, including its street-type abbreviation, such as `Park Rd`. Matching ignores case and repeated spaces.

For units, include the unit number before the house number, such as `8/1`. Include any house-number suffix, such as `12A` or `2/12A`. A house-only address does not match a unit address.

## Collection dates

The source uses Brisbane City Council's [collection-weeks dataset](https://data.brisbane.qld.gov.au/explore/dataset/waste-collection-days-collection-weeks/) and published zone rules. General waste (`Rubbish`) is collected each scheduled week. The matching recycling zone produces `Recycling`; the other zone produces `Garden`.

Green bins are now part of the standard service for eligible standalone houses. Council says these properties should have received a bin by December 2025. Units and townhouses can apply to opt in. See the [green waste service](https://www.brisbane.qld.gov.au/bins-waste-and-recycling/waste-and-recycling-bins/green-waste-recycling-service) for details.

Only published weeks are returned. Check the council calendar for changes to regular services.

Data attribution: Brisbane City Council, licensed under CC BY 4.0.
