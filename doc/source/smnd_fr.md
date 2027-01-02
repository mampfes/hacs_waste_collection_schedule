# SMND - Syndicat Mixte Nord Dauphiné

Source for waste collection schedules provided by the SMND in France.

## Supported municipalities

Currently supported:

- Saint-Pierre-de-Chandieu (69780)

## Configuration

Select the provider **SMND - Syndicat Mixte Nord Dauphiné**.

Enter the following parameters:

| Parameter | Description | Example |
|-----------|-------------|---------|
| commune | Municipality | Saint-Pierre-de-Chandieu |
| street | Street name | Chemin des Crêtes |

## Waste types

- General waste: weekly collection.
- Recycling (yellow bin): collection during even or odd ISO weeks, depending on the street.

## Data source

The integration retrieves the official PDF published by SMND:

https://smnd.fr/wp-content/uploads/2021/12/secteurs-de-collecte-st-pierre-de-chandieu.pdf

## Limitations

- Currently supports Saint-Pierre-de-Chandieu only.
- Some streets with multiple collection sectors are not yet supported.
- Exceptional collection changes and public holiday adjustments are not automatically handled.
- The published PDF may not reflect the latest collection arrangements. Verify the schedule with SMND.

## Example

For Chemin des Crêtes:

- General waste: Wednesday.
- Recycling: Thursday, even ISO weeks.
