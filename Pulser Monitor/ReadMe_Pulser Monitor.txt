Pulser Monitor — Short information
Created by Jan Moucka, ELI Laser

Bugs / suggestions: jan.moucka@eli-laser.eu
-----------------------------------------------------------------
Detailed version: ReadMe_Pulser Monitor_Full.txt  ("Details" button)
-----------------------------------------------------------------

WHAT IT DOES

  Reads the pictures the diode-array cameras took over a period you
  choose, and counts every BLINK — every time a pulser went out while
  the array ran at full power — saying which pulser, when (to the
  millisecond) and whether it went out fully or only dimmed. It also
  lists the pulsers that were dead, whole-array trips and which
  pulser most likely caused each one, how long the arrays spent
  warming up and running, and when fewer than all four arrays ran
  (maintenance).

  Nobody watches forty pulsers on four cameras all day. This does the
  watching afterwards, from the pictures that were saved anyway.


THE IDEA IN FOUR STEPS

  1. Ask the archive when the array was at full power (the dump-bus
     voltage) and when its energy dipped (low-power stretches, and dips
     no pulser explains). The same voltage says when each array was
     warming up (70-88 V) and how many of the four arrays ran at once.
  2. Find the frames on the share and read EVERY frame while the array
     was at full power; nothing is read while it warms up or is off.
     (Until 3 Dec 2026 only the frames around energy or file-size dips
     were read, and blinks could fall into the frames never read. Days
     read that way are orange in the calendar — scan them again.)
     The image folder on the share is only ever read, never written to.
  3. Measure each frame: how bright each pulser's own tile is
     compared with the dark gaps immediately around it.
  4. Compare each pulser with how it looked at the START of that
     stretch at full power — the way you would compare a frame with
     the picture at the start of the run. The one that moved against
     the rest is the one that blinked.

  Every threshold is per pulser. A corner pulser that is naturally
  dimmer is judged against its own level, never against a single
  number for all of them.


THE SIX TABS

  Pulser Map     the array as a grid, coloured from green (never even
                 flickered) to light red (the worst on the page; a
                 colour bar under the map shows the scale, 0 to most),
                 a pulser dead the WHOLE window in dark red (never lit
                 at full power, or for under 15 minutes in all) and a
                 small cross on any that took the whole array down (the
                 cross is in the legend only when one is on the map).
                 Each cell says how many times it blinked and, for a
                 death, from when to when: "† 31.08. 09:11 – 03.09.
                 14:02", "† start – …" dead from the start, "… – still
                 dead". On the All page (four arrays) the cells are
                 short: the number of blinks alone, "† 31.8.–3.9.",
                 "† –3.9.", "† 31.8.–", "(2×)" for two dead runs, and no
                 words on a pulser dead the whole window. The text
                 shrinks to fit its cell. A dead pulser
                 (the whole window or part of it) has a strip at the
                 bottom of its cell, from the first day to the last:
                 green = lit, red = dead, grey = not at full power —
                 so you see from when to when it was out. Pulsers that
                 never died have no strip. "Rep. rate: Both | 0.2 Hz |
                 3.3 Hz" above the map counts only the blinks of that
                 rate. Black text on a white label, always readable.
                 Hover for its numbers (every dead span with its exact
                 dates and times); click for its
                 events and its brightness on a timeline. The
                 timeline's line is the pulser's brightness divided by
                 its own normal level (1 = normal, 0.5 = half) — not
                 an intensity; the two dashed lines are the blink
                 thresholds "Dark below" and the pulser's own
                 full-blink line (see A BLINK).
                 The event table: "Drop" (how far it fell) and "Level"
                 (100 % = its normal level, 0 % = as dark as dead).
                 Click a heading to sort by it; "Kind", "Drop ≥" and
                 "Duration ≥" above it filter the rows; ◀ ▶ and the
                 slider walk the rows as shown. Moving the boundary
                 between the maps and the table scrolls them sideways
                 instead of squeezing them.
                 Click an event
                 row: in place of the map, the images Reference /
                 Before / Dark / After, the pulser boxed among its
                 neighbours ("Whole array" shows all of it, "Close"
                 brings the map back). Reference is the all-lit image
                 the ROI editor opens (its file name is under it),
                 shown on its own brightness scale; Before, Dark and
                 After share one scale, so dark against lit is seen as
                 it was. Dark is the darkest JUDGED image of the event.
                 The picked event is marked on the graph under the
                 table: an orange band from its start to its return, a
                 ▼ and its time. "Zoom to event" shows the half hour
                 either side of it; "Whole period" goes back.
                 Above the map:
                 the array's main numbers as tiles, dead pulsers in
                 red.

  Period         the bar above the tabs: the time every tab shows (the
                 result shown, else the picked time window). Click it:
                 a calendar, green = day already scanned, yellow =
                 part of it, white = not scanned yet. A period the
                 library holds is shown at once; for days it lacks it
                 asks whether to scan them.

  Statistics     the main numbers as tiles, and under them one line
                 saying what they rest on: how many images were found
                 on the share, how many were read and measured, the
                 time judged at full power and how long the scan took.
                 A bar of where the time
                 went (full power, below full power, warm-up, stops,
                 no data, pause, diodes off, not analysed) for
                 this array (each array on All), plus a "rep.
                 rate" bar (0.2 Hz / 3.3 Hz, counted only while the
                 diodes ran — the rest is "diodes off") — every bar is
                 the same window, so they compare one to one. Nothing
                 is written on the bars. Hover a legend entry: that
                 category is highlighted and its length shows above it
                 in every row (a piece too thin to see is framed);
                 hover a piece: its length right above it.
                 "Totals | Timeline" (on the graph's top-left corner):
                 Totals = how long each category lasted; Timeline =
                 the same rows on a real time axis, so you see from
                 when to when each was; the first and the last day are
                 always named under it, every day between where the
                 labels fit (hover a piece: its category, from-to,
                 length and what it means). The categories:
                   short stop       stopped, no pulser to blame, back
                                    within 8 min (a manual stop,
                                    references, a setting);
                   long stop        back only after 8 min, or not back
                                    (dark);
                   pause            no voltage on the arrays in working
                                    hours (07-21);
                   diodes off       no voltage outside them (night,
                                    weekend; light grey, as in the
                                    rep. rate bar);
                   no data          full power, but no usable image
                                    (white, hatched).
                 Hover a LEGEND entry on any graph: that category
                 stays, the rest fades, so you see where it is.
                 Then the
                 array stops by kind; blinks per pulser PER N SHOTS
                 (over the shots it was alive for), named with their
                 array ("PC1A8" = pulser A8 of array DA1) and in the
                 array's colour (blue DA1, orange DA2, brown DA3,
                 magenta DA4; partial = the same colour faded);
                 BLINKS PER ARRAY over time — one line per array, its
                 blinks per N shots per day ("Day | Week | Month" above
                 the graph, the same choice as "Bars" on Rates &
                 trends; a window of 2 days or less: finer);
                 right-drag zooms in, right-click steps back out, a
                 double right-click goes back to days and the whole
                 window. The band along its top shows the repetition
                 rate from when to when (one bar per run of 0.2 Hz or
                 3.3 Hz, nothing written on it — the legend names the
                 colours; hover it for from-to); and HOW LONG A
                 BLINK LASTED: how
                 many camera frames the pulser stayed dark before it
                 lit again, 1 to 7 (longer than "Bypass" takes the
                 array down, so those are not here), with the seconds
                 under each bar, one line per rate in its colour (0.3 s
                 a frame at 3.3 Hz, 5 s at 0.2 Hz; with one rate picked
                 only its line). "log scale" (in the graph's top-right
                 corner, on by default) makes the few 3- or 4-frame
                 blinks visible
                 next to thousands of 1-frame ones. Pale bars of the
                 rate's colour = the frames around that blink were not
                 read, so the length is only "at least". All pulsers together, or one picked
                 on the small pulser grid beside it. A pulser picked
                 there also narrows the logs: Pulser events to its
                 blinks and dark runs, Array stops to the stops it
                 caused. Click a bar of "How long a blink lasted" to
                 mark that length (blue): Pulser events lists only
                 those blinks. A blue line above the logs says what is
                 narrowed; "Show all" clears it.
                 Hover any graph: a box under the mouse gives the exact
                 numbers (time, count and shots of a bar, which pulsers
                 a length bar is made of, the length of a piece of
                 time, ...).
                 Below, the logs:
                 the STRETCHES at full power (what blinked in each),
                 every PULSER event, what the whole ARRAY did, TIME
                 (each category's length and share), ALL FOUR ARRAYS
                 together (operation, warm-up, not all four, all off),
                 ARRAYS SIDE BY SIDE (full-power time, shots, blinks
                 and outages per N shots, full-power time between
                 outages, all stops, how often the restart brought the
                 culprit back, dead pulsers, dark shots per N shots =
                 shots with a pulser dark, frames read per shot — one
                 row per array, and a bold ALL ARRAYS row: a shot dark
                 on two arrays counted once, the number to set against
                 PTM1 dropouts; PTM1 also drops for other reasons),
                 DOWNTIME BY PULSER (which pulsers took the array down
                 most: outages caused, total and longest downtime) and
                 STOP LENGTHS (each kind of stop: count, total,
                 shortest, typical, longest).
                 "Export stats (CSV)" saves these tables too.
                 Click a stretch: everything above, and the pulser
                 events, show that stretch alone. "Whole window"
                 goes back.
                 The tile "blinks per 1 000 shots" is the blink rate
                 over the shots fired at full power.

  SHOTS          every rate in the program is BLINKS PER N SHOTS at
                 full power — "Rate per [1000] shots", the same box on
                 Statistics, Rates & trends and History, remembered for
                 the next start. Shots = the time judged at full power
                 × the repetition rate running then (3.3 Hz: 12 000
                 an hour, 0.2 Hz: 720 an hour), so 0.2 Hz and 3.3 Hz
                 compare. Nights, weekends, pauses and stops hold no
                 shots. When the repetition rate cannot be read, the
                 camera's own frame rhythm says which rate it was.

  Rates & trends how OFTEN the pulsers blink, always per N shots at
                 FULL POWER, so a long window does not dilute a rate.
                 "Blinks": all | full | partial.
                 "Bars: Day | Week | Month" (Day by default; the same
                 choice as above "Blinks per array" on Statistics).
                 Graphs: the rate over time (a bar per hour up to two
                 days; beyond, a bar per day, week or month as picked;
                 right-drag zooms in, right-click steps back out, a
                 double right-click goes back to days and the whole
                 window); by hour of day, all days
                 together (tick "from switch-on" in its corner: hours
                 counted from each array's first full-power moment of
                 the day instead — hour 0, 1, 2 ... after switch-on);
                 and how DEEP the blinks went (see below).
                 On the "All" page, "Arrays: DA1-DA4" adds up only the
                 arrays ticked (any combination; none = all).
                 On the LEFT half, at the full height of the page, EACH
                 PULSER DAY BY DAY (hour by hour on a short window): one
                 row per pulser that blinked ("Pulsers that never
                 blinked" adds the rest), named with its array ("DA1
                 A8") with a strip of the array's colour, one column
                 per bar of the graph above (day, week or month), on
                 the same time span as the graphs. Colour = blinks per
                 N shots; the number = "Blink count" or "Per N shots";
                 grey = the array was not at full power. "Sort:
                 Blinks | Name | Trend", "Colour max" (auto = the
                 highest cell). The arrow after a name: ▲ getting
                 worse, ▼ getting better (explained under the map).
                 Hover a cell for the blinks and shots behind it and
                 the hours the ARRAY was at full power that day (the
                 same for all its pulsers — a short day, e.g. 4.5 h,
                 is a short day for the whole array); click it to pick
                 that pulser. How DEEP the blinks
                 went — each blink's LEVEL against its own pulser:
                 100 % = its normal level, 0 % = as dark as it reads
                 when dead (never below 0), in 2 % steps;
                 partial blinks pink, full red. All pulsers share this
                 scale; pick one pulser to see it alone. The lines
                 above it: "dead" (0 %), "partial dropout" (from the
                 full-blink line up) and "functioning" (above the
                 "Dark below" line).
                 Below, the ranking: full, partial, rate, the rate at
                 0.2 Hz and at 3.3 Hz side by side, shots between
                 blinks (on average), typical and deepest drop,
                 level vs dead, and the trend: ▲ getting worse (the
                 last third of the operating days at least double the
                 first third), ▼ better, — the same. Hover a cell for
                 what it means in words. Click a row or a pulser on the
                 pulser grid on the right: every graph shows that
                 pulser alone. "Export rates (CSV)" saves the ranking
                 and the picture. A bin with under 200 shots gets no
                 rate.
                 Click a bar of the rate over time, of the hour of day
                 or of the depth graph: it is marked (blue) and the
                 table lists the blinks in the marked bars instead of
                 the ranking; click a row to see its images, click the
                 bar again to unmark it. "Combine marks (filter)" on:
                 the marks of every graph are kept and only blinks
                 meeting all of them are listed (one day AND one
                 depth); off: a click in another graph moves the marks.
                 Drop: 66 % = the pulser fell BY 66 %, to 34 % of its
                 normal brightness. A pulser that is fully off still
                 reads about 30 % (its neighbours' light spills onto
                 it), so a drop of ~70 % can already mean "went out".
                 "Level vs dead" measures each pulser against its own
                 dead reading instead: 100 % = its normal level, 0 % =
                 as dark as when it is dead. The dead reading is
                 MEASURED for every pulser: photographed with that
                 pulser alone switched off (DA1-DA3 1.12.2026, DA4
                 3.12.2026). It is 0.17-0.75 of normal, by pulser. Dead
                 neighbours make it darker still, and that is
                 accounted for. Without the file "off_levels.json"
                 next to the program, the old rule applies: the
                 pulser's own lowest reading in the period shown.

  Rep. rate      on Pulser Map, Statistics, Rates & trends and History:
                 Both |
                 0.2 Hz | 3.3 Hz. One click shows the numbers of that
                 repetition rate alone — its blinks, its stops and its
                 hours at full power — no new scan. Read from
                 HAPLS-DLY_OUT_TIMING_ER6_TIMING_SYSRATE:SysRate. If it
                 cannot be read, only "Both" shows anything (a red line
                 says so).

  Pulsers lit    how many pulsers were lit each day of the result
                 shown, and how many were not (dead or never lit -
                 blinks do not count). A pulser is either dark or lit:
                 dark when it was dark for more than half of that
                 day's running. One point per day, joined by a line.
                 Blue point = every lit pulser at full light; orange
                 point = some lit pulsers gave only part of their
                 light for a while (weaker); hollow = an array not
                 running that day (its last state is kept); grey = no
                 array ran. The band along the top = the laser's
                 repetition rate (0.2 / 3.3 Hz). Hover a point: lit at
                 full / partly, hours at each rate, which pulsers were
                 dark (PC2D4) and which weaker.
                 "Arrays: DA1-DA4" (any combination, none = all; the
                 same pick on Pulser Map, Statistics and Rates &
                 trends), "Show: Lit | Dark | Weaker",
                 "Y from / to" (auto = from the points). Right-drag
                 zooms in, right-click steps out, double right-click =
                 whole window. The table lists only the days something
                 changed: -PC2D4 dark from that day, +PC2D4 lit again
                 (click a row: the graph zooms to it). "Export (CSV)" writes
                 pulsers_lit_days.csv (one row per day) and
                 pulsers_lit_changes.csv (only the changes).

  History        every scanned day, kept and added up. After each scan
                 (and Import report) every day of the result is saved
                 in %APPDATA%\PulserMonitor\history (one small file per
                 day and array). Scanning the same time again replaces
                 it; a shorter scan never replaces a longer one already
                 saved. It shows the days of the PERIOD (above the
                 tabs; before any result: every saved day); "Group by:
                 Auto | Day | Week | Month" (Auto: a day, a week or a
                 month a bar, whatever leaves the bars wide enough;
                 right-drag on a graph zooms in, right-click steps
                 out). "Arrays: DA1 DA2 DA3 DA4": click to show only
                 those arrays (several at once); none = all. Graphs: the blink rate per N shots for each
                 array (every calendar day on the axis; grey = no
                 array at full power then, e.g. a weekend — not
                 missing data; no blink sits visibly on the zero
                 line; a HOLLOW point = frames read for under 95 % of
                 the shots — scan those days again; the mouse over a
                 point gives its dark shots and frames read per shot)
                 and the array stops per day (week, month), one
                 colour per array (named in the legend above it) —
                 with one rate picked, only the stops at that rate.
                 Below,
                 the totals per pulser: rate
                 (over the shots it could blink — its dead time left
                 out), shots between blinks, typical drop, level vs
                 dead, days blinked / dead, last blink, TREND (its
                 rate in the array's last 14 operating days against
                 before: ▲ more often now, ▼ less) and WATCH: a living
                 pulser that lately blinks much more often than it
                 used to, as pulsers did before they died — a hint
                 where to look, not an alarm (hover it for the
                 figures). "Open folder", "Export history (CSV)" (also
                 stops and dead pulsers per day, and downtime by
                 pulser).

  Levels         how each pulser's light developed over a long period
                 (a year). Pick "From" / "to", the arrays (DA1-DA4)
                 and press "Load": every day's level of every pulser
                 is read from the library (the median of the day's
                 full-power frames against the February all-lit
                 reference, the rest of the array divided out — the
                 whole array dimming together cancels). The first load
                 of a year takes a while (progress bar; "Load" again
                 stops it, the days read so far stay); each day is
                 kept, so later loads are quick. "Level: vs reference"
                 = against the reference; "vs own start" = against the
                 pulser's own first 30 days in the period, so a slow
                 loss drifts from white to orange and red.
                 "By day": a heat map, one row per pulser, one column
                 per day (grey = dead that day, light grey = the array
                 did not run or the day is not in the library). Click
                 a row: that pulser's curve is drawn below (again =
                 taken away; "Clear" = all), with the "Weaker below"
                 line dashed.
                 "Array maps": per array, the change of each pulser
                 over the period (its last 30 days against its first
                 30) and the dead-neighbour effect (its level on days
                 a touching neighbour was dead, against days all of
                 them were lit). Red = lower, blue = higher; grey "-"
                 = fewer than 3 days to compare. "Export (CSV)" writes
                 pulser_levels_by_day.csv and pulser_levels_maps.csv.

  All Data       one sortable row per pulser, one array or all four,
                 with an export. Besides the counts: Full-power time
                 (how long the array was recorded at full power), Lit
                 time (how long the pulser ran), Dark time (all its
                 dark time: blinks + dead) and Dead time (the part of
                 it while dead), Shots, Blinks per N shots, Shots
                 between blinks, Typical drop, Level vs dead, Blinks
                 at 0.2 Hz and at 3.3 Hz. Scroll sideways for all of
                 them; hover a heading for what it means.

  Run Graph      "3D tower": the array's grid on the floor, coloured
                 as on the Pulser Map, time going up; each blink a
                 marker above its pulser, a dead pulser a red column,
                 stops, warm-up and un-analysed time as bands on the
                 back walls. Drag to turn it; "Angled", "From above",
                 "From the side" set the view; click a marker to see
                 which pulser and when.
                 "2D rows": every pulser's state over real time, each
                 blink a circle on its row (hollow = partial).
                 The colours of time when nothing is judged come from
                 the voltage on the arrays (dump bus):
                   pause            no voltage inside the working hours
                                    (07-21): lunch, before the start,
                                    after the switch-off;
                   diodes off       no voltage outside them: night,
                                    weekend;
                   below full power voltage, not full power: images
                                    exist, they are not read;
                   no data          full power, but no usable image —
                                    worth a look (white, hatched);
                   not analysed     voltage, but outside the analysed
                                    time you set.
                 "Show:" tick boxes pick which of these backgrounds
                 (and long stop, warming up) are drawn; an unticked
                 one is white. All start ticked. Remembered for the
                 next start.
                 Drag along the graph with the left button: a Playback
                 window plays that array's images over the stretch,
                 straight from the share, stopping at every blink and
                 stop (that pulser boxed red); an orange line on the
                 graph shows where the film is. "Export GIF" saves it.
                 A bar shows the listing of the share (hour k of N),
                 then the images being read ahead; the buttons work
                 once the images are listed.
                 A plain click still pins the time readout.

  Time axes      labels are horizontal, a tick every 5-10 % of the
                 axis, the date under the first tick of each day; over
                 months a tick on the 1st of a month, the year under
                 the first tick (and the first of each new year).

  Switching DA1-DA4 (View in the Cameras table) and switching tabs is
  instant: after a scan or "Show from library" — of any length, a year
  too — the Statistics, Rates & trends and Run Graph of every array,
  the All page, the Pulser Map and the History are drawn ahead, one
  after another ("preparing the tabs: 5 of 16" over the tabs).
  View "All" shows every scanned array on one page: the Statistics
  added up, the four maps side by side, all pulsers in one All Data
  table and the Run Graph with "Overview" (one row per array) or one
  array at a time. In the maps a pulser is just A7, with DA1 ... DA4
  above each map; in lists (red chips, tables) and graph titles it is
  PC1A7, PC3D5. "DA1" names only a whole array.

  Uptime %       printed with as many decimals as it takes: a pulser
                 that went out even for a second never reads 100 %.
                 The map's colour scale runs from the worst living
                 pulser to 100 %. A red outline marks every pulser
                 that went out at least once.

  A running scan is stopped with "Stop" (next to "Scan" in the left
  panel) or "Stop Scan" at the bottom right of the window.
  "Last scan" under the progress line keeps what the results shown
  rest on — window, images found / read / measured per array, time at
  full power, when it finished and how long it took — until the next
  scan or report; exports do not overwrite it.


THE DATA LIBRARY

  Every scan and every imported report is kept on this PC, day by day,
  in %LOCALAPPDATA%\PulserMonitor\library ("Open folder" in the Time
  window group). Nothing has to be imported again.

  Pick ANY time window — 7.11. to 14.11., 24.9. to 15.11., across
  months, whatever scans the days came from — and press "Show from
  library": the days are joined and analysed again with the settings
  in the panel, and every tab shows the window as if it had been one
  scan (a stop or a blink over midnight is one event). Nothing is
  read from the share or the archiver.

  Part of the window not scanned yet? "Scan" offers to read only the
  missing part, keeps it in the library, and then shows the whole
  window from it ("Scan missing"); "Scan whole" scans the whole
  window again. A window the library holds completely asks
  "Library" (show it from the library) or "Scan all".

  A day scanned twice keeps both scans' time; the newer scan replaces
  exactly the time it covered. A day measured with other pulser boxes
  (ROIs) is replaced by the new scan (the log says so). Time of the
  window the library does not hold is left out, like an hour the share
  would not list — never read as the array being down.

  Only the working hours you analyse (07-21 by default) have to be
  held for a day to count as scanned.

  ORANGE days in the calendar are held, but were read only in part:
  before 3 Dec 2026 only the frames around energy or file-size dips
  (and on old 0.2 Hz days every other frame) were read. Blinks in the
  frames never read are missing from them. "Scan" offers these days
  again with the missing ones; the hover box says how much of each
  array's frames was read. "Frames read per shot" on Statistics says
  the same for the window shown (grey below 0.95).

  PURPLE days were read in full, but the share holds far fewer camera
  images than the time the diodes ran asks for (under 80 %): the
  camera or its folder was not running. The images do not exist, so
  scanning the day again changes nothing and it is not offered again.
  The hover box says "images missing" and how many were there.


THE NIGHT SCAN

  Every night between 02:00 and 05:00 the Lab Assistant (the small
  always-on program next to Diagnostic) starts Pulser Monitor without
  a window and scans the previous day into the library — the same
  scan as the "Scan" button, with the pulser boxes set here; only
  arrays that have pulser boxes are scanned. Days of
  the last week that are still missing (PC off that night) are scanned
  too, oldest first. In the morning the day is already in the calendar.

  "Night scan" group in the left panel:
    Scan the previous day every night  — on/off
    Send the result to Webex           — a short summary to the room
    The line below says how the last night went.

  This window may stay open overnight: the night's days appear in its
  calendar as they are saved. The night scan starts no new day after
  06:00. The PC must be on and logged in; locked is fine.

  From Webex: /pulser (state and last result), /pulser on, /pulser off,
  /pulser notify on|off, /pulser now 2026-12-09 (scan that day now).


PTM1 — THE LASER ENERGY AS A WITNESS

  After every scan or "Show from library" the program reads PTM1, the
  laser's output energy per shot, for the days shown — from the shot
  log (Z:\PythonWorkspace\data\shots) or from the archiver, whichever
  holds more shots in each hour. One pulser out takes about 2 % off
  PTM1 (1 to 6.5 %).
  - The Map's event table gets a "PTM1" column: the drop on the shot
    the blink fell on. "weak" = less than 1 %, below what PTM1 can show
    (some pulsers are that weak) — not a false blink. "no shot" = no
    PTM1 value on that shot (the shot log keeps only one shot in ~15 s
    on most days).
  - The log says how many blinks dipped PTM1, and lists the PTM1 dips
    NO pulser explains — split into those where every array's frame of
    that shot was read (the ones to look at) and those where some array
    had no frame (days read only in part).
  - The events CSV holds the same in its ptm1_* columns.
  - Click a blink in the Map's event table: under its images two graphs
    show about 10 shots either side — the pulser's brightness (the dark
    frame red) and PTM1 energy in J per shot, the shot on the dark frame
    red, the green dashed line "normal" (the median of the shots around
    it at the same waveplate). Above them: how far that shot fell below
    normal, in % and J. "Save PNG" saves the images and the graphs as one
    PNG image.
  PTM1 per day is kept in the library folder (<day>_ptm1.npz).


THE LEFT PANEL

  The panel is made of coloured groups; click a group's title to fold
  or unfold it ("Expand all" / "Collapse all" at the top). Which
  groups are open is remembered. The panel keeps its width whatever
  it shows; long lines wrap.

  "Apply changes" (under the panel, always in view): a changed number
  or tick box is not used until this is pressed — set everything you
  want, then press it once. It turns amber when the panel differs from
  what the results on screen were made with, and the lines under it
  list what changed ("Dark below: 0.95 -> 0.9"). Pressing it analyses
  the results again from the frames already read (nothing is read
  again); the progress bar shows each array, then "Preparing the tabs"
  while every map, graph, table and History are drawn again. The
  Analysed time hours and the high-power / full-power gates decide
  what is read at all: changing them says "Needs a new Scan / Show
  from library" instead.

  Time window    "Time window" picks the period to scan, "Detailed
                 time window" the stretches inside it on the PV graph.
                 Red = still to pick. Once the time window is picked
                 it turns green and "Detailed time window" turns
                 yellow (optional). Both green = both picked.
                 In the calendar, days already scanned are green
                 (the whole day) or yellow (part of it); hover a day
                 for its hours. The line under the calendars says how
                 much of the picked window is already scanned.
                 "Show from library" shows the window from the days
                 already scanned (see THE DATA LIBRARY); the line
                 under it says what the library holds.
  Cameras        a small table, DA1 to DA4. "Scan": read this array.
                 "View": show this array's results in the tabs (one
                 at a time; available once a scan has read it).
                 "All": every scanned array together.
  ROIs           "DA1" ... "DA4", two by two — the boxes over each
                 pulser. An array left out of the scan is greyed.
  Detection      "Calibrate" (after a scan): measures the best values
                 for Detection, Stops and Advanced in the last scan
                 and lists them; tick what to use, "Apply ticked",
                 then scan again. Operator's rules (Bypass, Culprit,
                 Dropout, Replaced, Dead after, Never lit, Debounce)
                 are not measured and never proposed.
                 Dark below, Full blink below, Full blink at (% way to
                 off), reference baselines.
                 "Newer reference from its date" (on by default): the
                 all-lit reference each frame is compared with. On =
                 the February 2026 reference until 30.11.2026, the
                 December reference photos from 1.12.2026 on (the
                 camera and the pulsers drift a little over months).
                 Off = the February reference for every date, to
                 compare a whole year on one yardstick. "Apply
                 changes" then analyses the results on screen again.
                 A red "not
                 used" beside it means a box was redrawn after the
                 December photos were measured, so that reference
                 cannot be used for it (hover says which array); run
                 testing\measure_dec_reference.py --write to measure
                 it again with the new boxes. History says which
                 reference judged its days ("reference (array-days)"
                 in the line above the graphs, "reference" column in
                 the days CSV) and warns "MIXED" when days from 1.12.
                 on were judged on both.
                 "Dark below" is 0.90 (from 21.12.2026; 0.95 from
                 17.12., before 0.80): a shot under 90 % of the
                 pulser's level is a blink.
                 "Weaker below (% of baseline)" (95): a pulser that
                 stays lit but runs dimmer. A pulser under the dark
                 line for MORE than "Bypass" (7) camera frames in a
                 row while the diodes keep running, but not out (above
                 its full-blink line), is WEAKER, not a blink: it is
                 counted as lit and its statistics go on. 7 frames or
                 fewer = blinks. Blinks are judged against the level
                 at the start of each run, so a pulser that is weak
                 when the laser starts still reads 100 % there; it is
                 also weaker when its level is under 95 % of its
                 BASELINE for more than 7 frames in a row. Baseline =
                 its best day level of the 7 days with data before
                 (within 3 weeks), each day level = its median lit
                 level over the all-lit reference; so a pulser weak
                 for a few days does not lower its own yardstick.
                 Days missing from History are read from the library
                 once and kept in %LOCALAPPDATA%\PulserMonitor\
                 ref_level_days.json. No earlier day = the reference.
                 Shown as an orange strip on the Pulser Map (red
                 stays "dead") — on the map only runs of 2 hours or
                 more (each run on its own; runs are not joined).
                 EVERY weaker run, short ones too, is a row of the
                 "Pulser events" log (Kind "weaker", or "weaker (2
                 h+)" for the ones on the map; Drop = how far under)
                 and of pulser_weaker_<array>.csv written by the
                 Statistics export. Also an orange line in the detail graph
                 (level vs baseline, weak runs shaded), the "Level vs
                 baseline", "Baseline" and "Weaker time" columns of
                 All Data, a "weaker" tile in Statistics and a
                 "Weaker" view in Pulsers lit. No message is sent.
                 "Apply changes" analyses the results on screen
                 again with a new line. (17.12.2026: PC3D5 ran at ~91 % 07:57-09:57
                 and read 100 % before this was added.)
  Analysed time  the hours, the high-power key, full power.
                 Pulser tests are always left out: the times the
                 pulsers were switched off one by one for the
                 reference photos are neither read nor counted -
                 1.12.2026 DA1 10:14-10:32, DA2 10:38-10:53, DA3
                 10:53-11:12; 3.12.2026 DA4 11:53-12:08 (that array
                 only). The log says "left out as pulser test". Days
                 already in History keep them until shown again from
                 the library.
  Stops         the settings that decide what an array stop was:
                 Short stop up to, Outage from, Culprit dark from,
                 Bypass, Replaced if back after, Dropout up to.
  Advanced       folded at first: settings that are still used but
                 rarely worth changing (Gap factor, No-data level,
                 Dead after, Never lit, Warm-up level, Debounce).
  Map            "Heatmap" picks what the Pulser Map colours mean
                 (Status, Blinks, Partial blinks, Dropouts, ...),
                 plus "Export map (PNG)" and "Export events (CSV)".
  Export / import
                 full CSV / everything into a folder.
                 "Export report" saves the whole finished scan as one
                 .pmreport file; "Import report" opens it again later
                 and every tab shows exactly the same (nothing is read
                 from the share). "Export all" puts a report into its
                 folder too - in Import, pick any file of that folder.
                 A bar shows the step and %; Started / Elapsed /
                 Data / Speed / Left are in the time table at the top
                 of the left panel (the one table for every job).
                 Several months: Export report offers one file per
                 month; "Split report by month" cuts a saved report
                 into month files (the original stays). Pick several
                 files in Import report to see them joined as one.
                 "Export graphs" puts the graphs you tick into a PDF
                 or JPG: a table of graphs (rows) by array (DA1-DA4,
                 All) - Pulser Map, Statistics, Rates, Pulser x day,
                 the 3D tower angled / from above / from the side / as
                 turned now, 2D rows, Overview, History, and short
                 previews (first 15 rows) of three tables. Pulsers
                 picked on the grids beside the table get Statistics,
                 Rates, Pulser x day and Downtime by pulser of their
                 own - each on its own or together in one graph. The
                 picked pulsers decide the array, whichever column is
                 ticked: pulsers of several arrays "Together" = one
                 graph of them all summed. "Also the whole array of
                 the ticked column" adds that array's own graph.
                 History can be ticked per array (DA1-DA4); several
                 ticked + Together = one History of those arrays.
                 "Rep. rate: Both | 0.2 Hz | 3.3 Hz" for the graphs.
                 "Add to the export" puts what is ticked now into the
                 list "In the export" (under the preview); build the
                 PDF from several such items, each with "New page" to
                 start it on a sheet of its own; ↑ ↓, Remove, Clear
                 list. With an empty list the ticks are exported.
                 Several on one A4 sheet (1, 2, 3, 4, 6 or "Other" up
                 to 16, landscape or portrait), arranged to fill the
                 sheet, nothing on it but the graphs (each named in
                 its own title); or each on its own. The preview on
                 the right is the real page, its paper edge drawn.
                 Afterwards every tab shows what it showed.
  Log            the scan log.

  The arrays are called DA1 to DA4 everywhere, in exported files too.
  Only PV names keep their archive names (PD1M1 ...).


A BLINK

  Any time a lit pulser goes dark at full power and the array keeps
  running is a blink — one frame or several. It is dark below "Dark
  below" (0.95 of its level; more than 7 frames in a row under it
  without going out = weaker, see Detection). With "Dark below" set
  lower, a pulser whose measured off level is high (its neighbours'
  light keeps its box at 0.6-0.75 when it is fully out) gets half-way
  between lit and its off level instead, at most 0.90.
  A blink that read clearly BELOW its own off level is marked
  "(neighbour out too?)": alone it cannot read darker than fully out,
  so a touching neighbour most likely went out at the same moment.
  FULL or PARTIAL is judged against the pulser's OWN "off level": a
  pulser that is fully off does not read 0 — its neighbours' light
  spills onto it. Each pulser's off level was MEASURED with that pulser
  alone switched off: 0.17-0.75 of normal, by pulser (file
  "off_levels.json" next to the program). When a neighbour is dead
  too, both the pulser's lit and its off reading drop (by up to 20 %
  per neighbour). Both levels are corrected for that, so a pulser
  dimmed only by a dead neighbour is not a partial blink. A blink is
  FULL when it went at least "Full blink at" (70 %) of the way from
  its normal level to its off level (off 0.30 → full below 0.51),
  PARTIAL otherwise.
  A DEAD pulser whose reading stays clearly above its off level is
  shown as "dead (partly out)": it still gives part of its light.
  Without "off_levels.json" the off level is the pulser's own lowest
  reading in the period.
  The other array (DA1 <-> DA2, DA3 <-> DA4) is not affected by a
  pulser going out: measured, in the images and in its energy.
  Changing either re-sorts the finished scan at once. Not counted:
  anything in the 30 s after full power begins and the 15 s before it
  ends (the ramps), the low-power mode, a frame in which the whole
  array changed level at once, and a frame in which the whole array is
  darker than when warming up (below 15 % of the all-lit reference) —
  that is no picture of an array at full power, even when the voltage
  says it is.


THE FOUR THINGS A DARK PULSER CAN BE

  dropout   dark while the array kept running, for no more than
            "Dropout up to" camera frames. A flicker.
  fault     dark for longer while the array kept running (rare:
            the diodes normally stop when a pulser goes out). It
            either came back or was still dark when the window
            ended.
  trip      it took the array down (the culprit of a stop) and
            lit again afterwards.

  Lengths are counted in the CAMERA's frames (3.3 a second), not
  in the frames that happened to be read, so a dark run is the same
  kind whether every frame of it was read or only some.
  dead      it took the array down and never lit again (or only
            as a new pulser), or it stayed dark through 3 array
            restarts — lit on the third is revived ("Dead after
            (restarts)" — every time the
            diodes come back on after any stop counts), or it never
            lit at all ("Never lit, dead after (min)"). It is dead
            from the moment it went out until it lights again.

  ONE DARK RUN IS ONE EVENT, across stops too. A pulser still dark
  when the array comes back after lunch or the next morning is the
  same going-out, not a new fault. One dark up to a stop and lit
  right after it ends "back after stop", dated to the stop.

  A pulser that ran, went dark and simply stayed dark while nobody
  restarted the array is a fault, not dead — nobody tried to bring
  it back, so nothing was proven about it.

  Dropout, fault and trip are all blinks; a death is not.

  On the map a pulser dead the whole window is red, "dead whole
  window" — never lit at full power (lit only while the array warmed
  up, or for a moment between two dead runs, still counts as dead the
  whole window). One that died during it shows its blinks and
  "† 08.09. 10:37 – still dead"; one that lit again "† 08.09. 10:37 –
  11.09. 08:02"; one dark from the first frame but lit later
  "† start – 04.09. 07:50" (on the All page shorter: "† 8.9.–",
  "† 8.9.–11.9.", "† –4.9."). The
  strip at the bottom of the cell shows exactly when: red while dead.
  The red chips above say the same with times: "D3 † 08.09. 10:37",
  or "E6 † before the window → 04.09. 07:50 (lit again)".

  A dead pulser that gets replaced still counts as having died that
  day, and is reported with both times. The count answers "how many
  died today", not "how many are broken now".


WHAT AN ARRAY STOP WAS

  A stop lasts from full power ending to full power being back
  (warm-up included). The CULPRIT is the pulser that went out just
  before the diodes fell: lit, then dark right up to the stop for at
  least "Culprit dark from" (3) and at most "Bypass" (7) camera
  frames. Going dark, lighting for a frame or two and going dark
  again just before the fall is the same culprit, one event. A pulser
  that went out earlier than Bypass did not take the array down.

  culprit never lit again after the restarts, dark
  through 'dead after N restarts' restarts (even if it
  lit days later), or lit only after a pause of 30 min
  or more (new pulser)                                  dead pulser
  culprit lit again, stop up to 8 min                   pulser trip
  culprit, and the diodes were not switched on again
  in the scanned time (nothing shown about it)          pulser trip
  no new culprit, but the culprit of the stop before
  is still dark — switched on again to try it, the
  array ran at most 10 min, and at most 'dead after N
  restarts' tries (later stops are judged on their own) restart attempt
  no culprit, back within 8 min                         short stop
  back after longer (culprit or not); not back with no
  culprit; or still off when read past the end          long stop

  A restart that reaches full power for only a few seconds and trips
  again is a stop boundary of its own (usually a restart attempt);
  nothing in so short a run is judged for blinks.

  Without a culprit the pictures cannot tell a manual stop from wrong
  references or diodes set wrong and switched off, so those are not
  told apart: a short stop is any of them. A long stop is switched
  off for the day or a bigger problem.

  Each restart attempt is its own row, naming the pulser it was for.
  Short and long stops are listed in grey and not counted as outages.

  The timing change (OffB to Normal-SS through "Inhibit") takes the
  diodes off for 2-3 minutes, all four arrays at once, nearly every
  working day. A stop with no pulser to blame that begins just after
  the timing mode went to Inhibit is not a stop: it is not listed and
  not counted anywhere. The same for a change of power level, 520 A
  to 200 A and back, while the diodes keep firing. Switching up from
  200 A to 520 A in the morning was never a stop. Nothing has to be
  scanned again; days already in the History are corrected when they
  are shown from the library once more.

  The times of the switches to Inhibit are kept on this PC
  (timing_mode.json beside the library), from 1 Jan 2026 on, so this
  works with no network and no archive too. Each time the program
  reaches the archive it adds what is new. If a range was never kept
  and the archive cannot be reached, the scan log says so and those
  stops are counted like any other.

  A stop right before the end of the scanned time (the diodes stopped
  at 20:58 of 07:00-21:00) cannot be judged from that time alone. The
  program then reads a little past the end — the dump-bus voltage for
  up to 35 min ("Replaced if back after" + 5 min) and, if the array
  came back, a few frames after that — only to tell what the stop
  was. The stop is still counted only up to the end; the "Array
  stops" log shows "(back 21:03, after the window)".

  Know better? Click the kind in the "Array stops" log and pick
  another. The change is marked with a pencil, counted, exported,
  and kept for that stop when the same day is scanned again; picking
  the program's own kind undoes it. The pulsers follow: call a "dead
  pulser" stop a "pulser trip" and its culprit is no longer counted
  dead; call it a short or long stop and the culprit caused no
  outage. The array is re-counted in the background ("re-counting…"
  in the status line), then every tab shows the new numbers.


ALL FOUR ARRAYS TOGETHER

  The arrays run together or not at all: one never trips alone while
  the others carry on, and to switch one off by hand all four go off
  first. So from the four dump-bus voltages:

  all four at full power                 operation
  all four lit, one or more warming up   warm-up
  one to three arrays lit                maintenance (n of 4)
  none lit                               all off

  Statistics shows the total, count and shortest / median / longest
  of each, and the log "All four arrays" lists every period
  (maintenance in amber). Pulser blinks and dead pulsers in
  maintenance time still count as usual.


THE TWO MOST IMPORTANT SETTINGS

  "Only at full power (dump bus)", on by default.

  Only the time the dump-bus voltage says the array is at full power
  is judged; warm-up is measured from the voltage, never judged. If the archive cannot
  be reached, every frame is read and full power is judged from the
  pictures instead — the log and the Statistics tab say so.
  Every frame at full power is read; there is no faster, partial
  reading any more (removed 3 Dec 2026: "be certain when and which
  pulser went out"). A scan of several days runs one day at a time,
  each day saved to the library before the next, so a stopped scan
  keeps every day it finished.

  A time already scanned once is not read from the share again: the
  measured numbers are kept on this PC, as long as the ROI boxes have
  not moved. The list of frames on the share and the archiver's
  answer are also kept until the program is closed, so a re-scan
  after changing a setting starts at once.

  An hour folder the share will not list (a dropped connection) is
  named in the log and left out of the analysis — it is not read as
  the array being down. Frames that cannot be read are counted in the
  log. Scan again to retry both.

  After the frames are measured the status line says "Analysing…" and
  the bar moves to and fro; the window stays usable meanwhile. "Stop"
  ends the reading at once, the measuring processes included.

  Then the tabs are drawn: "Drawing Statistics — DA1 …" in the status
  line with the step and the seconds, and the bar. The window does not
  answer clicks while a page is drawn, except "Stop": press it and the
  drawing stops at the page's next step. That page is drawn when it is
  opened; the pages still waiting to be drawn ahead are left too.

  A long window scanned day by day shows "Day k of n" with the day
  being read, and the time table's "All days" the rough time left
  until the last day is done. "Elapsed" then shows the whole scan's
  time and this day's: "3:12:05 / 5:34"; the total stops when the
  last day is done, stopped or failed.

  "Only while high power is enabled", on by default.

  The cameras start recording in the morning long before the key is
  turned. Those hours are pictures of an array that was not supposed
  to be firing, and judged as if it were they produce dropouts and
  dead pulsers that never happened. With the setting on, that time is
  removed from the analysis before anything is classified.

  Excluded time is accounted for, not deleted: it is subtracted from
  every percentage, it never produces a fault, and nothing is carried
  across it. It is drawn on the graphs as hatched shading, so you can
  always see what was not looked at.

  It needs the archive to be reachable. If it is not, the scan still
  runs with the working-hours rule only, and says so.


PICKING THE STRETCHES TO SCAN ON A GRAPH

  "Detailed time window" (under "Time window") shows the
  dump-bus voltage of the arrays ticked at the top over the time
  window — with the 70 V (lit) and 88 V (full power) lines — their
  energy if ticked, and any other archiver PV you add with the search
  on the right, each on its own row.

  Drag with the LEFT button to add a window; drag again to add
  another (they are numbered and add up). Drag with the RIGHT button
  to zoom in, right-click to zoom back out. Ctrl+Z or Undo takes the
  last change back; the cross in the list removes one window.

  "Use these windows": the scan then reads only those windows (and
  only where the scan hours and the high-power key also allow). The
  rest of the time window is left out, hatched like time outside the
  scan hours. A new time window clears the picks; Clear, or picking
  nothing, scans the whole window again.


TWO WORDS THAT MEAN DIFFERENT THINGS

  Time window     which frames are read off the share. What you ask
                  for (narrowed further by any windows picked on the
                  PV graph).
  Analysed time   which of those frames are actually judged. What the
                  laser was really doing.

-----------------------------------------------------------------
