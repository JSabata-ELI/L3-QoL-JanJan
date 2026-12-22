CSS Logger — Detailed information
Created by Jan Moucka, ELI Laser

Bugs / suggestions: jan.moucka@eli-laser.eu
Verified against source: 2026-10-15
  (main.py 16213 lines, sp_t.py 10480, cpva_core.py 2411,
   daypicker.py 1078, cpva_cache.py 621,
   logger_tabs.py 561; 31364 lines in all)
  Program folder: 2.4 MB in 132 files (without testing/, build output and caches)
-----------------------------------------------------------------
Short version: Readme CSS logger.txt  ("ReadMe" button)
Code map:      STRUCTURE.md
Spectra tab:   ReadMe_Spectra tab_Full.txt (same folder)
-----------------------------------------------------------------


=================================================================
1. WHAT IT IS FOR
=================================================================

Everything the control system measures is archived: energies,
temperatures, voltages, positions, states, and the paths of camera
images. That archive is the record of what the machine did, and
almost every question about yesterday is a question to it.

The archive itself can only be asked small questions. Ask it for a
month and it will not answer usefully. Ask it for one value at a time
and a question with twelve values in it takes twelve times as long.

This program is the interface that makes those questions practical.
It cuts a long period into pieces, asks for them in parallel, joins
the answers, lines up values that were recorded at slightly different
instants, and hands you one table: one row per moment, one column per
value. The graphs, the filters, the statistics and the export all
read that one table.

The window has two tabs. This document is about the CSS Logger tab.
The Spectra tab is a different tool with its own documentation, in
this same folder: ReadMe_Spectra tab.txt and ReadMe_Spectra
tab_Full.txt.

UI SIZE (16.12.2026). At start the program measures the main screen.
If it is smaller than full HD at 100 % Windows scaling (1920 x 1040
usable), the whole window — side panels, buttons, text, toolbars —
is drawn smaller in proportion, down to 80 %, so the graphs keep their
room. Larger screens get the normal size. Moving the window to another
screen does not change it until the next start. When the attached
monitors have different Windows scaling (e.g. a laptop at 150 % with
two monitors at 100 %), nothing is shrunk: the window keeps its normal
size, because shrinking then made tooltips and pop-ups appear on the
wrong monitor (21.12.2026).

SETTING TABS. The CSS Logger itself can be open several times over,
one tab per setting. Its tabs sit in the same row as "CSS Logger" and
"Spectra", as small white chips, and show only while the CSS Logger
is on screen. The chip on screen is light green with a dark-green
edge. Each tab is a whole CSS Logger with its own values,
preset, conditions, time window and Live — e.g. the Operation preset
in one, a hand-picked set of values in another, the Operation preset
plus the ramping values in a third.

  +             a new tab, starting as a copy of the tab you are on;
                change what you need in it.
  ×             closes that tab (the last one cannot be closed).
  double-click  renames a tab. A first tab is named after its preset.
  drag          reorders the tabs.

Only the tab on screen draws. The others keep themselves up to date in
the background: in Live they ask the archive for new values every 10
seconds (instead of several times a second) and collect them without
redrawing; open one and it fetches up to "now" at once and draws what
it gathered. While the Spectra tab is on screen, every setting tab
works this way.

The tabs — names, values, conditions, period or "Live" with its span —
are remembered per user in %APPDATA%\CSS Logger\logger_tabs.json and
come back at the next start: the one you were on loads at once, each
of the others the first time you open it. Once opened, a tab stays
loaded until the program is closed.
Each tab also remembers which look (PROFILES section, 4.4) it had. The
saved looks themselves, the presets and the custom PVs are shared by
all tabs.


=================================================================
2. WHERE THE DATA COMES FROM
=================================================================

  Archive        the CPVA archiver, over HTTPS on the facility
                 network. Read only; nothing can be changed from
                 here. Channels it does not have come from the
                 L3 beam transport (L3BT) and facility (FCT)
                 archives on 10.78.0.64 (twin .65); the PV
                 search in both tabs finds them too.
                 If it cannot be reached at all, both tabs
                 read the same data from its backup, the L3 proxy
                 on 10.78.0.64 (twin .65), for a minute at a time
                 before trying the archiver again. A slow archiver
                 is not a reason to switch: the backup reads the
                 same data just as slowly.
  Images         the camera image store on the network, opened when
                 you double-click an image path in the table.
  Local data     a folder of ramping records kept next to the
                 program, left over from an earlier way of working.
                 Nothing has been written into it since June 2026 and
                 no tab reads it any more.

HOW MUCH IT WILL ANSWER AT ONCE. The archiver refuses a request when
the answer would be too big, and how much is "too big" depends on the
signal: a valve position changes a handful of times a day, a shot
energy many times a second. So the program does not guess a fixed
size. It asks for a lot, and whatever comes back refused it halves
and asks again, remembering per signal how much that signal will
serve. A quiet signal ends up costing one request for a whole month;
a busy one is cut down to what it can give. The pieces are fetched
many at a time.

Two consequences worth knowing:

  - No period is too long. Three months of the Operation preset take
    10-30 seconds the first time, depending on how busy the archive is.
    The progress bar moves with the share of the period already read
    (not with the number of requests, which used to hold it on one
    number for minutes), the LOG section on the left says how far back
    it has got and about how long is left, and "Stop loading" is there
    if you change your mind.
  - Nothing is skipped. Earlier versions asked one hour at a time and
    threw away every hour between 22:00 and 06:00 on the assumption
    that nothing is recorded overnight — without saying so, so a
    period over a night came back with holes in it. That is gone.

WHEN SOMETHING CANNOT BE READ. A signal that could only be read in
part still shows what there was, and LOG on the left names
it and says how many hours are missing; the Log lists the exact
stretches. If nothing at all came back, it says so in those words —
it never reports an unanswered archive as an empty one.

THE CARRY-FORWARD VALUE. For every value, the last sample BEFORE your
window is also fetched. Without it, a signal that has not changed for
two days looks like it has no data at all — the archive only stores a
sample when something happens. With it, a flat line is drawn as a
flat line, which is what actually happened.

This look-back has a limit: about 20 seconds in all, and a handful of
requests per signal, reaching up to 30 days back. It used to have
none — on a slow or refusing archive it kept halving its search down
to single minutes, and a three-month load stood still at "92 %" until
the program had to be closed (October 2026). A value whose earlier
sample is not found in time simply starts where its first sample in
the window is, and the Log says which values that was.

THE DAY CACHE. A day that is over never changes in the archive, so
once anyone has read it, it is kept: on the scratch share, in
Software\CSS Logger\shared\CPVA cache (until 10.12.2026 it was
Software\CPVA cache; those files are copied over), one small file per value per month (three months
of eight values: about 3 MB). The next load of a period — by you or
anyone else at another station — reads those days from there and asks
the archive only for today and for days nobody has read yet. LOG and
the Log say how many came from the cache. A day is kept only when it
was read without a gap, and only at the detail it was read with: a
shorter period asks for more detail, and then the archive is asked
again and the finer day replaces the coarser one. When the share is
not reachable the program simply reads everything from the archive.

TODAY. The archive has no thinned version of the day that is still
running, so today always comes in full — on a day of shots that is
tens of thousands of values per signal, the slowest part of a load.
What the program has read of today (and of the last three days'
partial days, e.g. yesterday afternoon in a "last 24 hours" window)
is kept in memory while it runs, so the next load asks the archive
only for the last few minutes. It is also saved in the day cache on
the share (at most every half hour per value), so after a restart —
or at another station — only what came since is read. When nearly
all of a load comes from there, the graph is drawn at once and the
last minutes are added when the archive answers. Today is asked for
in pieces of four hours side by side, which came back faster than
one big request.

THINNING. For a long window the program can ask the archiver for a
reduced version of the data rather than every single sample. That is
what makes a month-long load possible at all.

Each thinned point stands for a stretch of time and carries three
numbers: the average of that stretch, and the lowest and the highest
value really recorded in it. The curve is the average; the light band
around it runs from lowest to highest. So thinning never hides a
spike: measured on the SBW4 energy over a year, the averages peak at
86 while the band reaches 2263 — a real shot on 10.09., which the
old average-only curve did not show at all. This is how CS Studio's
Data Browser does it too ("Optimized" data, "Area" trace).

ZOOMING READS AGAIN. Zoom in (right-drag, the magnifier, the arrows)
and the stretch on screen is read from the archive again, as finely as
the point count allows. Zoom to about an hour and every recorded
sample comes back, so "when exactly and how much" has an exact answer.
The zoom, Back/Forward and the selection all stay while this happens.
Computed values (custom PVs) keep the detail of the first load.

WHEN A SIGNAL IS READ WHOLE. A signal that writes very little — a
motor position, a valve — is read sample by sample even over a long
period, because thinning would turn its steps into averages it never
stood on. That is decided on the WHOLE period: a meter writing 300
samples an hour is little for three days and far too much for two
months (460 000 samples per signal). Judging it by the hour once sent
eight energy meters raw over two months and ran the PC out of memory.
If a signal turns out bigger than expected while it is being read, the
read stops at 400 000 samples and it is thinned instead.


=================================================================
3. LOADING DATA
=================================================================

3.1 THE TIME WINDOW

    "Set time window" is laid out like the one in CS Studio: two panes
    side by side, Start and End, each with two tabs. "Absolute" is a
    calendar, a clock and the quick times Now / 00:00 / 07:00 /
    13:00 / 17:00.
    "Relative" is a span counted from now — years, months, days,
    hours, minutes, seconds — with "Before now" and a Now button.
    The window always keeps the same size, whichever tab is open.

    Opened while a fixed period is loaded, both panes start on the
    Absolute tab showing that period: the same days in the calendars
    and the same times in the clocks, so OK without a change gives the
    same period back. In Live mode it opens on the Relative tabs.

    Every number box has up/down arrows (since 30.10.2026): the six
    span boxes step by one, the clock box steps the part the cursor
    is in (hours, minutes or seconds). The span boxes are as wide as
    three digits and the arrows, and widen when a fourth is typed.

    The quick spans on the Relative tab — 30 min, 1 h, 2 h, 6 h,
    12 h, 1 day, 3 days, 7 days — mean on the Start pane "that long
    ago up to now" (End is set to now as well, so Live keeps going);
    on the End pane they set how long before now the period ends.

    "Live", the fourth quick button on the Absolute End tab, is the
    one-click way into Live mode: End switches to its Relative tab
    at "now" and Start to "- 1 hours". Start can still be changed
    afterwards. OK then turns Live mode on — as long as End is still
    "now"; move End away from now and OK gives a fixed period instead.

    THE "Start Time" / "End Time" FIELDS AT THE BOTTOM ARE THE ANSWER.
    They spell out what OK will hand back, and they are the one thing
    worth reading before pressing OK: each end is taken from the tab
    that is open, so a date picked on Absolute while the Relative tab
    is showing is not what you get.

    Turning the calendar to another month (◀ ▶, the month name, the
    year box) takes the chosen day with it — the same day of the
    month, or the last day of a shorter one. Before, the day stayed
    behind: February was on screen while the dialog still held today,
    and with the clock boxes untouched OK handed back the period you
    started from. A months-long request came back as the last hour.

    "Live mode" sits right next to the Time window button, the same
    size: the two together decide which stretch of time is shown.
    Under them is the period in use: From and To, and
    whether Live is on. In Live mode From reads "now − 30 d" (or 6 h,
    1 d 6 h, …) — the span really on screen. It used to keep the span
    Live had started with, so after picking a month it still said
    "now − 1 h".

    Clicking "Live mode" shows the empty "now − span … now" graph,
    with its time stamps, straight away; the signals fill in as they
    arrive. Live keeps the WIDTH of the From/To you had, not its
    position: from yesterday 10:00–11:00 it shows the last hour. (It
    used to show that old stretch instead — an empty graph with no
    time stamps for "now" until the window was picked again.) A zoom
    or a load still running from the fixed period is dropped.

    The end of the period is also what decides live mode. "Now" on
    the relative side means "keep up with the clock", and Live stays
    on. Any fixed end means "show me that stretch of the past", and
    Live switches off — see 3.5.

3.2 THE VALUE LIST

    The list shows each value by its NAME — the same name the graph,
    the table and the export use. Hover over a row for the full PV.
    Double-click (or F2) renames it; leave the box empty to go back to
    the automatic name. A name you give is remembered for next time,
    and typing a Display Name in the table under the graph does the
    same. Right-click a row for Rename, Change PV (point the row at a
    different archived channel), Copy PV name, Move up / Move down
    (Ctrl+Up / Ctrl+Down — the order is the order of the bands on the
    graph) and Remove (Delete key).

    "+ Add PV" opens the channel browser. The full list of archived
    channels — about ten thousand of them — is downloaded once and
    then filtered as you type, so typing is instant.

    HOW THE SEARCH WORKS. Type words separated by spaces. Every word
    has to appear somewhere in the name, in any order, so "023 l3"
    and "l3 023" find the same thing. A word typed twice has to
    appear twice: "timing timing" finds only names with TIMING in
    them at least two times. Inside a word an asterisk stands for
    any run of letters and a question mark for one. The Spectra
    tab's search follows the same rules.

    "Custom PV" defines a value calculated from the loaded ones — see
    section 5. It is the only place to do so; the tabs no longer have
    their own "Add custom PV" button.

    "Remove" drops the selected entries, the bin clears the list.
    Afterwards the entry that moved up into the freed place is
    selected, so pressing Remove again takes the next one. When the
    last entry went, the one above it is selected instead; with the
    list empty nothing is. Calculated (ƒ) rows are never selected.

3.3 PRESETS

    A named list of values. Load, Save, Save as new, and the red
    Delete button beside the preset list (it asks first). A
    recurring question — "the four chiller temperatures and the shot
    energy" — becomes two clicks instead of five searches.

    "Blank" is built in and always first: it has no values, so picking
    it empties the PV list (custom values stay defined). It is not
    stored in the presets file, so it can be neither saved over —
    Save on it asks for a new name — nor deleted, and no other preset
    may take its name.

    The program opens on Blank (since 30.10.2026; before, it opened on
    the "Operation" preset). Nothing is read until a preset is loaded
    or a value added. Custom values have nothing to be computed from
    then, so they are not listed and LOG says nothing about them; once
    the list holds a real value they are back, and the look profile
    picked last (PROFILES) decides which of them are shown. A saved setting
    tab still comes back with its own values; since 9.11.2026 a fresh
    "Blank" tab is added after them and is the one on screen at the
    start. An empty Blank tab is not kept for the next start, so they
    do not pile up.

    The presets file is shared by every computer running the program.
    Save changes only the preset you saved, so a copy open elsewhere
    cannot undo it, and Load always reads the file afresh. Save asks
    "Overwrite preset '<name>' with the current settings?" first, so one
    stray click cannot replace a preset. Save as new under a name that
    already exists asks before overwriting — two presets never share a
    name.

    WHAT A PRESET HOLDS (since 10.12.2026). Save and Save as new store
    everything that is set up, and Load brings all of it back:
      - the values and their order on the graph
      - the period, or — saved while Live runs — Live over the same
        span (loading it starts Live)
      - the RAMP / WAVEPLATE group (master PV, step, dead shots)
      - the Conditions rows and the "Apply conditions" tick
      - the whole look: graph settings (fonts, Y axes, margins, …),
        every value's colour, visibility, Y range, style and name,
        reference lines, PV-table columns, the statistics strip
      - Detail
      - the PV Time Plot's conditions and their tick
      - the XY tab's X and Y channels
    The window's size and place are not part of a preset. A preset
    saved before 10.12.2026 has only values, period and the waveplate
    group: loading it keeps the look as it is and unticks "Apply
    conditions" (the rows stay), so the conditions of the preset
    loaded before never filter it unseen. Blank does the same: the
    rows stay, both "Apply conditions" boxes unticked.

3.4 FETCHING IS AUTOMATIC

    There is no "Load data" button. Anything that changes what ought
    to be on screen fetches the data itself, with a progress bar:

      - a value added through Add +, removed, renamed, or the whole
        list cleared
      - a different period
      - a different preset

    A burst of changes — removing four values one after another — is
    collected into a single request instead of four, and a request
    asked for while another is still running waits its turn rather
    than being dropped. The period starts as the last hour, so there
    is always one set.

    IT DRAWS WHILE IT LOADS. The period is read from the present
    backwards, whole days at a time — every value of a day before the
    next older day; a long period in at most 16 steps of several days
    (three months: 15 steps of 6 days). The graph is redrawn with what
    has arrived every few seconds: never sooner than three times what
    the last redraw took, so the window always has time to answer, and
    not in the last tenth, when the full picture is moments away. The
    days not read yet are greyed and marked "loading" — exactly those
    days, for every value. While it loads, a value that changes rarely
    (a motor position) may not have its last earlier value yet, so
    rows with the Conditions on can be missing next to the grey part;
    they appear when the load ends. The table is filled from the first
    piece and once more at the end. "Stop loading", beside the bar,
    keeps everything already drawn and tells you what is missing; it
    is there because a year is a fair thing to ask for and changing
    your mind halfway should not cost you the wait.

    The reason there is no button: it could only ever do what the
    program already knows it has to do, and a button that must be
    pressed before the screen tells the truth is a button that will
    be forgotten.

3.5 LIVE MODE

    The one switch left. On, it keeps fetching — several times a
    second it asks for whatever is new, and the window rolls forward
    with the clock, so From and To read as "now minus the span, to
    now" rather than as fixed times. The countdown next to the button
    shows the next poll. Off, the period you chose stands still.

    Live mode follows the clock, so it belongs to a period that ends
    at "now". Choose an end at a fixed moment and it switches itself
    off: you asked to look at a stretch of the past, and holding Live
    on would have quietly turned your From and To into a WIDTH — ask
    for yesterday 08:00 to 12:00 and you would have got the last four
    hours instead. That is done for the calendar and for a preset
    that carries its own period. Setting only the START relatively
    (the 12 h / 1 Day / 3 Days / 7 Days buttons) leaves the end at
    "now", so those keep Live running. The Live button itself is
    always the override, in both directions.

    Five things about live mode are worth knowing, because they are
    all deliberate:

      - The graph and the table are refreshed on SEPARATE clocks. The
        graph update is cheap; rebuilding the table means re-merging
        the whole accumulated history, which with a dozen values can
        take about a second on its own. They used to share one clock,
        so the slow one set the pace for both and the whole window
        looked about five seconds behind. Now the graph refreshes as
        fast as the computer manages and the table about once a
        second. All three intervals are under Graph settings → Live
        speed.

      - Drawing the graph is the dear part: with a dozen values each
        picture takes about half a second. The time it really takes is
        measured, and the graph is redrawn at most so often that the
        window stays free about two thirds of the time — so the mouse
        and the buttons keep answering. With no new data the picture
        is redrawn only once the window has slid by about a pixel. The
        table keeps at least twice its own cost free. (The time axis
        used to slide between refreshes as well; each slide was a full
        drawing of every axis several times a second, for a move of
        less than a pixel, and was most of the lag.)

      - What is not on screen is not drawn. While the Table tab is in
        front, the graph waits; while the graph is in front, the
        table's cells are not written. Each catches up the moment it
        is shown.

      - A value with Show unticked in the list below the graph is not
        read at all (see 4.4).

      - The live window is NOT capped. It used to be shortened to
        twelve hours, which meant the graph disagreed with the period
        it was labelled with. It now uses what you give it; above a
        day the Log points out that every refresh re-reads and
        redraws the whole span, so it will feel slower. Nothing is
        shortened without telling you.

      - "Stop live" also cancels the requests already in flight. Just
        stopping the timer would leave a queue of archiver calls
        finishing in the background, so the program would keep
        working for a while after you told it to stop.

      - Custom (calculated) values keep up with the GRAPH clock, not
        the table clock. They are worked out from the table, so they
        used to stand still between two table rebuilds while the real
        curves moved on — and a rebuild that fell due on a poll which
        happened to bring nothing was skipped AND postponed, so with
        quiet signals they could lag for many seconds. Now the newest
        stretch of every custom curve is computed straight from the
        values it is made of on each graph refresh, and a due rebuild
        runs as soon as there is anything to merge.

      - Each value keeps its own "newest sample I have". Before, every
        value was cut at the newest moment of ANY value, so a sample of
        a slower signal that reached the archive a moment after a
        faster signal's newer one was thrown away for good. Each poll
        now also looks five seconds further back, and keeps only what
        is newer than that value's own last sample, so nothing is
        lost and nothing is counted twice.

3.6 RAMP / WAVEPLATE

    One PV — the waveplate position — marks the steps of a ramp. The
    group in the left-hand panel uses it three ways:

    Waveplate PV   the ramp master. A row where only the waveplate
                   moved and nothing else changed is dropped as the
                   same moment recorded twice. Click the PV to pick
                   another from the archiver list (type part of the
                   name, click it, Pick). Changing it reads the
                   period again.
    Keep steps     1000 to start with: a row is kept only when the
    every          waveplate stands on a multiple of this number (a
                   whole step). Empty keeps every row. It applies at
                   once — to the graph, the table, the XY plot, the
                   statistics and the export. When no row of the
                   period is on a step, every row is kept and the Log
                   says so.

    On a dataset where the archive recorded ten times more often than
    the experiment changed, this is the difference between a readable
    graph and a solid block of ink.

    Presets and setting tabs remember all of it, the dead-shot rule
    below included.

    Leave dead shots out of statistics
                   on to start with. A shot whose energy (the Energy
                   PV, the SBW4 energy to start with; click it to pick
                   another from the archiver list) is below the
                   "Dead below" number, while the waveplate
                   stands where it stood on the shot
                   before, is a trigger shot or a dropout. It is left
                   out of the selection statistics, and it does not
                   count as firing for "Count from last pause". A low
                   energy right after the waveplate moved is a real
                   reading at the new setting and is counted. Untick
                   it to count every shot — for instance to look at
                   the trigger shots themselves. The graph draws every
                   shot either way. A picked Energy or Waveplate PV
                   that is not in the PV list yet is added to it.

3.7 LOG, AND THE CONTROLS ABOVE IT

    LOG, at the very bottom of the left side, is what the program is
    doing right now. It sits under the part of the left side that
    scrolls, so it is always on screen, however short the window —
    loading and how far it has got, how much arrived, Live polling,
    errors, what could not be read. It used to be a grey line along
    the bottom of the window. Below it, in grey, a note about the graph
    (for example that zoom/pan is switched on), and in orange every
    custom value that cannot be computed and why — typically after
    switching preset, when a letter of the formula points to a value
    that is not in the new PV list. Before, such a value simply
    vanished with only a line in the Log tab. A formula that fails on
    some rows (division by zero, …) is named there too, with how many
    rows have no result.

    Until 30.10.2026 this group was called INFO and could not be folded.
    Now it folds like the others; folded, its strip still shows "⚠ n"
    when n problems are listed in orange. The loading bar and "Stop
    loading" sit under the strip, outside it, so a running load is
    never folded away. The Log tab (top of the window) keeps the full
    history; the LOG group is the short "right now" view.

    Between Master PV and LOG are the controls that used to sit in a
    row above the graph, grouped by what they act on:

      DATA FILTER   Conditions, Limit crossings
      GRAPH         Reference lines, Graph settings, View ▾, Clean graph,
                    Font, Detail
      PROFILES      look profiles (called LOOK until 30.10.2026)

    They are described in 4.3a. The SELECTION group (one "Clear
    selection" button) was removed on 30.10.2026; the same command is
    in View ▾.

    Every group (TIME WINDOW, PRESETS, PV LIST, RAMP / WAVEPLATE, DATA
    FILTER, GRAPH, PROFILES, LOG) is a coloured strip like the sections
    of Image Slider: a click folds it away or opens it, "Expand all" /
    "Collapse all" sit at the top, and which groups are open is
    remembered per user (%APPDATA%\CSS Logger\sections.json).

    LOG also names, in orange, a condition that was left out because
    its value has no data in the period ("Condition not applied (no
    data in this period)") — it used to be a yellow note at the top of
    the graph.

3.8 SPEED

    The program holds a great many small pieces of data — every
    archived sample is one. Python's memory clean-up, left at its
    default, looked through all of them every few hundred new objects,
    and that was most of the time a refresh took: measured on a custom
    value over 60 000 rows next to a million samples, 300 ms before,
    about 65 ms after the clean-up was told to run less often. Custom
    values are also computed over whole columns at once instead of row
    by row, the signal list under the graph is rebuilt once per load
    instead of twice, and while a long period loads, a new picture is
    only prepared once the window has finished drawing the previous
    one, so redraws can no longer pile up behind each other.


=================================================================
4. THE GRAPH TAB
=================================================================

4.1 THE LAYOUT

    One plot, and every value gets its own horizontal band inside it
    plus its own vertical axis in a column on the left. This is the
    same arrangement as the control-room displays, which is the point
    — a graph that looks like the one people already read.

    A value with autoscale on uses the full height of the plot rather
    than its band, and its vertical axis follows the time zoom: zoom in
    on a stretch where the value only moves between 0 and 1, and the
    axis fits 0 to 1 instead of the 0 to 100 of the whole period. Values
    without autoscale keep the range of the whole period. While the
    toolbar's Zoom is pressed in, the rectangle you draw sets the
    vertical range by hand and autoscale leaves it alone.

    VALUES THAT ARE WORDS. Some values are a word, not a number — Beam
    fate (L3BT-MSS:Beam_fate) says L3BT_closed, Beam_to_E2, Beam_to_E3
    and so on. Such a value is drawn as a staircase of whole numbers:
    the archive's own number for each state (Beam fate: 0 = L3BT_closed,
    1 = Beam_to_E2, 2 = Beam_to_E3, 3 = Beam_to_E4, 4 = Beam_to_E5A,
    5 = Beam_to_E5B). A value the archive keeps as plain text gets its
    numbers here, from 0 in the order the words first appear, and keeps
    them — the same word has the same number next time. The axis shows
    the numbers; the box at the mouse, the Cursor column, the PV table
    (Last, Min, Max), the selection cards and the data table show the
    word. Average and spread are "—" for such a value: the average of
    two states is no state. "Disconnected" is a gap, not a state.
    Conditions and custom values use the numbers (Beam fate between 1
    and 1 = only the shots sent to E2).

4.2 THE MOUSE

    CROSSHAIR. Moving the mouse draws a crosshair with the time, and
    next to each curve a small box with that curve's value at that
    moment. Each box sits where the crosshair crosses its own curve;
    boxes only move out of the way when they would genuinely overlap
    each other, and only as far as they have to.

    The boxes stay inside the window. Normally they sit just to the
    right of the crosshair; near the right-hand edge, where they would
    run off the plot and off the window, the whole set flips to the
    left of it instead. They are drawn without clipping — that is what
    let them wander outside — so the flip is what keeps them readable
    with the mouse at the far right. The time under the axis and the
    value box on the left-hand scale tuck themselves in the same way,
    and the value box no longer slides past the top and bottom of the
    plot.

    LEFT-HAND SCALES. Every Y axis on the left has its own box saying
    where the mouse is in that axis's units, in the signal's colour
    (a word signal gives the word). Each box starts at its own axis
    line, on the mouse's height. The axis lines sit close together,
    so a box that would run into its neighbour's box moves one row up
    or down instead — never on top of another box, never outside the
    plot's height. With more signals than the cursor-box limit only
    the axis nearest the plot keeps its box.

    THE SIGNAL UNDER THE MOUSE. With many curves it is hard to tell
    which box belongs to the curve you are looking at. The curve whose
    line is nearest the mouse (measured straight up or down, on
    screen) gets its boxes — the one at the crosshair and the one at
    its own Y axis — bigger and in bold. Graph settings → Cursor &
    performance → "Signal under the mouse":
        Highlighted     all boxes, the nearest curve's bigger and bold,
                        the others a little smaller (the default);
        Only this one   only the nearest curve's boxes are shown;
        Off             every box looks the same.

    The boxes can be switched off, and they switch themselves off
    above about twenty visible curves, where they would be a solid
    wall of numbers.

    When the graph shows more than one day, the time under the axis
    also carries the date. (The full date and time used to be written
    at the top right of the graph as well; that label is gone.)

    SELECTION. Drag with the LEFT button to get statistics for that
    interval: one card per value with the number of samples (N), the
    average (Avg), the spread (Std), the smallest (Min), the largest
    (Max) and the distance between those two (P-P). The numbers can be
    selected and copied. The cards follow the graph's order of signals.

    THE COUNT IS OF REAL SHOTS. N and the other numbers come from each
    value's own recorded samples inside the region — never from the
    curve on screen. The curve of a long period is thinned to a few
    thousand points whose boundaries shift with every live refresh, so
    counting it gave a number that wandered (709, 710, 709) without a
    single shot being added or lost.

    The strip of cards is exactly as tall as the cards themselves — no
    empty band under them — and grows to at most about half of the
    graph area (two rows of cards are always shown whole); past that a
    scroll bar appears. The switch at the right
    of its heading: "All" every card, "One row" only the first row
    (the rest one scroll away), "Hide" no cards, just the heading line.
    The choice holds while the program runs; every start begins on
    "All", so a "Hide" from yesterday never hides today's statistics.

    PLACING THE EDGES. On a two-hour graph one pixel is several seconds,
    so the first shot after a short pause is hard to hit by hand. Three
    helps:
      - An edge let go a few pixels from the first shot after a pause
        (or the last shot before one) lands exactly on that shot. Only
        a real pause counts — clearly longer than the usual spacing of
        the shots — and the edge never jumps over another shot.
      - Start and End in the heading show the two edges. Type a time
        and press Enter, or press -1 / +1 to move that edge one shot
        earlier or later.
      - The loupe (see 4.3) magnifies the graph around the mouse while
        you drag.

    THE HEADING AND THE SHOT COUNT. The line above the cards reads
      Selection statistics · 2026-10-16 10:00:00 → 11:30:12 ·
      1 h 30 min 12 s · 1,080 shots
    — start, end, the length written out in days, hours, minutes and
    seconds, and the number of shots in the selection. A shot is a
    moment when at least half of the signals running at the shot rate
    wrote a value. The program finds the rate itself: the spacing most
    signals repeat at. A signal on its own clock (a temperature read
    every minute, a camera running free at 10 Hz) has no vote, and one
    signal that skips a shot does not lose it. Hold the mouse over the
    heading for the rate and the deciding signals. With Conditions,
    "Keep multiples of" or the dead-shot rule leaving shots out, it
    says "950 of 1,080 shots".

    THE SHOTS CARD (since 10.12.2026). The same shot count also stands
    as the first card of the strip, in large type: "Shots 200 — in the
    selection — one every 5 s", or "950 — of 1,080 · 130 left out" when
    filters leave shots out. Hold the mouse over it for the rate and
    the deciding signals; right-click copies it. A saved graph with
    selection has a "Shots" row first in its table. This is the number
    to read for "how many shots were there" — the per-signal N below
    can differ from signal to signal (see the next paragraph).

    WHY A SIGNAL'S N CAN BE LOWER THAN THE SHOT COUNT. A card's N is
    the number of values that signal really recorded in the selection.
    The archive does not always store a value for every shot — a
    signal is often written only when it changes, and now and then a
    sample is dropped — so 187 against 200 shots means 13 shots that
    signal did not record. A custom PV has one value per shot: on a
    shot where a source recorded nothing new, its last value is used.
    (Before, a custom PV got a point every time ANY loaded signal
    wrote, including slow housekeeping ones, so its N was not a shot
    count either.)

    A SIGNAL THAT WROTE NOTHING IN THE SELECTION. A setting (a motor
    position, a valve state) is archived only when it changes, so a
    selection often holds none of its values. Its card then shows N 0
    and the last value it had before the selection as Avg, Min and Max,
    with "held" in place of Std and P-P. Hold the mouse over the card
    for when that value was written and how long before the selection
    start. Only a signal with no value at all before the selection
    shows dashes.

    EXACT NUMBERS FROM A THINNED LOAD. A period longer than an hour
    with Detail above 0 arrives as averaged points, one per time step,
    not one per shot. Counting those would be wrong, so a selection in
    such a period reads every archived sample of its own stretch first
    (two hours at a time); the cards show "…" and the heading how far
    the read has got. The numbers then are the same as with every
    sample loaded. Above 20 million samples the read stops — select a
    shorter range; the heading then says so and shows the thinned
    numbers, marked with ⚠.

    Avg, Min and Max are in the signal's own units. Std and P-P are
    given as A PERCENTAGE OF THE AVERAGE, to hundredths — that is the
    form a shot is judged in, and an absolute 0.07 says nothing until
    you have found the average to divide it by. A selection whose
    average is zero has no honest percentage, so those two cards show
    a dash instead of a number that would run away.

    The selected region is remembered as a moment in time, not as a
    picture. So it survives a redraw: change the font, edit the
    settings table, reload, let live mode redraw — the blue band and
    its numbers stay, and in live mode the numbers follow the newly
    arrived samples. Previously they lived only inside the drawing and
    the labels, so any redraw at all silently threw them away, which
    is exactly what happened whenever the period was changed.

    A region is only dropped when you say so ("Clear selection",
    "Clean graph") or when the new period does not overlap it at all.
    A period that covers only part of it keeps it and says so in the
    heading, so the numbers are never quietly taken for the whole
    selection.

    LIVE SELECTION. Drag out past the right-hand edge of the graph
    (anywhere beyond the last few pixels) and the selection follows
    the data: its start stays where you put it, its end sits on the
    newest point and moves on with every new one, so the statistics
    always include the latest value. The heading then says "end
    follows the newest point". It stays that way through redraws until
    you drag a new selection or press Clear selection. A selection
    that ends inside the graph stays exactly where it is. With the
    view zoomed into the past (the newest data off to the right) the
    edge is just the edge and the selection does not follow.

    A live selection counts EVERY shot since its start, however long
    ago that was. The graph keeps showing its own span (say the last
    30 minutes); the selection keeps its own copy of the shots, so a
    selection started at 10:00 still counts from 10:00 at 11:00 while
    the graph shows 10:30 – 11:00. The heading then adds "(starts left
    of the graph)". Before, the live window threw old shots away and
    the count stopped growing once the start was older than the graph.

    A selection over a stretch with no shots shows its cards at once,
    with N 0 and dashes, and a live one says it is live straight away
    — its end follows the clock until the first shot comes. Before,
    nothing appeared until data arrived.

    COUNT FROM LAST PAUSE (sidebar, DATA FILTER). It changes only the
    selection statistics; the graph and the table stay as they are.
    Tick it and set the
    seconds (15 s to start with): when firing stops for longer than
    that and then starts again, a live selection begins again at the
    first shot after the pause. Shooting every 5 s, a 15 s pause, then
    shooting again — the selection now covers only the new run. The
    heading says when it restarted and how long the pause was, and the
    Log keeps a line for each restart. A selection that does not
    follow the newest point works the same way, except that its blue
    band stays where you put it: the numbers count from the first shot
    after the newest pause inside it, and the heading says "counted
    from …". Dead shots (3.6) do not count as firing. With conditions on, a shot is a
    sample of a condition value that passes them (the energies), so a
    housekeeping value that keeps ticking through the pause does not
    hide it.

    ZOOM. Drag with the RIGHT button to zoom in on that stretch of
    time. It does not start a selection — before, matplotlib let every
    button drive the statistics selection, so a right-drag did both.
    The magnifier button does the same thing with a box; while
    it is pressed in, the left button zooms instead of taking
    statistics.

    A ZOOM ENDS LIVE MODE. Zooming in while Live runs (right-drag, or a
    drag with the magnifier or the cross) switches Live off, so the
    stretch you are looking at stays put and no new data arrives under
    it. From / To become the window that was on screen. Pressing the
    magnifier or the cross in without dragging does not stop Live. The
    house button switches Live back on; so does "⏵ Live mode".

4.3 THE PICTURE BUTTONS (the graph toolbar)

    One white bar of flat icon buttons in three groups, split by thin
    lines — the look of matplotlib's own graph toolbar, so it reads as
    part of the graph. A button the mouse is over gets a pale blue
    tint; a pressed-in one a stronger light blue, icon still black.

    VIEW
    house       back to the whole period. This also hands the view
                back to the program, so live mode may scroll it again.
                If a zoom switched Live off, the house switches it
                back on.
    arrows      the previous / next view. One shared history: a zoom
                made with the right button lands in it too, so there
                is never a second "back" that disagrees. Greyed out
                when there is no view to go to.
    NAVIGATE
    cross       pan — drag the plot around.
    magnifier   zoom by drawing a box. Pressed in, it takes the left
                button over from the statistics selection; press it
                again and the selection comes back. Pan / Zoom stay
                pressed in through a redraw.
    window      the LOUPE. A small magnified picture of the spot under
                the mouse follows it over the graph. It shows ONE
                value: the one whose line is drawn nearest the mouse
                (it switches as the mouse moves to another line). The
                patch shown is N times smaller than the loupe in both
                directions — time and value — so it is the graph
                magnified evenly, redrawn from the data (sharp, not a
                blown-up picture), in the line's own colour and style.
                Grey dashed cross-hair at the mouse; above it the
                value's name, the exact time (to the millisecond) and
                the value there. It keeps working while a
                selection is being dragged and shows the blue band
                with its edges, so an edge can be put on the right
                second of a two-hour graph. "10×" next to it picks N
                (5, 10, 20, 50). It never takes the keyboard and lets
                every click through to the graph.
    GRAPH
    sliders     MARGINS AND SPACING — a small window, changes show at
                once: gap between a Y-axis title and its numbers, gap
                between Y axes, left edge, right / top / bottom gap,
                gap inside a band. "Undo changes" goes back to the
                values from when it was opened, "Defaults" to the
                program's. Same settings as in Graph settings. The
                gaps are in real screen pixels at any window size; when
                the window or the split changes, the graph is laid out
                again (before, a graph narrower than about 970 px drew
                every gap smaller than set). "Gap inside band" also
                applies to values with Autoscale ticked.
                (It replaces matplotlib's own "subplots" window, whose
                horizontal / vertical spacing spaces several separate
                plots apart — this graph is one plot, so they did
                nothing.)
    axes        Y AXES (since 10.12.2026) — a menu of three, for more
                graph room:
                  Show Y axes        lines, numbers and titles (as before)
                  Hide Y axis names  lines and numbers stay, only the
                                     rotated value names go (since
                                     17.12.2026; replaced "Y axis lines
                                     only", which lost the numbers too —
                                     a saved "lines only" now opens as
                                     this)
                  Hide Y axes        nothing left of the plot; it reaches
                                     the left edge
                With the axes hidden the values stay readable in the
                boxes at the cursor.
                The same menu is on a right-click in the graph — that
                is the way in the focus window (F11) and full screen
                (Ctrl+F11), where this bar is hidden — and as "Y axes"
                in Graph settings. The choice is a graph setting, so it
                holds in every view and is saved with the look profile
                and the preset.
    disk        "Save graph": the graph as PNG / PDF / SVG, without
                the blue band and the table, even while a selection is
                on screen. "Save graph with selection": the selected
                region is saved with its statistics, as a table under
                the graph (title line, a "Shots" row with the shot
                count, then one row per PV in its own colour: N, Avg,
                Std, Min, Max, P-P). Either way
                the picture gets a heading on top: the period shown,
                the moment it was saved, and the names of the values
                in their trace colours. The file name offered is made
                of the period and the save time, e.g. "CSS Logger
                2026-10-07 141500 to 161500 (saved 2026-10-07
                161722).png", so saved graphs sort by themselves.

    Behind the bar sits matplotlib's own toolbar, hidden: it is bound to
    one canvas and rebuilt with every redraw, and the bar's buttons only
    press its buttons. The icons are matplotlib's own pictures, but
    re-inked black by the program for every button state — left to
    matplotlib, a dark Windows theme turns them white on white. The
    loupe and the Y axes button have no matplotlib picture; their icons
    are drawn by the program.

4.3a THE OTHER BUTTONS (on the left, above LOG — see 3.7)

    Clean graph       empties the plot but keeps the frame.
    View ▾            a menu: "Reset view", "Clear selection" (removes
                      the blue region and its statistics; greyed out
                      while nothing is selected), "Axis limits" to type the ranges in
                      by hand, and "Hide all grids". It is a button
                      and not a right-click menu because right-drag on
                      the graph is the zoom.

    Axis limits (in View)
        The time range as a date and a clock, From and To, to the
        second — it used to be a bare number (days since 1970), which
        nobody can type. OK zooms to it, and Back returns.

        The vertical range is set per signal, because every signal has
        its own axis: pick the signal from the list (its colour is
        shown beside the name), then type Y min and Y max. An empty box
        shows the signal's own data range in grey and means "follow the
        data". Several signals can be set before OK. These are the same
        numbers as the Y min / Y max cells in the list under the graph,
        so they stay after the next redraw — the old dialog set one
        unnamed axis and the next refresh put it back. "Fit to data"
        empties both boxes for the signal shown.

    Reference lines
        Horizontal lines at heights you choose — a limit, a target, a
        previous day's average — and vertical lines at times you choose
        (see "Vertical lines" below). The window has one part for each.

        A line can be tied to one signal. That matters here: every
        signal has its own vertical scale squeezed into its own band,
        so a line that belongs to nobody sits at the height of the
        first signal and means nothing for any of the others. Tie it
        to a signal and it is drawn on that signal's scale, where the
        number you typed is the number you meant.

        Each line has a name, the signal it belongs to, the height, a
        colour (black to start with), a style (the list shows a picture
        of each: solid, dashed, dotted, dash-dot) and a thickness. Lines
        can be moved up and down the list with the arrows, or deleted
        with the red cross. The name is written next to the line in
        the graph, so a line is never anonymous. "Crossing" says which
        side of the line is over the limit — above (the default),
        below, or off — for Limit crossings.

        "+ Add horizontal line" adds an empty row to fill in by hand. A
        row needs a Y value; one left without it is not kept.

        "+ Add by clicking in the graph" places a line by eye instead
        of by typing a number. The ⊹ button on each row starts the same
        thing. Either way the window closes for the clicks, keeps what
        you have typed so far, and the placed line is added at the
        bottom of the list as a new row. It is two steps and the
        program says which one you are on:

          Step 1  Click the vertical axis of the signal you want — its
                  numbers down the left-hand side — or click its
                  curve. Everything else is greyed out. For a vertical
                  line, click the time axis under the graph instead.
          Step 2  Click in the graph at the height the line should
                  sit (or, for a vertical line, at its time). Now the
                  axis columns are greyed out instead — except the
                  chosen signal's own column, which is tinted in its
                  colour, and its curve is drawn thicker while the
                  other curves fade, so you see what the line is being
                  added to.

        The line then appears back in the list, where it can be named
        or nudged. Esc, or the Cancel button in the blue strip, backs
        out at any point. While you are placing a line, dragging for
        statistics and dragging to zoom are switched off so a click
        cannot do two things at once; both come back afterwards.

        Vertical lines (since 17.12.2026). A line at a time — a shot, a
        change, the start of a test. Each has a name, an Anchor, the
        time, a colour, a style and a thickness. The Anchor says how
        the line behaves while Live scrolls the graph:
          Fixed time   the line stays at that moment (typed as
                       2026-12-17 14:32:10) and slides to the left with
                       the data, like the notes do
          Before now   the line stays so many minutes before now, so it
                       keeps its place on the screen while the times
                       under it change
        Switching the Anchor keeps the line where it was: a fixed time
        becomes "N min before now" and back. The name and the time (or
        "N min ago") are written at the top of the line. "+ Add vertical
        line" adds a row to fill in; a click on the time axis in step 1
        of "+ Add by clicking in the graph" places one by eye. Vertical
        lines take no part in Limit crossings.

    Limit crossings
        Every stretch in which a signal was over one of its reference
        lines, over the whole loaded period: the line, the signal, the
        start and end, how long, the peak and when it came, and how
        many samples were over. Double-click a row and the graph zooms
        to it.

        It works in two steps. The thinned data's band says WHERE a
        crossing can be — its highest value is the recorded one, so no
        crossing is missed. Only those stretches are then read sample
        by sample, which gives the exact times at a small cost: a year
        of SBW4 with a line at 100 took 1.4 s and found two crossings.
        When a signal is over the line so often that this would mean
        reading more than a week of raw data, the times are given to
        the thinned stretch instead, marked ≈, and the Log says so;
        zoom in or shorten the period for exact ones. Conditions are
        not applied here — every archived sample counts.

    Conditions
        One row per condition: a tick to switch it on or off without
        losing it, the value, and the kind — Between (min … max, either
        may be left empty), Target ± %, Target ± value, At least, At
        most. Beside each row: how many of the loaded rows it keeps on
        its own (red when none). A box that is not a number turns red
        and is ignored. Changes apply at once — the window only has
        Close. A row survives only if every switched-on condition value
        is present AND passes; everything else is dropped from the
        table, the graph AND the export.

        Two deliberate details:
          - If the whole window fails the conditions, the table stays
            empty rather than quietly showing you unfiltered data.
            The line under the table says so in dark ink — it names
            the conditions and counts the rows they threw away — and
            the XY tab says the same instead of blaming the two
            channels you picked. The Log has it too.
          - THE GRAPH STILL SHOWS THE LAST GOOD VALUE. With the laser
            off, every shot of the window fails the energy conditions,
            and so does the value from just before the window — the
            graph used to come up empty. The program now looks back
            (up to 14 days) for the last shot that passes the
            conditions and draws every signal as a flat line at its
            value from that shot. A yellow note at the top of the
            graph says so and gives that shot's date, time and age,
            so an old value is never mistaken for a fresh one. The
            same last good shot is where a line starts at the left
            edge whenever the value just before the window fails.
          - A condition on a value that has no data at all in this
            window is skipped, logged, and named on the graph: "Not
            applied (no data in this period)". Its last value from
            before the window does not count — over a month of 2025,
            when PTM1, PCM4 and PAP1 recorded nothing, a months-old
            reading used to throw away every row at the end of the
            load, after the data had already been shown while loading.
          - OVER A LONG PERIOD A POINT STANDS FOR A STRETCH OF SHOTS
            (about 10 minutes). It is kept when any part of that
            stretch — from its lowest to its highest recorded value —
            passes the condition, not judged by its average. A stretch
            with a few good shots among laser-off ones has an average
            below the limit, and a day with something important on it
            used to vanish. Zoom in: the zoomed stretch is read again
            and judged shot by shot (to the sample at about an hour).

        Computed values can be used as condition values.

        APPLY CONDITIONS (the tick box under the Conditions button)
        switches all of them on or off in one go, keeping the rows.
        Off shows every shot — trigger shots, ramps, everything outside
        the limits — and on filters again.

        The conditions now hold everywhere the data is shown. In Live
        mode every refresh used to draw the raw samples again, so a
        rejected shot (SBW4 under 0.15, say) was back on the graph a
        moment after the filter had removed it. Also fixed: the value
        from before the window is not drawn when it fails, and the
        Min / Max / Mean / Count in the settings table count only the
        points that pass. The shaded min–max band of a kept point is
        its whole recorded range, so a spike is never hidden.

        Zooming in reads finer data also with the conditions on and
        with "Keep steps every" at its 1000 — that box stops it only
        when the waveplate value is loaded and the filter really acts.

    Graph settings
        Fonts. Y axes: Shown / Names hidden / Hidden (see 4.3, the axes
        button). The spacing of the axis columns (they now start packed
        closer: 3 px between a title and the axis to its left). The time stamps
        along the bottom: how many, or a fixed spacing from one
        second to one day, and whether they show seconds. The plot
        margins, as percentages of the picture. The cursor boxes, and
        how the boxes of the signal under the mouse stand out (see
        4.2).

        THE TIME STAMPS. Left on "Automatic", they show as much of
        the clock as the spacing warrants and no more: seconds only
        while the stamps are seconds apart, the clock alone once they
        are minutes apart, and the date alone once they are days
        apart. Over more than one day, with stamps less than a day
        apart, the axis has two rows: the clock on top at every stamp
        (midnight included, "00:00"), and under it one date per day,
        centred in that day (left out where only a sliver of a day is
        in view). Before 30.10.2026 the date sat over the first stamp
        of each day, which cost so much room that a fortnight was
        labelled only every second day. When "06:00" fits only every
        12 hours or worse, the clock is written short ("06h") if that
        brings it down to every 6 hours or finer. Over a few months
        the year joins the date, because a year-long period would
        otherwise open and close on the same "09-02".

        The marks under the axis come in sizes — day start, 6 hours,
        hour, 15 minutes, 5 minutes, 1 minute — and a size is drawn
        only where its marks stand at least 9 px apart (it was 5 px,
        which drew a fortnight's hours as a solid comb). So a
        fortnight shows days and 6 hours, an hour every minute.

        "How many" is "auto" to start with: as many stamps as fit side
        by side at the graph's width, measured from the real text (an
        hour on a wide screen is stamped every 2 minutes). A number
        there is an upper limit. The old defaults (8, 12) saved by an
        older version are moved to "auto" once; set a number again by
        hand and it stays.

        Both ends of the period are always stamped, and an automatic
        stamp landing too close to one of them is dropped rather than
        written over it. The two outer stamps are also pulled inside
        the plot instead of being centred on its edge. Those two
        rules are what fixed the stamp on the right being written
        over its neighbour.
        The live speeds (section 3.5). And a couple of switches that
        trade detail for speed — minor tick marks are off by default
        because with a dozen stacked axes they are the single most
        expensive thing in a redraw.

        One thing the bottom margin does on its own: it is a
        percentage of the picture, but the time stamps and the "Time
        (Prague)" title under them are a fixed size in points. Opening
        the statistics strip shortens the graph by well over a third,
        and that percentage then stopped being enough — the title was
        cut in half. The gap now grows as far as it must to keep the
        title readable and goes back to your setting when the room
        returns, so no space is wasted either way.

    Font / Detail
        The font size, and how many points per PV are read for the
        period (up to 20 000; "all" = every sample as archived,
        slow for long periods). A million samples cannot be drawn as
        a million points; the question is only whether the reduction
        is done deliberately. Each drawn point keeps the lowest and
        highest value behind it (the light band), so the detail
        changes, never the extremes. Zooming in reads finer detail
        by itself. (This used to be called "Avg to"; nothing is
        averaged away.)

4.4 THE SIGNAL LIST BELOW THE GRAPH

    One row per value: show, the display name, the colour, the value
    under the cursor, the vertical minimum and maximum, autoscale,
    the line width, the line style, the point style, the point size,
    the transparency, smoothing and grid.

    POINT AT A ROW. Rest the mouse on a row for one second and that
    signal's line stands out in the graph: twice as thick, every other
    line faded to about a third. Moving to another row moves the
    highlight at once; moving off the table puts every line back
    exactly as it was set. Nothing is reloaded or rebuilt — the zoom
    stays. A row whose Show is unticked highlights nothing.

    GROUP TICK BOXES. With custom (ƒ) PVs in the list the rows are
    grouped under the "Original PV" and "Custom PV" headings. The tick
    box beside each heading shows or hides the whole group at once —
    one redraw, not one per row. Ticked = all of the group shown,
    empty = none, a bar = only some (a click then shows them all).

    SHOW UNTICKED = NOT READ. A value with Show unticked is not read
    from the archiver at all — not at the load, not on any Live poll
    — so it costs nothing and cannot slow Live down. Its row stays in
    this list. Tick Show again and only that value is read for the
    period on screen and drawn in. Three exceptions are still read
    while hidden, because the program needs them: a value used by
    Conditions, a value a shown custom (ƒ) PV is computed from, and
    the Waveplate (master) PV.

    HOW MUCH ROOM IT TAKES. The graph is what the tab is for, so the
    list opens on about four or five rows — roughly a quarter of the
    height, the graph keeping the other three quarters — and scrolls
    for the rest. It used to open tall enough for every row it had,
    which on a dozen signals left the graph a strip.

    Drag the grey bar between them for more rows or fewer, and the
    program leaves it alone from then on: before, the next window
    resize or table refresh put its own size straight back and the
    drag looked like it had not registered. Popping the graph out with
    F11 and docking it again starts over from the default split,
    because the list is rebuilt with it.

    It can be dragged taller only as far as it has rows to show, and
    never past half of the height: the graph always keeps the other
    half. Beyond that the list scrolls.

    Line style is solid, dashed, dotted, dash-dot or none. Point style
    is auto, none, or one of ● ○ ▲ ■ ✕ +, with its own size. "Auto" is
    what the program has always done: a small dot, but only while the
    markers switch in Graph settings is on and the curve is short
    enough for the dots to be readable. Choosing anything else settles
    it for that one signal and ignores the global switch.

    Switching the line off and the points off would leave nothing to
    look at, so in that case the line comes back as solid.

    GRID, one per signal. Tick it for as many signals as you like:
    each ticked signal gets its OWN horizontal grid, drawn in that
    signal's colour and with its own kind of line — solid, dashed,
    dotted, dash-dot, long dashes, and so on down a fixed list. The
    colour says which signal a grid belongs to and the line pattern
    says it a second time, which still works where two colours sit
    close together. The tooltip on the tick box names the pattern that
    signal has been given.

    Ticking or unticking Grid (or "Hide all grids" in View ▾) only
    switches the grid lines. The graph is not rebuilt, so the zoom, the
    view and Back / Forward stay exactly as they were; it used to
    redraw everything and jump back to the full period.

    The upright time lines are shared and drawn once, faintly, in
    grey: every signal shares one time axis, so there is nothing to
    tell apart.

    Why this needed fixing: the tick boxes were always independent,
    but at drawing time every one of them was collapsed into a single
    yes/no and one grid was drawn on the first signal's scale. So
    ticking the second, third or fourth box appeared to do nothing at
    all, and there was seemingly no way to have more than one grid.

    Grids are drawn underneath the curves. With the axes stacked the
    way they are, a later signal's grid would otherwise be painted
    across an earlier signal's line.

    No signal starts with its grid ticked, since each one now adds
    lines of its own.

    Six more columns are available but start switched off:

        Unit    the engineering unit the archive reports
        Last    the newest value in the loaded range
        Min     the smallest, over the whole loaded range
        Max     the largest
        Mean    the average
        Count   how many samples were recorded

    Count is the quickest way to find a signal that is not recording:
    it reads 0.

    THE ORDER OF THE SIGNALS

    Drag a row up or down with the left button. After a few pixels a
    blue line shows where it will land; let go and the row moves there,
    the graph redraws with its Y axes in the new order (no reload — the
    data is already here) and the moved row stays selected. Several
    selected rows move together. Original PVs and custom PVs each stay
    in their own group under their divider row.

    This order belongs to the table and the graph only. The PV list on
    the left keeps its own order (that list decides what is loaded).
    The order is remembered between runs (plot_order in the settings
    file); a PV that has never been placed comes after the placed ones.
    A signal keeps its colour when it moves.

    THE COLUMNS THEMSELVES

    Drag a heading sideways to put that column where you want it. A
    blue upright line shows where it will land when you let go.
    Right-click the headings for a list of every column with a tick
    next to the ones on screen. "Reset columns" — on the left-hand
    side under PV TABLE, and the last entry in that menu — puts the
    order, the widths and the selection back to how they started.

    When there are more columns than fit, the list scrolls sideways
    rather than squeezing everything into nothing. The signal name and
    the empty spacer at the end cannot be hidden.

    LOOKS

    The PROFILES section (left-hand side) keeps the whole appearance under
    a name, the way PRESETS keeps channels:

      every signal's colour, line width and style, point style and
      size, transparency, smoothing, grid, Y range and Autoscale, and
      whether it is shown (Show);
      the reference lines;
      the PV table under the graph: column order, widths, hidden
      columns, and its height once you have dragged the handle;
      graph settings (fonts, margins, time stamps, cursor readouts);
      the statistics strip (All / One row / Hide) and the loupe;
      the window: its size and place, or maximised.

    Detail (points per PV) is not part of a look: it changes what is
    read, not how it looks.

      the box          pick a look and all of it is applied at once
      Delete           removes the picked look, after asking
      Save             writes the look on screen into the picked look
                       (on Default it asks for a name instead)
      Save as new      asks for a name; an existing name asks before
                       it is replaced
      More             Export to file / Import from file (carry a look
                       to another PC; Import only puts it on screen),
                       Reset columns

    Default is built in and cannot be deleted: automatic colours,
    every signal shown, the starting line, axis and graph settings.
    Names given to signals and the reference lines stay as they are.

    The looks are shared by all stations (cpva_looks.json beside the
    presets). The look you picked last is remembered per user and
    comes back at the next start; each setting tab remembers its own.
    A signal the look knows gets its look also when it is loaded
    later. Changes not saved into a look are gone at the next start.

    Edits are collected and drawn once, when you stop clicking, so
    ticking six boxes costs one redraw rather than six.

4.5 THE POPOUT

    F11 puts the graph in its own resizable window; Ctrl+F11 makes it
    fullscreen. The same shortcut docks it back. The window opens where
    you last left it, at the same size (unless that place is on a
    monitor that is no longer connected).

    The window has no title bar. Press the left button anywhere on the
    graph and drag to move the window; drag the dark frame round it (or
    a corner) to make it bigger or smaller. Because the left button
    moves the window here, the left-drag statistics selection does not
    work in this window — dock it back for that. Right-drag still zooms.

4.5a FULL STATISTICS

    The selection statistics heading has a "Full statistics" button
    while the cards are shown (not under "Hide"). It opens a window
    with one tile per signal of the selection:

      * a histogram of the values. The solid line is the average, the
        dashed one the median, the grey band ±1 σ. A state signal gets
        a bar per state instead.
      * the values over time, with the straight line fitted through
        all of them (the dots are thinned to 4000 for drawing; the fit
        uses every value).
      * N, average, median, Std and P-P (as % of the average), min,
        max, Trend = slope of that line per hour (in the signal's units
        and in % of the average), and Change = how far the line moves
        from the start of the selection to its end.

    The values are exactly the ones the cards count: the same
    conditions, the same exact read of a thinned period. Double-click
    a tile for one signal on the whole window; "All signals" goes
    back. The window follows the selection (a new region, a live
    selection's new shots), redrawing at most every 2 seconds.

4.5b NOTES ON THE GRAPH

    A note is a short text pinned to the time axis — one moment or a
    stretch of time. Notes are shared: every station sees every note
    on any graph whose period contains it, whatever signals it shows.

      add        right-click in the graph WITHOUT dragging (a right-
                 drag is still the zoom) → "Add note at hh:mm:ss", or
                 "Add note to the blue selection" for a stretch. The
                 window lets you correct From / To before OK.
      read       a dashed violet line, a light violet band for a
                 stretch, and the first line of the text in a label at
                 the top (labels close together stack in rows). Hold
                 the mouse on the label or the line for the whole text,
                 who wrote it and when (and who edited it last).
      change     right-click on the note → Edit / Delete.
      list       "Notes" in the GRAPH group: every note, with Add,
                 Edit, Delete and Refresh. Double-click a row to see
                 the note in the graph (a note outside the loaded
                 period loads a period around it and switches Live
                 off).
      hide       "Show notes in the graph" — in the right-click menu
                 and in the list window.

    Each note is one small file on the scratch share
    (\Software\CSS Logger\notes). Delete only marks the file as
    deleted; nothing is removed from the share. Notes written on
    another PC appear within about half a minute. When the share
    cannot be reached, a new note is kept only until the program is
    closed, and LOG says so.

4.5c VIEW CODE

    "Copy view code" (PROFILES) puts a short code, e.g. CSSL-7K4QX2,
    on the clipboard; "Open view code" opens one in a new setting tab
    named after the code. It carries the whole view of the tab:

      * the values in the list, their display names, colours, lines,
        points, Y min / Y max, Show ticks and the PV table's columns,
      * the custom PVs that are shown or used by a condition, with
        their formulas and every custom PV they are computed from,
      * conditions (and Apply conditions), ramp / waveplate settings,
        reference lines, graph settings, Detail, the statistics strip
        mode,
      * the period on screen as a FIXED period (a Live tab is frozen
        at the moment of copying), the zoom, the blue selection and
        the inner tab (Graph, XY Plot, …).

    Not carried: the window size and position (the receiver's screen
    is their own).

    A custom PV the receiver already has under the same name and the
    same formula is used as it is. One with the same name but another
    formula is added as "<name> (CSSL-…)" and the view uses that one,
    so nobody's formula is changed.

    The code points at a small file on the scratch share
    (\Software\CSS Logger\views). When the share cannot be reached the
    code is long instead — "CSSL:" followed by the whole view packed —
    and it works without the share. A code pasted with words around it
    ("have a look: CSSL-7K4QX2") is found anyway; one already on the
    clipboard is offered when the Open window comes up.

4.6 A SMALL BUT IMPORTANT DETAIL

    The mouse wheel does not change a number box or a dropdown just
    because the pointer happens to be over it. A field only reacts to
    the wheel once you have clicked into it; otherwise the scroll
    goes to the panel underneath, which is what you meant. Scrolling
    past a settings row used to silently change it. Tabs and
    calendars never react to the wheel at all: the wheel over a
    calendar used to flip the month and move the chosen day.

    Changing how a signal looks in the PV table (Width, Style, Points,
    Size, Alpha, Y min / Y max, Autoscale, Smooth, Display Name) shows
    on the graph at once, without redrawing it, and a zoomed view
    stays zoomed. Moving a PV up or down or removing it uses the data
    already loaded; only a NEW PV is read from the archive.

    Nothing pops up on its own later. Limit crossings opens its
    window at the click and fills it when the search ends. A long
    export writes its result ("Finished" or the error) into its own
    progress window and the Log tab instead of a new message box.


=================================================================
5. COMPUTED VALUES
=================================================================

5.1 WHAT THEY ARE

    A new signal defined by a formula over the loaded ones. The
    values are referred to by letters: A, B, C and so on, in the
    order they appear in the list. So

        compressed beta = A * 0.749

    is a new column equal to the first value times 0.749.

    What a formula may use: the letters, numbers, + - * / and
    brackets, comparisons (> < ==), "A if A > 0 else B", the
    functions min, max, abs, round, and math.sqrt, math.log and the
    other math.… functions. A power (**) needs a small plain number
    as its exponent (A**2). Anything else is refused when you press
    OK, with the reason — and a formula that arrives in a view code
    and breaks these rules is not added (the LOG says so).

5.2 THE THING TO UNDERSTAND ABOUT THE LETTERS

    The letters are positions in the list, and the list changes — you
    load another preset, you remove a value, you reorder them. If the
    formula only stored "A", its meaning would change every time the
    list did.

    So each formula also stores WHICH VALUE each letter stood for,
    and that is what is actually computed. The letter you SEE can
    therefore change between sessions while the formula keeps its
    meaning:

        "compressed beta = SBW4 * 0.749"
        shows as A*0.749 when SBW4 is first in the list
        shows as H*0.749 when SBW4 is eighth

    Same value, same result. Only the stored value names are
    permanent.

5.3 THE TWO TABLES IN THE DIALOG

    Available channels
        The automatic letter assignment for the list exactly as it is
        loaded now — the letters follow the list. The Channel name of
        a real PV can be typed over here (double-click it); it is the
        same Display Name as in the PV table and is used everywhere
        after OK. An emptied name goes back to the automatic one. A
        custom PV is renamed in its Name box instead.

    What each letter means
        One row per letter per formula, with the value behind it.
        Pick a different value there to re-point that letter, and the
        expression is rewritten to match, so it stays honest about
        what it reads.

5.4 A VALUE A FORMULA NEEDS BUT THAT IS NOT LOADED

    It appears in both tables, marked "not loaded". Its column stays
    empty and the Log says why. The binding is KEPT, not silently
    re-pointed at whatever now happens to hold that letter — which
    would be the one behaviour capable of producing a wrong number
    that looks right.

    The same goes for a letter typed while no value had that letter:
    it stands for nothing until you pick a value for it, and the
    formula stays empty until then.

    Renaming a formula keeps every formula built on it working — the
    new name is carried into them when you press OK.

5.5 SBW4 HAS TWO NAMES

    The SBW4 energy is archived under two names that take turns:
    HAPLS-ENER_IN_SBW4_LT5_DIAG2:Energy and L3-SBW4-PM311:Energy.
    Whichever of the two is in the PV list, every day is read under
    the HAPLS name first; a day with nothing under it is read under
    the L3 name — while the load runs, not after it. The result is
    shown as the one SBW4 line, so every formula built on SBW4
    (Beta/Green, Comp. Beta Output, Back Reflection Ratio) covers both.
    The Log says how many days came from the L3 name.

    "Nothing under it" includes a day the archive makes up: asked for
    a thinned day a name holds nothing for, it answers with a flat
    line of 144 points of one value instead of with nothing. That flat
    line hid the L3 name's real data for 12.-29.08.2026 until October
    2026; it is now recognised and the other name is asked. A day
    neither name holds is left empty.

    Both names in the list as two separate values: each is read
    exactly as named.


=================================================================
6. THE OTHER TABS
=================================================================

6.1 XY PLOT

    One loaded value against another, as a scatter. This is the tab
    for "does this depend on that", which a pair of time plots cannot
    answer. Pick the two from the lists at the top; the plot redraws
    as soon as either changes. It has the same picture buttons as the
    main graph, and dragging a rectangle with the right button zooms.
    "Clean XY" removes the points and keeps the frame.

    PAIRING THE TWO UP. A point is one shot in which BOTH values were
    recorded. A value recorded a few milliseconds after the other one
    (an energy usually is) still counts for its own shot. A value from
    an earlier shot is never used. Until October 2026 the last known
    reading was carried forward for minutes. That paired a low SBW4
    reading from one shot with a full-power PTM1 reading from another,
    which drew points that never happened. The points pass the same
    filters as the shot count of a selection: Conditions, "Keep
    multiples of" and the dead-shot rule. The caption says how many
    points came out of how many shots.

    A PERIOD LONGER THAN ONE HOUR is loaded as 1-minute archive
    averages, not single shots. A strong shot among weak ones then
    shows up as a small average (several joules of SBW4 came out at
    about 0.3 J). The caption under the XY plot says so in dark orange
    ink. Load one hour or less to see every shot.

    THE COLOURS say how far through the period each point is, from
    dark blue through purple to red. Built by hand rather than taken
    from the ready-made ranges: those end in a pale yellow that is
    almost invisible against white, which hid the newest points —
    usually the interesting ones. Nothing in this range is pale. The
    dots also carry a hairline dark edge and shrink as the count
    grows, so a dense cloud can still be read as points rather than
    as one blob.

    IT KEEPS UP BY ITSELF. In live mode the cloud grows with every
    refresh, and pressing Conditions thins it out at once. It used to
    do neither: the rows behind it were kept fresh all along, but
    nothing ever redrew the plot, so the only way to see new points
    was to switch the whole tab off and on again. Now the same live
    refresh that fills the table also refreshes the cloud, and the
    Conditions button does the same job from the XY tab as it does
    from the Graph tab.

    Only the tab you are looking at is redrawn. A hidden XY tab is
    marked instead and caught up the moment you switch to it, so a
    plot nobody is watching costs nothing several times a second, and
    what you do see is never an old picture.

    ONCE YOU HAVE ZOOMED, the view is yours: a live refresh adds the
    new points but leaves the axes where you put them. The house
    button hands the view back and the plot follows the cloud again.

    BACK AND FORWARD work after a rectangle zoom. Both views now go
    onto the toolbar's history — the one being left, so Back returns
    to it, and the one being entered, so Forward comes back. Only the
    first used to be recorded, and since the buttons are switched on
    purely by where the toolbar sits in that history, both stayed
    greyed out after the first zoom.

6.2 PV TIME PLOT

    THE QUESTION IT ANSWERS is "how did this value behave day by day",
    over days that need not be next to each other. It reads the
    archive itself, whole days at a time, and is independent of the
    period the Graph tab is showing.

    PICK DAYS opens the same calendar the rest of the suite uses: a
    click takes one day, Ctrl+click adds days one by one, and
    Ctrl+Shift+click takes a stretch. The tab opens on the last five
    working days. Weekends are not offered on purpose — nothing is
    archived there.

    Y VARIABLE is any channel in the PV list on the left, including a
    computed one. The channels do not have to be loaded in the Graph
    tab; the list is what the tab reads.

    DAILY DISTRIBUTION draws one shape per day — a violin, at its
    widest where most of the shots were, with the median marked in
    red. A day that ran at two different levels shows as two humps,
    which a daily average and an error bar hide completely. A day with
    fewer than two shots is left out and said so in the caption.

    RAW SHOTS draws every shot on a real time axis instead. Each day
    is its own run of points, so no line is dragged across the gap
    between two days that are not neighbours.

    ONE POINT PER MEASUREMENT of the chosen value, and no more: the
    conditions are read at those moments, holding their last value.
    Without that, a slowly-changing channel like the waveplate would
    add points of its own and the same number would be counted into
    the distribution several times over.

    CONDITIONS sit in their own window, opened by the "Conditions"
    button in the row at the top of the tab. The button shows how many
    are in force — "Conditions (2)", or "Conditions (off)" when they
    are switched off. The window can stay open: the plot behind it
    redraws as the rows change. These rows belong to the PV Time Plot
    alone. They work like the rows of the Conditions window (section
    on Conditions above): on/off tick, value, kind (Between, Target
    ± %, Target ± value, At least, At most, Outside) and how many
    shots each row keeps on its own. "+ Add condition" adds a row. A
    new row starts switched off, because a filter that appears already
    active would empty the plot for no stated reason; it switches
    itself on as soon as you type a number into it. The same goes for a
    saved row that is off and has no numbers yet — before, such a row
    stayed off when a limit was typed in, so an SBW4 0.15 J limit typed
    into it never filtered and the trigger shots stayed on the plot. A
    row with limits that you switched off yourself stays off. The rows
    are kept for next time. The caption always says which conditions
    were in force and how many shots of how many survived them.

    "Apply conditions" above the rows switches all of them off and on
    again without losing them. "Copy from Graph conditions" replaces
    the rows with those of the Conditions window.

    A condition value (the SBW4 energy, say) is read up to 137 ms
    after the shot, as in the Graph tab: it is often archived a few ms
    after the shot's other values, and reading it exactly at the shot
    used to give the previous shot's energy.

    IT REDRAWS BY ITSELF. Changing the value, the days, the mode or a
    condition redraws the plot a moment later — no button to press.
    "Refresh" draws again on request (for example to pick up today's
    newest shots). The dates along the bottom are written upright,
    date over weekday; with many days only every second or third is
    written.

    WHAT IT COSTS. A day of eight channels is about fifty requests and
    two or three seconds; a week is read while you watch, a month is
    worth starting and leaving alone. While days are being read, a
    green bar under the plot shows how far the reading has got (it
    moves within each day, not only when a day is finished); it
    disappears when the plot is drawn. Every day that has been read
    stays in memory for as long as the program runs, per channel, so
    changing the Y value, adding a condition or retyping a target
    redraws at once. Only a day — or a channel — that has not been
    read yet is fetched, and pressing Refresh in the middle of a
    long read keeps everything already fetched.

    A CHANNEL THAT REPORTS RARELY (a waveplate, a valve) can have its
    last change hours before the day starts. Its value still holds, so
    the value from before the day is fetched and carried in, instead of
    leaving the morning's shots blank and having a condition drop them
    all.

6.3 TABLE

    Every merged row. Only the newest few thousand rows are actually
    drawn, to keep the window responsive — the export, the graph and
    the scatter always use all of them.

    The columns are the values that are on the GRAPH. Switch one off
    in the list under the graph and its column goes too, so the table
    can never disagree with the picture. A value with nothing in the
    period at all — no sample and no earlier value to carry in — is
    left out rather than shown as an empty column. A value that is a
    word (a beam fate) has no line on the graph but does have a
    column: a table of shots is where it belongs.

    A value that did not change inside the period is not blank. The
    last value it had BEFORE the period is carried across it, in every
    row, the same carry-forward the graph draws. Formulas are computed
    from those carried values too, so a computed value is no longer
    empty for a period in which its sources happened to stand still —
    which is what made every formula look broken on an old period.

    Right-click a row to copy it or to open its image. Double-click a
    cell containing an image path to open that frame.

6.4 LOG

    What the program did, and every problem it decided not to shout
    about: conditions that were skipped, formulas that could not be
    computed, the live window being shortened, rows dropped by a
    filter. When a result surprises you, read this first. "Clear log"
    empties it.


=================================================================
7. EXPORT
=================================================================

"Export table", under the table, opens one window with two lists and
three switches.

7.1 THE TWO LISTS

    Channels to export
        The COLUMNS of the file. It opens with exactly the values that
        are on screen — the same rule as the table: what the graph
        shows, nothing switched off, nothing with an empty column.

    Channels that define a shot
        The ROWS of the file. This is the question that decides whether
        the file is a table of shots or a table of "something was
        written here".

        Only a value that is recorded once per shot can say when a shot
        happened. The diagnostic energies do that. A shot rate, a
        timing or state word, a beam fate, a valve or shutter position,
        the waveplate — these are written at their own pace, whenever
        the control system feels like it, and letting them mark shots
        multiplies the file: one measured window of eight minutes held
        sixteen real shots and two thousand two hundred rate samples.

        They are still exported. Every shot carries the last value each
        of them had at that moment, exactly like the carry-forward on
        the graph. They simply do not add rows.

        The program ticks the numeric diagnostics and leaves the rest
        unticked, going by the name (rate, timing, fate, state, status,
        mode, enable, open, close, shutter, valve, position, raw
        position, temperature, pressure, flow, alarm) and always
        leaving out the master value and the computed ones. It is a
        starting point, not a verdict — tick and untick freely.

7.2 THE SWITCHES

    Rows
        "Every shot in the window — reads the archive again" goes back
        to the archive for the whole period in FULL detail. This is
        what you want for data: the graph is thinned to a couple of
        thousand points per signal for drawing, and exporting that
        would be exporting the picture, not the measurement.
        "The rows already on screen" writes the merged rows as they
        are, instantly, with no reading at all.

    Keep only rows that pass the Conditions
        The same filter as on screen. Available for the re-read; the
        rows on screen have already been through it.

    Decimal comma
        Writes 1,5 instead of 1.5, for an Excel set to Czech.

7.3 WHAT IT WRITES, AND HOW LONG IT TAKES

One time column (to the millisecond, Prague time), then one column per
value, headed with the same name the value wears on the graph. A
semicolon between the columns and the separator announced on the first
line, so Excel opens the file directly instead of showing an import
wizard. A value that is a word — a beam fate — is written as the word,
quoted if it contains a semicolon itself.

Numbers are written with ten significant digits, so nothing is rounded
away, and 0.1+0.2 comes out as 0.3 rather than 0.30000000000000004.

A year is a legitimate period. The period is read a couple of hours at
a time and each piece is appended to the file straight away, so the
file can be far larger than the computer's memory. The window on top
says which day it is on and how many shots are written so far, and
Cancel stops it — everything already written stays, and the Log says
where it stopped.

While it runs you can keep working. It is reading the archive, though,
so if Live mode is on the two are competing; the Log says so.


=================================================================
8. WHAT IS STORED NEXT TO THE PROGRAM
=================================================================

  the main settings file      window state, the last time range, the
  (cpva_explorer_config.json) conditions, the master value, the graph
                              settings
  the looks file              the looks of the PROFILES section, shared
  (cpva_looks.json)           by all stations (made at the first Save)
  the presets file            named value lists
  (cpva_presets.json)
  the conditions presets      named filter sets
  (cpva_conditions_presets.json)
  the computed values file    the formulas and their bindings
  (custom_pvs.json)

Deleting those resets the program to its defaults. Nothing about a
particular load is saved.

These shared files are saved safely: the new content is written next
to the old file first and only then put in its place, so a crash or a
lost network never leaves half a file. A file that exists but cannot
be read (damaged, or the share hiccuped) is never saved over — the
program works with its defaults and the LOG says so.

Per user, in %APPDATA%\CSS Logger:

  window.json                 the window's size and place on screen
  logger_tabs.json            the setting tabs (section 1)
  css_logger.log              the installed program's error log: when
                              it misbehaves or closes by itself, this
                              is the file to send. Kept small (2 MB,
                              plus two older copies .1 and .2)

On the scratch share (\Software\CSS Logger\shared), shared by every
station — "shared" is the subfolder a deploy never removes:

  notes\<id>.json             one graph note each (4.5b)
  views\CSSL-XXXXXX.json      one view code each (4.5c)

Until 10.12.2026 these sat in \Software\CSS Logger\notes and \views.
Files found only there are copied into "shared" when the program
starts; the old folders are left as they are.


=================================================================
9. WHEN SOMETHING GOES WRONG
=================================================================

  A value loaded no data
      Either it genuinely has none in that window, or it has not
      changed for longer than the carry-forward search reaches back
      (about a month). The Log distinguishes the two.

  The table is empty after loading
      Almost always the Conditions, and the line under the table now
      says so outright: which conditions were in force and how many
      rows they threw away. The Log has the same. That the table is
      left empty rather than unfiltered is deliberate.

  The XY plot draws nothing and Plot XY looks dead
      The cloud is built from the table's rows, so if the Conditions
      emptied the table there is nothing to draw. The line under the
      plot says which it is: the conditions, or two channels that
      really are silent in this window.

      A condition can now also judge a value that has no sample inside
      the period, because the value carried in from before it is a
      real value. Before, such a condition was skipped and said so in
      the Log. So a condition on a value that was last left outside
      its range — a closed shutter, a laser that was off — empties the
      table, which is the honest answer.

  A computed value's column is empty
      A value the formula needs is not loaded, or the formula has a
      syntax error. Both are in the Log, and the dialog marks the
      missing value. It is no longer caused by the sources standing
      still: the last value from before the period is carried in and
      the formula is computed from that.

  A computed value has no column at all
      Then it cannot be computed anywhere in this period — one of its
      values is not in the list and has no earlier value either. The
      Log names it. A column that would be empty from top to bottom is
      left out on purpose.

  I asked for a long period and got the last hour
      Turning the calendar to another month used to leave the chosen
      DAY where it was, so February looked selected while the dialog
      still held today — and with the clock boxes untouched that is
      the period you started from. Fixed: the day follows the month
      you turn to. Whatever happens, the blue line at the bottom of
      the dialog spells out the two moments OK will hand back; if it
      does not say what you meant, OK will not either.

  Live mode is falling behind
      Too many values, or too long a window. Under Graph settings →
      Live speed, "Table refresh" is the one that costs: rebuilding
      the table walks the whole history. Raising it to two or three
      seconds leaves the graph moving as before. If that is not
      enough, shorten the list, or untick Show for the values you do
      not watch — those are then not read at all.

  The graph moves in jumps instead of gliding
      Each picture of a dozen values takes about half a second to
      draw, and the program keeps the window free about two thirds of
      the time, so with many values the graph steps forward every
      second or two. Fewer values shown (Show unticked), or a smaller
      "Detail", both help.

  My selected region and its statistics disappeared
      They should not, and no longer do — see section 4.2. They are
      only dropped deliberately, or when the new period does not
      overlap the region at all.

  A long load is very slow
      A busy signal over a long period still means many requests
      (section 2). Reduce the window, reduce the list, or let the
      thinning do its work.

  Nothing loads at all
      The archiver is not reachable from this computer. Nothing will
      load, the PV Time Plot tab included — it reads the archive too.

  The PV Time Plot says "add a channel to the PV list first"
      Its Y drop-down is filled from the PV list on the left. An empty
      list, or a preset that carries no channels, leaves it with
      nothing to offer.

  The PV Time Plot came out empty with conditions on
      The caption says how many shots were read and that none passed.
      Read the target and the tolerance: they are a percentage of the
      target, so "70 ± 10 %" means 63 to 77, and a condition left
      pointing at the wrong channel will drop everything.

  The graph is a solid block of ink
      Too many samples for the width. Use "Detail" to reduce the
      point count, or the master multiple filter to thin the rows.

  The time stamps along the bottom disappeared
      A fixed time-stamp spacing on a very long window asks for more
      stamps than the drawing library will produce. The program
      doubles the spacing until the count is sane, but if you have
      set something extreme, set it back to automatic.

  The time stamps are written over each other
      Set the spacing back to "Automatic" and lower "Max time
      stamps" in Graph settings. On automatic they should never
      collide, whatever the period — if they do, that is a fault
      worth reporting.

  A long period seems not to load
      Watch LOG on the left (section 3.7): it says how far back the
      reading has got and about how long is left, and the picture
      fills in from the right as the data arrives. If it ends with a
      warning that some signals are incomplete, the Log lists the
      stretches that could not be read. "Nothing could be read"
      means the archive was not answering.

  Scrolling changed a setting
      It should not any more — see section 4.6. If it still does,
      the field had keyboard focus from an earlier click.

-----------------------------------------------------------------
