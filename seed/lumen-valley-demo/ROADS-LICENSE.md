# Road data licence (Lumen Valley Demo)

`roads.json` in this folder is made from OpenStreetMap data.

**© OpenStreetMap contributors.** OpenStreetMap data is available under the Open Database
License (ODbL) 1.0: <https://opendatacommons.org/licenses/odbl/1-0/>. See
<https://www.openstreetmap.org/copyright>.

`roads.json` is a derivative database of OpenStreetMap, so it is also available under the
ODbL 1.0. Maps that draw these roads show "© OpenStreetMap contributors" (in this console
through `MAP_ATTRIBUTION`, which the map tiles need too).

## How it was made

- Written on 2026-10-26T03:36:35Z by `scripts/fetch_roads.py` from the Overpass API
  (https://overpass-api.de/api/interpreter); OpenStreetMap data as of 2026-10-26T03:32:51Z.
- Area: south 38.3895, west -121.4390, north 38.4510, east -121.3630 (the region's service
  areas and stops plus a margin).
- Kept: ways with `highway` = motorway, trunk, primary, secondary, tertiary, unclassified,
  residential, living_street, motorway_link, trunk_link, primary_link, secondary_link,
  tertiary_link, service (service roads only without a `service` kind or as an alley),
  except areas, ways closed to cars (`access`, `vehicle`, `motor_vehicle` or `motorcar` =
  no or private) and ways whose direction changes during the day.
- Changed: names, IDs and every other tag removed; ways cut at the edge of the area; only
  the largest strongly connected part kept; ways joined where one simply continues
  another; shapes simplified to within 2 m; lengths measured on the original
  shapes.
