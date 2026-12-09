# Abfallwirtschaftsbetrieb LK Mainz-Bingen (Deprecated)

This source is deprecated and kept for existing configurations. KAW moved the calendar of Landkreis Mainz-Bingen to Müllmax; please use [Müllmax](./muellmax_de.md) with service `Mzb` for new setups.

Existing `awb_mainz_bingen_de` configurations use the [Müllmax calendar](https://www.muellmax.de/abfallkalender/mzb/res/MzbStart.php) internally. The waste types are now named as Müllmax names them (for example `KAW Restabfall`, `KAW Bioabfall`, `KAW Altpapier`), so `customize` entries and sensor `types` that use the old names need to be updated.

## Configuration via configuration.yaml

```yaml
waste_collection_schedule:
    sources:
        - name: awb_mainz_bingen_de
          args:
            bezirk: Abfuhrbezirk
            ort: Ort

```

### Configuration Variables

**bezirk**  
*(String) (required, kept for existing configurations; Müllmax selects the calendar by `ort` only)*

**ort**  
*(String) (required)*

**strasse**  
*(String) (optional, legacy parameter; ignored)*

## Example

```yaml
waste_collection_schedule:
    sources:
        - name: awb_mainz_bingen_de
          args:
            bezirk: Stadt Ingelheim
            ort: Ingelheim Süd

```

## Moving to Müllmax

```yaml
waste_collection_schedule:
    sources:
        - name: muellmax_de
          args:
            service: Mzb
            mm_frm_ort_sel: Ingelheim Süd

```

`mm_frm_ort_sel` is your `ort`, written as in the `Ort` list of the [Müllmax calendar](https://www.muellmax.de/abfallkalender/mzb/res/MzbStart.php). `bezirk` is no longer needed.
