# Landratsamt Bodenseekreis

Landratsamt Bodenseekreis is supported by the generic [ICS](/doc/source/ics.md) source. For all available configuration options, please refer to the source description.


## How to get the configuration arguments

Führe folgende Schritte aus:
- Öffne die Seite vom Abfuhrkalender-Erstellung: <https://www.bodenseekreis.de/umwelt-landnutzung/abfallentsorgung-privat/termine/abfuhrkalender/>
- Klicke den Button "Los geht's!"
- Fülle das Formular aus, um den Ort zu bestimmen für den Kalender und die Abfallarten auszuwählen
- Wähle `iCal-Kalender` aus für das aktuelle Jahr
- Kopiere die URL und nutze sie in der Home Assistant Konfiguration
- Alle anderen Felder werden nicht geändert

Hinweis: die URL ändert sich jedes Jahr (`year` / `cHash`) und muss neu generiert und eingetragen werden.

## Examples

### Hagnau

```yaml
waste_collection_schedule:
  sources:
    - name: ics
      args:
        url: https://www.bodenseekreis.de/umwelt-landnutzung/abfallentsorgung-privat/termine/abfuhrkalender/export/?tx_bodenseeawacalendar_export%5Baction%5D=export&tx_bodenseeawacalendar_export%5Bcity%5D=41&tx_bodenseeawacalendar_export%5Bcontroller%5D=Date&tx_bodenseeawacalendar_export%5Bdistrict%5D=8&tx_bodenseeawacalendar_export%5Bformat%5D=ics&tx_bodenseeawacalendar_export%5Bwastetypes%5D=1%2C4%2C2%2C5%2C16%2C7%2C9%2C8%2C10%2C6&tx_bodenseeawacalendar_export%5Byear%5D=11
```
