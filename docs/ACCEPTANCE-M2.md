# Milestone 2 acceptance walk-through

Milestone 2 is accepted when every page in requirements Appendix A passes its functional acceptance
on mock data and the console is complete in English and Korean (requirements document section 3). This
walk-through checks that in the browser, page by page. It takes about 2 to 2.5 hours; it can
be done in several sittings (each part starts from the sidebar).

Run it once every Phase 12 pull request is merged (#37 to #45, in order): some steps check
fixes from the last of them.

How to use it:

- Do the steps in order within a part. **Expected** says what you should see.
- Tick each box (`[x]`) when the step behaves as expected. When it does not, write the
  step number and what you saw in the results table at the end (a screenshot helps), and
  carry on.
- `A > B` means: in the sidebar, open group A, then page B.
- Times are in the region's time (Daejeon Demo: Korea time).
- Counts and names in the lists vary with the time of day; the steps never depend on them.

## 0. Before you start

- [ ] **0.1 Fresh start.** From `orrery-console` (Docker Desktop running): in `.env` set
  `SIM_ALL_DAY=true` (vehicles then run whatever the time), then
  `docker compose down -v` and `docker compose up --build`.
  **Expected:** the api log shows the seed for `Region DJ (daejeon-demo)` and
  `Region LV (lumen-valley-demo)`, then two `simulator_backfill_done` lines (30 days each).
- [ ] **0.2 Open the console.** Open <http://localhost:8080> in Chrome or Edge, at least
  1280 px wide. **Expected:** the sign-in page.
- [ ] **0.3 Files.** Have Excel (or LibreOffice) at hand for part 3.2, and a text editor
  (Notepad) for part 6.2. Everything else is downloaded during the walk-through.

The accounts (passwords from `.env`):

| Account | Password (default) | Role |
| ------- | ------------------ | ---- |
| `demo.admin` | `demo-admin-2026` | Administrator: every module, every region |
| `demo.region` | `demo-region-2026` | Region official: sees every module but Accounts, exports some, edits nothing (Daejeon) |
| `demo.operator` | `demo-operator-2026` | Operator: only Hanbit Transit (Daejeon) |
| `demo.counselor` | `demo-counselor-2026` | Counselor: customer center and passengers (Daejeon) |

Parts 1 to 11 use `demo.admin` unless a step says otherwise.

## 1. Sign-in, shell and error pages

- [ ] **1.1 Wrong password.** Sign in as `demo.admin` with the password `wrong-password`.
  **Expected:** one general message ("Invalid username or password, or the account is
  temporarily locked."), still on the sign-in page.
- [ ] **1.2 Sign in.** Sign in as `demo.admin` with the right password. **Expected:** the
  Live dashboard; the header shows the brand, the region switcher (Daejeon Demo), the
  language switch (English / 한국어) and Demo Admin; the sidebar lists the ten modules.
- [ ] **1.3 Sidebar.** Open and close a few groups; click the ≡ button at the top left.
  **Expected:** the sidebar collapses to icons and opens again; the active page is
  highlighted.
- [ ] **1.4 Favorites.** Open *Fleet > Vehicles* and click the star next to the page title;
  at the bottom of the sidebar choose **Favorites**. **Expected:** Vehicles is listed there.
  Choose **All** again; click the star once more to remove it.
- [ ] **1.5 Unknown page.** Open <http://localhost:8080/no-such-page>. **Expected:**
  "Page not found" with **Back to home**.
- [ ] **1.6 Language.** Click **한국어**. **Expected:** every text on the screen is Korean
  (sidebar, header, page, dates). Click **English** again.

## 2. Home: Live dashboard (`/`)

- [ ] **2.1 Map.** **Expected:** the Daejeon service area (dashed outline) with its green
  zone, 40 stops, and vehicles DJ01 to DJ06 moving (arrows with their names); DJ-T is
  Offline. The connection indicator at the top right says **Live**.
- [ ] **2.2 Layers and legend.** Untick and tick each box in the toolbar (Service area,
  Stops, Vehicles, Waiting riders, Destinations, Routes); open the vehicle filter
  ("7 of 7 vehicles") and untick two vehicles. **Expected:** each layer hides and shows; the
  unticked vehicles disappear. The legend (bottom left) explains every symbol, including
  "Paused by a suspension". Tick the vehicles again.
- [ ] **2.3 Stop search.** Type `DJ1` in **Find a stop** and choose a stop. **Expected:** the
  map zooms to it.
- [ ] **2.4 Vehicle popover.** Click a moving vehicle. **Expected:** a popover with plate,
  driver, status, riders on board, assigned waiting, next stop and a **Trip history** link.
- [ ] **2.5 Track.** In **Real-time** click **Track** on a vehicle that is Live. **Expected:**
  the map follows it; the button turns into **Stop**. Click **Stop**.
- [ ] **2.6 Event log.** Click an entry in **Event log**. **Expected:** its vehicle and stop
  are highlighted on the map for a few seconds.
- [ ] **2.7 Key stats.** Click **This week**, then **This month**, then **Today**.
  **Expected:** Calls completed, Calls, Average wait and Distance change with the period.
- [ ] **2.8 Trip history link.** Open a vehicle's popover and click **Trip history**.
  **Expected:** *Trip history (list)* opens, filtered to that vehicle.

## 3. Operations

### 3.1 Schedule (`/operations/schedule`)

- [ ] **3.1.1 Week chart.** Open *Operations > Schedule*. **Expected:** operator Hanbit
  Transit, the version "Sep 1, 2026 · in effect today", weekday tabs Mon to Sun (today's
  selected) and a chart of each vehicle's blocks that day (preparation, in service, breaks,
  reserved service) with a legend. Click another weekday tab: the chart follows.
- [ ] **3.1.2 Table view.** Switch **View** to **Table**. **Expected:** the same blocks as
  rows (Vehicle, Start, End, Kind) for the selected weekday. Switch back to **Chart**.

### 3.2 Schedule upload (Phase 11)

- [ ] **3.2.1 Template.** Click **Upload schedule**, then **Download template**.
  **Expected:** `schedule_DJ_<date>-<time>.xlsx` downloads; in Excel it has the sheet
  "Schedule" (Vehicle, Weekday, Start, End, Kind) filled with the schedule in effect today,
  a "Read me" sheet, and drop-down lists in the Weekday, Kind and Vehicle columns.
- [ ] **3.2.2 A file with a mistake.** In Excel, change the End of the first block (row 2,
  DJ01 Monday 06:00-06:30) to `05:00`, save as `schedule-bad.xlsx`, and choose it with
  **Choose file**. **Expected:** "The file cannot be used:" and
  "Row 2 – End: Must be after the start." (the Excel row number).
- [ ] **3.2.3 A good file.** Undo that change and instead change DJ01's Monday 06:30 block
  to start at `07:00` (and the block before it to end at `07:00`), save as
  `schedule-good.xlsx` and choose it. **Expected:** "The file is fine: … blocks for 6
  vehicles" and the week chart of the file below.
- [ ] **3.2.4 Schedule it.** In **2. When it applies**, change **Apply at** (it starts at
  tomorrow 00:00) to about 3 minutes from now, type a **Reason** (`Acceptance test`) and
  click **Schedule the change**. **Expected:** "The new schedule applies at … You can follow
  it under Administration > Scheduled changes."
- [ ] **3.2.5 Waiting.** Open *Administration > Scheduled changes* at once and click the tab
  **Scheduled**. **Expected:** the change is there with its apply time, "Hanbit Transit: 276
  blocks for 6 vehicles", the file name and the reason. Part 11.1 checks it after its time.

### 3.3 Trip history (list) (`/operations/history`)

- [ ] **3.3.1 Today.** Open *Operations > Trip history (list)*. **Expected:** today's trips,
  newest first: vehicle, date, operator, driver, time, distance in km, from and to stops,
  route icon and passenger IDs.
- [ ] **3.3.2 Filter.** Choose **Vehicle** `DJ01` and **Period** preset **1 week**, click
  **Search**. **Expected:** only DJ01; the address bar holds the filter (reload the page:
  the same list).
- [ ] **3.3.3 Search.** Choose **Search for** "Passenger ID", type a passenger ID from a row
  and press Enter. **Expected:** only trips with that rider. Click **Reset**.
- [ ] **3.3.4 Sort and page.** Sort by **Distance**; go to page 2; change the page size.
  **Expected:** the list follows each change.
- [ ] **3.3.5 Export.** Click **Export to Excel**. **Expected:** `trips_DJ_<date>-<time>.xlsx`
  with translated headers, start and end times in Korea time and "Distance (km)".
- [ ] **3.3.6 Passenger link.** Click a passenger ID in a row. **Expected:** *Passengers*
  opens with that passenger's drawer.

### 3.4 Trip history (map) (`/operations/history/map`)

- [ ] **3.4.1 Replay.** In 3.3 click the route icon of a trip. **Expected:** *Trip history
  (map)* with that vehicle and time: the path on the map, a summary (vehicle, window,
  drivers, distance, trips) and a timeline (arrived, boarded, alighted, departed).
- [ ] **3.4.2 Playback.** Click **Play**, then click **8×** in the speed buttons next to it;
  drag the position slider. **Expected:** the vehicle arrow moves along the path; **Pause** stops it.
- [ ] **3.4.3 Timeline.** Click a timeline entry. **Expected:** the map shows that place and
  the playhead moves to its time.

### 3.5 Operating rules (`/operations/rules`)

- [ ] **3.5.1 Table.** Open *Operations > Operating rules*. **Expected:** Hanbit Transit with
  Max wait 1 hr, Max detour 50 %, Arrival notice 3 min and 500 m, "demo data".
- [ ] **3.5.2 Out of range.** Open the row, set **Max wait** to `200` minutes, **Save**.
  **Expected:** "Must be at most 120." under the field; nothing saved.
- [ ] **3.5.3 Save.** Set Max wait to `45`, **Save**. **Expected:** "Saved"; the row shows
  45 min and Last modified now, by Demo Admin. Set it back to `60` and save.

## 4. Fleet

### 4.1 Operators (`/fleet/operators`)

- [ ] **4.1.1 List.** **Expected:** Hanbit Transit with address, phone (in full for the
  administrator, who may see personal data; other roles see it masked), business
  registration no. and License "No file".
- [ ] **4.1.2 Register.** **Register**: name `Acceptance Bus`, address, phone `042-000-1234`,
  business registration no. `000-00-12345`, and a PDF or JPG as license (**Choose file**).
  **Save**. **Expected:** "Saved"; the operator is listed; its license downloads with
  **Download**. (Part 11.1 then needs one extra choice of operator; it says so.)
- [ ] **4.1.3 Export.** **Export to Excel**. **Expected:** an .xlsx with both operators.

### 4.2 Vehicles (`/fleet/vehicles`)

- [ ] **4.2.1 Plate format.** **Register**: Operator Hanbit Transit, Name `DJ07`, Plate number
  `ABC-123`, Model `MB-15`, Model year `2025`, Seats `8`, Fuel efficiency `5`, **Save**.
  **Expected:** "This plate number does not match the region's format." under the plate.
- [ ] **4.2.2 Save.** Change the plate to `00바2001` and **Save**. **Expected:** "Saved";
  DJ07 is listed.
- [ ] **4.2.3 Edit.** Open DJ07: the drawer lists its "Last 20 trips" (none yet). Change
  **Seats** to `9`, **Save**. **Expected:** "Saved"; the row shows 9.
- [ ] **4.2.4 Tabs and search.** Click the tabs Active, Maintenance, Inactive, All; search for
  `DJ0`. **Expected:** the list follows.
- [ ] **4.2.5 Deactivate.** Open DJ07, **Deactivate**, confirm ("Deactivate DJ07?").
  **Expected:** "DJ07: Inactive"; close the drawer: DJ07 is on the **Inactive** tab.
- [ ] **4.2.6 Export.** **Export to Excel**. **Expected:** an .xlsx of the listed vehicles.

### 4.3 Drivers (`/fleet/drivers`)

- [ ] **4.3.1 Register.** **Register**: Operator Hanbit Transit, Name `Test Driver`, Mobile
  `010-0000-9999`, Default vehicle DJ06, **Save**. **Expected:** "Saved"; listed (the
  administrator sees the number in full). The Default vehicle list offers only active
  vehicles (not DJ07 from 4.2.5).
- [ ] **4.3.2 Deactivate.** Open the driver, **Deactivate**, confirm. **Expected:** "Test
  Driver: Inactive".

## 5. App content

### 5.1 Home content (`/app/home`)

- [ ] **5.1.1 Banners.** **Expected:** tab **Top banners** with the demo banners (image,
  title, language, In the app, publish window, registered); above the table "Not published
  yet" and "Changes not published" (on a fresh start nothing has been published).
- [ ] **5.1.2 New banner.** **Register banner**: language English, title `Acceptance
  banner`, an image (PNG or JPG, at most 2 MB), status ON, **Save**. **Expected:** listed;
  "Changes not published" appears.
- [ ] **5.1.3 Preview.** Open it and click **Preview**. **Expected:** a phone-sized rider-app
  home screen with the banner at the top.
- [ ] **5.1.4 Order.** Choose **Language** English and click **Search**: an **Order** column
  with ↑/↓ buttons appears. Move the new banner up. **Expected:** the order changes.
- [ ] **5.1.5 Publish.** **Publish**, confirm ("Publish … items to the rider app?").
  **Expected:** "Published … items"; "Last published <now> by Demo Admin (… items)".
- [ ] **5.1.6 Spot bubbles.** Open the tab **Spot bubbles**. **Expected:** the demo spot
  bubbles; the same actions work.
- [ ] **5.1.7 Bulk.** Tick two rows. **Expected:** a bar with Turn ON, Turn OFF, Delete,
  Uncheck all. **Turn OFF**, confirm: "2 items turned OFF". Tick the same two rows again
  (the ticks clear after an action) and **Turn ON**: "2 items turned ON".

### 5.2 Popups (`/app/popups`)

- [ ] **5.2.1 Text popup.** **Register popup**: language English, Type **Text**, title
  `Acceptance popup`, a short content with **bold** text, Status ON, **Save**. **Expected:** listed with "Text" in the
  image column; **Preview** shows it over the app screen with "Don't show again today".
- [ ] **5.2.2 Image popup without an image.** Change its Type to **Image** and **Save**
  while ON. **Expected:** "Add an image before turning this ON." under Status.

### 5.3 Notices (`/app/notices`)

- [ ] **5.3.1 Register.** **Register notice**: language 한국어 (the default), title `점검 안내`, content
  with a bulleted list and a link (`https://example.com`), ON, **Save**. **Expected:**
  listed; **Preview** shows the notice as in the app, in Korean.
- [ ] **5.3.2 Filters.** Filter **Language** Korean, **Status** ON; search the title.
  **Expected:** the list follows.
- [ ] **5.3.3 Delete.** Open the notice, **Delete**, confirm. **Expected:** "Notice deleted".

### 5.4 App versions (`/app/versions`)

- [ ] **5.4.1 Current.** **Expected:** "Current versions" for each app and platform, then the
  list.
- [ ] **5.4.2 Too low.** **Register version**: App Rider app, Platform Android, Version name
  `1.0.1`, Version code `100`, Minimum required code `100`, link
  `https://example.com/rider`, then the drawer's **Register version**. **Expected:** "Must
  be higher than 110, the latest code of this app on this platform."
- [ ] **5.4.3 Register.** Version code `120`, **Register version**. **Expected:** listed; "Current
  versions" shows 1.0.1 (code 120) for Rider app · Android. Opening it shows it read-only
  ("Versions are registered once and never changed.").

### 5.5 FAQ (`/app/faq`)

- [ ] **5.5.1 Register.** **Register FAQ**: language English, category: type a new one
  (`Acceptance`), question, answer, ON, **Save**. **Expected:** listed; the **Category**
  filter now offers Acceptance.

## 6. Map (Phase 11)

### 6.1 Stops (`/map/stops`)

- [ ] **6.1.1 List and map.** **Expected:** 40 items in the table (20 per page); the map shows
  the stops of the current page; clicking a row selects that stop on the map. On a window
  1440 px wide or more, every column, the Name last, fits beside the map without scrolling
  the table sideways.
- [ ] **6.1.2 Add.** **Add stop** ("Click the map where the new stop goes."), click the map
  among the stops. **Expected:** the drawer "New stop" with the next free code (DJ41), the
  boundary area, call type "On-demand and reservation", category New, status Temporary.
  Give a Korean name (required) and an English one, **Save**. **Expected:** "Saved"; DJ41
  in the list (page 3) and on the map.
- [ ] **6.1.3 Edit.** In the **Details** column of DJ41 click the pencil ("Edit stop DJ41"),
  change the English name and the status to Permanent, **Save**. **Expected:** the row
  changes.
- [ ] **6.1.4 Move.** Select DJ41 in the list, drag its marker to a new place and drop it.
  **Expected:** "Move stop DJ41 here?"; **Cancel** puts it back; dragging again and **Move**
  gives "Stop DJ41 moved."
- [ ] **6.1.5 Duplicate code.** **Add stop**, click the map, set the code to `DJ1`, **Save**.
  **Expected:** "This code is already used in this region." **Cancel**, then **Discard**.
- [ ] **6.1.6 Live map.** Open the Live dashboard. **Expected:** DJ41 is drawn at its new
  place.

### 6.2 Service areas (`/map/areas`)

- [ ] **6.2.1 List and map.** **Expected:** the boundary and the green zone with their kind
  (with a colour swatch), description and "Show on map" ticked; the map below draws them.
- [ ] **6.2.2 Draw.** **Register area**: click the map four times inside the boundary.
  **Expected:** "4 corners"; drag a corner, then click a round handle between two corners
  (a fifth corner appears, "5 corners"). **Undo** once: the fifth corner goes ("4 corners");
  **Undo** again: the dragged corner moves back. Name it `Acceptance zone` (English and
  Korean), kind **Restricted area**, **Save**. **Expected:** listed and drawn.
- [ ] **6.2.3 Crossing outline.** Open it and drag one corner across the opposite side so
  the outline crosses itself, **Save**. **Expected:** "The outline crosses itself. …"
  under the polygon. **Cancel** (discard).
- [ ] **6.2.4 Show on map.** Untick **Show on map** for Acceptance zone. **Expected:** a
  message that it is no longer shown; it leaves this page's map and the Live dashboard.
  Tick it again.
- [ ] **6.2.5 Copy GeoJSON.** Click **Copy GeoJSON** on a row. **Expected:** "The GeoJSON of
  … is on the clipboard."
- [ ] **6.2.6 Export.** **Export GeoJSON**. **Expected:** `service_areas_DJ_<date>-<time>.geojson`.
- [ ] **6.2.7 Import (dry run).** Open the file in Notepad, change the English name of
  Acceptance zone (for example to `Acceptance zone 2`), save it. **Import GeoJSON**,
  **Choose file**. **Expected:** a table of the areas in the file with **Update** for each
  (and a small map) and "Ready to import: no new areas, 3 changes." Nothing has changed yet.
- [ ] **6.2.8 Import.** **Import**. **Expected:** "Imported: no new areas, 3 changes."; the
  new name is listed.
- [ ] **6.2.9 Bad file.** Save a text file with any words in it as `bad.json` (the file
  dialog lists .geojson and .json files) and choose it in **Import GeoJSON**.
  **Expected:** "The file cannot be imported:" and "This is not a GeoJSON file with
  polygons."

## 7. Customer center

### 7.1 Calls (`/support/calls`)

- [ ] **7.1.1 Tabs.** **Expected:** today's calls; tabs All, In progress, Reserved and
  Completed with the FR-CS-01 columns (phone shows the last 4 digits only).
- [ ] **7.1.2 Register an on-demand call.** **Register call**: in the passenger field type
  `DJ0000` and pick a passenger; pickup and drop-off stops (from the lists, or with
  **Choose on the map**: pick Pickup or Drop-off, then click a stop); Riders 1. **Check
  wait**. **Expected:** "Expected wait about … (DJ0x). Select Register call to confirm."
  **Register call**. **Expected:** "Saved"; it is listed under In progress;
  on the Live dashboard the assigned vehicle heads for the pickup (Event log: "New call …",
  "… assigned").
- [ ] **7.1.3 New passenger.** **Register call**, **New passenger**: nickname, phone
  `010-0000-7777`, **Save**. **Expected:** "Passenger DJ000301 registered" (or the next
  number) and it is chosen.
- [ ] **7.1.4 Reservation.** For that passenger choose a reservation for tomorrow at 10:00,
  two stops that take reservations, **Check wait** ("A vehicle is chosen 20 minutes before
  the reserved time. …"), **Register call**. **Expected:** listed under **Reserved**.
- [ ] **7.1.5 Cancel.** Open the reservation, **Cancel call**, keep the reason "The rider
  asked", confirm with **Cancel call**. **Expected:** "Call cancelled"; it moves to
  Completed with status "Cancelled by rider".
- [ ] **7.1.6 Export.** **Export to Excel**. **Expected:** an .xlsx with phone last 4 only.

### 7.2 Inquiries (`/support/inquiries`)

- [ ] **7.2.1 List.** **Expected:** tabs All, Waiting for an answer and Answered, with the
  simulation's inquiries (about 3 a day over the 30 days of history).
- [ ] **7.2.2 Answer.** Open an inquiry waiting for an answer, type an answer, **Save
  answer**. **Expected:** it moves to Answered; its drawer says "Answered by Demo Admin" and
  the time.

## 8. Accounts (`/accounts`)

- [ ] **8.1 List.** **Expected:** the four demo accounts with role, affiliation, regions
  ("All regions" for the administrator), status and a Permissions column.
- [ ] **8.2 Register.** **Register**: username `accept.user`, **Temporary password** and
  **Repeat the password** `accept-pass-2026`, name `Acceptance User`, role Counselor,
  **Regions** Daejeon Demo, language English, **Save**. **Expected:** listed as Active with
  "Must change password".
- [ ] **8.3 Permissions.** Click **Edit permissions** on Acceptance User, tick
  **Statistics: View**, **Save**. **Expected:** "Permissions of Acceptance User saved";
  the row is marked Custom.
- [ ] **8.4 First sign-in.** Log out (user menu > **Log out**), sign in as `accept.user`.
  **Expected:** "Choose your own password". Type `accept-pass-2026` as **Current password**,
  a new one twice (at least 10 characters), **Change password**. **Expected:** the dashboard
  opens; the sidebar includes Statistics (granted in 8.3).
- [ ] **8.5 Deactivate.** Sign in as `demo.admin` again, open Acceptance User,
  **Deactivate**, confirm. **Expected:** "Acceptance User: Inactive"; signing in as
  `accept.user` fails with the general message.
- [ ] **8.6 Own password.** User menu > **Change password**: a wrong current password.
  **Expected:** "The current password is not correct." Cancel.

## 9. Passengers (`/passengers`)

- [ ] **9.1 List.** **Expected:** 300 or more riders with masked email and phone; filters
  sign-up type, minor and period; search.
- [ ] **9.2 Reveal.** Open a passenger with a phone number, **Show contact details**.
  **Expected:** the full number and "Full contact details are shown. This was recorded in
  the audit log." Close and reopen the drawer: masked again.
- [ ] **9.3 History.** **Expected:** the drawer lists the passenger's calls and inquiries.
- [ ] **9.4 Export.** **Export to Excel**. **Expected:** an .xlsx with masked contacts.

## 10. Statistics (`/statistics`)

- [ ] **10.1 Cards.** **Expected:** twelve KPI cards for the last 7 days in three groups
  (Demand, Service, Efficiency); pointing at a card shows its definition.
- [ ] **10.2 Charts.** **Expected:** Calls by outcome, Pooling ratio, Calls by hour of day and
  Daily trend; each switches to a **Table** view.
- [ ] **10.3 Filters.** Open **Period** and choose the preset **1 month**, choose **Operator**
  Hanbit Transit, **Search**. **Expected:** cards and charts follow.
- [ ] **10.4 Export.** **Export to Excel**. **Expected:** an .xlsx of the KPIs.

## 11. Administration (Phase 11)

### 11.1 Scheduled changes (`/admin/changes`)

- [ ] **11.1.1 Applied at its time.** Open *Administration > Scheduled changes*, tab
  **Applied**. **Expected:** the schedule from 3.2.4 (seen under Scheduled in 3.2.5) is
  there with status Applied; opening it shows "Applied" and the time it was applied (within
  about 15 seconds of its apply time).
- [ ] **11.1.2 The schedule follows.** Open *Operations > Schedule* and choose **Operator**
  Hanbit Transit (after 4.1.2 the page may open on Acceptance Bus, which has no schedule).
  **Expected:** the version "… · in effect today" with source file `schedule-good.xlsx`;
  on the **Mon** tab DJ01's block after 06:00-07:00 starts at 07:00.
- [ ] **11.1.3 Register and delete.** **Register change**: Change type **Service areas**, the
  GeoJSON file from 6.2.7, keep **Apply at** tomorrow 00:00, reason `Acceptance`, **Schedule
  the change**. **Expected:** "The change applies at …"; listed under Scheduled with "no new
  areas, 3 changes". Open it: each area with "Update"; **Delete**, confirm ("Delete this
  scheduled change?"): "Scheduled change deleted."
- [ ] **11.1.4 History is kept.** Open the applied schedule change. **Expected:** no
  Delete; "Applied and failed changes are kept as history and cannot be deleted."
- [ ] **11.1.5 Filters.** Choose **Change type** Schedule and click **Search**; then type
  `Acceptance` in the search box and press Enter. **Expected:** the list follows.

### 11.2 Service suspensions (`/admin/suspensions`) and the dashboard

- [ ] **11.2.1 Register.** **Register suspension**: title `Acceptance pause`, suspended
  service All service, scope **Stops**, stops DJ1 and DJ2, first and last day today (the
  default), no weekdays and no times (all day), then the drawer's **Register suspension**.
  **Expected:** listed under **Active** with "DJ1 Science Park North, DJ2 Pine Hill
  Apartments", All day, Every day.
- [ ] **11.2.2 Greyed on the dashboard.** Open the Live dashboard and wait up to a minute.
  **Expected:** DJ1 and DJ2 are grey; pointing at one (untick **Vehicles** if a parked
  vehicle covers it) shows "Science Park North (DJ1)" and "Suspended: Acceptance pause".
- [ ] **11.2.3 No staff call there.** *Customer center > Calls > Register call* with pickup
  DJ1, then **Check wait**. **Expected:** "Service is suspended here: Acceptance pause."
  under Pickup stop, and no **Register call** button. Close the drawer.
- [ ] **11.2.4 A vehicle.** Register a second suspension (**Register suspension**): scope
  **Vehicles**, vehicle DJ03, suspended service On-demand calls, today, all day.
  **Expected:** on the dashboard DJ03 turns grey within a minute; **Check wait** for a new
  call never offers DJ03.
- [ ] **11.2.5 End it today.** Open "Acceptance pause", set **From (HH:MM)** `00:00` and
  **Until (HH:MM)** `00:30` (a time already past), **Save**. **Expected:** within a minute
  DJ1 and DJ2 are no longer grey on the dashboard. (The list still says Active: the status
  follows the days, the time window decides when it pauses.)
- [ ] **11.2.6 Rules.** **Register suspension**: set **First day** a few days ahead and
  **Last day** to today, fill only **From (HH:MM)**, then **Register suspension**.
  **Expected:** "Must not be before the first day." and "Give both times, or neither (all
  day)." Cancel and discard.
- [ ] **11.2.7 Planned.** Register one whose first and last day are next week (set both).
  **Expected:** under **Planned**.

The question of what exactly a suspension stops is open (D-174, `docs/OPEN-QUESTIONS.md`).

## 12. Other roles

- [ ] **12.1 Region official.** Sign in as `demo.region`. **Expected:** every module except
  Accounts; the region switcher offers only Daejeon Demo. Then on each page below there is
  no way to change anything:
  - [ ] Vehicles, Drivers, Operators: no Register; a row opens read-only; **Export to Excel**
    is there.
  - [ ] Operating rules: the drawer is read-only.
  - [ ] Schedule: no **Upload schedule**.
  - [ ] Stops: no **Add stop**; the **Details** column has an eye ("View stop …") instead
    of a pencil; the selected stop cannot be dragged.
  - [ ] Service areas: no Register area, Import or Export GeoJSON; **Show on map** boxes are
    greyed out; a row opens read-only.
  - [ ] Scheduled changes: no Register change; the rows have no check boxes; a change opens
    without Delete.
  - [ ] Service suspensions: no Register suspension; a suspension opens read-only.
  - [ ] App content pages and Inquiries: no Register, no Publish, read-only drawers.
  - [ ] Calls: no Register call.
  - [ ] Passengers: no **Show contact details**, no Export (the region official may export
    only Operations, Fleet and Statistics).
- [ ] **12.2 Operator.** Sign in as `demo.operator`. **Expected:** Home, Operations, Fleet,
  Map, Statistics and Administration only; only Hanbit Transit's vehicles, drivers, trips
  and schedule ("Figures for your operator's vehicles only." on Statistics); Scheduled
  changes shows Hanbit Transit's schedule changes and the region's service-area changes;
  Service suspensions lists every suspension of the region, read-only.
- [ ] **12.3 Counselor.** Sign in as `demo.counselor`. **Expected:** Home, Operations, Fleet,
  Map, Customer center and Passengers; Calls has **Register call** (no Export); Fleet pages
  are view only; opening <http://localhost:8080/accounts> shows "No access".

## 13. The second region: Lumen Valley Demo

- [ ] **13.1 Switch.** As `demo.admin`, choose **Lumen Valley Demo** in the region switcher.
  **Expected:** the map moves to California with stops LV1-LV40 and vehicles LV01-LV06;
  Key stats shows distance in **mi**.
- [ ] **13.2 Units and formats.** Open Vehicles (fuel in **mpg**, plates like `9DEM101`),
  Operating rules (arrival notice in **ft**), Trip history (distance in **mi**, times in
  Pacific time), Statistics (period shown with PDT or PST), Passengers (phones like
  `(916) ***-0187`).
- [ ] **13.3 Plate format and units.** *Fleet > Vehicles > Register*: Fuel **Gasoline**.
  **Expected:** the Unit becomes **mpg**. Plate `00바2001`: "This plate number does not
  match the region's format."; `8ABC123` is accepted.
- [ ] **13.4 Back.** Switch back to **Daejeon Demo**.

## 14. Korean

- [ ] **14.1 Every page in Korean.** Switch to **한국어** and open every page once (the
  sidebar order). **Expected:** no English text left in the console's own labels (data
  such as names in the Lumen Valley region may stay English), dates and numbers in Korean
  style, and no label cut off.
- [ ] **14.2 Korean export.** On Vehicles, **Export to Excel** in Korean. **Expected:** Korean
  column headers and a Korean sheet name.
- [ ] **14.3 Back to English.**

## 15. Automated checks

In PowerShell, with the backend's virtual environment active (`backend\.venv\Scripts\Activate.ps1`):

- [ ] **15.1 Backend.** From `orrery-console\backend`:
  `ruff check .` ; `ruff format --check .` ;
  `mypy --config-file pyproject.toml app simulator` ; `pytest`.
  **Expected:** "All checks passed!", "… files already formatted", "Success: no issues
  found …", and "… passed, 1 skipped" with nothing failed (about 20 minutes).
- [ ] **15.2 Frontend.** From `orrery-console\frontend`: `npm run check`. **Expected:**
  "Test Files 84 passed (84)".
- [ ] **15.3 End-to-end.** From `orrery-console\frontend`: `npm run e2e`. **Expected:**
  "9 passed".
- [ ] **15.4 Speed and accessibility.** From `orrery-console\frontend`: `npm run e2e:checks`;
  from `orrery-console\backend`: `python -m app.perf_lists`. **Expected:** "6 passed" and
  "Every list is within budget."
- [ ] **15.5 Commit hooks.** From `orrery-console`: `pre-commit run --all-files` and
  `python scripts/check_denylist.py --all`. **Expected:** every hook "Passed" and
  "Confidentiality check passed (… files, … terms)."

## Results

| Part | Passed | Problems (step and what happened) |
| ---- | ------ | --------------------------------- |
| 1 Sign-in and shell | | |
| 2 Live dashboard | | |
| 3 Operations | | |
| 4 Fleet | | |
| 5 App content | | |
| 6 Map | | |
| 7 Customer center | | |
| 8 Accounts | | |
| 9 Passengers | | |
| 10 Statistics | | |
| 11 Administration | | |
| 12 Other roles | | |
| 13 Lumen Valley | | |
| 14 Korean | | |
| 15 Automated checks | | |

When every part has passed (or its problems are fixed): merge, tag `v0.2.0-m2` and build the
release zip (PLAN 12.6c).
