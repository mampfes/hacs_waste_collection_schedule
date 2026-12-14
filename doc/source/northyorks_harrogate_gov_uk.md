# North Yorkshire Council - Harrogate

Support for schedules provided by [North Yorkshire Council - Harrogate](https://northyorks.gov.uk), serving Harrogate, North Yorkshire, UK.

## Configuration via configuration.yaml

```yaml
waste_collection_schedule:
  sources:
    - name: northyorks_harrogate_gov_uk
      args:
        uprn: "UPRN"
```

### Configuration Variables

**uprn**  
_(String | Integer) (required)_

## Example

```yaml
waste_collection_schedule:
  sources:
    - name: northyorks_harrogate_gov_uk
      args:
        uprn: "100050389710"
```

## How to get the source argument

You can find your Unique Property Reference Number (UPRN) by visiting the [North Yorkshire Council bin calendar](https://www.northyorks.gov.uk/bin-calendar/lookup) website, selecting the Harrogate area and entering your address details. You should now see your collection dates. Your UPRN will be in the URL of the page. For example, if the URL is `https://www.northyorks.gov.uk/bin-calendar/Harrogate/results/100050389710`, then your UPRN is `100050389710`.

An other way to discover your Unique Property Reference Number (UPRN) is by going to <https://www.findmyaddress.co.uk/> and entering in your address details.
