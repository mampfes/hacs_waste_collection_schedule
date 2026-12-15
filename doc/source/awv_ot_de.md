# AWV: Abfallwirtschaftszweckverband Ostthüringen

Support for schedules provided by [AWV Ostthüringen](https://awv-ot.de/) via the official AWV API.

## Configuration via configuration.yaml

```yaml
waste_collection_schedule:
  sources:
    - name: awv_ot_de
      args:
        city: Gera
        street: Ebelingstraße
        hnr: "10"
        api_key: YOUR_API_KEY
```

### Configuration Variables

**city**  
*(string) (required)*  
Town / city name (`place`, 1–100 characters), e.g. `Gera` or `Kraftsdorf OT Oberndorf`.

**street**  
*(string) (required)*  
Street name (`street`, 1–100 characters), e.g. `Ebelingstraße`.

**hnr**  
*(string) (required)*  
House number (`houseNumber`, 1–20 characters), e.g. `10`, `10/1`, or `15A`.

**api_key**  
*(string) (required)*  
Personal API key (Bearer token) issued by AWV Ostthüringen.

## How to get an API key

Request your personal API key via the AWV Ostthüringen website:  
`https://awv-ot.de/api-zugang`

## How to get the source argument

Find the parameter of your address using [https://awv-ot.de/abfuhrtermine](https://awv-ot.de/abfuhrtermine) and write them exactly like on the web page.
