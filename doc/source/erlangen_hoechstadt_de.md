# Erlangen-Höchstadt

Support for Landkreis Erlangen-Höchstadt located in Bavaria, Germany.

## Configuration via configuration.yaml

```yaml
waste_collection_schedule:
  sources:
    - name: erlangen_hoechstadt_de
      args:
        city: CITY
        street: STREET
```

### Configuration Variables

**city**  
*(string) (required)*

**street**  
*(string) (required)*

### How to get the source arguments

Visit [erlangen-hoechstadt.de](https://www.erlangen-hoechstadt.de/Aktuelles/Abfallkalender/) and search for your area. Use the value from the "Ort auswählen" dropdown as `city` argument and the one from "Straße auswählen" as `street`. Both arguments are case insensitive.
