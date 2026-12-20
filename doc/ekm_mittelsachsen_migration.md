# EKM Mittelsachsen: setup and migration from ICS

The native **EKM Mittelsachsen** source retrieves the public waste calendar
from [EKM's website](https://www.ekm-mittelsachsen.de/service-dienstleistungen/entsorgungstermine-abfallkalender).
Unlike the existing **EKM Mittelsachsen GmbH** ICS preset, it resolves the
provider's address identifiers for each calendar year. There is no need to copy
an ICS URL, edit a year placeholder, or maintain provider IDs. The existing
ICS preset remains available and is not changed by this source.

## Home Assistant setup

1. Add Waste Collection Schedule and select Germany / **EKM Mittelsachsen**.
2. Select the full locality name, including the district where applicable.
   Select a street only if the wizard asks for one.
3. Choose a mode for each collection type:
   - **Disabled**: exclude the type, retaining any saved customization.
   - **Active – Standard**: use the default dedicated calendar and type settings.
   - **Active – Individual**: edit the alias, icon, picture, calendar title,
     color and optional day offset, or choose whether to use a dedicated calendar.
     Previously saved values are prefilled; clearing an optional field inherits
     its default. Selecting Standard explicitly resets type customizations.
4. Choose the desired sensors. Existing custom sensors can be recreated with
   their original names, templates and detail formats.

| Collection type | Canonical type ID | Default calendar color |
| --- | --- | --- |
| Residual waste | `general_waste` | `#757575` |
| Paper | `paper` | `#2196F3` |
| Recyclables / lightweight packaging | `recyclables` | `#FBC02D` |
| Organic waste | `organic` | `#795548` |

The default colors apply to dedicated calendars on Home Assistant versions
that support native calendar colors. The provider's internal one-letter codes
are not offered as separate collection types. Home Assistant's entity ID
naming configuration may still influence newly created IDs.

## YAML example

For a locality that does not require a street:

```yaml
waste_collection_schedule:
  sources:
    - name: ekm_mittelsachsen_de
      args:
        city: "Flöha OT Falkenau"
      customize:
        - type: general_waste
          use_dedicated_calendar: true
        - type: paper
          use_dedicated_calendar: true
        - type: recyclables
          use_dedicated_calendar: true
        - type: organic
          show: false
```

For a street-based locality, add the exact street name under `args`,
for example `city: "Flöha"` and `street: "Adlerstraße"`.
Only specify a street where EKM requires it. Use the canonical type IDs
above when filtering collection types; adjust aliases as desired.

## Migrating an existing ICS setup

Migration is optional and is not automatic. Before changing an existing
installation:

1. Back up Home Assistant and the existing YAML configuration, if applicable.
   Record the entity IDs and sensor templates used by dashboards, automations
   and scripts, and record any custom names and colors.
2. Validate the new source in a test instance if possible. Check the next
   collections for each selected type and the dates around the year boundary.
3. Remove or disable only the old EKM source and its related entities; retain
   unrelated sources and sensors. For YAML configurations, remove the old
   source/sensor definitions before restarting. Avoid having two active copies
   of the same EKM schedule.
4. Configure the native source, recreate the required sensors and verify
   their values and date attributes. If an old entity ID is available,
   rename the replacement in Home Assistant's entity settings to match it.
   Do not edit the entity registry storage files manually.
5. Check dashboards, automations, the calendar view, manual refresh and a
   full restart. Restore the backup if migration fails.

The native source and ICS source have different internal identities;
entity ID reuse is possible, but automatic transfer of entity registry
metadata or history is not promised. The original ICS configuration remains
an alternative.

## Year boundaries and outages

The current year's calendar is required. In December the source also
requests the following year, when available. It resolves locality, district
and street identifiers separately for each year; malformed or empty calendars
are rejected rather than being treated as an empty collection schedule.
The source relies on Waste Collection Schedule's existing refresh and
persistent-cache mechanisms. Following a failed request, a valid cache may
keep previously fetched dates available; it cannot provide dates that have
never been fetched.
