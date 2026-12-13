# Sopdag

Support for waste collection schedules provided by [Sopdag](https://sopdag.se), Sweden.

Sopdag is a free service that gathers the household waste collection dates published by the waste operators of ~130 Swedish municipalities (for example Falu Energi & Vatten, June Avfall & Miljö, Stockholm Vatten och Avfall, Vafab Miljö, Skellefteå kommun) and makes them available in one place. One source therefore covers every municipality supported by Sopdag.

## Configuration via configuration.yaml

```yaml
waste_collection_schedule:
  sources:
    - name: sopdag_se
      args:
        kommun: KOMMUN
        address: ADDRESS
```

### Configuration Variables

**kommun**  
*(String) (required, unless `source_id` and `ref` are given)*

The Swedish municipality, either by name (`Falun`, `Falu kommun`, `Stockholms stad`, `Region Gotland`) or by its 4-digit SCB municipality code (`2080`). Names are matched case-insensitively.

**address**  
*(String) (required, unless `source_id` and `ref` are given)*

Street and house number, optionally followed by the locality, e.g. `Slaggatan 14` or `Slaggatan 14, Falun`. Add the locality if the same street exists in several localities of the municipality.

**source_id**  
*(String) (optional, advanced)*

Sopdag source id of the waste operator, e.g. `fev`. Must be used together with `ref`; skips the address search.

**ref**  
*(String) (optional, advanced)*

Sopdag address reference, e.g. `Slaggatan 14|FALUN`. Must be used together with `source_id`.

## How to find your address

1. Open [sopdag.se](https://sopdag.se) and search for your address.
2. If Sopdag shows your collection dates, enter the municipality as `kommun` and the address exactly as Sopdag displays it (for example `Slaggatan 14, Falun`) as `address`.
3. If the address is ambiguous, the integration shows the matching addresses to choose from.

If your municipality is not supported by Sopdag, or the operator does not publish dates for your address (common for apartment buildings and businesses), the source reports an error.

## Examples

```yaml
waste_collection_schedule:
  sources:
    - name: sopdag_se
      args:
        kommun: Jönköping
        address: Björkvägen 3, Jönköping
```

```yaml
waste_collection_schedule:
  sources:
    - name: sopdag_se
      args:
        kommun: "2482"
        address: Kanalgatan 7, Skellefteå
```

```yaml
waste_collection_schedule:
  sources:
    - name: sopdag_se
      args:
        source_id: fev
        ref: Slaggatan 14|FALUN
```

## Waste types

The collection type is the bin label used by the waste operator (e.g. `Restavfall`, `Matavfall`, `Kärl 1 - restavfall och matavfall`). If the label does not name the fractions in the bin, they are appended, e.g. `Fyrfackskärl 1 (Matavfall, Restavfall, Tidningar, Färgat glas)`.

| Sopdag fraction | Name | Icon |
|---|---|---|
| `rest` | Restavfall | `mdi:trash-can` |
| `mat` | Matavfall | `mdi:food-apple` |
| `papper` | Pappersförpackningar | `mdi:package-variant` |
| `tidningar` | Tidningar | `mdi:newspaper` |
| `plast` | Plastförpackningar | `mdi:recycle-variant` |
| `metall` | Metallförpackningar | `mdi:nail` |
| `glas` | Glas | `mdi:bottle-soda` |
| `glas_fargat` | Färgat glas | `mdi:bottle-wine` |
| `glas_ofargat` | Ofärgat glas | `mdi:bottle-soda` |
| `tradgard` | Trädgårdsavfall | `mdi:flower` |
| `fyrfack` | Fyrfackskärl | `mdi:recycle` |

Bins holding several fractions get `mdi:trash-can` if they contain residual waste, `mdi:food-apple` if they contain food waste, and `mdi:recycle` otherwise.
