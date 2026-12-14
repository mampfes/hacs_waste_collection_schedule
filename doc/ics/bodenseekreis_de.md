# Landratsamt Bodenseekreis

Landratsamt Bodenseekreis is supported by the generic [ICS](/doc/source/ics.md) source. For all available configuration options, please refer to the source description.


## How to get the configuration arguments

- Go to <https://www.bodenseekreis.de/umwelt-landnutzung/abfallentsorgung-privat/termine/abfuhrkalender/> and click `Los geht's!`.
- Fill in the form to select your municipality and the waste types.
- Select `iCal-Kalender` for the current year and copy the link address.
- Use this URL unchanged (including the `cHash` parameter) as the `url` argument.
- The URL changes every year (`year` / `cHash`), so it has to be regenerated and updated at the start of each year.

## Examples

### Hagnau

```yaml
waste_collection_schedule:
  sources:
    - name: ics
      args:
        url: https://www.bodenseekreis.de/umwelt-landnutzung/abfallentsorgung-privat/termine/abfuhrkalender/export/?tx_bodenseeawacalendar_export%5Baction%5D=export&tx_bodenseeawacalendar_export%5Bcity%5D=41&tx_bodenseeawacalendar_export%5Bcontroller%5D=Date&tx_bodenseeawacalendar_export%5Bdistrict%5D=8&tx_bodenseeawacalendar_export%5Bformat%5D=ics&tx_bodenseeawacalendar_export%5Bwastetypes%5D=1%2C4%2C2%2C5%2C16%2C7%2C9%2C8%2C10%2C6&tx_bodenseeawacalendar_export%5Byear%5D=11
```
