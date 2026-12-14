# North Yorkshire Council - Hambleton

Support for schedules provided by [North Yorkshire Council - Hambleton](https://northyorks.gov.uk), serving Hambleton North Yorkshire, UK.

## Configuration via configuration.yaml

```yaml
waste_collection_schedule:
    sources:
    - name: northyorks_hambleton_gov_uk
      args:
        uprn: "UPRN"
        
```

### Configuration Variables

**uprn**  
*(String | Integer) (required)*


## Example

```yaml
waste_collection_schedule:
    sources:
    - name: northyorks_hambleton_gov_uk
      args:
        uprn: "010070735142"
        
```

## How to get the source argument

You can find your Unique Property Reference Number (UPRN) by visiting the [North Yorkshire Council bin calendar](https://www.northyorks.gov.uk/bin-calendar/lookup) website, selecting the Hambleton area and entering your address details. You should now see your collection dates. Your UPRN will be in the URL of the page. For example, if the URL is `https://www.northyorks.gov.uk/bin-calendar/Hambleton/results/100050360667`, then your UPRN is `100050360667`. If your UPRN starts with a zero, both the zero-padded and unpadded forms are accepted.

An other way to discover your Unique Property Reference Number (UPRN) is by going to <https://www.findmyaddress.co.uk/> and entering in your address details.
