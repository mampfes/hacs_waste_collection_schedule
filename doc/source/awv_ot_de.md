# AWV: Abfall Wirtschaftszweckverband Ostthüringen

Support for schedules provided by [AWV: Abfall Wirtschaftszweckverband Ostthüringen](https://www.awv-ot.de/), serving Ostthüringen, Germany.

## Configuration via configuration.yaml

```yaml
waste_collection_schedule:
    sources:
    - name: awv_ot_de
      args:
        city: CITY (Ort)
        street: STREET (Straße)
        hnr: HNR (Housenummer)
        api_key: YOUR_API_KEY
        
```
How to get an API key

Request your personal API key via the AWV Ostthüringen website:
https://awv-ot.de/api-zugang
**city**  
*(String) (required)*
*Town / city name (place, 1–100 characters), e.g. Gera*

**street**  
*(String) (required)*
*Street name (street, 1–100 characters), e.g. Ebelingstraße.*

**hnr**  
*(String) (required)*
*House number (houseNumber, 1–20 characters), e.g. 10, 10/1, or 15A.*

**api_key**
*(string) (required)*
*Personal API key (Bearer token) issued by AWV Ostthüringen.*

## Example

```yaml
waste_collection_schedule:
    sources:
    - name: awv_ot_de
      args:
        city: Bethenhausen OT Caasen
        street: Caasen
        hnr: 15A
        api_key: <YOUR_API_KEY>
```

## How to get the source argument
Find your address using the AWV Ostthüringen search tool at http://www.awv-ot.de/abfuhrtermine

##How to get an API key

Request your personal API key via the AWV Ostthüringen website:
https://awv-ot.de/api-zugang
