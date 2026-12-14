# Abfall-App (Softwareentwicklung Roth)

Support for schedules provided by the Abfall-Apps of [Softwareentwicklung Roth](https://abfallapp.softwareentwicklung-roth.de), used by:

| District | `landkreis` |
|---|---|
| Donnersbergkreis ("Abfall-App Donnersbergkreis") | `KIB` |
| Landkreis Kaiserslautern ("Abfallratgeber KL Land") | `KL` |

The source uses the same JSON interface as the apps. It is used with the permission of the developer, who asked to query it at most once a week, so the source caches the data for 7 days.

## Configuration via configuration.yaml

```yaml
waste_collection_schedule:
  sources:
    - name: softwareentwicklung_roth_de
      args:
        landkreis: LANDKREIS
        ort: ORT
        strasse: STRASSE
```

### Configuration Variables

**landkreis**
*(string) (required)*
`KIB` for Donnersbergkreis, `KL` for Landkreis Kaiserslautern.

**ort**
*(string) (required)*
Town as listed in the app.

**strasse**
*(string) (optional)*
Street as listed in the app. Only required for towns that are split into streets (in Donnersbergkreis: Eisenberg, Kirchheimbolanden, Rockenhausen, Winnweiler; in Landkreis Kaiserslautern many towns). If it is missing, the error message lists the streets of the town.

## Examples

```yaml
waste_collection_schedule:
  sources:
    - name: softwareentwicklung_roth_de
      args:
        landkreis: KIB
        ort: Stetten
```

```yaml
waste_collection_schedule:
  sources:
    - name: softwareentwicklung_roth_de
      args:
        landkreis: KIB
        ort: Kirchheimbolanden
        strasse: Alte B 40
```

## How to get the source arguments

Use the town and street exactly as shown in the app. If a value is not found, the error message lists all valid towns or streets.

The lists can also be viewed directly:

- Towns: `https://abfallapp.softwareentwicklung-roth.de/2025/KIB/` (or `/KL/`)
- Streets: follow the `strassen` link of the town in that list
