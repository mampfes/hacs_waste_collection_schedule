# Shropshire Council

Support for schedules provided by [Shropshire Council](https://shropshire.gov.uk), serving Shropshire Council, UK.

## Configuration via configuration.yaml

```yaml
waste_collection_schedule:
    sources:
    - name: shropshire_gov_uk
      args:
        postcode: POSTCODE
        address: ADDRESS (optional)
        uprn: UPRN (optional)
```

### Configuration Variables

**postcode**  
*(String) (required)*

**address**  
*(String) (optional)*  
Part of the address as shown on <https://bins.shropshire.gov.uk>. Needed if the postcode has more than one property.

**uprn**  
*(String | Integer) (optional)*  
Alternative to `address`: selects the property with this UPRN among those of the postcode.

## Example

```yaml
waste_collection_schedule:
    sources:
    - name: shropshire_gov_uk
      args:
        postcode: "SY8 1AA"
        address: "FLAT 1, 19 BULL RING"
```

## How to get the source argument

Enter your postcode at <https://bins.shropshire.gov.uk/recycling-rubbish/property-search> and use part of your address exactly as listed. If the address is ambiguous, an error lists the matching addresses.

Note: the council's website no longer accepts a UPRN on its own, so `uprn` alone no longer works; `postcode` is now required.
