<img src="/images/icon.png" alt="Waste Collection Schedule logo" title="Waste Collection Schedule" align="right" height="60" />

# Installation

## Automated Installation via Home Assistant Marketplace (Recommended)

![hacs_badge](https://img.shields.io/badge/HACS-Default-orange)
![hacs installs](https://img.shields.io/endpoint.svg?url=https%3A%2F%2Flauwbier.nl%2Fhacs%2Fwaste_collection_schedule)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=mampfes&repository=hacs_waste_collection_schedule&category=integration)

Starting with Home Assistant **2026.11**, the **Marketplace** is built into Home Assistant (replacing HACS). You can install `Waste Collection Schedule` directly from the Marketplace and receive update notifications under **Settings** > **Updates**:

1. Click the badge above, or open the **Marketplace** in Home Assistant and search for `Waste Collection Schedule`.
2. Click **Install** to download the integration into `config/custom_components/waste_collection_schedule/`.
3. Because this integration uses a config flow, it loads right away on first install without requiring a restart (a restart is only required after updating or removing an already-loaded integration).
4. [Configure your waste collection source(s) and sensor(s)](#configuring-waste-collection-schedules).

### Installing on Home Assistant < 2026.11 (HACS)

On Home Assistant versions earlier than 2026.11, install via [HACS](https://hacs.xyz/):

1. Visit the HACS `Integrations` panel in Home Assistant.
2. Click `Explore & Download Repositories`.
3. Search for `Waste Collection Schedule`.
4. Click on the `Waste Collection Schedule` entry.
5. Click on `Download` to copy the relevant files to your `config/custom_components/` directory.
6. Restart Home Assistant.
7. [Configure your waste collection source(s) and sensor(s)](#configuring-waste-collection-schedules).

## Manual Installation

1. Navigate to the [waste_collection_schedule](https://github.com/mampfes/hacs_waste_collection_schedule/tree/master/custom_components) directory.
2. Copy the `waste_collection_schedule` folder (including all files and subdirectories) to your Home Assistant `config/custom_components/` directory.
3. [Configure your waste collection source(s)](#configuring-waste-collection-schedules).
4. [Configure your waste collection sensor(s)](#configuring-waste-collection-schedules).
5. Restart Home Assistant.

# Configuring Waste Collection Schedules

Waste Collection Schedule has two main configuration sections:

1. Configuring source(s)

   For each service provider, a source has to be added to the configuration. The source takes care of the arguments  required to get the correct information from the service provider's web page, e.g. district, city, street, house number, etc.

   If you have to fetch data from multiple service providers, you have to add multiple sources. You can also add the same service provider multiple times. This only makes sense if you use it with different arguments, e.g.  you are looking to display  waste collection schedules for multiple districts served by the same provider.

   If you prefer to combine the data into one calendar entity, you can use the [multiple](/doc/source/multiple.md) wrapper source. 

2. Configuring sensor(s)

   Sensors are used to visualize the retrieved information, e.g. waste type, next collection date, or number of days to next collection. The sensor state (which can be shown in a Lovelace/Mushroom cards) can be customized using templates. For example, you can display the collection type only, or the next collection date, or a combination of all available information.

   You can also add multiple sensors per source if you are going to display the information in separate entities. For example,  if you want each waste type to have its own entity, you can add one sensor per collection type.

## GUI Configuration

As of version 2.0.0 of the Waste Collection Schedule component, you can configure the component using the Home Assistant GUI. This is the recommended way for most configurations. There are a few limitations for advanced configurations, which can still be done using `configuration.yaml`.

### Adding Integrations

1. You can add sources and sensors like adding any other integration in Home Assistant. Just go to `Configuration` -> `Integrations` -> `Add Integration` and search for `Waste Collection Schedule`.
1. You will be asked to select your country (or Generic)
1. You will be asked to select your service provider
1. You will be asked to enter the required arguments for the service provider (you can find a detailed description of the arguments in the documentation of the source you selected (linked in the [README](/README.md#supported-service-providers))) and the name of the calendar.
1. Choose the default sensor sets to create. To configure waste types during setup, enable the optional waste type customization menu. Add custom sensors afterwards under **Configure → Sensors**.
1. If customization is enabled, choose a mode for each discovered waste type: **Enabled (defaults)** uses the source defaults, **Enabled (customized)** opens the individual settings, and **Disabled** hides collections of that type. Individual settings include the name, icon, picture, color and dedicated calendar. Select fields in the reset list to restore their defaults. Alternatively, use the advanced rule selection to configure provider-specific labels or wildcard patterns; do not combine this with overview changes in the same submission. See [Attributes for customize](#attributes-for-customize) for details.
1. Open **Configure** to edit **Source settings**, **Sensors**, or **Waste types**. Use the entry's three-dot menu → **Reconfigure** to change provider arguments or address.

### Default sensors and editing

Setup offers one sensor per discovered waste type and the overview sensors **Next collection**, **Days until collection**, and **Last update**. Both sets are preselected. New per-type sensors use relative text such as “Tomorrow” in Home Assistant's language. Overview sensors expose collection types, a numeric countdown, and the last successful fetch time respectively.

Open **Configure → Sensors** to enable or disable predefined sensors, edit a saved sensor, or add a custom sensor. Disabling retains settings, registry identity, entity ID, and history. Renaming or changing display settings also retains identity. Custom sensors can be deleted; predefined sensors can be reset or duplicated as custom sensors.

State text, language, date format, details, count, lead time, include/exclude filters, and **Each type only once** are ordinary settings. **Advanced settings** opens a separate form for pickup index, custom templates, and a sensor color override. Existing templates remain custom until you explicitly replace them. Clearing a template or color restores built-in behavior.

**Device controls** is optional and off by default. It adds a device for each sensor and native select, number, switch, text, and button controls. These edit the same saved records as the options editor. The source device offers creation buttons for predefined sensors. Sensor-only edits update in place. Reloading an unchanged source reuses its in-memory schedule and retries a due fetch in the background. A failed attempt leaves cached sensors available. This also applies after re-enabling an entry or an entity.

On the device page, a count of `0` means unlimited. Lead time uses `-1` for unlimited and `0` for today only; positive values limit the number of days shown.

Home Assistant limits native text controls to 255 characters. Longer saved templates or names remain intact; their native text control is unavailable until the value is shortened through **Configure → Sensors**. The options editor and YAML support longer templates.

For new entries that choose per-type sensors, newly discovered types are added automatically. Migrated entries keep this off; the setting is available under **Configure → Sensors**. A seasonal type disappearing does not delete its sensor.

### Sensor migration

Existing UI sensors migrate automatically to config-entry version 4. Names, entity IDs, custom templates, and registry-disabled states are retained. Recognized built-in templates keep their existing English output; new sensors use the selected language. Old sensors left behind by earlier renames are listed in **Repairs** for explicit removal after checking dashboard and automation references.

Older integration versions cannot load a version-4 entry. Restore a backup before downgrading. YAML configuration does not require migration.

Negative legacy lead time and pickup indexes normalize to zero and produce a warning naming the affected sensor. Negative indexes previously selected from the end of the schedule; review those sensors after migration. Conflicting customization keys retain their separate settings and calendar identities.

### GUI limitations

- You cannot define sensors in the YAML configuration that access the GUI sources (or the other way around)
- You cannot have sensors, that access multiple sources (source_index of YAML configuration)
- static source configuration is not ideal (but should work)
- `multiple` sources wrapper is currently not supported

## configuration.yaml

If you want to configure the Waste Collection Schedule using `configuration.yaml`, you can use the YAML snippet below

## Configuring Source(s)

```yaml
waste_collection_schedule:
  sources:
    - name: SOURCE
      args:
        arg1: ARG1
        arg2: ARG2
        arg3: ARG3
      customize:
        - type: TYPE
          alias: ALIAS
          show: SHOW
          icon: ICON
          picture: PICTURE
          use_dedicated_calendar: USE_DEDICATED_CALENDAR
          dedicated_calendar_title: DEDICATED_CALENDAR_TITLE
          day_offset: TYPE_DAY_OFFSET
      day_offset: DAY_OFFSET
      calendar_title: CALENDAR_TITLE
  fetch_time: FETCH_TIME
  fetch_interval_days: FETCH_INTERVAL_DAYS
  random_fetch_time_offset: RANDOM_FETCH_TIME_OFFSET
  day_switch_time: DAY_SWITCH_TIME
  separator: SEPARATOR
```

| Parameter | Type | Requirement | Description |
|-----|-----|-----|-----|
| sources | list | required | Contains information for the service provider being used. For details see [Attributes for sources](#attributes-for-sources) |
| fetch_time | time | optional | representation of the time of day in `"HH:MM"` (**must be quoted**, see note below) that Home Assistant polls service provider for latest collection schedule. If no time is provided, the default of "01:00" is used |
| fetch_interval_days | int | optional | fetch interval in days. If set to `1` (default), behavior stays unchanged and fetching happens daily at `fetch_time` (plus optional random offset). If set to `>1`, data is fetched every _n_ days. |
| random_fetch_time_offset | int | optional | randomly offsets the `fetch_time` by up to _int_ minutes. Can be used to distribute Home Assistant fetch commands over a longer time frame to avoid peak loads at service providers |
| day_switch_time | time | optional | time of the day in `"HH:MM"` (**must be quoted**, see note below) that Home Assistant dismisses the current entry and moves to the next entry. If no time if provided, the default of "10:00" is used. |
| separator | string | optional | Used to join entries if the multiple values for a single day are returned by the source. If no value is entered, the default of ", " is used |
| day_offset | int | optional | Offset in days to add to the collection date (can be negative). If no value is entered, the default of 0 is used |

> **Note: always quote `fetch_time` and `day_switch_time`**
>
> Home Assistant's YAML loader follows the legacy YAML 1.1 spec, which parses an unquoted `H:MM` value as a **sexagesimal (base-60) number** rather than a string whenever the hour starts with a non-zero digit. For example, an unquoted `fetch_time: 10:00` is silently read as the integer `600` (10 × 60 + 0), which then fails validation with an error like `Invalid time specified: 600`. Times with a leading zero on the hour (e.g. `09:59`) happen to be unaffected, which is why this only seems to break for times from `10:00` onward.
>
> To avoid this, always wrap these values in quotes so they are parsed as strings:
>
> ```yaml
> waste_collection_schedule:
>   fetch_time: "10:00"
>   day_switch_time: "18:30"
> ```
>
> This is a characteristic of the YAML 1.1 parser used by Home Assistant/PyYAML, not something this integration can change on its own.

## Attributes for _sources_

| Parameter | Type | Requirement | Description |
|-----|-----|-----|-----|
| name | string | required | name of the service provider source to use. Should be the same as the source filename, but without the `.py` extension. See the [README](/README.md#supported-service-providers) for supported service providers |
| args | various | required | source-specific arguments provided to service provider to unambiguously identify the collection schedule to return. Depending on the service provider, some arguments may be mandatory, and some may be optional. See individual sources for more details |
| customize | list | optional | Can be used to customise data retrieved from a source. For details see [Attributes for customize](#attributes-for-customize) |
| calendar_title | string | optional | A more readable, or user-friendly, name for the waste calendar. If nothing is provided, the name returned by the source will be used |

## Attributes for _customize_

| Parameter | Type | Requirement | Description |
|-----|-----|-----|-----|
| type | string | required | The identity of the waste type as returned from the source. May contain an [fnmatch](https://docs.python.org/3/library/fnmatch.html) wildcard (`*`, `?`, `[...]`) to match a family of waste types with a single entry, e.g. `Sonderabfall *`. See the note below. |
| alias | string | optional | A more readable, or user-friendly, name for the type of waste being collected. Default is `None` |
| show | boolean | optional | Show (`True`) or hide (`False`) collections of this specific waste type. Default is `True` |
| icon | string | optional | Icon to use for this specific waste type. Any [Material Design Icon](https://pictogrammers.com/library/mdi/) name in the form `mdi:icon-name` is accepted (e.g. `mdi:bottle-soda`). When omitted, the source's default icon is used — defaults follow the canonical [`Icons`](../custom_components/waste_collection_schedule/waste_collection_schedule/icons.py) catalogue so the same logical category looks consistent across sources. Set this to override the default for any single waste type. |
| color | string | optional | A quoted `#RRGGBB` display color, available in YAML and under Configure → Waste types. Overrides the source color and global default. |
| picture | string | optional | string representation of the path to a picture used to represent this specific waste type. Default is `None` |
| use_dedicated_calendar | boolean | optional | Creates a calendar dedicated to this specific waste type. Default is `False` |
| dedicated_calendar_title | string | optional | A more readable, or user-friendly, name for this specific waste calendar object. If nothing is provided, the name returned by the source will be used |
| day_offset | int | optional | Offset in days for this waste type only (can be negative). When set, it **replaces** the source's `day_offset` for this type instead of adding to it, so `0` keeps this type on the provider's date even if the source has an offset. If omitted, the source's `day_offset` applies. Also available under Configure → Waste types. See [Day offset for a single waste type](#day-offset-for-a-single-waste-type) |

### Customize one provider variant

When several bins share a waste type, use the provider's original label to customize one of them. For example, AWIDO can report both `Restmüll` and `Restmüll Container` as `general_waste`. To hide the container and keep the icon for regular collections, use

```yaml
customize:
  - type: general_waste
    icon: mdi:delete
  - type: Restmüll Container
    show: false
```

For each of `show`, `alias`, `icon`, `picture`, `color` and `day_offset`, an exact provider label takes priority over the waste type ID, then the translated name. Omitted fields inherit the more general setting. Explicit `show: true` can enable a single variant of a hidden type. Matching works even when `show_original_label` is off.

### Wildcard type matching

The `type` key may be an [fnmatch](https://docs.python.org/3/library/fnmatch.html) glob pattern, so a single `customize` entry can cover a family of waste types. For example, to hide every waste type starting with `Sonderabfall`:

```yaml
customize:
  - type: Sonderabfall *
    show: false
```

Matching rules:

- An exact `type` match always takes precedence over a wildcard pattern, so you can override a single type while a pattern covers the rest.
- Patterns are matched case-sensitively against the type returned by the source (after whitespace is stripped). A key counts as a pattern only if it contains `*`, `?`, or `[...]`.
- Wildcards apply to `alias`, `show`, `icon`, `picture`, `color`, and `day_offset`. They do **not** apply to `use_dedicated_calendar`: a dedicated calendar still requires an exact `type`, because one pattern can match several types.

### Day offset for a single waste type

Sometimes one waste type is collected on a different day than the provider's schedule says, for example because your street is on a different general waste round than the rest of the municipality. Instead of adding the source twice, set `day_offset` on that type's `customize` entry. The example below moves general waste one day earlier and leaves all other types on the provider's dates:

```yaml
waste_collection_schedule:
  sources:
    - name: SOURCE
      args:
        arg1: ARG1
      customize:
        - type: Restmüll
          day_offset: -1
```

- The per-type value replaces the source-level `day_offset` for that type; it is not added to it. With `day_offset: 2` on the source and `day_offset: -1` on `Restmüll`, general waste moves one day earlier and every other type two days later.
- The shift is applied to sensors and calendars alike. A holiday shift the provider already applied is shifted again, so check the result around public holidays.
- If a shifted collection lands on a day that already has the same collection type, the calendar merges the two when `ignore_duplicates` is enabled for the source.

## Configuring Sensor(s)

Add the following lines to your `configuration.yaml` file:

```yaml
waste_collection_schedule:
  sensors:
    - source_index: SOURCE_INDEX # (YAML only)
      name: NAME
      details_format: DETAILS_FORMAT
      count: COUNT
      leadtime: LEADTIME
      value_template: VALUE_TEMPLATE
      date_template: DATE_TEMPLATE
      event_index: EVENT_INDEX
      types:
        - Waste Type 1
        - Waste Type 2
```

| Parameter | Type | Requirement | Description |
|--|--|--|--|
| source_index *(YAML ONLY)* | int | optional | Used to assign a sensor to a specific source. Only needed if multiple sources are defined. The first source defined is source_index 0, the second source_index 1, etc. If no value is supplied, the default of 0 is used.<br><br>If you want to have a sensor which combines the data from multiple sources, just add a list of sources here. [Example](#combine-data-from-multiple-sources). This parameter is not available when using GUI configuration, as you're adding sensors directly to sources |
| name | string | required | The sensor's display name |
| unique_id | string | optional | YAML only. Defaults to `name`; set it to the old name when renaming an existing YAML sensor to keep its identity |
| kind | string | optional | `schedule` (default), `days_to`, or `last_update` |
| state_format | string | optional | `types_in_days` (default), `in_days`, `relative`, `date`, `types`, `days`, or `custom`. A `value_template` takes precedence |
| language | string | optional | `auto`, `en`, `de`, `fr`, `it`, `nl`, `sl`, `da`, `fi`, `sv`, or `nb`. YAML defaults to English for compatibility |
| date_format | string | optional | `dmy`, `weekday_dmy`, `mdy`, `weekday_mdy`, `iso` (default), or `weekday_iso`. A `date_template` takes precedence for detail dates |
| unique_types | boolean | optional | Default `false`. Keep the earliest eligible collection per provider bin when the source uses `carry_raw_label`, otherwise per type ID, before applying `event_index` and `count` |
| exclude_types | list of strings | optional | Remove matching types or provider labels after applying the include filter. New, unlisted types remain included |
| color | string | optional | Sensor-local `#RRGGBB` override for the color attribute and structured collection records |
| details_format | string | optional | Specifies the format used to display info in Home Assistant's _more info_ pop-up. Valid values are: `upcoming`, `appointment_types`, `generic` and `hidden`. If no value is supplied, the default of "upcoming" is used. See [options for details_format](#options-for-details_format-parameter) for more details |
| count | int | optional | Limits Home Assistant's _more info_ popup to displaying the next _int_ collections |
| leadtime | int | optional | Limits Home Assistant's _more info_ popup to only displaying collections happening within the next _leadtime_ days|
| value_template | string | optional | Uses Home Assistant templating to format the state information of an entity. See [template variables](#template-variables-for-value_template-and-date_template-parameters) for further details |
| date_template | string | optional | Uses Home Assistant templating to format the dates appearing within the _more info_ popup information of an entity. See [template variables](#template-variables-for-value_template-and-date_template-parameters) for further details |
| add_days_to | boolean | optional | Deprecated, has no effect: the `daysTo` attribute is now always set. Still accepted so existing configurations stay valid |
| event_index | int | optional | Used to assign a sensor to a specific pickup date index. The next pickup date has event_index 0. Useful if you want to have dedicated sensors for next collection, second collection, third collection, ... |
| types | list of strings | optional | Used to filter waste types. The sensor will only display collections matching these waste types. Use canonical IDs such as `paper` to survive display-language or alias changes. Display names and retained original provider labels also match. Distinct bins sharing one category can be selected by their exact provider labels, even with `show_original_label: false`. Filtering happens before same-day duplicate merging. |

### Attributes of a sensor

Every sensor that has an upcoming collection exposes these language-neutral attributes of that next collection, so cards and templates can show them in your own language:

| Attribute | Description |
|--|--|
| `daysTo` | Number of days until the next collection (`0` = today) |
| `date` | Date of the next collection, ISO format (`YYYY-MM-DD`) |
| `next_types` | List of the waste types collected on that day |
| `color` | Display color of the next collection (`#RRGGBB`), if known |

`collections` contains structured records for the next collection day. Both `upcoming` and `generic` details also expose an `upcoming` list of records with `date`, `type_id`, display `type`, `original_label`, effective `color`, icon, and available picture, location, or description. Transformers retain provider labels for matching and metadata even when descriptions are hidden. A source must opt into `carry_raw_label` for separate provider-bin identity; other sources keep type-based uniqueness.

Color precedence is sensor override → raw-label customization → type-ID customization → provider color → canonical default. A raw-label customization without a color still inherits the type's color. Native sensor icons do not automatically take their color from this attribute; compatible cards can use it.

The rich `collections` and `upcoming` lists remain available to cards and templates but are excluded from recorder history to avoid HA’s attribute-size limit. State history and the smaller date/type attributes are retained.

`appointment_types` remains a per-type attribute view. `unique_types` instead changes the date-ordered collection list; several bins on one date still share that date group.

```yaml
waste_collection_schedule:
  sources:
    - name: static
      args:
        type: Paper
        frequency: WEEKLY
        weekdays: MO
  sensors:
    - name: Next of each bin
      state_format: relative
      language: auto
      unique_types: true
      count: 4
      details_format: generic
      exclude_types: [hazardous]
```

## Options for _details_format_ parameter

Possible choices:

| upcoming | appointment_types | generic | hidden |
|--|--|--|--|
| shows a list of upcoming collections |shows a list of waste types and their next collection date | provides all attributes as generic Python data types. | hide attributes of upcoming collections |
| ![Upcoming](/images/more-info-upcoming.png) | ![Waste Types](/images/more-info-appointment-types.png) | ![Generic](/images/more-info-generic.png) | |

## Template variables for _value_template_ and _date_template_ parameters

The following variables can be used within `value_template` and `date_template`:

| Variable | Description | Type |Comments |
|--|--|--|--|
| `value.date` | Collection date | [datetime.date](https://docs.python.org/3/library/datetime.html#datetime.date) | Use [strftime](https://docs.python.org/3/library/datetime.html#strftime-strptime-behavior) to format the output |
| `value.daysTo` | Days to collection | int  | 0 = today, 1 = tomorrow, etc |
| `value.types`  | Waste types | list of strings | Use `join` filter to join types |
| `value.color`  | Color of the collection | string | Hex code such as `#9E5E23`. Also available as the `color` attribute of the sensor. |

Examples:

```yaml
    value_template: '{{value.types|join(", ")}}'
    value_template: 'in {{value.daysTo}} days'
    value_template: 'on {{value.date.strftime("%a")}}, {{value.date.strftime("%d.%m.%Y")}}'
```

## Combine Data from multiple Sources

### Combine Sensor Data (YAML only)

To combine data from multiple sources into one sensor, just add the source indexes like that:

```yaml
    source_index: [0, 1]
#or
    source_index:
      - 0
      - 1
```

### Combine Source Data (Not yet supported in GUI)

If you prefer to combine the data into one calendar entity, you can use the [multiple](/doc/source/multiple.md) wrapper source.

## HomeAssistant Service to manually trigger update

If you want to trigger a manual update of the sources, you can call the service:

`waste_collection_schedule.fetch_data`

Normally the configuration option 'fetch_time' is used to do this periodically.

Manual Reload and `fetch_data` honor `fetch_interval_days`: they skip the provider request if the last successful fetch is still inside that interval. When a fetch is due, reloading an unchanged UI source starts the request in the background while its cached schedule remains available. A failed request does not advance the last successful fetch date, so a later Reload or `fetch_data` can retry.

Generic `upcoming` attributes contain `Collection` objects for local templates such as `.daysTo` and `.date.strftime(...)`. Jinja's `to_json` filter cannot serialize those objects directly; use the REST API for JSON records or select the required scalar fields in your template.

You can also configure `fetch_interval_days` in the Home Assistant UI:
`Settings` → `Devices & Services` → `Waste Collection Schedule` → `Configure`.
This option defaults to `1` to preserve current behavior.

## Further Help

For a full example, see [custom_components/waste_collection_schedule/waste_collection_schedule/source/example.py](/custom_components/waste_collection_schedule/waste_collection_schedule/source/example.py).

For other examples on how to configure source(s) and sensor(s), see the [FAQ](/doc/faq.md).
