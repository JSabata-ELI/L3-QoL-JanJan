Image Tools — Detailed information
Created by Jan Moucka, ELI Laser

Bugs / suggestions: jan.moucka@eli-laser.eu
Verified against source: 2026-10-15
  (main.py 660 lines, is_t.py 35839, if_t.py 15940, wk_t.py 8943,
   sf_t.py 7389, cpva_client.py 2343, daypicker.py 1083,
   img_scale.py 857, slider_tabs.py 644,
   sort_by_camera.py 120; 73818 lines in all)
  Program folder: 10.7 MB in 19 files (without testing/, build output and caches)
-----------------------------------------------------------------
Short version: Readme Image Tools.txt  ("ReadMe" button)
Code map:      STRUCTURE.md
-----------------------------------------------------------------

Image Tools is a multi-tab application for browsing, analysing and
exporting camera images from ELI Laser experiments.
It consists of five integrated tools accessible via tabs at the top:
Image Finder, Image Slider, Shot Finder and Workshop. (One Moment was
merged into the Image Finder on 04.09.2026 — picking a moment out of a
graph and seeing every camera at it is done there now, under PV Search.)


=================================================================
GENERAL NOTES
=================================================================

  - Images: //users-L3.tier0.lcs.local — one path, the same from the
    lab and from the office.
  - Daily CSV files (the fallback for older days): Z:\Salvation or
    the same folder on the scratch share.
  - CPVA archiver: https://10.78.0.57:8443 (SSL cert not verified)
  - The PV search in every tab also finds the channels of the L3 beam
    transport (L3BT) and facility (FCT) archives on 10.78.0.64 (twin
    .65); a channel only they have is read from them.
  - If the CPVA archiver cannot be reached at all, PV values are read
    from its backup, the L3 proxy on 10.78.0.64 (twin .65), which
    serves the same archive. The program stays on the backup for a
    minute, then tries the archiver again. A slow archiver is not a
    reason to switch: the backup reads the same data just as slowly.
  - The source pickers say whether they are answered: "Time window",
    "Cameras" / "Camera", "PV Search" (Image Finder) and "Configure
    PVs" (Shot Finder) are faint red until something is picked and
    light green once it is. Time window counts once its calendar was
    OK'd in this session (the day a tab opens on is only a default);
    Cameras once at least one camera is picked (in the Image Slider:
    loaded into the view); PV Search once a search was set in it;
    Configure PVs while at least one PV is on its list.
  - Guided start (Image Finder and Shot Finder): the first time the
    tab is shown, "Time window" opens by itself; after OK the next
    unanswered picker follows — "PV Search" then "Cameras" (Image
    Finder), "Configure PVs" (only when no PV is listed) then
    "Cameras" (Shot Finder). Cancel in any of them stops it, and once
    it is over nothing opens by itself any more.
  - Image Finder, "Image size": while the size keeps changing the
    pictures are quick, slightly soft stand-ins; one second after the
    last change they are drawn sharp again. Saved sheets are always
    sharp.
  - No "nothing selected" messages: a button that needs a day or
    cameras opens "Time window" or "Cameras" instead, and carries on
    after OK. If the camera list of the picked days is still being
    read, the camera picker opens as soon as it is in.
  - Supported image formats: PNG, TIFF, JPG, BMP
  - 16-bit PNGs are stored scaled onto 65535 (the archiver multiplies
    raw counts by 65535/(2^bits - 1), with the bit count taken from
    each frame's own peak). The tabs display every frame of a camera
    on one fixed range, so brightness is comparable between frames and
    between cameras — see "Pixel normalization" under Image Slider.
  - All background operations (scanning, loading, analysis) run in
    thread pools; the red "Stop All" button in the status bar halts
    everything.
  - Temp files created during viewing are cleaned up on exit.
  - A busy day can hold more samples than the archiver will
    answer for in one go (it refuses somewhere above 110 000 and
    the request simply fails). The programme notices this and asks
    for the day in halves until each piece fits, so a search over a
    busy day returns its shots instead of an empty table. It is
    only slower, never incomplete.

-----------------------------------------------------------------


=================================================================
TAB 1 — COMPARE DAYS   (this tab was called "Image Finder")
=================================================================

One camera across many days, side by side, so a change shows
itself. It is the mirror image of the Image Slider: the Slider puts
many cameras next to each other at ONE moment, this puts many DAYS
of one camera next to each other. Nothing else in the program does
that — the Shot Finder gives you a table and shows one row at a
time, so it never puts two days side by side.

It also still finds the frames: by date and hour, over a range of
days, by PV conditions, or with no target at all.

DAYS SIDE BY SIDE
  - The days come up as tiles filling the window, sized so that
    even the smallest picture is as large as the arrangement
    allows.
  - Every day is drawn on the SAME scale, and with NOTHING MARKED
    one set of brightness / contrast / gamma / colour controls
    applies to all of them — the whole point being that the same
    colour means the same intensity in every day.
  - MARK a picture and those controls apply to it alone. Clicking a
    picture is what marks it, and EVERY CLICK ADDS: click picture
    after picture and all of them stay marked. Click a marked one
    again to let just that one go. SHIFT+CLICK marks a whole
    CAMERA — every day of it on the wall at once, which on the
    day-by-day view would otherwise be one click per day — and adds
    it to whatever was already marked; Shift again on a camera that
    is wholly marked takes it back off. To let EVERYTHING go: press
    Esc, or right-click and choose "Unmark every image", or click
    the empty black background where there is any. Nothing is ever
    unmarked behind your back — a plain click used to drop whatever
    was marked before it. A
    control changes whatever was marked AT THE MOMENT YOU MOVED IT
    and nothing else, so marking another picture afterwards never
    drags someone else's settings onto it — the same rule the Image
    Slider follows.
  - The count of marked pictures is at the foot of the Image /
    Display group, and hovering it lists all of these gestures.
  - A picture that is no longer on the shared setting SAYS SO under
    itself: "(adjusted)" when its brightness differs, "(own
    palette)" when only its colours do. Without that, one opened-up
    day would quietly look like a strong one. "Reset" puts every
    picture back on the shared setting.
  - One reading stays over the whole wall whatever is marked: "Auto".
    It is worked out across all the days at once, and a per-picture
    version of it would mean nothing.
  - Why that matters: the archive does NOT store the camera's own
    numbers. It stretches every frame by its own factor to fill the
    16-bit file, so a weak day and a strong one can both sit near
    51 000 in the file. Shown as stored, three days of 400, 1600
    and 3200 counts all come out at the same brightness. This tab
    undoes that stretch, so those three days read as 24, 99 and 199
    — the real ratio.
  - "Auto" is worked out ONCE over all the days together, never per
    day. A per-day automatic stretch measures each day against
    itself, which is exactly what flattens them into looking the
    same.

  - "Deselect" (Image / Display) lets every marked picture, camera and
    mark go at once — the same as Esc.

MARKS (Circle / Square / Cross in Image / Display)
  - A picture holds AS MANY marks as you draw: several crosses, boxes
    and circles. With a shape's button on, a press on empty picture
    starts a new mark; a press on an existing mark of that shape grabs
    it (drag to move, drag a white grab point to resize).
  - CLICK A MARK to pick it — with or without a shape button on. The
    picked mark wears a white dashed outline. DELETE removes it (from
    every picture its copies are on). CTRL+Z steps back, like "Undo".
  - WHERE A MARK GOES (22.12.2026 — the "Same action on every frame"
    box is gone, its behaviour is simply the rule):
      · NOTHING MARKED — a mark drawn on one picture appears on every
        picture of the SAME camera (exactly the same name, e.g.
        PFM13NF), at the same relative point: on every day, on every
        tab and on "Day by day", and also on pictures of that camera
        loaded later. Clearing it on one picture clears it on the
        whole camera.
      · PICTURES OR CAMERAS MARKED — a mark drawn on a marked picture
        goes onto the marked pictures OF THAT CAMERA only; drawn on an
        unmarked picture, it stays on that one picture.
      · OTHER CAMERAS NEVER GET IT — not even when they are marked.
  - SHIFT while drawing gives a true circle (same radius across and
    down, in screen pixels) or a true square, also close to an edge.
  - The DETAILED VIEW shows the marks too, and they can be drawn and
    moved there with the same shape buttons. Each camera keeps its
    own marks: switch to another camera and back, they are still
    there. (A turned picture shows no marks there.)

SEARCH TIME AND THE SEARCH LOG
  - The search window shows "Elapsed m:ss" while it runs.
  - When the search ends, the Log says how long it took and where the
    time went: archiver requests, waiting for a free archiver
    connection, share folder listings, image reads, the slowest days.
    The times of parallel workers are added up, so together they can
    be more than the search itself.
  - The same text is added to %APPDATA%\ELI_ImageTools\search_log.txt
    (kept under about 1 MB). Send that file when a search is slow.
  - Shot Finder does the same for Load images / Load data.
  - Only what is needed is downloaded (21.12.2026):
      · a condition search walks forward, stops at the first moment
        the condition holds, takes the image AT that moment (within
        5 min) and checks that it holds a beam (see below); a blank
        image sends it on to a later moment;
      · the PV values of a few found images are read in a few minutes
        round each image, not the whole day;
      · Shot Finder reads each PV's day in one request.
  - "Check the beam with TotalPower" (above Load data, in Image
    Finder and in Shot Finder, ticked by default, remembered):
      · TotalPower is a PV of each camera in the archiver: it follows
        how much the camera sees in its picture — high with a beam, at
        its background level without one (also said in the tooltip).
      · ticked: an image counts only when the camera's TotalPower at
        that moment is above its background. Where TotalPower cannot
        tell, the pixels decide (Shot Finder looks at the file size
        first). The peak written in the image file is NOT enough: a
        frame of pure noise passes it.
      · not ticked: the file size and the pixels only — the archiver
        is not asked; faster, but weaker on noisy cameras.
      · TotalPower is read cheaply: one thinned overview of the day
        gives the background level, and the value at an image is read
        from the few minutes round it. When the overview does not look
        right (flat, or stopping early), the whole day is read instead.

PV VALUES ON THE PICTURES
  - Pick the PVs with "PVs" in the PV Values group. With "PVs on
    images" ticked, a WHITE STRIP with their values sits under every
    picture on the wall (and under the close-up).
  - The values are read WHILE the search looks for the pictures (it
    used to start only after the wall was up), up to three days at a
    time, and fill in day by day. A bar over the pictures says
    "Reading PV values 34 / 79 images" until they are all in.
  - A PV picked AFTER the search is read for every picture on the wall
    at once — it used to print "n/a" everywhere until the next search.
    While it is being read the strip says "…".
  - A picture taken between two bursts of shots has no shot within
    30 s. It shows the LAST shot before it, marked "(older shot)" —
    never "n/a" for a PV that was being recorded.
  - The ◀ k / N ▶ row, "Browse energy rows" and the text box under the
    table are gone: the group only says which PVs go on the pictures.

SPEED WITH MANY CAMERAS
  - Each picture on the wall is drawn once and kept; the ones scrolled
    out of sight are drawn in idle moments, so a mouse-wheel step only
    shows pictures that are already made. (A one-pixel difference in
    tile widths used to throw every drawn picture away on every
    repaint — about 0.4 s per wheel step with 8 cameras.)
  - The sharp copy of the picture under the mouse is made in the
    background and no longer holds the window.
  - "Quality" (Image / Display, next to Fit): Fast / Normal / Full —
    how many of each frame's pixels a picture on the wall is drawn
    from. Fast for many cameras, Full for every pixel. Saving always
    uses every pixel; remembered for the next start.
  - NOTHING IS READ TWICE (03.11.2026). Running the same search again,
    or pressing Load data twice, keeps the walls and every drawn
    picture when the same pictures come out. Whether a frame is empty
    is asked of the network drive once per frame. Finding the cameras
    of the picked days reads only the hour folders of the picked time
    window, not all 24 hours of every day, and keeps what it read.
  - FINDING A FRAME reads each camera's hour folder once and answers
    every moment in that hour from memory; it used to guess file
    names — up to about 530 questions to the drive per moment for a
    fast camera — and then read the folder anyway. A day searched
    again for the same camera and hours is answered from memory once
    that time is over.
  - PRAGUE 00:00–01:59 IS SEARCHED. The archive files each hour under
    its UTC time, so those two hours sit in the folder of the day
    before; they used to be skipped.

COMPARING TWO DAYS
  - The Comparison group (the reference day and A / B) is gone since
    29.10.2026. Comparing frames will be done in the Workshop.

THE DETAILED VIEW TAB
  - One picture, big. It holds EVERY picture of the search — every
    camera tab, whatever is marked. The camera name above the picture
    is a button: pick another camera there; ◀ ▶ (or ← →, or the mouse
    wheel — down is the next one) step through the pictures of that
    camera. The wheel never changes the camera; only the button does. Opening the tab starts on the camera
    of the tab you came from, on its marked picture if one is marked.
    (Until 29.10.2026 it took only the last tab or the marked pictures,
    so opened from the PCW3 tab it showed PCW3 and nothing else.)

THE LOG
  - The "Log" group, the last group of the left panel (under Image /
    Display, scrolling with the others), 340 px tall (it was
    an 84 px box). Click its title to fold it; it stays folded on the
    next start.

SAVING (the "Save" button in Actions)
  - ONE button, one window. It saves EVERY picture on the wall —
    every tab, every row, also the ones scrolled out of sight — never
    only what fits on the screen. (Save As and Save view used to be
    two buttons, and "one file, every picture" put the pictures four
    across, so eight cameras came out as rows of four.)
  - The window ("Split") asks how to split the pictures. With 8
    cameras and 8 days, as PNG:
      · Camera by camera, day by day ........... 64 PNGs, one image in each
      · Camera by camera, all days together .... 8 PNGs, one per camera,
                                                 its 8 days side by side
      · Everything together .................... 1 PNG: a row per camera,
                                                 a column per day
      · Day by day, all cameras together ....... 8 PNGs, one per day,
                                                 every camera on it
    Each choice says how many it makes, named by the format picked
    ("64 PNGs", "8 JPEGs", "8 pages in one PDF"). The window never
    says "file" or "picture" (user, 29.10.2026).
  - "Layout" (03.11.2026) says how the pictures of one sheet are
    arranged: "Cameras in rows" (a row per camera, a column per day,
    as the Horizontal wall) or "Cameras in columns" (a column per
    camera, a row per day with the newest on top, as the Vertical
    wall). It starts on the layout the wall is in.
  - "Images per row" ("Images per column" for Cameras in columns)
    breaks a long line: three cameras over thirteen days with 5 typed
    come out GROUPED BY DAYS (22.12.2026): days 1–5 of camera 1,
    camera 2, camera 3, then days 6–10 of each, then days 11–13 —
    nine lines, the same days under each other, instead of three
    lines thirteen pictures long. (Until 22.12.2026 each camera took
    all its lines first, which pulled the cameras of one day apart.)
    The Day by day wall breaks its lines the same way. In columns, the next five days stand to the right. Empty
    means no break. With one camera or one day the pictures are
    simply that many to a row. It starts with the wall's own "Images
    per row" (Image / Display, under "Label size"; since 10.11.2026 —
    and since 22.12.2026 the same box also sits right of "Day by day
    layout: Horizontal / Vertical"; both boxes hold the same number).
  - Format: PDF, PNG or JPEG. For PDF there is one more choice: "One
    PDF, a page each", or "A separate PDF each". Each one is always
    ONE page — 16 days saved day by day into one PDF are 16 pages.
  - "PV values under each image" adds a WHITE BOX with the PVs picked
    in PV Values under every picture — Shot Finder's box: big type
    that breaks onto two lines before it shrinks (it was one thin line
    of small text). The values are the archiver's sample nearest the
    picture's own time; checked against the archive on 04.08.2026
    12:21:39 (PTM1 100.882 J; SBW4 −0.106 J, i.e. laser-off noise
    that day, ×0.749 = the −0.079 printed for Compressed SBW4).
  - THE PREVIEW on the right shows what will be written — drawn by the
    same code that writes it, only smaller. ◀ ▶ step through them; the
    line under it names each one ("PNG 3 of 64: …").
  - "Copy to clipboard" copies what the preview shows as one image
    (at most 6000 px on its long side, so the PC does not stall on a
    huge clipboard).
  - Every picture is saved exactly as you see it: its own
    brightness, rotation and palette, the marks drawn on it, the
    caption (camera, day, time) and the PV strip. "Auto" is worked
    out per tab, so a picture is saved with the Auto of the tab you
    are looking at it in (until 03.11.2026 every picture took the Day
    by day tab's, and a camera tab's pictures came out brighter or
    darker than on screen). The notes under a picture — "(adjusted)",
    "(own palette)", "(nothing on it)" — are in the saved label too.
  - "Right 90°" / "Left 90°" turn a picture by exactly 90°, whatever
    number of tabs the search made. (Until 03.11.2026 the turn was
    added once per tab: with two camera tabs and Day by day a picture
    turned 270°, with three camera tabs a full 360° — nothing seemed
    to happen.)
  - After saving, a short message says how many files and where, with
    "Open folder". (It used to show a drop-down list of the files,
    which only chose what "Open" opened.)

SENDING TO THE WORKSHOP ("➤ Workshop" in Actions)
  - Sends the marked pictures, or with nothing marked every picture
    of the tab on screen, from memory, with the camera's own numbers.
  - A picture turned on the wall arrives turned — the picture and
    its numbers alike (03.11.2026).
  - Its look goes with it as the Workshop's own display settings:
    palette, contrast, brightness and gamma show in the Workshop's
    Display group and can be moved back there; nothing is baked into
    the pixels, so the measured numbers stay the camera's. "Auto"
    arrives as the numbers it gave on the wall, because the wall's
    Auto is worked out over all the days together and the Workshop's
    would be the picture's own.

THE DAY-BY-DAY TAB
  - A row is a CAMERA, and the next row down is the next camera,
    sorted by name. A column is one DAY, in the same place all the
    way down. So five cameras over five days come out as a five-by-
    five grid: one camera per line, its days running across it.
    (It used to be the other way round — a row was a day and a column
    a camera — which put every camera of one day on one single
    horizontal line.)
  - When a day carries several picks — four marked regions, or five
    picked moments — they sit side by side inside each camera's row,
    that day owning one column per pick, and the camera's name says
    how many. (Before, all four shared one slot and three of them were
    painted underneath the fourth.)
  - FOUR DAYS FILL THE WINDOW and the rest are off to the right:
    scroll sideways for them, and down for more cameras. Dividing the
    window by however many columns there are, which is what it did,
    turned twelve of them into twelve slivers a couple of centimetres
    wide, and a picture that size answers nothing.
  - The CAMERA's name sits on a small plate at the left end of the
    row's label line, the same line that carries the day and the time
    under each picture — no separate band over the row, so the
    pictures get that height. The name stays at the left of the
    window however far you scroll sideways, and "Label size" makes it
    bigger or smaller together with the day and time labels.
  - About three rows fill the window and then it scrolls. When there
    are more days than fit, a plain mouse wheel steps a WHOLE DAY
    sideways per notch: wheel down goes right, wheel up goes left.
    When every day fits, the wheel steps a WHOLE CAMERA down or up
    instead. Ctrl+wheel still zooms.
  - Within one camera and one day the pictures are ordered BY TIME —
    the time of the picture that was found, whether a click or a
    marked stretch found it. A clicked moment and a marked stretch
    can both be "number 1", so ordering by the number put two of
    them in the same place.
  - Several moments picked at once give a tab per camera plus this
    one, exactly like a day search — the flat grid of every camera
    against every moment is what the exported file is for.
  - Everything above is the HORIZONTAL layout. "Day by day layout:
    Horizontal / Vertical" above the pictures switches to VERTICAL:
    a column per camera, the newest day on top. There each picture
    comes first (03.11.2026): a row is as tall as ITS OWN pictures
    need to fill their columns, and the window scrolls down rather
    than shrinking them (rows used to be held to a third of the
    window, and the labels ate what was left). The label under a
    picture is just its pick number and time — the camera name is at
    the top of the column and the grey band names the day.
  - Vertical starts with FOUR cameras across, like Horizontal starts
    with four days (09.11.2026; it used to fit six, which made its
    pictures a third smaller). "Image size" then adds or takes away
    one camera per step, as before.
  - "Image size" never makes a picture narrower than the label under
    it (the time line and the PV line, at the chosen "Label size").
    Below that the wall scrolls instead; a smaller "Label size" lets
    the pictures go smaller.
  - "IMAGES PER ROW" (beside the layout buttons, 09.11.2026) breaks a
    long line of days. In Horizontal, type 5 and each camera's line
    goes on in rows of five, one under the other, the camera's name
    at the start of each of them; the mouse wheel then steps those
    rows. In Vertical the box reads "Images per column": after that
    many days the next days stand to the right, under their own
    camera names and day bands. "Image size" keeps working on the
    broken wall. Empty = no break. The number is remembered, like
    the layout, and the Save window starts with it.
  - Pictures already read stay in memory, so going back to an
    earlier search does not read them from the share again — up to
    about 1.5 GB; past that the oldest ones not on screen are let go
    and read again if needed.

LOOKING AT ONE DAY CLOSELY
  - Clicking a picture MARKS it; it does not open anything. It used
    to do both at once, so every attempt to brighten one day threw a
    window over the very comparison being made, and the only way to
    mark a picture without that was to hold Ctrl — which nobody
    guesses.
  - THE CAMERA LIST IN THE PANEL FOLLOWS THE SAME RULE. Clicking a
    camera there marks all of that camera's pictures on the wall and
    opens nothing; every click adds another camera, and clicking one
    that is already marked takes it back off. It used to open the
    close-up window as well, for exactly the reason above.
    Double-click still takes the camera out of the search.
  - DOUBLE-CLICK a picture, or right-click it and choose "View", to
    open it in a WINDOW sized well above the stored picture, with
    the arrows under it stepping through the rest of the wall. The
    wall stays clickable behind it, so the next day can be opened
    without closing the window first.
  - THE "DETAILED VIEW" TAB is the other way: last in the row of
    tabs, one picture filling the pane, and ◀ ▶ under it (or the
    left and right arrow keys) stepping through THE MARKED PICTURES
    — or through the whole wall when nothing is marked. It and the
    window are the same page built twice and they share one place in
    the list, so stepping in one moves the other.
  - Both used to be a permanent "One frame" tab: a half-size picture
    nobody switched to. What looking at a frame closely was asking
    for is a picture as big as the screen allows.
  - "Open in Image Slider" hands over the frames that are on the
    wall — the ones actually picked, each with its own day caption.
    (It used to open the first camera's whole folder and ignore the
    rest, throwing away the selection it had just worked out.)

SEARCH
  - The Source group is laid out the way the Image Slider's Source
    group is: "Time window" and "PV Search" side by side — the two
    that say WHEN to look — "Cameras" on its own row under them with
    the list of picked cameras right below it, and "Load data" at the
    bottom — the button that actually goes and reads the frames.
    Actions (Save and Make a GIF side by side, Load camera folder
    under them — it opens the picked cameras' archive folders in
    Explorer — and the three send buttons "➤ Image Slider",
    "➤ Shot Finder" and "➤ Workshop" on the row under that) sits
    directly below Source.
  - "Make a GIF" makes an animated GIF of the tab on screen: the
    marked images of it, or every image when none is marked, in time
    order. On Day by day (or any tab with several cameras) it first
    asks which camera; a camera's own tab needs no question. Each
    frame of the GIF shows the image big as the wall draws it, the
    camera, day and time under it, and at the bottom a strip of every
    frame with the current one outlined in orange (up to 16 frames
    small pictures; more than that a time line with a moving marker).
    The label under each small picture says only what tells the frames
    apart: all from one day → the time ("14:03", with seconds only
    when two share a minute); one per day → the day ("13.11."); else
    the day over the time, on two lines. The day itself is in the
    caption above. The labels' font is fitted to the width of a small
    picture, so ten frames show ten whole labels (it used to be a fixed
    size: "13.1…" under each).
    The GIF PLAYS IN THE TAB, in place of the pictures — the very
    frames the file is made of, so what you see is what is saved.
    While they are drawn a progress bar and Cancel stand there. Under
    the GIF one row: ◀ / Pause-Play / ▶ (the arrows stop playing),
    the frame counter, Frame time (ms, 500 by default, changes the
    speed at once), Loop (off = plays once and stops, like the file
    will) and "Save GIF", which asks where to save and writes the
    frames on screen without drawing them again. A click on a frame
    in the strip under the picture shows that frame and pauses; a
    click on the big picture pauses / plays, like the Pause/Play
    button. The room left and right of the GIF is
    the Image Slider's dark grey; the GIF itself (picture, caption,
    strip) stays on white. The Make a GIF button reads "Close the
    GIF" meanwhile; it (or a new search) puts the pictures back.
  - A search remembers its answers per day (for the session). Search
    3 weeks, then widen it to 5 weeks with the same condition, regions
    or hours: the first 3 weeks come from memory at once and only the
    new days are searched. The log says how many days came from
    memory. A day whose time window is still running (today) is
    always searched again.
  - The log — every line the tab writes about what it is doing — is
    the "Log" group, the last group of the left panel. It used to be
    a band across the whole tab under the pictures.
  - "Time window" opens the calendar — the SAME window the Image
    Slider and the Shot Finder open. A plain click takes
    one day. Ctrl+click adds or removes one day, weekends included.
    Ctrl+Shift+click takes the stretch back to the last day you
    clicked, and skips Saturdays and Sundays unless you tick them in
    the Mon-Sun row under the calendar; clicking the same stretch
    again takes it back out.
  - Pick a second day and a table appears with a row per day, each
    with its own From and To. There is nothing to switch on. Go back
    to one day and the table goes away again.
  - A day you have just added starts at 07:00-21:00, or 07:00 to the
    current hour if it is today. The From/To above the table moves
    every day at once; a row you type in keeps what you typed.
  - Nothing happens until you press OK. Cancel throws the whole
    change away and leaves the previous pick as it was.
  - There is no "Lab time" switch any more: the times are the real
    (Prague) clock, everywhere. There is no automatic "busiest hour"
    either — it leaned on a file that stopped being written in May
    and had been guessing 14:00 ever since, which was often the
    emptiest hour of the day. Pick the window yourself, and use
    "PV Search..." to find the moment inside it.
  - What is picked is written under the buttons — the day (or how
    many days) and the hours — and the dot next to that line turns
    green when the camera list for those days is ready.
  - The calendar is Monday first, weekends in red, with the month
    and the year on the bar above it.

CAMERAS
  - "Cameras" sits next to "Time window" — the day and the
    cameras are the one question of what to look at. The list is
    the cameras actually found in the days you picked; search by
    name or by number, and a click adds or removes one. "Select all"
    takes everything the search box is showing, "Clear" empties the
    choice.
  - Presets are on the right of the picker, and they are the SAME
    presets the Image Slider has: a set saved in one tab is offered
    in the other. Save stores the cameras picked at that moment,
    Rename and Delete work on the preset selected in the list.
    A preset can name a camera the chosen days have no recording of
    — loading it picks the ones that are there and says how many
    were missing.
  - The chosen cameras are listed under the row of send buttons
    ("➤ Image Slider", "➤ Shot Finder" and "➤ Workshop"). Click a
    camera to look at its first frame, double-click it to take it
    out. The button itself carries no count any more: "0/92" said
    nothing useful, because nobody knows which 92 cameras a given
    day happens to hold.
  - There used to be a table of every camera taking up a whole
    column of the window, with a tick box, an image count and a
    "3.3+Hz?" column. It is this button now — the list is only
    interesting while you are choosing — and the space it took goes
    to the pictures.

PVs
  - Click "PVs" to open the picker. It is the SAME picker the Image
    Slider has, over the same list of PVs: the presets, any archiver
    channel you search for or type in full, and your own formulas.
    See "PVs" under Image Slider for how it works.
  - What you add is shared with the Image Slider. What each tab
    remembers on its own is only WHICH of those PVs it shows.
  - The picked PVs are listed in the panel with their values for the
    frame in the preview. The eye in front of a PV takes it off the
    picture (the bar under the preview and the bar burned into a
    saved image) without stopping it being read.
  - Values come from the CPVA archiver per PV, with the daily CSV
    files (dataof{YYYY}{Mon}_{DD}.csv) as a fallback for the older
    days. A frame is matched to a sample within 30 s (archiver) or
    120 s (CSV).
  - Every PV is reported exactly as the archiver has it. SBW4 used
    to be multiplied by the compressor transmission (0.749) behind
    the scenes, so SBW4 here did not match SBW4 anywhere else; it no
    longer is. For the compressed energy tick "Compressed SBW4" in
    the picker — it adds SBW4, adds the formula SBW4 x 0.749 under
    that name and takes SBW4 off the picture, so only the compressed
    value is printed.
  - Back Ref and PAP1 are still shown in mJ, and the waveplate is
    still snapped onto its own 1000-count grid.
  - The CSV-only columns (Camp ON, E2-E5 Open) have no archiver
    channel. They are still reachable for older days: type the
    column name into the picker's search box.

PV SEARCH
  - "PV Search..." opens a window with a calendar, a graph and the
    list of machine values to plot. It starts on the days already
    picked in the Time window.

  - IT OPENS AS YOU LEFT IT. The ticked PVs, the conditions, the
    primary PV, the marked regions and the picked moments come back
    the next time the window opens — whether it was closed with Search
    or with Cancel, and also after a search was cancelled half way.
    If the Time window now holds other days, those days are used and
    the regions and moments that were on the old days are left out;
    the status line says how many.

  - THE CAMERAS DO NOT HAVE TO BE PICKED FIRST. Which cameras to
    look at and which moments to look at are two separate halves of
    one question — the graph does not depend on a camera at all — so
    either may be set first. Press Search with no camera picked and
    the camera picker opens; the search then runs by itself. If you
    close the picker without choosing, the search is kept and starts
    the moment you do choose.

  - THE DAYS. Mark as many as you like, the same way as in the Time
    window: a plain click takes one day, Ctrl+click adds or removes
    one, Ctrl+Shift+click takes the range back to the last day you
    clicked. Under the calendar every marked day is listed with what
    is picked on it — "3 moments, 1 region" — and each day OPENS:
    click the arrow and the moments and regions on that day are
    listed underneath with their times. Click a day to show it in
    the graph. A day that carries something picked is never
    unmarked, so building the set up day by day cannot lose what
    came before. This list is not saved, so closing the window
    forgets the picks.
    The Search button sits at the very foot of the panel, under the
    PVs and every condition row — the last step after picking days,
    PVs and conditions. It stays in view however far the panel is
    scrolled. There is no Cancel beside it — the window's ✕, or Esc,
    closes it.

  - PICKING MOMENTS. Click the graph: every click adds one more
    moment, on this day or on any other marked day, and they are all
    searched together. Each pick snaps to the nearest real sample of
    the primary value and carries a number on the graph — the same
    number the tiles wear. Ctrl+Z takes the last pick back (a marked
    region too); one pick at a time comes off by the ✕ on its own
    row in the table under the graph. The result is one wall of every
    camera at every picked moment.

  - A CLICK IS A MOMENT, ANY DRAG IS A RANGE. Press and let go
    without moving and you get one moment; move the mouse at all
    while the button is down and you get a marked stretch of time,
    however narrow it looks on screen. It used to take a drag of five
    screen pixels before it counted — which on a whole-day graph is
    four minutes, a band plainly visible on screen — and anything
    shorter was silently turned into a single moment instead.

  - MOMENTS AND MARKED REGIONS ARE BOTH SEARCHED. Four clicks and
    four drags give eight pictures from every camera, not four. The
    Search button says how many there are altogether ("Search 8
    selections"), the line over the table under the graph says how
    many pictures per camera that is, and the banner over each day's
    row on the wall names both halves.
    ONE RUN OF NUMBERS COVERS BOTH. Whether a pick was made by a
    click or by a drag, it gets the next free number and no two picks
    ever share one — so on the wall every picture simply wears its
    number ("2)"), with no "r" in front of anything. Before this the
    moments were numbered across the whole window while the regions
    started again at 1 on each day, so "2" named two different picks
    at once and the wall had to letter one of them to keep them
    apart. Within one camera and one day the pictures are in the
    order of their own times.
    Before this, only the moments were searched: the regions were
    dropped at search time and the status line called them ignored,
    so four drags could disappear on one stray click. Neither one
    deletes the other, and neither one is dropped.
  - A marked region needs a primary value chosen (its picture comes
    from that value's peak inside the region). Without one the
    window says so and refuses, instead of losing the regions.
  - Turning the regions into times costs one reading of the archive
    per day — not one per camera — so it is the same handful of
    requests whether you asked for two cameras or twenty. A small
    box shows the progress and can be cancelled.

  - THE GRAPH, two ways. "One day" shows one marked day at a time —
    the arrows at the top right step through them and say which one
    you are on ("Thu 13.08.2026  2 / 3"). "All days" puts every
    marked day on one axis side by side, with a line and the day's
    name between them, so two days a week apart sit next to each
    other with no empty week in between.
    The time axis carries the same day and hour marks as every time
    graph of Image Tools (03.11.2026): a dashed line at midnight,
    weekends tinted light red, and tick marks for whole hours (longer)
    down to minutes (shorter), as far as they stand clearly apart. In
    "All days" a Saturday's or Sunday's block is tinted and each block
    has its own hour marks.

  - MARKING A REGION. Drag on the graph. The region belongs to the
    day it was drawn on and stays there when you step to another
    day. In "All days" a drag that runs over midnight is split into
    one region per day rather than being quietly cut short. Each
    region gets a colour, and each one gets its own frame from every
    selected camera — three regions on a day give three pictures,
    not one.

  - BY A NUMBER INSTEAD. Tick "Each day, the first moment a PV
    was...". Under it there is one row for every PV ticked in "PVs to
    plot", formulas included (for example "compressed SBW4"). No row is
    ticked to begin with. The rows can ALWAYS be ticked: ticking one
    ticks "Each day, the first moment a PV was..." by itself, and
    unticking the last one unticks it (29.10.2026 — a greyed-out PTM1
    box looked like a frozen program). Tick the
    rows you want and give each its comparison (above / at or above /
    below / at or below / between) and number. When several rows are
    ticked, ALL of them must hold at the same moment ("SBW4 at or
    above 13 AND PTM1 above 3"). A PV that is unticked and ticked
    again keeps its row as it was left. On EVERY marked day
    the search looks for the FIRST moment the condition held — inside
    that day's marked regions, or its Time window when none are
    marked — and takes that one moment from every camera, so the
    pictures of one day really are of the same shot. Twelve days give
    up to twelve pictures per camera; the days where it never happened
    are listed when the search ends.
    It only accepts a moment where the cameras were recording
    something, judged by each camera's own TotalPower; if no moment
    had all of them live it takes the first where some were, and
    says so. A frame that turns out to be empty is not passed off as
    a result — the next matching moment is tried.

  - "≈" — CLOSE TO A VALUE (03.11.2026). Pick "≈" as the comparison
    and a "± [1] %" box appears under the row. "SBW4 ≈ 15 ± 1 %" takes
    the first shot between 14.85 and 15.15 J. On a day with no shot
    that close, the CLOSEST shot of the day is taken instead, and it
    says so: the Log writes "nothing inside the band — closest ...
    (2.8 % off)" and the picture's caption reads "(closest, 2.8 % off)".

  - WHY IT IS QUICKER (03.11.2026). The search first asks the archiver
    for one small summary of the day — the lowest and highest value of
    every minute — and then reads the real values only in the minutes
    where the condition can hold, earliest first. With two PVs ticked
    it reads only where both can hold at once, and stops at the first
    moment instead of reading both PVs' whole day. Hours that PV
    Search has already drawn cost no reading at all. Several days are
    searched at the same time. If the summary looks wrong (flat, or
    missing part of the day) it is not trusted and the day is read the
    old way. When every camera's image at the found shot is empty, the
    search goes on to a later shot using what it has already read, and
    asks the archiver again only past that (11.12.2026).

  - WHERE THE TIME WENT. Each day ends with one "time:" line in the Log:
    the archiver (how many overview and sample requests, how long they
    took together, the slowest one, how many were answered from data
    already read), the images (finding them and the empty-image check),
    and how many tries it took when every camera came back empty.

  - IT SAYS WHICH WAY IT FAILED. "never happened on the marked days"
    is not the same answer as "happened, but no camera was recording
    then", and neither is the same as "the archiver did not answer
    for 13.08., so it cannot be said" — each is reported as itself.

  - SBW4 HAS TWO NAMES. It was re-archived under a new name on
    14.08.2026, but which name a given stretch of time was written
    to depends on the configuration that ran, so the date alone is
    only a guess. Whenever a day (or a marked region) comes back with
    nothing under one name, the other name is asked for before it is
    believed — and the status line under the graph says which value
    was read that way. A value that answers normally costs no extra
    request.

  - ADDING AND REMOVING VALUES. "Browse" searches every archiver
    channel; what is added is ticked, selected and scrolled to, and
    the status line names it. "Remove" takes the selected rows off
    and says which. Nothing on that list is silent any more.
    "Own axis" gives the SELECTED value a scale of its own — two
    values in the same unit but a thousand times apart share a scale
    on which neither can be read. It is a setting of that one value
    and nothing else: the rows that have it wear an amber band, the
    scale on the left stays the one most of the curves are on, and
    each value put on its own gets a new scale on the right. "Edit"
    is the row itself — WHICH CHANNEL it reads (Search there is the
    same archiver-wide value search as everywhere else: type words,
    best match first), its name on screen and its unit. A row is no
    longer welded to the value it started as, so "PAP1" can be
    pointed at anything. Name and unit go to the shared list, so
    every tab shows the same name afterwards; for a channel the
    shared list does not know, they are kept for this window and it
    says so.

  - THE FORMULAS on the shared value list are drawn too, over the
    whole day, marked "(formula)". What they are built from is read
    even if you did not tick it, and the line BREAKS wherever one of
    those is missing rather than being drawn straight across the gap.
    A formula that cannot be worked out says why, on its row and on
    the status line, instead of just not appearing. A formula with no
    unit of its own that is built on ONE value is drawn in that value's
    unit — "compressed SBW4" (SBW4 x 0.749) sits on the joules scale
    beside SBW4, as a lower curve. On a scale of its own it lay exactly
    under the SBW4 curve and could not be seen. A formula CAN be used
    in the condition rows (see "BY A NUMBER INSTEAD"); it is not
    offered as "Primary (peak)", which is asked of the archiver.

  - TICKING VALUES IS QUICK. What was read stays read: unticking a
    value only redraws, ticking one reads just that value, and the
    graph waits until you stop clicking (about half a second), so
    several ticks in a row are one load and one redraw.
    SIDE BY SIDE. Up to three values are read at once, and each is
    drawn the moment it arrives — a slow PTM1 no longer keeps SBW4 off
    the graph. The status line says what is still coming ("Loading
    PAP1 (2/4)…"). The window stays clickable the whole time: values
    are read in two-hour pieces, so ticking, unticking, the condition
    rows and the days all work while the graph is still loading. A day
    of hundreds of thousands of samples does not freeze the window
    either: the graph draws the lowest and highest value of every pixel
    column, so every spike is still there, and zooming in draws every
    sample again.
    EVERY TICKED VALUE IS IN THE LEGEND. A ticked value with no curve
    says why, next to its name: "loading…", "no data in these hours"
    or "archiver did not answer".

  - ONLY THE PICKED TIME. The window reads and shows each day from
    the time picked for it in the Time window (07:00–21:00 unless you
    set it otherwise), not the whole day — the same hours the search
    itself looks at. A day added in this window's own calendar gets
    07:00–21:00. In "All days" each day is that window wide, so the
    night is not on the axis at all.

  - THE STRIP UNDER THE GRAPH is the graph's settings: Grid, Legend,
    Log Y, "Y range" (type the two numbers, or leave them empty for
    automatic), "Time range" (part of one day, as two clock times),
    "Ticks" (minutes between the time labels), "Whole window" (undo
    every zoom and hand-set range, back to the day's picked time),
    "Copy" (the graph to the clipboard) and "Save" (the graph as a
    PNG).

  - EVERYTHING YOU PICKED, IN ONE TABLE. Under the graph is one
    list of the moments AND the marked stretches together, in time
    order, each with its number, its colour, its day, its time (or
    its two times and how long it is), and a ✕ at the end of the row.
    The ✕ throws that one pick away; Ctrl+Z brings it back like any
    other pick. Until this table existed the stretches were listed
    only in the narrow left panel and the moments nowhere, so the
    only way to drop a moment was to undo every pick made after it
    and make them all again. That narrow list in the panel is gone
    now — it said the same thing twice, in a quarter of the width.
    THE NUMBERS DO NOT MOVE WHEN YOU DELETE ONE. Pick four things,
    throw the third away, and what is left still reads 1, 2, 4 —
    on the graph, in the table and on the wall — so the number you
    were talking about is still the same picture. "Renumber" is the
    only thing that counts them again from one, 1…n straight down
    the table.
    The line above the table counts what is picked and says how many
    pictures per camera that is.

  - "IMAGES": HOW MANY PICTURES A STRETCH GIVES. Each stretch's row
    has a small number box, "Images" (1 to 50; type the number, or
    click it and turn the wheel). 1 is the old rule: the picture at
    the peak of the primary value inside the stretch. With more, the
    stretch is cut into that many equal parts and each part gives the
    picture from its middle — moved onto the primary value's sample
    nearest that middle inside the part, so it lands on a real shot.
    5 on a one-hour stretch = 5 pictures per camera, about 12 minutes
    apart. A moment's row says 1. The line above the table and the
    Search button ("Search 2 selections (6 images)") count the
    pictures that will come back. Two parts that land on the same
    frame of a camera give it once.

  - PICKING KEEPS THE ZOOM. Zoomed in (right drag, or the toolbar's
    magnifier) and then clicked a moment or dragged a stretch: the
    graph stays zoomed where it was (16.11.2026 — every pick used to
    jump back to the whole day). Undo and the ✕ keep it too, and so
    does ticking one more value to plot. A different day, the other
    mode or "Whole window" start from the whole day again; right
    click still steps back out.

  - WHILE THE PICTURES ARE LOOKED FOR, a small "Finding images" window
    counts them ("12 / 40", cameras × picks) with a Cancel. It shows
    after half a second, so a quick search never blinks it, and closes
    when the wall is filled. Before, a search of several picks showed
    nothing at all until the wall appeared, and looked as if it had
    not started. A search that ends while another tab is in front is
    put on the wall all the same (it used to be dropped).

  - AND WHAT THE VALUES DID, ON THE SAME ROW. The right-hand half of
    that table is what used to be a page of its own called "Marked
    ranges" — so the range and its numbers can be looked at together
    instead of one at a time. For each marked stretch, per plotted
    value: how many samples it has in that stretch, its mean, its
    spread and the two extremes — with the median, the peak-to-peak,
    the first and last value and the trend in the row's tooltip. A
    stretch takes one row per plotted value, with its number, day and
    times merged down the block, so the numbers can never be read
    against the wrong range. A clicked moment is one row and leaves
    those columns as dashes: it is one picture, not a range, and
    there is nothing to average over.
    A value with NO sample inside the stretch still gets its numbers:
    the value it was already sitting at, in amber, with "0" and the
    word "held", because a setting that did not move is not a broken
    sensor. Only when there is nothing before the stretch either does
    it read as dashes.
    The bar between the graph and this table can be DRAGGED: a plot
    with five or six curves on it needs the height, and the table
    only needs it while its numbers are being read. Pulled all the
    way down it closes and the graph takes the whole pane.

  - WALKING THE DAY. Back in the tab, the two arrows under the camera
    list step to the shot before or after the one on the wall — no
    need to reopen the graph. Stepping records nothing.
    (The list of saved moments with Save / Forget / Clear and the
    "Send moment" / "Send + cameras" buttons were removed on
    03.11.2026.)

  - MARKING A WHOLE CAMERA FROM THE LIST. A click on a camera in the
    list under "Cameras" marks every frame that camera has on the
    wall on screen — on "Day by day" too — the same as Shift+click on
    one of its pictures. Every click adds another camera; a click on
    a marked camera takes it back off. A marked camera's row is blue.
    Double-click a row to unpick the camera.

MULTI-DAY SEARCH
  - Pick a date range, the cameras and the hour; the result opens
    in a preview grid with Day and Camera tabs.
  - Per image: palette, brightness, overlays (circle / square /
    cross) — an overlay edit can be mirrored to every selected
    thumbnail, keeping each shape centred and scaled.
  - Right-click a picture: "Search this day again (same settings)"
    runs the search that filled the wall once more for that day, every
    camera of it, forgetting what was remembered about the day first;
    the day's pictures are replaced with the new answers.
  - Load data again over the same hours does not search the pictures
    already on the wall: a (day, camera) whose picture came from the
    same search over the same hours is kept as it is. The progress box
    names each day / camera as it finishes.
  - "Search next (this camera)" (right-click, after a PV Search with a
    condition): the next shot of that day that meets the condition and
    lands on a DIFFERENT image of that camera — the very next shot
    would usually give the same image, so the search starts half way
    to the camera's next stored image. An empty image is skipped the
    same way. Only that one picture changes; the other cameras keep
    their shot.
  - "Search from an hour…" (right-click) looks for a different picture
    of that one camera and day from a chosen hour in the background:
    it prefers energy-anchored candidates, rejects empty frames, logs
    each attempt and can be cancelled.
  - COMMENTS (11.12.2026). Right-click a picture -> "Comment" and
    type your own words; several lines are fine. They appear in a
    white box under the picture's caption (and under the PV values when
    those are on). With several pictures marked, right-clicking one of
    them writes the same comment under every marked picture. "Edit
    comment" / "Remove comment" change it again; Undo takes it back.
    "Comment style" (right-click a picture, under "Comment") sets ONE
    look for every comment: font, size, Bold, Italic, colour (dark
    colours only, so it always reads on the white box) and alignment
    (left, centre, right). Changes show on the wall at once.
    Comments go into everything you save or copy (PNG, JPEG, PDF, the
    preview, the clipboard) and into GIFs. They last for the session;
    nothing is written next to the images. The style is remembered.
  - Searching is faster (11.12.2026): the empty-frame check reads a
    camera's TotalPower once per day for every search and both finders,
    an archiver answer for a past window is asked once, and the old
    Salvation energy file is no longer looked for after 19.08.2026.

ACTIONS ON RESULTS
  - View: send selected images to Image Slider.
  - Save: export selected images to disk (with energy annotation).
  - Compare: side-by-side A/B pixel difference view.
  - Send to Workshop: hand the image over for editing.
  - Open Folder: open the source folder in Explorer.
  - Info: show detailed image metadata.

DISPLAY
  - Same palette selector as Image Slider.
  - Pixel normalization identical to Image Slider — the camera's own
    fixed range, so one palette colour always means one intensity, in
    every frame and on every camera.
  - Three rows — "Con:", "Bri:" and "Gam:" — exactly the block the Image
    Slider has: a slider, the number in use, a reset button and an Auto
    box on each. The rule is the same everywhere: ticking Auto takes
    that row over, greys out its slider and parks it on the value Auto
    actually used, and unticking gives you your own value back. All
    three apply to the preview AND to what Save / Send to Workshop
    write, so an exported frame looks like the one you saw.
  - Con (Contrast, -384..+384, default 0): a gain around the frame's own
    black level — it spreads the values apart or squeezes them together.
    Every 64 steps double the gain, so +64 is twice, +128 four times and
    the top of the slider 64 times; the dim cameras need 40 times before
    anything is visible, which is why the slider goes that far.
    Its Auto box sets THIS SLIDER for you: the gain that spreads the
    frame's own p0.5..p99.5 window over the whole range. Nothing else
    moves — the dark background stays where it is. It makes a dim frame
    readable and gives up the comparability above, so leave it off
    unless you need it.
    Binary and False Colors are copies of the NI viewer's palettes: leave
    this box off to see them as NI shows them.
  - Bri (Brightness, -255..+255, default 0): an offset added to every
    pixel — it lifts or darkens the whole frame, it does not spread it.
    Its Auto box sets THIS SLIDER for you too: the offset that puts the
    frame's dark background at 0. It only shifts — on a dim frame that
    alone changes very little, because spreading is the other box's job.
    Tick both Autos and you get the full stretch: the background at
    black and the picture spread over the whole range.
    Whichever box you tick, the number beside the slider is the number
    it chose, and it is a real setting: type it in by hand with Auto off
    and you get the same picture back.
  - Gam (Gamma, 0.30-1.50, default 1.00): below 1.00 lifts the dark end
    WITHOUT giving up comparability — the curve depends only on the
    pixel value, so one colour still means one intensity. 0.50 is the
    working point on these cameras. Auto picks the curve per frame
    (median to 45 % of the range), which does give up comparability.
    The row stays usable whatever the other two Autos are doing — a
    curve and a gain work together, the same as with the sliders.
  - Under the preview: the frame's peak in raw counts, how much of the
    camera's full scale that is, the sensor bit depth, which of the two
    mappings produced the picture, and any gamma, contrast or brightness
    on top of it. A frame reading "3 % FS" is a weak frame, not a broken
    display.



=================================================================
TAB 2 — IMAGE SLIDER
=================================================================

Browse and play back sequences of camera images frame by frame.
Supports both offline (recorded) and online (live) modes.

LAYOUT TABS
  - The row of small tabs at the top of the Image Slider holds several
    set-ups side by side (e.g. "Ghost tile", "Laser running"). Each tab
    is a complete Image Slider: its own cameras, arrangement, time
    window, live mode, settings and position.
  - "+" (right after the last tab) adds a tab and opens the Time window
    dialog in it. A new tab is named "Panel 1", "Panel 2", … (the first
    free number); tabs still carrying the old automatic "Tab N" names are
    renamed to Panel N on start, names you typed stay (05.10.2026).
    × on a tab closes it; the last tab cannot be closed.
    Double-click a tab's name to rename it (Enter or a click elsewhere
    keeps the new name). Tabs can be dragged into another order.
  - Right-click a tab (20.10.2026): New tab, Duplicate, Rename, Move
    left, Move right, Close, Close other tabs (asks first). Duplicate
    puts "<name> (copy)" right after the tab with the same cameras and
    time window (or live); the arrangement follows from the cameras.
    Zoom and marks are not copied. Right-click on the empty part of
    the row offers New tab only.
  - The tab on screen is light blue with a thick dark-blue rim; the
    others are white with a thin grey rim (20.10.2026).
  - Only the tab on screen works. A hidden tab sleeps:
      * no reads from the share, no drawing, no machine-value fetches,
        no preview preload, no playback;
      * in live mode it only notes the NAMES of new pictures as they
        are written (the folder watch costs nothing while it waits);
      * everything already loaded stays in memory.
  - Clicking back to a tab carries on where it was left — the timeline
    is never re-scanned:
      * a live tab jumps at once to the newest pictures that arrived
        while it slept, then one quick check of the folders picks up
        anything the watch could not see (e.g. a new hour folder);
      * a recorded tab is still on the same picture, with its preview
        preload kept.
  - Leaving the Image Slider for another of the main tabs puts the
    current layout tab to sleep the same way.
  - Memory: the preview preload can take up to 2 GB per tab. The tab
    on screen and the one used just before it keep theirs; an older
    hidden tab frees it and rebuilds it when opened again.
  - F11 (focus mode) and Ctrl+F11 (watcher mode) act on the tab on
    screen. Watcher mode also hides the layout tabs.
  - Where the layout tabs are (05.10.2026): in the main tab row, right
    after "Workshop", as small chips on a light grey strip, with "+"
    after the last one.
    They show only while the Image Slider is the main tab on screen.
  - Remembered on close (in %APPDATA%\ELI_ImageTools\slider_tabs.json):
    the tab names and order, the tab that was open, and for each tab
    its cameras, time window and the picture on screen. The camera
    ARRANGEMENT comes back through the saved camera layouts as before.
      * a live tab comes back live on today's current hour (e.g.
        14:00–15:00); later hours come in through live mode. The same
        when live mode reaches a new day: the first picture of the day
        at 7:30 gives 7:00–8:00, and only ever onto today. The program
        never sets "to 23:59" by itself (27.10.2026).
      * a recorded tab comes back on the same period and picture;
      * a single folder opened by hand comes back as that folder;
        pictures handed over by another tab (copied to a temporary
        folder) do not come back — the tab returns empty.
    A tab restored at start-up is only loaded the first time it is
    opened, so tabs you do not look at cost nothing.
  - "Send to Image Slider" from the Image Finder, the Shot Finder or
    the Workshop always opens a NEW tab, named after the camera, the
    folder or the moment.

LOADING IMAGES
  - Click "Settings" to open the time-window dialog: pick the day
    (or several), the From/To time to the minute, and the cameras.
      * The dialog opens on "Now" — today, the current hour.
      * To is the EXCLUSIVE end of the window, so 12:00–13:00 is
        exactly one hour.
      * Two multi-day modes: a day → day range (click first and
        last day), or one time window per day ("Add day"). Both
        preset every day to 07:00–21:00, and the ⚙ column gives a
        single day its own window (marked with *).
      * The camera list is the union over every selected window,
        so an empty day or hour cannot blank it out.
  - Single camera or multi-camera mode.
  - Under the pickers sit the three ways out of this tab, side by
    side: "➤ Image Finder", "➤ Shot Finder" and "➤ Workshop". The
    first two ask first what to send (see "SENDING BETWEEN THE TABS"):
      "Cameras only"  the cameras loaded here go into the other tab's
                      selection and are searched there.
      the results     "➤ Image Finder": the MOMENT on screen, where
                      that one instant is put side by side for every
                      camera and every day (one scrubbed to between
                      two frames can be sent as well).
                      "➤ Shot Finder": the cameras AND this tab's
                      time window.
    "➤ Workshop" sends the picture itself for measuring and marking.
  - Live mode is opt-in: tick "Live mode" in the time-window dialog.
    Without it the window is loaded once and nothing follows the
    newest frame. The "Now" button beside the tick is a different
    thing: it sets the pick to today and the hour it is, and leaves
    live mode exactly as it was.
  - In live mode new files are picked up by a Windows directory
    watcher (plus a 0.5–5 s adaptive poll as a safety net) and the
    view auto-advances to the latest frame. A silently dead watcher
    is detected and recreated.
  - The watcher reports a file the moment it is CREATED, which on the
    share is before the picture inside it has finished arriving. The
    picture is now waited for (up to about a second) instead of being
    read half-written, failing, and being asked for again a second and
    a half later by the safety net. That wait is what used to make a
    new shot appear roughly a second after it was really there — one
    camera measured 1.5 s before, 0.06 s after.
  - A file older than two minutes is never waited for: a picture that
    was truncated in the archive hours ago is not going to finish, and
    browsing must not stall on it.
  - Refresh (⟳) reloads new frames without resetting position.
  - Live mode (⇢) jumps to the newest frame automatically; green =
    on, red = off. Turns off the moment you move through time
    yourself, however you do it: dragging a slider, the mouse wheel,
    the arrow keys, clicking beside the handle, the frame arrows, or
    jumping to a saved timestamp or a trip. (Before 21.10.2026 only a
    drag did it, so the wheel or a jump left live running and the next
    picture pulled the view back to the newest one.)
  - While live mode runs, only the newest 3600 pictures per camera are
    kept in memory (about 6 minutes for a camera taking 10 a second).
    Turning it off reads the rest back from the share, which takes a
    few seconds. When that is done the view stays on the moment you are
    looking at by then — it used to go back to the moment live mode was
    turned off — and every camera is put on the main camera's moment
    again. Until then a fast camera may not move with the main one into
    the past, simply because its older pictures are not loaded yet.
  - EVERY camera updates on every shot. The camera whose radio button
    is ticked (the main one) sets the moment the grid is showing, and
    the others are put on that same moment. A camera that receives a
    picture a moment later than the main one now shows it straight
    away instead of waiting for the next shot. That also covers the
    camera whose file lands while the main camera's own picture is
    still being read off the share: it used to be put on the previous
    moment and then left there for a whole shot, which is why one
    particular tile always looked slower than its neighbours.
  - A camera that saves pictures far less often than the main one is
    kept at ITS own newest picture rather than being left frozen. Its
    clock is then red, because it is not on the same moment as the
    rest of the grid.
  - A camera that really received nothing new keeps its last picture.
    That is the only case a tile stands still.
  - Switching live mode on or off reloads every tile: all cameras are
    put on the current moment and redrawn at the resolution that mode
    uses.
  - FAST SCRUBBING (11.12.2026). After a fast drag through many
    pictures, a camera sometimes stayed empty, or kept showing a
    neighbouring preview picture, where the laser had been running.
    Now every camera checks, also when you are not in live mode,
    whether it shows the exact picture the slider points at; if not,
    it asks for it again after 1.5 s (then after 2, 4, 5 s). The same
    goes for the single-camera view. When you let go of the slider, the
    reads still queued from the drag are dropped, so the pictures where
    you stopped are read first.

PREVIEW PRELOAD
  - The PRELOAD PREVIEW switch is in SOURCE, next to the Live mode
    button: it is about where the frames come from — memory or the
    share, one read per slider position — not about how a picture
    looks, and it is the other half of the live/stored choice made on
    that row.
  - With live mode off the whole loaded window is preloaded at low
    resolution in the background, so dragging the slider repaints
    from memory instead of reading the share frame by frame. The
    frame you stop on is then re-rendered at full resolution.
    Progress is shown next to the frame info and hides when done.
  - Every way of stopping ends at full resolution, camera by camera as
    each one's read finishes (27.10.2026): releasing a slider, but also
    the arrow keys, the mouse wheel and the frame buttons, a zoomed
    tile and the Binary palette. Before, those last ones could leave a
    tile at grid size for good, and a slow read of the small picture
    that arrived late could replace the sharp one.
  - Turn it off to keep all the share bandwidth for the frame you are
    looking at; the slider then loads on demand and lags on stretches
    it has not read yet.
  - A typical window (4 cameras, a few hours) is held completely, so
    every frame you drag across is shown. On much longer windows the
    preload samples evenly instead, and the sampling is visible: see
    the timestamp colours below.
  - The preview is deliberately low resolution while you are moving.
    It sharpens about 0.2 s after you stop.

TIMESTAMP COLOURS (multi-camera tiles)
  Each tile's clock shows the frame ACTUALLY on screen, never the one
  requested, and its colour says how the two relate:
    amber            showing exactly the frame the slider asked for
    blue, with "~"   showing the nearest PRELOADED frame instead of
                     the exact one. Normal while the window is still
                     preloading; the time shown is the frame you are
                     really looking at.
    red              this tile is genuinely behind — it has not got
                     the frame it was asked for yet, or (in live mode)
                     it is showing its own newest picture because the
                     main camera has run more than 3 s ahead of it.
  In single-camera mode the same "~" appears in front of the Prague
  time when a preloaded neighbour is being shown.

PLAYBACK
  - Scrub with the slider or use Play (triangle) / Stop (square). The
    four buttons and the Speed box share one row; the buttons carry
    drawn symbols only, hover one for its name.
  - The time axis sits right under the slider(s) (06.10.2026): the
    axis line first, its ticks hanging down, the hours under them and
    the blue time of the frame on screen at the bottom, where it never
    covers an hour.
  - Its tick marks come in sizes: the longest at the start of a day,
    then 6 hours, hours, 15 minutes, 5 minutes and single minutes
    (03.11.2026), each size only while its marks stand at least 9
    pixels apart (the same rule as the CSS Logger graphs). Weekends
    are tinted light red and midnight is a dashed line.
  - With only a few frames loaded (up to 200, one tick per frame) the
    axis has the same calendar marks since 03.11.2026: the frames'
    own short ticks point UP from the axis line, the clock marks hang
    below it, weekends are tinted, and the dashed midnight line stops
    at the row of frame times so it never runs through one.
  - The two step buttons (triangle + bar) move ONE IMAGE per click
    (← / → do the same).
    HOLD one down and it keeps going, faster the longer you hold it:
    two images a second for the first second, then three, then four,
    five from the third second, EIGHT from the fifth and TEN from the
    eighth. Let go and it stops where it is. The two fast steps come
    only at the end of a long hold on purpose — every image is a read
    off the share for every camera on screen, so at ten a second the
    reads are outrun and only the pictures that arrive in time are
    drawn. That is what you want when you are holding the arrow to get
    somewhere; it is not what the first second of a hold should do.
  - Play speed: 0.10 to 5 %/s, as a % of the loaded frames per second
    of real time. So 1 %/s over 6000 loaded frames plays 60 frames a
    second. Speeds above 5 %/s were removed: on a window of any size
    they need to skip most of what they play, so the file names scroll
    but almost nothing is actually shown.
    Under the % speeds the Speed box also offers fixed rates (12.2026):
    1, 2, 5, 10 and 30 fr/s — frames per second, one frame at a time,
    never a skip, whatever the window size.
  - KEYS (12.2026), whenever no text or number box has the keyboard:
      Space        play / pause
      Home / End   first / last frame
      PgUp / PgDn  10 frames back / forward (also on the timeline
                   slider itself, instead of its own page step)
      A / B        Set From / Set To at the frame on screen
      Ctrl+Z       undo the last change to the marks on the picture
                   you are editing — adding, moving (a whole drag is
                   one step) or deleting; the last 50 steps are kept.
  - REMEMBERED (12.2026): the play speed, the camera label size, the
    last camera set and the main window's place and size (or
    maximized) come back at the next start. The first start, or a
    broken settings file, opens maximized.
  - SHARE ERRORS AND STOP (12.2026). When an archive folder cannot be
    read while frames are listed, the other folders still load and the
    status line says in red "⚠ Incomplete — share error (N folders
    unreadable)"; hover it for the details. Saving a range shows a Stop
    button: it ends the save between two images and keeps every image
    already written, and the Saved box says "Stopped". The "Loading PV
    values" box that a save waits in has Cancel. Save range takes only
    the frames between From and To (until 12.2026 a range with fewer
    than two frames could take any later frame, however far past To).
  - While the preview carries playback the tick runs at 60 Hz rather
    than 30, which halves how many frames have to be skipped at the
    same playback speed.
  - PREPARED PLAYBACK (22.12.2026). Play first reads small copies of
    every image in From..To (or the loaded time window when no range is
    set) for every camera on screen. A bar under the Play buttons shows
    "Preparing playback 130 / 400 images"; Stop cancels it. Then it
    plays from memory at the asked speed BY THE CLOCK: the frame shown
    is the one that belongs to the time elapsed since Play, so a slow
    computer skips frames instead of playing slower than asked (a stall
    of more than half a second is not caught up — playback resumes from
    there). A range too long for the preview memory is prepared every
    few images, and the status line says so. Until 22.12.2026 play
    read the share for every camera on every step, so with many cameras
    at 30 fr/s or 2 %/s it stuttered and showed half-empty tiles.
  - AUTO VALUES ARE HELD WHILE PLAYING (22.12.2026). The Auto contrast /
    brightness / gamma values of each camera are measured when Play
    starts and kept for the whole run, so the picture does not pump
    from frame to frame; they are measured again on Stop.
  - Two play modes: discrete (frame-by-frame) or continuous
    (time-based interpolation).
  - F11 — focus view: every camera gets its own borderless window that
    stays on top, and the main window goes down to the taskbar. Each
    window is cut to its picture: the picture keeps the size it had,
    and the grey band around it is taken away. Drag a picture to move
    its window, drag the edge to resize it; when you let go, the
    window is fitted to the picture again. The PV panel has a window
    of its own and always stays above the camera windows, even right
    after you click one. Ctrl+F11 — watcher view: edge-to-edge, for a
    wall display; the PV panel stays above the cameras there too. ESC
    or the same key returns.
  - Hide the left panel (16.12.2026): the thin grey strip with the
    arrow right of the left panel hides it and gives the cameras its
    width; click again to bring it back. Remembered between runs.
    Watcher view hides the strip too and leaves the panel as it was.
  - A new Time window for the same cameras (16.12.2026) keeps every
    camera where it is on screen. The automatic arrangement also
    follows the camera picker's "List order / Coverage" choice.
  - UI size (16.12.2026): at start the program measures the main
    screen. If it is smaller than full HD at 100 % Windows scaling
    (1920 x 1040 usable), the whole UI is drawn smaller in proportion,
    down to 80 %. Larger screens get the normal size. Moving the
    window to another screen does not change it until the next start.
    With monitors of different Windows scaling attached (a laptop at
    150 % next to monitors at 100 %) nothing is made smaller: on top of
    mixed scaling, tooltips and pop-ups came up on the wrong monitor
    (21.12.2026).
  - Double-click a camera (26.10.2026): that one camera moves into a
    window of its own — focus mode for one camera — and the other
    cameras stay in the Slider, spread over the space it left. The
    window still plays live. Drag it anywhere to move it, drag its edge
    to make it bigger or smaller, drag with the RIGHT mouse button over
    the picture to zoom into that part, middle-click to zoom back out.
    A double-click inside the window, ESC, F11 or Alt+F4 puts the
    camera back into its place. Several cameras can be out at once.
    Each camera's window opens where you left it last time. A new time
    window keeps the camera out. Starting focus mode (F11 in the main
    window) or watcher view brings the lifted-out cameras back first.
    The double-click does not change which cameras are selected. While
    a drawing tool (Cross / Circle / Square) is armed, a double-click on
    the picture stays a drawing click. (Until 26.10.2026 the
    double-click filled the whole monitor with that one camera.)

DISPLAY OPTIONS
  - WHICH CAMERAS A DISPLAY SETTING HITS (several cameras on screen):
    Palette, Auto-stretch, Brightness, Contrast and Gamma go to the
    cameras selected in the layout, or to every camera when nothing is
    selected. They are applied AT THE MOMENT YOU MOVE THE CONTROL, and
    only then. Selecting another camera afterwards does NOT copy the
    current settings onto it — each camera keeps what it was last
    given, so you can put one camera on Binary and leave the rest on
    Gradient. Each control also travels on its own: changing the
    brightness of a camera does not repaint its palette.
    Saving works the same way — each camera is written out with the
    palette it is shown with.
    ADDING A CAMERA (10.12.2026): the cameras already on screen keep
    their own settings, and the new camera starts on the plain defaults
    (Gradient, 0 / 0 / 1.00, no Auto, 0°) — it never takes over the
    settings of another camera. The cameras you had selected stay
    selected.
  - WHAT THE PANEL SHOWS is the other half of that rule: click a camera
    and the palette, the three rows and their Auto boxes jump to THAT
    camera's own settings. Set one camera to 0 / 50 / 0, click another
    that was never touched and you see 0 / 0 / 0; click back and the
    0 / 50 / 0 is there again. Clicking a camera never changes it —
    it only changes what you are looking at in the panel.
    With several cameras selected that are NOT set the same, the rows
    that differ show a "≠" instead of a number and an amber line under
    them names those rows. Move any of the controls and every selected
    camera is set to what you moved it to, so the "≠" goes away.
  - Color palette: Default, Grayscale, Gradient, Binary, False Colors,
    Rainbow, Hot, Black & White, Viridis, Plasma, Inferno, Jet, Turbo.
    Binary, False Colors and Rainbow are the NI Vision palettes of those
    names.
    Binary was MEASURED against the real NI viewer (re-measured on 16
    cameras in October 2026) and now matches it: 15 colours — red,
    green, blue, yellow, magenta, cyan, orange, rose, chartreuse,
    violet, azure, spring green, light red, light green, light blue —
    repeating, black at 0 and white for a saturated pixel. The colour
    changes every 16 camera counts (out of 4095), so the cycle repeats
    17 times over the scale and a few counts of noise already change
    the colour — the "confetti" look of the NI window. A colour boundary
    is always the same pixel value: the same colour means the same
    intensity in every frame and on every camera, and you can read a
    level off the picture. That also means Binary ignores Brightness,
    Contrast and both Auto boxes — they are greyed out, the same as on
    Default — because any stretch would move every pixel to a different
    colour.
    Because its colour changes with the value, Binary is also drawn
    without any smoothing: fitting the frame into the view picks whole
    pixels instead of averaging them, since the average of two cycle
    colours is a third, unrelated one and averaging turned the picture
    into grey mush. Expect it to look grainy — that grain is the data.
    In live mode (26.10.2026) a Binary camera is read at full size
    straight away: at 3.3 Hz it used to show a small first picture —
    which on Binary is not just blurry but wrongly coloured — and the
    full one half a second later. Drawing a Binary or False Colors frame
    also got about six times faster.
    Rainbow goes blue to red with a wide green
    middle, black at 0 and white at 255.
    False Colors was MEASURED against the real NI viewer (October 2026)
    and now matches it colour for colour: a whole spectrum from dark
    magenta through blue, cyan, green, yellow and red to pink, with fine
    lighter/darker contour bands (about 21 over the scale) that draw the
    outline of a beam. The very bottom fades to dark, the top fades to
    pale pink, a pixel at 0 is grey and a saturated pixel is white. Like
    Binary it sits on the fixed 16-bit scale — the same colour is the
    same intensity on every frame and camera — so it too ignores
    Brightness, Contrast, Gamma and the Auto boxes (greyed out).
  - Brightness: additive offset, -255 to +255. Auto sets that same
    slider for you: the offset that puts the frame's dark background at
    0. It only shifts the picture, it never spreads it — on a dim frame
    that alone changes very little, and spreading is what Contrast and
    its own Auto are for.
  - Gamma: slider 0.30-1.50 with its own Auto box and reset, next to
    Brightness and Contrast. This is the control for "the picture is
    dark but I want to keep the numbers honest": below 1.00 it lifts the
    dark end of the range, and unlike Auto contrast it does NOT rescale
    the frame to its own content, so the same pixel value still gives
    the same colour in every frame and on every camera. 0.50 is the
    working point on these cameras (a PASF1 frame goes from mean code 21
    to 73). What you give up is that equal count differences stop
    looking equally big - the dark end is stretched and the bright end
    compressed - so the readout always names the gamma in use.
    Auto picks the curve that puts THAT frame's median at 45 % of the
    range; being per-frame it gives up comparability the same way Auto
    contrast does, and it parks the greyed-out slider on the value it
    used so you can always read what you are looking at.
    The gamma row stays usable whatever the other two Autos are doing -
    a curve and a gain work together, exactly as they do when you set
    the sliders by hand.
  - Rot (rotation, 10.12.2026): slider 0-359°, the angle in the box
    next to it (type a number to set it exactly), ↺ back to 0°, and
    the buttons 90°, 180° and 270° under it. Only the PICTURE turns;
    the camera's frame on screen stays as it is, so at 45° the corners
    are cut off (shown black), and at 90° / 270° a frame that is wider
    than tall loses its left and right ends. Like the rows above it
    goes to the selected cameras (every camera when none is selected)
    and is kept per camera. Saved images and images sent to the
    Workshop are turned the same way as on screen.
    "Whole" (the box at the end of the Rot row, where the other rows
    have Auto): the turned picture is shrunk just enough that the
    whole camera picture stays inside the frame — at 90° a 1600×1200
    camera is shown at 3/4 size with black bars beside it, at 45° no
    corner is lost. Kept per camera like the angle; saved and sent
    images are shrunk the same way.
  - Reset all (right of "Label size", 10.12.2026): the selected
    cameras go back to the raw image — Default palette, contrast,
    brightness and gamma neutral with Auto off, rotation 0° with Whole
    off, zoom reset, subtraction reference removed, marks deleted.
    With no camera selected (and with one camera on screen) it asks
    first; on Yes every camera is reset, and the shared Subtraction box
    is switched off with Diff threshold and Offset back to 0.
  - Contrast: multiplicative gain around the frame's own black level,
    so raising it spreads the signal instead of crushing the picture.
    Every 64 steps double the gain (+64 twice, +128 four times, the end
    of the slider 64 times) — the dim cameras need about 40 times before
    anything can be seen, which is why it reaches that far.
    Auto sets that same slider for you, and since 22.12.2026 each Auto
    box does something useful alone as well as together:
      · The window is measured on the BEAM, not the whole frame: black
        level = p0.5 of the frame, top = the brighter of p99.5 and the
        beam's own level (p99 of the pixels clearly above the
        background). A small beam that fills under 1 % of the frame
        used to fall below p99.5, so the autos stretched noise.
      · Auto contrast alone: the gain that puts that top at white,
        with the dark background left where it is.
      · Auto brightness alone: moves the beam towards mid-grey (128),
        but never lifts the background above near-black (12); on an
        already bright frame it darkens. It used to only ever darken.
      · Auto gamma: bends the scale so the median of the BEAM pixels
        sits at mid-grey. It used to aim the frame median — background
        noise on a laser frame — at mid-grey, so it always ended at
        0.30 and turned the background milky. No beam = gamma 1.00.
      · Auto contrast AND Auto brightness together: the picture an
        auto-scaling viewer (ImageJ, Windows Photos) shows — the
        background pulled to black and the beam spread to white.
    The fast preview drawn while you drag or play now uses the same
    gamma as the finished picture (it left gamma out before, so the
    picture jumped when the sharp image arrived).
    While an "Auto" box is ticked its slider is greyed out but still
    moves to the value that box chose. That number is a real setting:
    untick Auto, type it in, and the picture is the same. Unticking puts
    your own value back rather than keeping Auto's, so a tick and an
    untick never lose what you had set.
  - The three rows are labelled "Con:", "Bri:" and "Gam:" and each shows
    the number in use to the right of its slider (contrast -384..+384,
    brightness -255..+255, gamma 0.30-1.50) — the setting on screen is
    always readable, including the value an "Auto" box picked. The names
    are abbreviated to make room for that number; hover the name, the
    slider or the number for the full name and what it does.
    That number is printed two different ways, because it means two
    different things. Black = a setting you made. Grey and italic = the
    row's "Auto" box is on, so it is a value Auto MEASURED, and with
    several cameras on screen it is the MASTER camera's measurement (the
    one with the radio button). Every other camera is levelled from its
    own frame and has its own value, which is not shown anywhere — one
    slider row cannot print six numbers. Black on grey is the whole
    difference between "all cameras are set to this" and "this is what
    one camera came out at"; hover the number for the same note.
  - All four controls work on every palette EXCEPT "Default".
    "Default" is view-only: the file exactly as it is stored in the
    folder, no palette and no brightness/contrast, so those four
    controls are greyed out while it is selected. Pick "Grayscale" for
    the same picture with the controls live. Subtraction still works
    on "Default".
  - Subtraction mode: load a reference frame; subsequent frames show
    the pixel-wise difference. Threshold slider suppresses noise, and
    the difference statistics are shown next to it. The reference is
    named in a green "Ref:" strip under the camera name, and a
    warning appears if it no longer belongs to the loaded set.
      · SET REF and REMOVE REF sit on the same row as the Subtraction
        checkbox, so the switch and the thing it needs set are read
        together. Both act on the cameras selected when you click,
        and offer to cover all of them when nothing is selected.
        Removing the reference leaves the Subtraction checkbox
        exactly as you set it; with no reference left, the panel says
        so instead of quietly showing plain frames. REMOVE REF is
        greyed out while there is nothing to remove.
      · THE NUMBERS MEAN THE SAME THING ON EVERY FRAME. Gamma,
        Contrast and Brightness are applied to the finished
        DIFFERENCE, never to the frame before it is subtracted, so
        moving any of them changes only what you see and not a single
        number. (Gamma used to bend the current frame before the
        subtraction while the reference stayed linear - and with Auto
        gamma it bent every frame by a different amount, which is why
        the maximum wandered for no reason.)
      · AUTO IS MEASURED ONCE PER RUN. With Auto contrast, Auto
        brightness or Auto gamma ticked, the values are worked out on
        the first difference frame that actually differs and then held
        for every later frame, so the picture stays steady and two
        frames can be compared by eye. They are measured again when
        you set or remove a reference, switch Subtraction on, change
        the Diff threshold or Offset, or tick an Auto box. Without the
        hold each frame was adjusted by its own numbers and the
        picture kept brightening on its own.
      · WITH A REFERENCE SET THE FRAMES ARE READ AT FULL RESOLUTION
        STRAIGHT AWAY, because the statistics are measured on the
        picture that was actually decoded and a shrunken one averages
        neighbouring pixels - a lower maximum and a different pixel
        count for the same pair of frames. While you are dragging the
        slider or playing back, the smaller render is still used for
        speed; the numbers from it are then shown in AMBER with "..."
        after them and the histogram bars go grey with "not final"
        written on them, and they turn green again the moment the
        full-size render lands. This holds with Subtraction OFF too
        (03.11.2026): with a reference set, every new live shot used
        to be read small first and its histogram flashed grey "not
        final" for a moment before the right one; now it is read at
        full size at once and the numbers change only when the
        picture they belong to is on screen.
      · THE NUMBERS AND THE HISTOGRAMS BELONG TO THE REFERENCE, NOT TO
        THE CHECKBOX. Untick Subtraction and they stay exactly where
        they are and go on following the frames - every frame is still
        measured against the reference, only the picture goes back to
        being the ordinary one. That is what lets you click Subtraction
        on and off to compare: nothing moves. (They used to vanish the
        moment the box was unticked, and because the INFO panel sits
        ABOVE the settings column the whole column - the Subtraction
        checkbox included - jumped about 110 px up under the cursor.)
        They go away when the REFERENCE goes: Remove ref or a new
        reference.
      · A REFERENCE STAYS UNTIL THE PROGRAM IS CLOSED (26.10.2026).
        Pick a reference at 8:30, then open a time window without
        8:30 in it: the reference is still there, on the same camera,
        with its green "Ref:" strip. It is remembered by camera name,
        so it follows its camera whatever the order or the set of
        cameras. Only Remove ref or closing the program forgets it.
      · CHANGING THE DIFF THRESHOLD OR OFFSET MOVES NOTHING
        (26.10.2026). The old numbers and histograms stay in place,
        in amber with "...", until each camera's new ones arrive, so
        the settings column under the cursor stays still.
      · THE HISTOGRAM STAYS EVEN WHEN NOTHING DIFFERS. On the
        reference frame itself the difference is zero everywhere, and
        the picture is then drawn as an empty box with its 0-255 axis
        rather than being taken away. Otherwise stepping off the
        reference brought it back and the whole settings column slid
        down by its height under the cursor.
      · The statistics say HOW MANY PIXELS ARE ABOVE THE BACKGROUND
        of the difference frame (the background being its darkest
        value, which on a difference is 0 and is printed only when it
        is not), WHAT SHARE OF THE FRAME that is, the AVERAGE and the
        BRIGHTEST difference on the 0-255 display scale, and - the
        line that says whether anything actually happened - HOW MANY
        PIXELS DIFFER BY AT LEAST 10, 25, 50 AND 100. A bare count of
        everything that is not exactly the reference is dominated by
        sensor noise and reads the same on a quiet frame as on a
        changed one; the level counts do not. All of it is counted
        after the diff threshold and before the visibility offset, so
        the numbers stay physical.
      · Under them sits a small histogram: how many pixels differ at
        each brightness, 0 on the left, 255 on the right, with tick
        numbers across the axis. Only the pixels above the background
        are counted - the background alone is nearly the whole frame
        and would flatten every other bar - and the bars are on a
        square-root scale, so a handful of very bright pixels is
        still visible.
      · THE NUMBERS ARE WRITTEN INSIDE THE HISTOGRAM. Top left,
        "top" is how many pixels the tallest bar stands for - that
        one is a pixel count. The three on the right are the
        difference itself, on the same 0-255 scale as the bars:
        "max" in red is the brightest differing pixel (the red line
        marks where it sits), "mean" in blue the average of every
        counted pixel, and "min" in purple the faintest pixel that
        still counts (a purple dotted line marks that one). With the
        diff threshold at 0, "min" is the noise floor the sensor
        leaves behind; set a threshold and "min" reads it back, which
        is how to check the threshold is doing what it says. A
        histogram too narrow for all three drops "min" first, then
        "mean", rather than printing them on top of each other - so
        a one-camera panel shows everything and a small tile in a
        grid keeps "max".
      · EVERY CAMERA GETS ITS OWN BLOCK: its name and numbers, then
        its own histogram directly beneath them. (There used to be
        one histogram for the whole grid - the selected camera's -
        above a list of numbers for all of them, so the picture
        described a different camera than the lines above it.) The
        blocks scroll once they fill their box, so a many-camera grid
        cannot push the settings column off the screen.
      · What used to be printed here and no longer is: the size of
        the frame, the same on every frame.
  - Pixel normalization: the 16-bit value against the camera's own
    range. No per-frame auto-scaling, so one palette colour always
    means one intensity, and low-signal cameras (the PDxM1 diodes)
    show their real intensity without needing Auto contrast.
    Why the archive does NOT destroy the intensity: it stores
    value = counts x 65535/(2^bits-1), a FIXED factor within a frame,
    not a per-frame stretch. Measured on the PD reference frames — a
    warmup frame whose peak is 3378 counts stores a maximum of 54061
    (= 3378 x 16.0037), not 65535, and dividing back gives exactly 3378.
    A dark frame therefore stays dark in the file.
    The PNG "MaxValue" field is the PEAK OF THAT FRAME in counts, not
    the sensor range (it reads 4095 only on a saturated 12-bit frame),
    so nothing here divides by it.

  - Why the range is not simply 65535: the archiver picks that factor
    from EACH FRAME's own peak, rounded up to the next power of two. A
    camera whose peak sits right on one of those steps therefore gets a
    factor that changes from frame to frame, and dividing everything by
    65535 made its picture jump between two brightnesses with nothing
    physical behind it — C03-081-PCW3NF alternated between dark orange
    and green every few seconds at the same shot energy.
    So every frame is shown against the CAMERA SENSOR's range instead:
    4095 counts. That is one number for the whole archive, worked out
    from each picture's own metadata, so two pictures — from the same
    camera or from different ones — can be compared by eye. Checked
    2026-08-20 over a whole day: all 88 cameras are the same model
    (Basler acA1600-20gm) and no picture anywhere reads above 4095.
    What this means in practice: a camera running at a tenth of its
    sensor range now LOOKS a tenth as bright, because it is. Use Auto
    contrast or Gamma to open up such a picture — the readout line
    always names what was applied.
    Earlier versions instead learned, per camera, the largest range
    that camera had been seen to use, and kept it in
    %APPDATA%\ELI_ImageTools\cam_depths.json. That went wrong in two
    ways, so it is gone: a camera the app had only ever seen dim was
    shown against its dim range, and a single picture with an unusually
    high peak darkened that camera for good — C03-081-PCW3NF ended up
    recorded at the 65535 range and came out black on screen while the
    file held a perfectly normal picture. The old file is no longer
    read; you can delete it.

OVERLAYS
  - Circle, square and cross marks, drawn on the picture with the mouse.
  - AS MANY OF EACH AS YOU LIKE. Every click adds another mark: three
    crosses on three spots, two boxes around two regions. Switch Draw on
    for the shape you want and
      · click an empty place        — a new mark there (drag it to draw
                                      an ellipse or a rectangle at the
                                      size you want; a plain click makes
                                      a small one you can then pull out)
      · click a mark you already
        have                        — picks it out, and you can drag it
      · press Delete                — takes the picked-out mark away
      · Ctrl+click on a mark        — a NEW mark on top of it, instead of
                                      picking up the one that is there
    You only ever click the shape whose Draw button is on: with crosses
    switched on, the circles and boxes are not in the way. The mark that
    is picked out is drawn thicker, with a black casing and white dashes,
    so it can be seen on a black field and on a blown-out beam core
    alike; a circle and a box also show their white grab points, which
    are what you pull to resize them. "Remove selected" still takes every
    mark off at once.
    Switching Draw on picks out the last mark of that shape on the camera
    being drawn on, and Delete then really removes it. Corrected
    02.10.2026: switching Draw off and on again left the last mark LOOKING
    picked out while Delete did nothing — the Draw button had taken the
    keyboard away from the picture.
  - Ticking a box no longer draws anything by itself — the picture stays
    as it is until you place a mark. It used to put a cross in the middle
    of the image, which also meant a save wrote an extra "annotated" file
    that was identical to the original.
  - NO CAMERA MARKED. Draw is switched on for every camera, but
    nothing appears until you click a picture: the mark is drawn on
    that one camera, at the spot you clicked, and on no other.
  - SEVERAL CAMERAS AT ONCE. The Draw and Cal buttons work on the
    cameras you have marked.
    Draw and one click puts the same mark on every marked camera at the
    same place in the picture: click the middle of one camera and it
    lands in the middle of the others too, whatever size their pictures
    are. Adding, moving and deleting all travel the same way, so the
    marked cameras always carry the same set of marks. Only the shape you
    moved is copied, so moving a cross leaves their circles alone. Cal
    measures each marked camera on its own picture — one click, one
    result per camera — and if it cannot find the shape on some of
    them, it names those cameras in one message, with the reason ("no
    beam", "beam touches the frame edge", "not beam-sized").
    SQUARE CAL (22.12.2026) measures on the camera's RAW numbers, not
    on the coloured, contrast-adjusted picture: the frame is averaged
    down to about 512 px and median-filtered (hot pixels), the
    background and noise are taken from the frame border, and the beam
    is every pixel above half-way between background and the beam's
    plateau. The biggest connected piece is the beam; a bright ring
    round the whole frame (a lit sensor edge) is skipped when anything
    else is there. The box edges sit where the beam crosses half its
    height, measured on the middle half of the beam only, so rounded
    corners do not shrink it. A frame with no beam gets no box. A new
    square Cal REPLACES the previous Cal box instead of adding a second
    one, and the marked cameras follow as with any other mark. Until
    22.12.2026 it took the single strongest edge of the displayed
    picture and pushed it outwards, so the box often sat on the frame
    edge or grew too big, and every click added another box. The
    circle Cal is unchanged.
    Marking a camera is done on its name bar; while Draw is switched on
    a click on the picture draws instead of marking.
  - TURNING A MARK. The picked-out mark has a knob above it — a white
    disc with a dark turning arrow, on a stalk that starts at the edge
    of the mark (it used to start at the centre and ran over a cross's
    upper arm).
    Drag it round to turn the mark about its centre; hold Shift for
    steps of 15°. Crosses, circles (ellipses) and boxes all turn;
    moving or resizing a turned mark keeps its angle, and a turned box
    is resized along its own turned edges. The angle travels with the
    mark to the other marked cameras and into every saved picture.
  - "Overlay settings" (the paint-brush button) — one section each for Crosses, Circles and
    Squares (rebuilt 20.10.2026). Each section starts with "Apply to",
    and EVERYTHING below it is for that choice:
      "All crosses – all cameras" (the default) — every cross on every
      camera, and the look new crosses get; this is also the look
      saved pictures use;
      "All crosses – selected camera(s)" (only while cameras are
      selected) — the crosses of the selected cameras only;
      "Cross 1", "Cross 2", … — that one mark. It keeps its own look
      (colour, thickness, size, outline) when it is moved, turned or
      copied to other cameras, and in every saved picture. Setting
      "All crosses – all cameras" again gives it back the common look.
    While this window is open every mark on the pictures carries a
    small white number tag — the same 1, 2, … — so you can see which
    mark "Cross 2" is. Switching "Apply to" keeps what you already
    changed for the previous choice; OK keeps it all, Cancel undoes it
    all. The fields:
      color, thickness;
      size (crosses: arm length from the centre) — width and height
      (circles, squares: in pixels of the camera picture, about the
      mark's centre; shown only when such marks are drawn);
      outline — "On", its colour (black by default) and width in px
      on EACH side of the line. It is a rim under the line, so the
      mark stays visible on a blown-out beam and on a black field. On
      by default, 1 px. Drawn on screen and in every saved picture;
      on a large saved frame it grows with the line;
      angle in degrees, counter-clockwise — the marks turn while you
      type (shown only when such marks are drawn).
    No number has a made-up upper limit any more (the old "max ~"
    hints were wrong for large frames). "All marks angle" at the
    bottom turns every cross, circle and box on every camera at once.
    The common look is REMEMBERED between runs, and a camera opened
    for the first time draws its marks in it.
  - Overlay settings for the PV panel: configure size, opacity, and
    limits.
  - Overlays can be burned into exported images ("Save with overlay").
    With it ticked, the PV values are added as a white bar under the
    picture. Two things decide what appears there: the tick box itself,
    and the eye column in the PV values list — a PV switched to the
    crossed-out eye is left out. The bar goes into the extra file whose
    name ends with "_annotated", not into the file you name in the save
    dialog. A value the archiver cannot deliver gets the same coloured
    dot as on screen (red = not published yet, grey = no value, orange
    = an earlier shot's number), so the bar is never quietly left off; if the
    bar itself cannot be drawn, the "Saved" box says so and the reason
    is written to image_tools_diag.log.
  - PDxM1 / PDxM2 diode cameras have a configurable measuring grid:
    right-click the picture to open it, set the number of rows and
    columns and drag individual lines. Every line is stored as an
    absolute position in the image, so moving one does not shift the
    others, and cameras of the same type share one configuration.
    The window (26.10.2026) shows "Show grid" and the grid preview
    first; the rest is in two folding groups, closed at the start:
    "Grid layout" (Columns, Rows, Reverse columns, Equal columns /
    rows) and "Lines and labels" (line width, transparency and colour,
    label size, transparency, colour and outline). Click a group's
    bar to open or close it; it stays that way until the program is
    closed.
  - REFERENCE FRAMES (26.10.2026). The camera program draws white
    reference frames on its live screen (where the beam belongs), but
    they are not written into the stored picture, so the Slider draws
    them back on. Every camera can have several. Right-click the
    picture and press "Reference frames" at the bottom of the Image
    settings window (or right-click the camera's name bar ->
    "Reference frames") to open the "Reference frames" window:
      * The table lists the camera's frames: a Show tick, the name, where
        it came from ("By hand" or "Camera window" with the date and
        time it was read) and its colour. Tick the ones you want on the
        picture; several can be shown at once, each in its own colour.
        A tick is saved the moment you click it.
      * "Add by hand" adds a new frame (a copy of the selected one, or
        the middle of the picture). Set its edges, line width, opacity
        and colour under the table.
      * "Read from camera window" photographs the camera program's
        window on THIS computer and adds the reference marks it shows
        as new rows: rectangles, circles (ellipses) and crosses, white
        or in one flat colour (yellow, green, cyan, red, …). Each keeps
        its shape and the colour it was drawn in. A cross may run
        across the whole picture; its centre is where the arms meet. A
        circle drawn round a cross in the same colour gives both. A
        filled spot (a saturated beam) and the bands of a false-colour
        palette are not taken for marks, and neither is text written on
        the picture (camera name, time, read-outs — white or yellow,
        small or large): a blob standing in a line of similar blobs is a
        letter, so a large "O" is not a circle and a "+" is not a cross
        (2.12.2026). The window is found by the camera's name in its title
        ("Automatic"). For the L3 cameras that is the camera's real
        name, not the archive folder's: folder "L3-OM1NF-C311" finds the
        window "C311_OM1NF", and the camera number tells apart names
        inside one another (PTM9NF / CPTM9NF). A white frame or white
        text on the camera picture does not stop the picture from being
        found. If its title does not say the camera, pick the
        window in the "Camera window" list ("Refresh list" lists the
        open windows again). The camera program must be open and not
        minimised. If it is not open on this computer, the window says
        "The window of camera ... was not found on this computer" and
        nothing is added. Before anything is added you see the
        photographed window: the camera picture in blue and every mark
        found in red, in its own shape and numbered. Under it one tick
        box per mark ("2) Circle, #ffe600 — left …"); untick any that is
        not a reference mark and press "Add the ticked marks". If the
        blue box is wrong, drag over the camera picture with the mouse
        and it is read again (that area is remembered for the camera).
        The camera program is assumed to show the whole frame, not
        zoomed in. Every read keeps the photographed window (the last
        20) in %APPDATA%\ELI_ImageTools\ref_reads, so a mark that was
        missed or misread can be looked at afterwards.
      * "Shape" under the table (Rectangle / Circle / Cross) changes
        the selected mark's shape. Left / Top / Right / Bottom are its
        box (the circle fills it; a cross's arms run from edge to
        edge); a cross also has "Centre X / Centre Y", where the arms
        meet. The number boxes are plain fields — type, or click and
        turn the wheel.
      * "Rename" (or double-click a name) and "Delete" (asks first).
      * NOTHING IS OVERWRITTEN: every read and every "Add by hand" is a
        new row. Renames, deletes and moved edges wait for OK; Cancel
        puts everything back.
    PCW3_NF keeps its hand-measured square as the frame "Measured by
    hand" — its saved position, style and on/off state are taken over
    unchanged; "Reset to measured default" puts that one back to the
    measured position. Frames are drawn on screen only — a picture you
    save stays the plain stored frame.
  - IMAGE SETTINGS WINDOW (17.12.2026). A plain right-click on a
    picture opens the "Image settings" window: Con / Bri / Gam with
    their Auto boxes, Rot with 90° / 180° / 270° and Whole, Palette,
    Subtraction with Set ref / Remove ref / Diff threshold / Offset,
    Cross / Circle / Square with Draw and Cal, Overlay settings,
    Remove selected, Reset zoom and Reset all. These are the same
    controls as in the left panel: a change in either place shows at
    once in the other and on the pictures. The window can be moved
    anywhere, stays on top — also over full screen and over the
    camera windows of F11 — and reopens where it was last left.
    × or Esc closes it. Which cameras it changes:
      * nothing selected: the camera you right-clicked. It is selected
        while the window is open and unselected again when it closes;
        a right-click on another camera moves the window over to that
        one.
      * one or more cameras selected: the selected ones, whichever
        camera you right-clicked.
    The title bar says which: "Image settings – <camera>" or
    "Image settings – 2 selected cameras". "Reference frames" at the
    bottom (on a diode "Reference grid") opens the window that a right
    click used to open directly. Right-click and DRAG still zooms on
    every camera. All these windows are light whatever they are opened
    from (until 2.12.2026 the dark camera area leaked into them).
  - The menu of a camera's name bar (right-click it) is white with
    dark text; until 17.12.2026 it came out black with dark text,
    unreadable, most visibly in full screen.
  - OWN CAMERA NAME (2.12.2026). Right-click a camera's name bar ->
    "Rename camera", or use the "Camera name" box at the top of the
    Reference frames / Grid Config window. The name bar shows the own
    name; its tooltip gives the camera's folder name. An empty box
    means the folder name. Only the name bar changes — camera lists and
    saved image names keep the folder name. Kept per station:
    <scratch>\Software\Image Tools\shared\<COMPUTERNAME>\
    camera_names.json (office leg first, then the lab leg; until
    10.12.2026 the folder was Software\Image Tools settings, and a file
    found only there is copied into the new place once), with a copy
    in %APPDATA%\ELI_ImageTools\camera_names.json used while the share
    is out of reach. The share is read once in the background when the
    first camera tile appears; names renamed here while the share was
    out of reach are newer and go up to it on the next read.
  - MIDDLE-CLICK a picture and that camera shows the whole frame
    again. It undoes the zoom on the camera you clicked and on no
    other one, whether that camera is selected or not — the "Reset
    zoom" button still works on the selected ones together. A middle
    click on a camera that is not zoomed does nothing, so it never
    reloads a picture for no reason.
  - MARKS STAY ON THE PICTURE WHEN YOU ZOOM (05.10.2026). A cross,
    circle or box is stored as a place on the whole frame, not on
    the screen: zoom in and it stays on the same sensor pixels and
    grows with the picture; its shape is kept whatever shape the zoom
    box had (a circle stays round, a square stays square); zoom out
    or middle-click and it is exactly as drawn. A mark drawn while
    zoomed lands on the pixel you clicked, and a click-made circle or
    box gets the usual size on SCREEN. A saved picture — always the
    whole frame — gets the mark where it was drawn. Before, a mark
    kept its place on the screen, so zooming slid it off the beam and
    stretched it with the zoom box.
  - THE COUNTER at the top of INFO. One camera: frame on screen /
    frames loaded. Several cameras: "12 / 340 merged · 1020 in total":
      · merged = SHOTS. Frames of different cameras whose times fall
        together are one shot — within half of the fastest camera's
        usual frame gap, never more than 2 s — and two frames of
        the same camera are never one shot. 12 is the shot on screen.
      · in total = every frame of every camera loaded.
    Before, the second number was the count of distinct time stamps,
    so a shot the cameras stamped a few ms apart counted several
    times. Corrected 05.10.2026: the cap was 0.5 s, but the cameras
    stamp one shot up to 0.68 s apart (measured on 05.10, 8 cameras,
    one frame per 5 s), so ~100 of 1084 shots were counted twice.
  - Units: a unit typed as mm^2, cm^-1, fs^3 is SHOWN as mm², cm⁻¹,
    fs³ — in the PV values list, the panel on the picture, the
    graphs and the Shot Finder. The Unit box itself keeps showing
    what you typed.

MULTI-CAMERA LAYOUT
  - NAME BAR ON THE PICTURE (11.12.2026). A camera's name and time bar
    sits directly on top of its picture, and the two are centred in
    the window together. In a wide window the bar used to stay at the
    very top with an empty band between it and the picture. The Layout
    picture shows it the same way.
  - The arrangement is made in the "Camera" window, in the Layout
    picture under the list of picked cameras. It is there the moment
    the window opens — there is no second button to find and no second
    window to open.
  - The Layout picture is a true SCALE MODEL of the camera area, not a
    sketch: the arrangement in it is worked out for the real area in
    real pixels and then drawn smaller by one single factor, so every
    window, every picture and every name bar has the proportion it will
    really have. Before, the arrangement was worked out on the small
    board itself while the name bar kept the real area's height in
    plain pixels — so the name bar came out several times too fat, and
    the arrangement shown could genuinely differ from the one the
    cameras ended up in.
  - The picture is shaped to the camera area exactly, so there are no
    hatched strips down its sides. Room left over in the window shows
    as ordinary window background above and below it, which is what it
    is. The strips were the first attempt and they misread badly: they
    looked like area the cameras had failed to use.
  - Because the name bar is drawn at its REAL proportion it is only a
    few pixels tall, far too thin for a name. So each camera's name is
    written across its picture instead, with its size underneath. The
    text shrinks to fit; when the full name will not fit even at the
    smallest readable size it drops to the short name (PAM10NF rather
    than C03-039-PAM10NF), and on a picture too small for two lines the
    name wins and the size is left out. Nothing is ever drawn too small
    to read.
  - Cameras can be arranged automatically, or placed by hand. Auto-
    arrange searches split layouts (rows, columns and any nesting of
    the two). It first works out how large the SMALLEST picture can
    possibly be — counted per share of the area that camera asked for
    — so a portrait diode array next to square far-field cameras is
    never squeezed down to a postage stamp. Among the arrangements
    that keep it within tolerance of that, it then takes the one
    showing the most picture altogether, and prefers the one whose
    windows come out most alike in size. Insisting on the very largest
    smallest picture was the earlier rule and would rather grow one
    picture a few percent than fill the area: three wide cameras came
    out as a single row along the top with two thirds of the area
    empty, where two columns show twice as much picture for a picture
    barely smaller.

CAMERA SIZES
  - Every camera has a size: Smallest, Small, Medium, Large or
    Largest. Click a camera in the Layout picture and the five buttons
    above it come alive, showing which one it is on now. The size is
    also written across the camera, so the whole arrangement can be
    read without clicking anything — unless every camera has the same
    size, when the word would say nothing and is left out.
  - The sizes are shares of PICTURE AREA: 1, 4, 8, 12 and 16. A
    Largest camera is asked for sixteen times the picture area of a
    Smallest one, which is four times the width and four times the
    height, and the program cuts the area up so that it really comes
    out that way. New cameras start at Medium, and portrait diode
    arrays at Largest — they are the ones read for per-diode detail.
    Set a diode array to Medium if you would rather have the room back
    (see the last point below).
  - The size belongs to the CAMERA, not to the set: set it once and it
    holds in every set that camera appears in, and after a restart. It
    is kept in cam_sizes.json next to the other settings.
  - Setting a size re-arranges the Layout picture at once — including
    over an arrangement you had dragged by hand or loaded from a
    preset. It has to: the picture opens on a remembered hand-made
    arrangement whenever there is one, so a size press that spared it
    was a button that did nothing at all.
  - Asking for very different sizes costs empty space, and that is
    normal. A small camera gets a small window, and its picture cannot
    fill a window of any other shape, so there is grey room left
    around it — that is the price of "make that one big and that one
    small". The program picks, out of all the arrangements that come
    out at the sizes you asked for, the one that shows the most
    picture. Move a camera up a size or two if a shift wants the area
    filled instead. With more than twelve cameras the program falls
    back to equal-length rows and the sizes are ignored.
  - The windows always reach every edge instead of sitting as a small
    block in the middle of a large grey rectangle. Whatever room is
    left over goes first to the windows where it actually makes the
    picture bigger; only what no camera can use is shared out by
    window size. That leftover shows as a grey margin around the
    picture, and the margin is now EVEN — the picture sits in the
    middle of its window. Before, it hung from the label bar and the
    whole leftover height piled up underneath it, which is what made
    the cameras look pushed to the top edge with the bottom stretched
    to the floor.
  - After OK the cameras come up in exactly the arrangement the Layout
    picture showed. Only an arrangement you actually dragged is
    remembered as fixed; one left automatic stays automatic, so it is
    recomputed for the real camera area — and follows any size you
    change later — instead of being frozen as it looked that day.
  - "Prefer" above the Layout picture: "List order" puts the cameras
    in rows, read left to right and top to bottom, in the order of the
    "Selected cameras" list, and only then looks for the arrangement
    with the most picture. "Coverage" (the default) puts them wherever
    they show the most picture, so cameras of different shapes may be
    shuffled. Pressing either re-arranges the picture at once; the
    choice is remembered for every camera set (layout_pref.json next to
    cam_sizes.json) and also used by "Auto-arrange cameras" on the live
    pictures.
  - Clicking a camera in the Layout picture only selects it, for the
    size buttons. It takes a real drag to hand the arrangement over to
    you.
  - The cameras can also be arranged where they are playing: drag a
    camera by its name bar to move it, drag the
    border or a corner of its window to resize it. Edges stick to the
    neighbouring window and to the middle and sides of the area, so
    windows meet exactly instead of leaving ragged gaps; hold Alt while
    dragging to place an edge freely. A short click on the name bar
    still just selects the camera.
  - Moving or resizing a camera this way switches that set of cameras
    to a hand-made arrangement and remembers it, exactly as a drag in
    the Layout picture does. Right-click a camera's name bar and choose
    "Auto-arrange cameras" to throw the hand-made arrangement away —
    for the open window and for the remembered one — and let the
    program size the cameras again from their sizes.
  - "Reset layout" in the Display group is the gentler way back: it
    puts the cameras where they were when you opened this set — the
    arrangement the preset carries, or the one remembered for these
    cameras — and when nothing was ever saved for them, back to the
    automatic arrangement. It only works with several cameras on
    screen.
  - Each camera has its own slider; one camera can be the master
    that the others follow in time.
  - A CAMERA YOU MOVE YOURSELF STAYS WHERE YOU PUT IT. Move the master
    and every other camera jumps to the master's moment — that is what
    the master is for. Move any OTHER camera's slider and it keeps that
    moment: nothing pulls it back until you move the master again. The
    ⟳ Refresh button leaves the positions alone as well.

SPATIAL CONTRAST
  - With several cameras on screen it measures the one camera you have
    clicked in the layout. With no camera, or more than one, selected
    the Measure button says so and does nothing.
  - Computes the spatial contrast of the current frame, with an
    automatic or manual threshold, a histogram of the values, and
    exclusion regions you can draw to ignore parts of the image.
  - The strongest N points can be marked in the image.
  - TWO CUT-OFFS (renamed 22.12.2026):
      · "Dark cutoff" (the side panel row, called "Threshold" before)
        cuts DARK pixels from below: everything at or below it is
        background. Its "Auto" sets it from the picture (Otsu); since
        22.12.2026 Otsu works over the image's own range, so a 12-bit
        camera is no longer squeezed into a sliver of a 16-bit scale.
      · Bright pixels (hot or saturated spots) are taken out in
        "✏ Exclude". "⚡ Hide bright pixels" (called "Auto-detect"
        before) marks every pixel at or above the "Bright cutoff" — a %
        of the CAMERA'S OWN range (it used 65535 for every camera, so
        99 % on a 12-bit camera hid nothing). The marks are ADDED to
        what you painted; a new cutoff replaces only the previous
        bright marks. Reopening Exclude shows what is already excluded
        on that frame (it used to open empty).
  - The titles "Pointing Analysis" and "Spatial Contrast" are drawn
    white with a black outline, so they stand out from the rows.

POINTING ANALYSIS
  - Run on the loaded image set. With several cameras on screen it
    analyses the cameras you have clicked in the layout, or ALL of
    them when you have clicked none — one graph per camera, computed
    one camera after another.
  - With more than one graph, a strip above the graph carries ◀ ▶
    arrows, the camera's name and "2 / 4"; the arrows step between the
    cameras and stop at the first and last one. Each camera keeps its
    own graph: deleted points, zoom and the Show Path switch are still
    there when you come back to it.
  - A camera with no frames inside the Set From / Set To range is
    skipped and named in the status line under the buttons.
  - How the position is found, per frame: the background (median of
    the four corners) is taken off, every pixel below Thr is ignored,
    and the brightness-weighted centre of what is left is the beam
    position, measured on the sensor (the centre of a 2048 px sensor
    is pixel 1023.5). The graph shows every shot relative to the FIRST
    (earliest) shot of the run: that one sits at 0, 0 and the dashed
    lines cross there, so the cloud is the drift of the pointing, not
    where the beam happens to sit on the chip. Changed 02.10.2026 —
    the graph used to be relative to the sensor centre. "First" means
    the first point still in the graph: delete it (Delete mode) and
    the next one in time becomes 0, 0, every other point is measured
    from it, and a zoom you set moves with it so the view stays on the
    same points; Undo / Restore All bring the old zero back. σX / σY
    do not depend on where the zero is. Before 05.10.2026 the zero
    stayed on the deleted point. A small
    copy of the frame is used only to FIND the beam; the position is
    measured on the full-resolution pixels around it. Checked against
    synthetic spots: correct to a few hundredths of a pixel (up to
    ~0.2 px for a spot only 4 px wide, where the threshold edge itself
    moves it).
    Corrected 01.10.2026: every point used to sit half a pixel (up to
    2 px on a large sensor) up and to the left, measuring on the small
    copy cost about a quarter of a pixel, Thr 0 % gave no result at
    all, and the status line promised a different number of analysed
    frames than were analysed.
  - While it runs, a progress bar under the buttons shows how far the
    whole run has got (with several cameras: "Camera 2/4 · name").
    Above ~6000 frames every n-th frame is analysed; hover the bar to
    see which.
  - Method (06.10.2026), remembered, each with its own Thr:
      · Peak core — this program's own measurement, described below.
      · Full-frame centroid (named "Kuba (MATLAB)" until 06.10.2026) —
        the script pointing_stability_from_batch_of_files.m exactly: background = the brightest pixel of the
        frame's first column, taken off the whole frame; every pixel
        at or below Thr (in counts, default 100) set to 0; the rest
        weighed with its FULL value over the whole frame. Zero of the
        graph = the MEAN shot, as in plotting.m. The only thing
        added: a frame with no beam gives no point (the script's
        arithmetic puts such a frame hundreds of pixels off). Checked on
        the C310 frames of 3 Sep 2026, 9–12 h: the same 1225 centroids as
        the script's file to 0.00002 px, σX 1.938 µrad, σY 2.209 µrad.
        Peak core gives σX 1.98, σY 2.17 µrad on the same frames.
      Hovering a method in the list shows a one-line summary of it.
  - Thr (Peak core): % of the peak a pixel must reach to count towards
    the centroid. Default 90 % — the bright core only. Lower it if the
    beam gets cut off, raise it if noise pulls the centroid. 0 % =
    every pixel counts.
  - How a frame is measured by Peak core (more exact since 05.10.2026):
      · background and its noise from the four corners;
      · a lone hot pixel or cosmic-ray hit (brighter than 3× every
        pixel round it) is ignored, so it can neither win the peak
        nor pull the centre;
      · the beam window is the patch CONNECTED to the peak, not every
        bright pixel anywhere on the frame;
      · each pixel weighs by how far it stands ABOVE the threshold —
        the old hard cut moved a small spot up to 0.2 px depending on
        which edge pixels made it over the threshold (now under 0.05);
      · the centre is then measured again on a window centred on the
        first answer (±6σ of the spot, as ISO 11146), until it stops
        moving. At 0 % the negative noise is kept too: clipping it
        pulled a noisy frame tens of pixels towards the middle.
  - EMPTY FRAMES are left out: a frame whose brightest spot is less
    than 8× the corner noise above the background, or is a speck
    rather than a spot, gives no point; so does a frame whose beam
    is under 10 % of the run's typical beam (a glow, no shot). The
    status line adds "N empty frames left out" and "N saturated" (the
    beam hit 255 / 65535).
  - ZERO = THE MEDIAN (05.10.2026): 0, 0 on the graph is the median X
    and the median Y of all shots kept — where the beam sits most of
    the time — not the first shot (the mean with Full-frame centroid).
    Deleting points moves it; Undo and Restore All move it back.
  - Optics button (05.10.2026): opens a window (it does not block the
    rest of the program) with the camera type, a field for every term
    and the equations, each with what one pixel comes to with the
    numbers typed. Set PER CAMERA and remembered.
      · Far field — the chip sits in the focus of the lens in front of
        it (the C310). A spot on the chip is the focus of the beam, not
        an image of it, so its shift is an ANGLE in disguise; the beam's
        size does not show up there at all:
            x [mm]   = px · pixel          (shift on the chip)
            θ [µrad] = x · M / f            (angle at the experiment)
      · Near field — the chip sees an image of the beam, M times its
        size at the experiment (05.10.2026):
            x [mm]   = px · pixel / M      (real shift at the experiment)
        µrad is greyed out in Unit (an image has no pointing angle; the
        graph moves to mm if it was on µrad) and f is hidden.
    Pixel = sensor pixel size in µm, f = focal length of the lens in
    front of the camera in mm, M = magnification from the measuring
    point to the experiment, typed as a fraction (1/66) or a number
    (0.01515). A camera never set up gets far field, 4.5 µm, 1/66 and
    300 mm — the C310 values; "C310 defaults" puts them back. The window
    shows the camera whose graph is on screen; a change redraws the
    mm / µrad graph at once, nothing is measured again.
  - Unit: px, mm or µrad. mm = px × Pixel for a far-field camera (the
    shift on the chip, 0.0045 mm per pixel with the C310 values), px ×
    Pixel ÷ M for a near-field one. µrad = mm × M ÷ f
    (0.227 µrad per pixel). The Unit and Optics tooltips show the
    current numbers. mm and µrad count Y UPWARDS (in px, Y grows
    downwards like the picture).
    Switching redraws the graph, the σ values and the axis labels
    without measuring again, and keeps the zoom on the same part of
    the cloud. The choice is remembered.
  - View (05.10.2026), remembered:
      · X–Y by time — the scatter + histograms (with Show Path beside
        it), each point coloured by when it was measured, with the time
        colour bar beside it (see below). The plain one-colour "X–Y"
        view was removed on 06.10.2026; a remembered "X–Y" opens as
        this one.
      · X-Y drift (called "X, Y over shots" until 06.10.2026) — the X
        deviation above and the Y deviation
        below, against the shot number, with σ and the time span. Both
        graphs have their own shot axis. Pale line = every shot; dark
        line = the trend, a running median over ~5 % of the shots — a
        slow drift is much smaller than the shot-to-shot noise and
        only shows in the trend. Between the two graphs runs the SHOT
        SLIDER (06.10.2026): a strip in the time colours, first shot
        left, last right. Drag its round knob: the time and shot
        number are shown beside it, a line runs through both graphs at
        that shot, the X and the Y point are ringed, and the image
        viewer follows to that frame. Moving through the frames in the
        viewer moves the knob too. The strip is coloured by TIME but
        laid out by SHOT, so a pause in the shooting shows as a step in
        colour; a thin black line on the strip marks each such pause
        (a gap over 5× the usual one and over 1.5 % of the run).
      · 3D — X and Y across, shot number up, coloured by time. Drag to
        turn it, right-drag to zoom; the time colour bar and its
        slider work as on the beam path (a redraw keeps the turn).
    Points can be clicked and deleted only in X–Y by time; the others
    show the points that are left.
  - Time colours (06.10.2026): every time colour — the points, the beam
    path, 3D, the colour bars and the shot slider — runs as a rainbow,
    dark blue (first shots) → cyan → green → yellow → dark red (last).
    The old blue → grey-white → red faded into the white plot halfway.
    The colour is TIME only — not the energy or brightness of a shot.
    On the X-Y drift shot slider the strip is laid out by shot number,
    so its colour steps where the shooting paused (black line).
  - "Leave out frames with no beam" (22.12.2026, under the View row,
    off by default, remembered). When ticked, every frame is first
    checked for a beam, in this order:
      1. TotalPower of the camera from the archiver at that frame's
         time, judged against the camera's own dark level (as the Image
         Finder does) — used when the camera has TotalPower and at
         least 20 readings come back;
      2. the file size: a frame no bigger than 1.008 × the smallest
         sizes of the run (0.2nd percentile) is a dark frame — used
         when there are at least 50 frames and some are bigger;
      3. the pixels: the spot found is weaker than 6 × the noise or
         3 % of the camera's range.
    Frames with NO beam are left out before anything is computed; the
    rest is joined (the shot axis, σX / σY and the trend run over the
    frames that are left). Weak beams stay. It costs one archiver
    reading per frame, so the run takes longer. The status line says
    "N frames without beam left out". Without the box nothing changes:
    a Full-frame centroid then keeps every glow frame as before.
  - Results shown as scatter + histogram panel with zoom/pan.
  - Click any point — in the scatter plot or on the beam path — to
    open that frame. The point of the frame on screen is ringed in
    red (with a dark rim, so it shows on the red points too) — on the
    cloud and on the beam path / 3D points alike — also when you move
    with the slider or the arrows. It is the only marker of the shot
    on screen (the green dot is gone, 06.10.2026). The ring was made
    smaller and thinner the same day, so it no longer hides the points
    round it.
    Corrected 01.10.2026: any step with the slider or the arrows used
    to HIDE every point later than the frame on screen, so after one
    step most of the cloud — and everything a click could hit — was
    gone. Only Replay hides points now.
  - Wheel zooms the plot under the cursor — the cloud OR the beam
    path, each on its own; middle-drag pans it; double-click shows
    all of it again. A zoom survives deleting points and Replay.
  - "✕ Close graph" only hides the graph: the button then reads
    "Open graph" and brings back the same graph, deleted points and
    zoom included. The results are thrown away when you open OTHER
    cameras (a camera that is still loaded keeps its graph), or
    replaced by the next Run Analysis.
  - With the graph open the cameras get about half the width, and
    their tiles are arranged anew for it, so each camera's name and
    time sit straight above its picture. With one camera the name and
    time strip sits at the very top of the camera area, in the grey,
    never on the picture (06.10.2026). Corrected 06.10.2026: the
    arrangement for the full width was reused (tall thin tiles, the
    picture far below its name).
  - Show Path draws the beam trajectory coloured by time (dark blue =
    start, dark red = end) with a colour bar beside it.
  - The time colour bar (beam path, X–Y by time, 3D; 05.10.2026): on
    its right up to 5 or 7 real times at ROUND clock times (03.11.2026:
    14:00, 14:15, 14:30 … — the finest round step, from a second to a
    week, that fits; they used to be spread evenly from the first shot
    to the last, so they fell on odd minutes), HH:MM (HH:MM:SS when
    the step is under a minute); every full hour has a longer mark of
    its own, as long as the hours stand clearly apart. The date is
    written above the bar. Drag the round knob ON the bar (a dark
    triangle beside it until 06.10.2026 — it looked like a fixed
    marker): the exact time (HH:MM:SS) is shown left of it, the
    red ring jumps to that shot on the cloud and on the path / the 3D
    points, and the image viewer follows to the matching frame; when
    the viewer moves, the knob follows it. The cursor
    snaps to real shots, so it never lands in a gap between
    measurements. The graph is laid out so neither the knob's time
    nor the tick labels ever sit on it, at any width.
  - If the analysis spans more than one day, a line crosses the
    colour bar at every midnight, the tick labels carry the day
    (MM-DD HH:MM) wherever the day changes, and the knob's readout
    adds the day on its own line.
  - Delete mode: click a point to delete just that one, or drag a
    rectangle to delete everything inside it. While it is switched on
    the button is red. Undo delete (or Ctrl+Z over the graph) takes
    back the last deletion, one step at a time; Restore All brings
    back everything.
  - Save Plot exports the current zoom state to PNG. The day markers
    are part of the figure; the draggable cursor and its time readout
    are not. With graphs for several cameras it first asks whether to
    save the one on screen or one file per camera — then each file
    gets the camera name added to its name, and the camera name is
    written above the picture.
  - Calibration shapes: circle, square, cross for spatial reference.

SAVING
  - Save Image: current frame.
  - Save Range: all frames between Set From / Set To marks.
    Set From / Set To / Clear sit in the Save section, the row above
    Save Image (moved there from Timeline 30.10.2026). Run Analysis
    (pointing) uses the same marks.
  - "➤ Workshop" with Set From and Set To both set sends every frame
    of that stretch (several cameras: the selected ones, or all of
    them when none is selected); the button shows the count, e.g.
    "➤ Workshop (120)". Without the marks it sends the frame on
    screen — of EACH selected camera (every camera when none is
    selected), one image per camera (10.12.2026; it used to send only
    one). A camera turned with Rot is sent turned, its measured
    numbers too. The frames are read in the background with a progress bar
    and Stop under the button; over 200 it asks first.
    A single frame goes on its own full scale, the same as on screen.
  - WITH SUBTRACTION ON, "➤ Workshop" SENDS THE DIFFERENCE (03.11.2026),
    the way it is on screen, its name ending in "− ref". The picture
    is the viewer's own difference with its Diff threshold, Contrast,
    Brightness and Gamma — but without the Offset, which only helps
    faint differences show on screen and is not part of the data, and
    in grey, because the Workshop sets the colours. The numbers the
    Workshop measures are how far each pixel is from the reference,
    in the camera's own counts, and zero wherever the difference on
    screen is zero. A From–To stretch is sent the same way, every
    frame against the reference. With several cameras, a stretch with
    Subtraction on goes one camera at a time (each against its own
    reference): select the camera and press "➤ Workshop" again — the
    program says so rather than sending plain frames.
  - Save Layout (several cameras only): every camera, placed as on
    screen, in ONE PNG — the tiles as on screen (grey frame, dark grey
    inside, the camera's name, timestamp and refresh dot above its
    picture), the pictures with their marks (each camera in its own
    mark style), and — with "PV overlay" ticked next to the button —
    the PV values panel where it floats. A selected camera is saved
    with the ordinary grey frame, not the blue selection frame. The
    tick is remembered. The page is cut
    to the area the tiles cover, with the grid's own dark grey between them, and drawn
    larger than the screen when the frames have the pixels for it (up
    to 4×, at most ~60 megapixels, never smaller than the screen). A
    zoomed camera shows its zoomed part. Suggested name:
    layout_<Prague date_time>.png.
  - What "Save with overlay" and "Save original (unmodified)" do:
      "Save with overlay" puts the PV values in, as a bar under the
      picture. Drawn marks go in whenever they are shown, ticked or
      not.
      Whenever anything is burned in, Save Image writes TWO files: an
      exact copy of the original under the name you chose, and
      <name>_annotated.png with the marks / values. Both boxes ticked
      = these two files.
      "Save original" only matters with the Default palette and
      nothing to burn in: ticked, a plain copy of the original is
      saved; unticked, the save is skipped because the copy would be
      identical. It has no effect on Save Range or the several-camera
      saves.
      Corrected 01.10.2026: a .png frame with marks but no PV values
      gave the marked copy the SAME name as the original, so it
      silently replaced it. It is now always <name>_annotated.png.
  - After every save (Save Image, Save Range, Save Layout, ± frames,
    the pointing plot, and the Image Finder / Shot Finder saves) the
    "Saved" message has "Open" beside "OK". One file: Open opens it.
    Several: a list of the saved files sits above the buttons, Open
    opens the one picked (the message stays, so you can open more),
    and "Open folder" shows the folder.
  - ±N frames: include N frames before and after each saved frame.
  - Optional: save metadata sidecar .txt file (PNG tEXt chunks).
  - The save dialog opens in a LOCAL folder the first time, then
    follows wherever you last saved. It used to open on the scratch
    share, which the dialog has to enumerate before it can appear —
    from the office network that name is unreachable and every Save
    Image click waited out the full SMB timeout (~48 s) first.
    Saving to the share still works, it is just not the first thing
    the dialog has to reach.

TIMESTAMPS
  - Save Timestamp stores the current frame time. Every saved
    timestamp is marked on the time axis under the slider with a dark
    orange line topped by a small triangle; Clear removes the marks.
  - Go to Saved jumps to the nearest matching frame in the current
    camera (useful for syncing across camera folders).
  - The two amber "Pin" buttons, side by side ahead of Save Timestamp
    (or Alt+← / Alt+→), step to the previous / next SAVED TIMESTAMP, in
    time order. They carry an arrow and a red push-pin (the same pin as
    on Save Timestamp; 05.10.2026 it replaced a map marker, which said
    "map", not "picture") — not to be confused with the
    grey step buttons (triangle + bar) in the playback row, which move
    ONE IMAGE at a time.
    Stepping is relative to where the timeline currently sits, so it
    still works after scrubbing or playback, and it does not wrap around
    at the first/last pin (the status line says when you are there).
    The status line shows "📌 2/5", the frame it landed on, and the
    residual Δt to the saved moment.

PVs
  - The group holds two buttons on one row: "Configure PVs" and
    "Overlay settings". The "Refresh" button that used to sit beside
    Configure is gone — the panel already asks the archiver again by
    itself whenever a number is missing, and every minute even when
    nothing has changed, so the button only repeated what was
    happening anyway.
  - "Configure PVs" opens the PV picker. It is one dialog for this
    tab, for the Image Finder and for the Shot Finder, over one list
    of PVs — a PV you add or rename in any of the three is the same
    PV in the other two. The Shot Finder gets it without the Min and
    Max columns and without "What it is": it judges a PV against the
    value and tolerance typed on its own row, and every PV it can
    read is an archiver channel.
  - THE PICKER READS AS TWO TABLES, ruled like a table with the
    column names once at the top of each: "On the picture" and
    "Read, not on the picture". A PV being in the list at all is what makes it
    read; the Show column in front of it is the eye, i.e. whether
    its value is printed over the frame and burned into a saved
    image. Ticking or unticking Show moves the row between the two
    tables, so what you show and what you only read is the split you
    are looking at. The X at the end of a row is what stops a PV
    being read.
  - Each row says: Show, the channel LETTER (for formulas), the PV
    (the archiver channel it reads, or the formula), the name you
    want to see, the unit, its Min and Max alarm limits (see ALARM
    LIMITS AND TRIPS below), and what kind of PV it is.
  - Presets are TICK BOXES under the search box. Ticked means the PV
    is in the list and read; unticking is the same as pressing that
    row's X. The tick always shows what is in the list, so it can
    never disagree with the tables below it.
  - "Compressed SBW4" is not a channel of its own but a RECIPE.
    Ticking it does three things at once: it adds SBW4, it adds the
    formula SBW4 x 0.749 (the compressor transmission) under the
    name "Compressed SBW4", and it takes SBW4 off the picture — so
    only the compressed energy is printed while the raw channel is
    still read, which the formula needs. Unticking removes the
    formula and puts SBW4 back on the picture. The factor is in the
    formula row for anyone to read and change; it used to be applied
    invisibly inside the programme, which meant the picker showed a
    PV whose number matched no archiver reading.
  - Own PVs: the search box browses ALL archiver channels. Type
    fragments — they are AND-matched with wildcards between them, so
    "hapls sbw4" finds every channel holding "hapls" and, later,
    "sbw4" (i.e. *hapls*sbw4*). Click a result (or press Enter) to
    add it; a bare name typed in full is added literally, even when
    the archiver list is unavailable. Typing the channel a preset
    already reads adds THE PRESET, not a second row for the same
    number.
  - Added PVs are named after their channel, are shown in the PV
    panel and the overlay, and are burned into saved images exactly
    like the presets.
  - UNITS. A preset knows its own unit. For a PV of your own there
    is a Unit box: the archiver's channel list does not tell us the
    unit, so this is the only place it can come from. Left empty,
    the programme uses what the channel name gives away (a name
    ending in ":Energy" is J, ":RawPos" is counts) and prints
    nothing at all when even that is unknown — never a guess.
  - GIVE A PV YOUR OWN NAME. Every row has a "Displayed name" box.
    Type a short name there and that is what the
    image overlay, the PV table and the burn-in on saved images
    show, instead of a channel name like
    "HAPLS-ENER_IN_SBW4_LT5_DIAG2:Energy" which is far too long to
    read over a picture. Presets can be renamed the same way.
      · Leave the box empty to keep the PV's own name.
      · The name is only what is DISPLAYED. Behind it the PV keeps
        its own name, so a name cannot move a channel letter,
        repoint a formula, or hide which channel is being read —
        the full channel is still in the tooltip of the PV table
        and of the row in the picker.
      · Names survive a restart, and taking a PV off the picture
        does not throw the name away.
  - Formulas (derived PVs), the same idea as in the CSS Logger:
    every PV carries a CHANNEL LETTER shown in the Letter column
    (A, B, …), and a formula computes a new PV from those letters as
    a Python expression — B/D, A*0.749, round(A-B, 2).
      · A FORMULA IS A ROW OF THE TABLE, like any other PV. Press
        "+ Add formula" and a row appears; write the expression
        straight into its PV column (that is what the row reads, so
        that is where it belongs), the name in "Displayed name" and
        the unit in "Unit". There is no separate formula block under
        the tables any more — it was a second place to edit the same
        row. The syntax is in the tooltip of the PV column and of
        every expression box.
      · The Unit box is open for a formula and for a PV you added
        yourself. A preset's unit is a code constant and is only
        shown.
      · The letters are positional, so they move when the PV list
        changes. Each formula stores which PV every letter stood for
        and is re-lettered from that, so adding or removing a PV can
        never repoint a formula at a different one. The presets come
        first, so A…H never move.
      · A formula may use an earlier formula's letter. Using one
        defined BELOW it, or itself, reads n/a — they are evaluated in
        row order. The row flags it with ⚠ and the tooltip says why.
      · A source PV is read as soon as it is in the list, whether it
        is on the picture or not, so a formula never quietly reads
        n/a because its input is not shown.
      · A missing source, a division by zero or a deleted source PV
        gives n/a, never a number built on the wrong PV. An
        approximate or held source passes its ~ / (older shot)
        marker on to whatever is computed from it.
  - The eye column in the PV table switches a PV off in the IMAGE
    OVERLAY only (👁 shown, 🚫 hidden). The value keeps being read and
    stays listed in the table with its number — hiding is about the
    picture, not about the reading. The burn-in follows the eye, so a
    saved file shows what the screen showed.
  - MASTER EYE — the eye in the table's header, above the eye column
    (20.10.2026; Image Slider and Image Finder). One click hides every
    PV (and the shot counter) on the picture; the next click brings
    back exactly the ones that were shown before. A double-click shows
    all of them. The header shows 🚫 while nothing is shown.
  - SHOT COUNTER — the last row of the PV table, always there, and
    shown on the PV panel over the picture (its eye works like a PV's).
    In live mode it counts shots (rewritten 06.10.2026). It keeps
    counting while another tab is open — another Slider layout tab,
    Image Finder, Shot Finder or Workshop — and is the only thing a
    hidden Image Slider tab still does: the pictures that arrive in the
    meantime are counted, also across the change to a new hour folder.
    A shot is a moment, not a file:
      · The laser energy readings (PTM1, SBW4) decide. Each reading is
        a laser pulse, and how often they come is the shot rate.
      · An open camera adds a shot only where the energy readings have
        a gap of whole missing shots (the archive drops one now and
        then), exactly on the beat of that gap.
      · A camera that takes pictures faster than the shots (3.3 Hz or
        10 Hz beside 0.2 Hz shots), or keeps taking pictures after the
        laser has stopped (several cameras do, at the same 5 s), adds
        nothing — whichever camera is on screen.
      · When the energies cannot be read at all, the cameras decide:
        the shot rate is the one most cameras repeat at, and a moment
        is a shot when at least half of the cameras on that rate saw it
        (one camera alone: each of its pictures).
      · Low power (13.10.2026): the archiver answers, but the energy
        meters read only noise — no pulse. Once the cameras have gone on
        for 7 shots (at least 10 s) past the last pulse, the cameras
        decide as above, shot by shot. When a camera that saw the last
        shots stops while others go on, the laser has stopped: nothing
        more counts until it comes back. Limit: with only a camera that
        runs free at the shot rate open (PD1M1DF & co.), a laser that is
        off looks exactly like low power, and its pictures count.
    Checked against a real half hour (06.10.2026 12:30–13:00, 13
    cameras): 176 of 176 shots, whichever camera was on screen.
    Every camera writes its files with its own small delay; the counter
    learns it, so two cameras seeing one shot never count it twice. A
    late picture still belongs to its own shot.
    Changing the camera on screen (310 → 312), reloading, Auto-follow
    or the next day keep the number — it only goes up with a new shot.
    When no shot comes for X seconds, the count starts again from zero,
    but the panel keeps showing the old number until the next shot,
    which then reads 1. Double-click the row to set X (10 s to start
    with).
    "⚙ Configure PVs" shows it in a table of its own, "Shot counter",
    under the PV tables: Show, its Displayed name, and "Start again
    from 1 after" (X). It cannot be removed.
  - The selection, the added PVs, their names, the formulas, the
    eye state and the shot counter's X survive a restart
    (%APPDATA%\ELI_ImageTools\slider_ui_state.json).
  - Values update in real time alongside image playback. A frame
    change refreshes the panel immediately; changes arriving faster
    than 0.25 s are coalesced into one archiver query. Requests never
    queue up behind the shots - only one is ever in flight, and the
    next one always asks about the newest frame, so a long run cannot
    build a backlog.
  - HOW LONG AFTER THE PICTURE THE NUMBER APPEARS: about a fifth of
    a second, measured 17.09.2026 end to end (234 ms, half-way point
    of ten shots). It used to be 351 ms, and the difference was the
    program's own refresh pacing, which had been set to half a second
    back when the archiver itself took about a second to publish a
    shot. It no longer does - re-measured the same day, a reading is
    available as soon as it is stamped (within the 0.2 s the method
    can resolve), for the energies and for a utility channel alike.
    So the pacing was shortened to a quarter of a second and the
    first re-ask after a missing value to 0.12 s. At an ordinary shot
    rate this costs nothing - the same 2.7 archiver queries per shot;
    a 3.3 Hz live run asks about twice as often as before.
  - At that point the slower half of the pair is the PICTURE, not the
    number: a new file is noticed within half a second and then takes
    a share read (0.13-0.16 s) to appear.
  - THE PANEL WAITS FOR THE ARCHIVER. When a value for the frame is
    not published yet the panel says so (a red dot) and keeps
    asking until it lands, which normally takes one or two retries;
    it gives up after 20 s, when "nothing was archived for this
    frame" is the true answer. While the answer is still expected —
    the first 2.5 s — it asks again every 0.12 s at a steady pace,
    and only after that does it start slowing down. It used to double the gap from the
    first retry, so it stepped straight over the moment the sample
    became readable and the number appeared about 0.7 s later than it
    had to, on every single shot. Measured: 0.8 s before, 0.02 s
    after, for about half an extra request per shot.
    Until then it goes on showing the last number it did read, with
    the dot; the PV table's tooltip says how far back that shot was.
    Before this, that older number was shown with a quiet "(old)"
    and nothing ever re-asked, so with one frame per shot the panel
    stayed ONE SHOT BEHIND the picture for as long as you kept
    shooting.
  - FASTER THAN ~1 SHOT/S the newest frame is always younger than
    that delay, so the panel deliberately steps back to the newest
    shot the archiver HAS published and shows THAT shot's real
    numbers, with the orange dot (the gap is in the tooltip). The numbers
    skip a shot or two; the IMAGES never do. It only reaches 3 s
    back (the scale of the publication delay), so a value from a
    quiet stretch or an earlier run is never dragged in: those
    frames wait and then get the grey dot (no value).
  - IT KEEPS READING ALL DAY. The panel only ever has one archiver
    request open at a time. If that one request never came back
    (a connection that died quietly, the archiver going away for a
    moment), the panel used to stay silent for the rest of the
    session and only a restart brought the values back. Two things
    now prevent that: a request that has not answered in 2 minutes is
    abandoned and a fresh one is sent, and even with nothing moving
    on screen the panel re-asks at least once a minute. Nothing to
    switch on, and nothing to click when it happens.
  - WHEN THE LASER STOPS the panel catches up on its own: it keeps
    re-asking until the last frame's own sample is published, then
    shows that number with no offset label. So the value you are
    left looking at always belongs to the last picture on screen.
  - Nothing of this applies away from the live edge. A frame older
    than the archiver's published point is answered exactly, so
    scrubbing, browsing the archive and the burn-in of saved images
    still resolve EVERY shot's own energy.
  - A SETTING is not a measurement. A value that is written only
    when somebody CHANGES it — a GDD order, a motor position, any
    setpoint readback — has nothing archived next to a picture,
    because nothing was written at that moment. Such a PV is shown
    with the last value written before the picture, however many
    hours back that is: that is simply what the machine was set to
    when the shot was taken. The program works out which PVs behave
    that way from the archive itself, so a newly added setting needs
    nothing switched on for it.
  - A READING BELONGS TO THE PICTURE IT IS NEAREST TO. Every camera
    is triggered by the shot, but each one stamps its file with its
    own small, constant lag behind the reading — and the old fixed
    ±0.3 s ran straight through the middle of that. Measured on
    16.09.2026, 15:00 to 16:00, with every one of these cameras
    storing one picture every 5.00 s, against PTM1:

        PCM4NF   reading 0.16 s from the picture   paired  92 %
        PCM2NF   reading 0.37 s from the picture   paired   5 %
        PCW3NF   reading 0.51 s from the picture   paired   0 %
        PTM9NF   reading 0.39 s from the picture   paired  20 %

    Same shots, same channel, same rate: three of those four said
    "no data" for readings that were plainly theirs, while the next
    shot was five seconds away and was never a candidate.
      A reading is now taken as a picture's own when it is nearer to
    it than to any other picture OF THAT CAMERA — in practice up to
    half the gap to the neighbouring picture (never under 0.3 s,
    never over a minute). Nothing to calibrate per camera: the
    program reads the spacing off the pictures themselves. With the
    same measurement, every 5 s camera now pairs 92–93 % with PTM1
    and 99 % with SBW4, and the ones that reported nothing pair like
    all the others.
      It tightens by itself when the pictures come faster. A camera
    running at 3.3 pictures a second gets 0.15 s, i.e. the strict
    floor, so the neighbouring shot can never be claimed — which is
    exactly the case the fixed window existed for, and the one to be
    ready for when the energies start arriving at that rate too.
  - A PICTURE BETWEEN TWO SHOTS still has no reading of its own — a
    camera free-running at 3.3 or 10 pictures a second while the
    laser fires every 5 s stores forty pictures per shot. Those show
    the nearest reading with the orange dot — the tooltip gives the
    exact moment and whether it was taken before or after the picture;
    and the grey dot when even that is too far, with the reason in
    the tooltip too.
  - LIVE MODE IS A FEED, NOT A PAIRING (13.10.2026). Following the live
    edge (Live mode on, newest frame shown) the PV values are the
    NEWEST the archiver holds, read about once a second
    (PV_LIVE_POLL_MS), and they are NOT matched to the picture on
    screen: they may belong to a shot a second or two earlier or later.
    The camera stores ~3 frames/s and the archiver answers in 1-7 s
    from the office, so matching every live frame left the numbers
    seconds behind and the dots lit all the time. Live-mode dots: blinking
    green while values come in; red when the archiver has not answered
    for 20 s (PV_LIVE_STALE_S, the tooltip says since when) or a PV has
    had no value for 15 s (PV_LOAD_FAIL_S). A value
    nothing was written for in the last 60 s (a setting such as GDD)
    is the last value written.
    The moment the view leaves the live edge — an arrow, the slider,
    Live mode off — every value is matched to its own frame exactly, as
    described below. A picture saved with its values (burned-in bar)
    always gets that frame's own values, in live mode too.
  - WRITTEN ONLY ON CHANGE (13.10.2026). The archiver writes a sample
    only when the value changes (SBW4 with the laser off flips between
    two noise levels at irregular gaps; GDD can sit for hours). So a
    frame with nothing inside its own window reads the last sample
    before it, as its own value and with no dot, once the archiver's
    own clock (its HTTP Date header) is 1 s past the frame's window.
  - PV HEARTBEAT (17.12.2026). On the panel over the picture every row
    always starts with a dot, LEFT of the PV name, so the operator sees
    at a glance that the PVs are being read: blinking green (bright/dim,
    1.8 s, like the camera's idle dot) = readable, also while a value is
    loading; red = cannot be read (archiver error, PV without a channel,
    live archiver silent 20 s, or still no value after 15 s); grey = no
    value near this frame; orange = an earlier shot's number. The PV
    table shows the same dot, steady. The dot is a painted disc with a
    dark rim, so it stays visible on any panel colour. A burned-in bar in
    a saved picture keeps the older per-frame dots described below.
  - HOW TO READ A VALUE — A DOT, NOT WORDS (05.10.2026). The panel over
    the picture, the PV table in the side panel and a burned-in bar
    show the number and, next to it, a coloured dot for its state:
      12.3 J          (no dot) the shot's own archived value.
      ~12.3 J         approximate. Only the waveplate uses this now:
                      the motor was caught mid-move and the position
                      was snapped onto its 1000-count grid.
      12.3 J  orange  a real reading, but of an EARLIER (or later) shot
                      than the picture: this frame has none of its
                      own, or the archiver has not published it yet
                      and the last published shot is shown. The PV
                      table's tooltip says when it was taken and how
                      far from the picture ("2.5 s before").
      red             not loaded yet: the first read is in flight, the
                      archiver has not published this frame yet (it
                      fills in by itself), or the numbers lag the
                      frame by more than 1 s while a read is on its
                      way. A number next to a red dot is the last one
                      read, until the answer arrives.
                      A PV the archive simply skipped for this shot
                      while the other PVs have it (Back_Ref misses
                      about one shot in ten, measured 06.10.2026)
                      turns orange after 2 s instead of staying red
                      until the next shot; if its reading still
                      arrives, the dot goes away by itself.
      grey            no value: nothing archived near this frame at
                      all (the tooltip says how far the nearest
                      reading is), or the archiver request failed
                      (the next refresh retries it).
    The words used before — "no data yet", "(older shot)", "(-28 s)",
    "n/a", "ERR" and the "⟳" / "no data yet" line along the bottom of
    the overlay — are gone: they changed the width of the panel, and a
    word had to be read where a colour is seen. Every row of the
    overlay keeps room for its dot whether it is lit or not, so a dot
    appearing or going away never changes the overlay's size. Hover
    the overlay, or any value in the PV table, for what the colours
    mean.
  - Tooltips that explain a value (the ones above, and the greyed
    numbers in the side panel) now stay up for two minutes. Windows
    takes an ordinary tooltip away after about ten seconds and then
    refuses to show it again until the pointer has left and come
    back, which is why they used to vanish mid-sentence.
  - The overlay never shrinks while the same PVs are selected, so a
    value that renders narrower (4.5 after 12.34, or "n/a") cannot
    make it jump either. Changing the selection or the font size
    re-measures it.
  - HOW BIG THE PANEL IS, in "Overlay settings" beside the font and
    the colours: "Panel size (w x h)". Both boxes read "auto" at 0,
    which is what the panel has always done — exactly as big as the
    values. Type a number and that side is held at that many pixels
    whatever the values do, so a box laid out over the picture stays
    the size it was put at, and a long value cannot widen it either.
    "Fit to text" puts both back to auto. A size smaller than the
    text needs cuts the text off — the font size above is what makes
    the numbers fit. The size is remembered, like the font and the
    colours.
  - A value carried over from another shot keeps its orange dot when
    it is burned into a saved image, so the file cannot claim a
    reading the panel did not. A frame saved sooner than the archiver
    publishes its sample burns a red dot for that PV — save it again
    later to get the number.

ALARM LIMITS AND TRIPS
  - LIVE MODE ONLY. This watches the shots as they arrive; it is not a
    search of the archive, and browsing is not shooting. Turning the
    Slider on in archive mode and picking a whole day does NOT walk
    the day looking for a value over its limit — nothing flashes and
    nothing is recorded while you scrub, however bad the numbers on
    screen are. Two reasons, and the second is the real one:
      · a trip dated by when the operator happened to drag past a
        frame is not a record of anything;
      · only the frames actually looked at are ever read, so there is
        no day to search. Answering "was the back reflection ever
        over 0.3 today" would be a different feature — a sweep of the
        day's archived samples, not a check of the frame on screen.
    Leaving live mode stops the flashing at once and closes whatever
    was still going; the trip LINES stay, because going back to look
    at one is exactly what takes the program out of live mode. A new
    live run therefore opens a new trip rather than counting shots
    onto one dated in the previous run.
  - SETTING A LIMIT. Every row of the PV picker has a Min and a Max
    box. Fill in either, or both, and that value is watched — a back
    reflection kept under 0.3, a temperature kept between 10 and 40.
    An empty box is never watched: an empty box is NOT a limit of
    zero.
      · A comma is accepted as the decimal mark as well as a dot, and
        is normalised when you leave the box, so what the box shows
        is what is stored. Something that is not a number at all
        turns the box pink and says so — a limit you believe is set
        but is not is the one failure this must not have.
      · Formulas can be given limits too: a ratio or a difference is
        exactly the sort of number worth watching.
      · Limits live with the rest of the PV setup
        (%APPDATA%\ELI_ImageTools\pv_registry.json), so they survive
        a restart and the Image Finder's picker shows the same ones.
      · Removing a PV with X removes its limit with it. Merely taking
        it off the picture does not.
  - WHAT HAPPENS. A value past its limit is printed RED and flashing
    over the picture, and red in the side panel. Only that value —
    the others are untouched.
      · The flashing stops by itself the moment the next shot comes
        in. It is about the shot on screen, and a value shouting
        about a moment that has passed is noise.
      · Only a real reading for THIS shot can trip. A number carried
        over from an earlier shot, "no data yet", "n/a" and "ERR"
        never do — a held value next to a live picture would
        otherwise raise an alarm about a shot nobody is looking at.
      · The comparison is the raw threshold you typed. No deadband,
        no smoothing.
  - THE TRIP LIST, at the very top of the Info panel, and invisible
    until something trips. One line per trip:
        14:32:07  Back reflection 0.42 J — above 0.30  ×12   [See]
    the time of the shot it happened on, what happened, and how many
    shots it went on for. Hover it for the whole story.
      · ONE line per problem, not one per shot. A value that stays
        high for ten seconds is one trip with a count on it, and the
        time is the FIRST of those shots — the one worth looking at.
        A value that goes back inside its limits closes the trip; the
        line stays, and the next crossing starts a new one.
      · "See" puts the picture back on that shot: every camera at
        that moment, and the machine values read again for it. Live
        mode switches off first, or the next arriving frame would
        drag the slider straight back off it.
      · "Clear trips" empties the list. It changes nothing about the
        limits — the next value past one starts a new trip.
      · The list holds the last 50 and scrolls; it never grows past
        about four rows of the panel.
      · Every trip also writes a line to image_tools_diag.log.
  - A CAMERA THAT STOPS DELIVERING NO LONGER TRIPS (26.10.2026).
    The trip list is for the energy limits only. A camera fault
    still shows on the tile's red refresh dot and its tooltip. The
    rest of this paragraph describes the switched-off behaviour
    (CAM_FAULT_TRIPS = False in is_t.py brings it back).
    It left the same kind of line —
    live mode only, for the same reason plus one of its own: outside
    live mode nothing is supposed to be refreshing, so "not
    refreshing" is not a fault. It leaves a line so a
    gap in the record can be gone back to as well: "the image cannot
    be read", "the camera folder cannot be read", "the folder is not
    answering", "a newer image is not on screen", "the program was
    busy". These are the same five faults the red refresh dot names,
    and the trip uses the dot's own verdict — already latched over
    8 s — so a frame caught mid-write cannot fill the list. The row
    is one short line; the seconds and the filename are in the
    tooltip.
      · A read fault counts the frames that would not decode. The
        other four are one event, however long it lasts, so nothing
        counts 600 ms ticks.
      · A PV the archiver will not answer for is NOT a trip. Only a
        number that passes Min or Max is. "ERR" says the read
        failed, not that the beam did anything, and the row and the
        corner badge already say so.
      · No new retrying was added. The program carries on; the frame
        is read from the share again when you press "See".
  - HOW LOUD, in "Overlay settings":
      · "Flash the value" — just the number flashes.
      · "Flash the value, then the whole panel" — the panel goes red
        with white text between the red-value steps. The text turns
        white because the values are black by default and black on
        red is the one thing this must never produce.
    The value flash always dies with the next shot. The PANEL flash
    keeps going until every trip has been looked at, or "Clear trips"
    is pressed — so a trip cannot pass unnoticed while you are
    looking away. This choice survives a restart, along with the
    overlay's font, size, opacity and colours, which used to be
    forgotten every time.
  - The flash is only a colour. It never changes the overlay's size,
    weight or row count, so it cannot make the panel hop or move
    under the cursor.
  - Saved images are not affected: the burned-in values bar stays
    plain black on white. A limit trip is a live warning, not part of
    the record.

CAMERA LIST — CAMERAS THAT ARE DOWN
  - Every camera list (Image Slider, Shot Finder, Image Finder) shows
    every camera that exists, not only the ones that recorded in the
    picked time. Searching "pap" always gives PAP1FF, PAP1NF and PAP1DF.
  - A camera with no images in the picked hour / time window is
    light red. Hold the mouse over it to see when it last recorded.
    It cannot be picked — the row is there to show that the camera
    exists and is not recording. "Select all" and presets leave it out.
  - The list is kept on this computer and brought up to date once a
    day in the background, when a camera list is first opened. The
    very first time it looks two months back. A camera stays on the
    list until it has gone half a year without a single image.

CAMERA PRESETS (multi-cam mode)
  - Save/load named sets of cameras via the Presets panel in the
    camera picker dialog (stored in %APPDATA%\ELI_ImageTools).
  - A preset remembers the ARRANGEMENT as well as the camera list:
    where each camera sits, and the size each one is set to. Arrange
    the cameras the way you want them — by dragging them where they are
    playing, or in the Layout picture — then open "Camera", type a name
    and press Save. Loading that preset later brings the same cameras
    back in the same places, at the same sizes.
  - The preset's sizes WIN when it is loaded: they are written in as
    those cameras' sizes, so the Layout picture, the live cameras and
    the next session all agree. Presets saved before sizes existed
    carry none and change nothing.
  - If the cameras were left arranged automatically when you pressed
    Save, the preset says "arrange these automatically" instead of
    freezing the window rectangles. That is deliberate: frozen
    rectangles belong to the window they were measured in, and the
    preset will be opened in a window of another shape. The sizes are
    saved either way — they are what the automatic arrangement is
    steered by.
  - "Auto-arrange cameras" (right-click a camera's name bar) does not
    touch the preset's copy. It rearranges what is on screen; load the
    preset again to get your arrangement back.
  - Presets saved before this carry the camera list only, and open
    arranged automatically.


=================================================================
TAB 3 — SHOT FINDER
=================================================================

Find specific shots by PV target value across a date range.
Useful for locating shots at a given energy, waveplate angle, etc.

WHAT IS SEARCHED
  - "Time window" and "Cameras" sit side by side, the picked days are
    listed under them, and "Load data" and "Load images" are at the
    bottom of the same group — the actions next to everything they
    act on.
  - "Time window" opens the one picker every tab opens: a single
    calendar (Monday first, weekends in red, the month and the year
    on the bar above the days) and the times From and To to the
    minute. Ctrl+click adds a day, Ctrl+Shift+click a whole stretch
    of them. Pick a second day and a table appears with a row per
    day, each with its own From and To — there is no tick to find,
    and no separate window for one day's times. So the days need NOT
    follow one another: Monday and Thursday alone is a perfectly good
    search. The From/To above the table moves every day at once; a
    row you type in keeps what you typed. "Now" jumps the whole pick
    to today and the hour it is - one day, the last hour - so it is
    one click back to the present from wherever you had wandered off
    to. Nothing happens until OK; Cancel throws the change away.
    There is no Live mode here; this tab searches what is already
    archived.
    It opens on 07:00 to 21:00 — the shift, not the whole calendar
    day. Nothing is shot at four in the morning, and a window that
    started at midnight made every search read hours that hold
    nothing. Those hours are not even asked for now: the archiver is
    queried for the picked window, not for the whole day.
    What this replaced was a pair of calendars of its own, Start
    point and End point, which could only pick whole hours and only a
    run of days from one date to another.
  - "Cameras" — the camera list. It is the Image Slider's own
    picker, with the same saved sets ("presets"), so a set of
    cameras saved in one tab is offered in the other. The cameras
    you picked stay listed on the panel below the button.
  - TWO buttons, because the work has two halves and they cost very
    different amounts.
      "Load data" (left) reads the PV data of the picked days and
      says which shots fall inside the band - how many, and when. It
      does NOT go to the network drive for a single picture, which is
      what makes it fast over a long range. The rows are green and
      say "no image loaded"; the Folder column shows a dash. You can
      still double-click a day and get its list of shots and its
      curve.
      "Load images" (right) does the same AND fetches the picture of
      every day for every selected camera.
  - Press "Load data" first and then "Load images" and the numbers
    are NOT read again: only the pictures are fetched. Changing the
    cameras in between is fine - the numbers do not depend on the
    camera. Retyping a target or a tolerance does read again, because
    that is a different question.
  - The list does NOT disappear when you press "Load images". The
    rows that are already there stay where they are and fill in, and
    the "Image" column beside the date says what has happened to each
    one:
      a green tick   the picture of that row is on the network drive
      a red cross    it was looked for and it is not there
      a grey dash    nobody has looked yet (you only pressed
                     "Load data")
      an amber dash  nothing on that day was inside the tolerance,
                     so no picture was looked for
    So you can watch the dashes turn into ticks instead of watching
    an empty table refill itself.
  - A DAY WITH NOTHING IN RANGE IS SKIPPED. If no shot of that day
    fell inside the tolerance, "Load images" does not go to the
    network drive for it at all. Those rows used to be the slowest
    of the whole search - a moment with no picture near it is looked
    for in five folders per camera instead of one, and the table had
    already said there was nothing there. The row stays in the list,
    yellow, and says "nothing in range - closest shot - image not
    searched", so it never pretends a picture was looked for and not
    found. The count at the end says how many were skipped. Widen
    the tolerance if you want those days searched.
  - The pictures of several days and cameras are looked for at the
    same time, not one after another, which is where most of the
    waiting used to go. A picture is also no longer opened and read
    in full just to put it in the list - a few megabytes a row off
    the network drive. If one turns out to be completely black, you
    are told when you look at it: that row's tick becomes a cross
    and says "image is blank (all zero)".
  - While either runs, the bar under them says how far along it is
    and how many matches are in, and the grey line under the bar says
    what is being read right now - the PV data of a given day, or the
    frame of a given camera. The bar fills gradually inside a single
    day as well, so one day with one camera no longer sits at zero
    for the whole wait.
  - How long is left is MEASURED, never estimated from a table. The
    two halves are timed separately - the archiver read per PV and
    day, the picture hunt per day and camera - and what is left is
    the sum of the two, so the number does not jump as the search
    crosses from one to the other. Each search remembers the two
    speeds and the next one starts from them, so only the first
    search after opening the program has to run for a moment before
    it can say anything.
  - The same bar appears when you change the picked days: before
    anything can be searched, the cameras of those days have to be
    looked up on the network drive, and that walk is now counted in
    hour folders instead of showing only "Loading cameras…".
  - There used to be a Lab / Office switch next to the Time window
    button. Both of its settings pointed at the SAME network path
    for the pictures, the archiver answers the same from the lab and
    from the office, and the daily CSV files it also switched are no
    longer written. It could only ever be set wrong, so it is gone.

PVs
  - "Configure PVs" opens the picker. It is the Image Slider's own,
    over one shared list of PVs, so a PV you add or rename here is
    the same PV in the Slider and in the Image Finder. It comes up
    without the Min and Max columns and without "What it is": here a
    PV is judged against the value and the tolerance on its own row,
    and everything this tab can read is an archiver channel.
  - The Image Slider's computed values — its formulas and
    "Compressed SBW4" — are NOT offered here (10.12.2026): as a
    condition they found nothing. They stay in the Slider as they
    were. One saved in this tab's list by an older version is left
    out when the tab starts, and the log says which.
  - SEARCH SPEED (10.12.2026): the check whether a frame is empty
    reads the camera's TotalPower first; only when TotalPower cannot
    tell does it go through the file sizes of every hour folder of
    that camera, which over the share takes the better part of a
    minute per camera and day. That listing used to be read on every
    search and is what made searching slow.
  - Every PV whose EYE is open gets a row in the conditions table
    under the button. Shut the eye and the PV stays in the list for
    later but has no row here, so it is neither searched on nor shown.
  - The table (03.11.2026) has the columns: tick · Condition · Values
    · ✕ · PV. On a row: tick it to SEARCH by it. "Condition" says how
    the band is given, and its numbers are under "Values":
      "± value"   target ± tolerance (the old way)
      "± %"       target ± a percentage of the target
      "↔ Range"   from one value to another, both ends included;
                  typed the wrong way round it is swapped for the
                  search (and marked)
      "≥ above"   this value or more
      "≤ below"   this value or less
    Every condition is ONE line, a range with a long channel name
    too (it used to break onto a second line). The PV name is the
    LAST column and always shown whole, never cut or shortened with
    "…": a long name only widens its own column, so the tick, the
    condition, the values and ✕ of every row stay in view in the
    narrow panel, and when the table is wider than the panel a scroll
    bar under it moves it sideways. The table is exactly as tall as
    its rows. The mouse wheel over it scrolls the panel; a box in it
    takes the wheel only after you have clicked it and while the
    pointer is over it (moving the pointer away keeps it picked,
    clicking elsewhere ends it).
    Switching between them keeps the same band where it can: 20 ± 2
    becomes 18 – 22 and back. Leave the row unticked and its value
    is only reported in the results and on the pictures.
  - "Δ from target" is measured from the target, from the middle of
    a range, or from the one limit of "above" / "below".
  - The numbers and the mode you choose stay put when you open the
    picker again, and are remembered for the next start.
  - The number boxes are as wide as the value in them (two digits
    at the least) and widen as soon as a longer value is typed, so
    nothing is ever cut off. They have no up/down arrows - a value
    is typed - which is what used to leave them half empty.
  - Formulas cannot be searched for here — this tab reads channels
    straight out of the archiver, so a computed row would be empty
    every day. One is left out of the list and the Log says so.

CAMERA SELECTION
  - "Cameras" opens the picker; search by name or number and
    click to add or remove. Every camera you pick is searched and
    gets its own results tab. Pointing at "Cameras" lists the picked
    ones. (22.12.2026: the separate CAMERAS group with "✕ Remove
    selected camera" is gone - the picker and the result tabs already
    show and change the cameras.)
  - ROTATION (22.12.2026): IMAGE / DISPLAY has a "Rot:" row under
    Gam, like the Image Slider - a slider and a degree box (0-359), ↺
    back to 0, "Whole" (shrink so the turned image keeps its corners)
    and 90° / 180° / 270° buttons. Each camera keeps its own angle; it
    follows the result tab in front and comes back at the next start.
    The preview, "As on screen" saves and the Workshop get the turned
    image; the PV caption stays upright; original copies are never
    turned.

RESULTS
  - Table shows the best-matching image path for each
    camera × day combination, with annotated PV values.
  - Click a row to preview the image with an energy overlay bar.
  - "Shot histogram" (the tick under the picture, off by default):
    how many of the found shots - the ones inside the band - came at
    which value of the FIRST searched PV, for the selected day row.
    Select several rows and their shots are counted together; the
    title then names how many days. "bar width" makes one bar 0.05,
    0.1, 0.2, 0.5 or 1 in the unit of the PV, the bars starting on whole
    multiples of it (10.0, 10.2, ...). The dashed lines are the ends
    of the band. Every bar carries its shot count: inside its top
    when it fits, above a short bar, turned upright above a narrow
    one, and left out on a bar too thin to hold a number (pointing at
    it still tells the count). The list on the left always counts per WHOLE unit
    whatever the bars show: "10 J" is every shot from 9.5 up to, not
    including, 10.5 J; a unit with no shots is listed as 0, and the
    last line is the total. mJ channels are counted in the unit the
    table prints. "Log scale" (next to the bar width) puts the shot
    axis in decades - 1, 10, 100, 1000 - so a one-shot bar is visible
    beside one of 2000 (2.11.2026). The bars then stand on half a
    shot, so a one-shot bar is a short stub under the 1 line; an empty
    bar shows nothing. The counts stay on the bars. The tick, the bar
    width and "Log scale" are remembered.
    The bars answer the mouse. Pointing at a bar (anywhere in its
    column, so a one-shot bar is as easy to hit as a tall one) turns
    it orange and puts "12 … 13 J: 2 shots (click for the list)" on
    the title line; an empty bar does nothing. A click opens a small
    window, not modal, in the left half of the screen and centred up
    and down (2.11.2026 - beside the histogram its ➤ Workshop button
    fell below the screen edge, and it covered the image), listing
    that bar's shots in time order (Day,
    Time, value). Clicking a shot there, or walking the list with the
    arrow keys, shows ONLY that shot's image (with its caption) in the
    preview. Its day's shot list is not opened (30.10.2026 - it used to
    open, which replaced what you were looking at when all you wanted
    was the picture). A "Load data" row has no picture and says so.
    The selection in the results table is left alone, so a histogram
    of several days stays as it is while you go through the list. A
    new selection, another bar width or a new search redraws the bars
    and closes the window.
    "➤ Workshop (12)" under the list sends every shot of the bar to the
    Workshop; pick several rows with Ctrl or Shift and it sends only
    those (the count on the button follows).
  - "Acts on:" (a line of text at the top of SAVE & SEND, 22.12.2026 -
    it replaced the "Act on" choice, which was greyed out and could not
    be explained) says what the send buttons and Save work with. It
    follows by itself:
      day window open AND ranges picked
          -> "Acts on: 6 images of 2 ranges (1 day) - picked in the
             day window": the shots of the ranges ("whole days" below
             means the other case).
      otherwise
          -> the selected day rows, or every day when none is
             selected ("whole days").
  - RANGES IN THE DAY WINDOW (double-click a day row; 22.12.2026):
      drag with the LEFT button over the curve
                             makes a range from where you press to
                             where you let go. A plain click (no drag)
                             still shows the nearest shot. The right
                             button zooms, as before.
      "From here" / "To here"
                             the shot on screen starts / ends a range
                             (two clicks make one range).
      "Whole day"            one range over the whole day.
      "This shot"            a range of just the shot on screen.
    Ranges add up - also over several days - and each one is shaded
    on the curve with its number; the shots inside them are tinted
    light blue in the shot list. Under the curve the RANGES table
    lists them all: #, Day, From, To, Length, Shots, Images, Taken,
    Mean, Min, Max of the first PV, and ✕ to drop one. "Images" says
    how many images of the range are used:
      All                    every shot of the range
      Best                   the shot closest to the target
      Spread  n              n shots spread evenly over the range
      Every   n              one shot in every n
    "Taken" is what that gives. Double-click a range row to open its
    day and zoom to it. "Undo" (also Ctrl+Z) takes back the last
    change, "Renumber" closes gaps in the numbers, "Clear all" drops
    every range.
  - One row of send buttons, in tab order. "➤ Image Finder" and
    "➤ Image Slider" ask first what to send (see "SENDING BETWEEN THE
    TABS"): "Cameras only" — the picked cameras, live as soon as a
    camera is picked, before any search — or the results:
      "➤ Image Finder"  sends the MOMENTS of those rows, with the
                        camera whose tab is in front. Nothing is
                        copied: the Finder looks the frames up itself
                        and puts them on one wall, so the same shot
                        of many days can be compared. A day whose
                        picture was never loaded can be sent too —
                        only the instant is needed. Over twelve
                        moments it asks first.
      "➤ Image Slider"  copies the found IMAGES into a set and hands
                        them over in a new Slider tab: for whole days
                        EVERY matching shot of each selected day row
                        (until 11.11.2026 only the day's best shot, so
                        three days gave three images); with ranges the
                        images of the ranges. Nothing selected → it
                        asks whether to send everything found.
      "➤ Workshop"      hands the pictures over for measuring and
                        marking, each turned by its camera's angle:
                        with ranges the images of the ranges (each
                        range's Images choice) — the button shows the
                        count, e.g. "➤ Workshop (47)". For whole days a
                        window asks first: the selected day rows or
                        every day in the tab, and the best shot of
                        each day or every shot in range — each choice
                        with its count. The
                        frames are read in the background with a
                        progress bar and a Stop button under the row;
                        the window keeps working. Over 200 frames it
                        asks first and says how much memory they take
                        and how much the computer has free. When they
                        do not fit in the free memory it always warns,
                        however few they are, with No as the default.
    All three stay in place and grey out when there is nothing for
    them to do, so the row never moves under the pointer.
  - "💾 Save images" (22.12.2026) opens a window, the Image Finder's
    Save window made for many shots (a day can hold 1300+):
      IMAGES OF EACH RANGE   (with ranges) "As in the ranges table",
                             "Every shot", "Best shot of each range",
                             "Spread: n per range, evenly", "One in
                             every n shots" - each with its count.
      DAYS / IMAGES          (whole days) the selected days or every
                             day; the best shot of each day or every
                             shot in range.
      SAVE AS                "As on screen" (palette, Con / Bri / Gam,
                             rotation, PV caption) or "Original files"
                             (untouched copies; the parts below then
                             go away).
      SPLIT                  one image in each file, one file per range
                             (or day), or everything in one file;
                             "Images per row" for the sheets.
      FORMAT                 PNG, JPEG, PDF (one PDF with a page each,
                             or a separate PDF each) or GIF (one per
                             range; "Frame time" in ms and "Loop").
      ALSO                   "PV values under each image".
    The preview on the right is the real file, ◀ ▶ walks through the
    files (a GIF plays, the first 60 images); "Copy to clipboard"
    copies the one shown. Over 500 images a warning line says how
    long it takes; over 200 images on one sheet it warns they come
    out small; a GIF over 150 images is refused there. Save asks for
    a file (one file) or a folder, then writes in the background with
    a progress bar and Stop; missing images are listed at the end. The
    choices are remembered.
  - STOP, COPY, COMPARE (08.12.2026).
      Stop              beside the search bar ends Load data; every
                        row already found stays. Sends and Save images
                        run in the background with a progress bar and
                        Stop too, and keep what has arrived.
      Copy / CSV        right-click the results table -> Copy or Save
                        as CSV, or Ctrl+C: the rows, tab-separated,
                        with the header.
      Pin for compare   right-click day rows -> "Pin for compare": the
                        day's best shot (camera of the tab in front)
                        goes into a Compare panel under the results,
                        one column per pinned shot with its difference
                        to the first. A pinned row has a blue dot in
                        its Date cell. "➤ Send pinned to Slider" sends
                        every pinned shot as one set.
  - REMEMBERED: the last save folder, the time window, each camera's
    rotation and the Save window's choices come back at the next start
    (the cameras are not: every start begins with none picked). If
    they cannot be written, a line under the search bar (and the Log)
    says so.
  - ARCHIVER CACHE ON DISK: answers for a window wholly in the past
    are kept on this computer (up to 256 MB, oldest dropped first), so
    searching the same days again does not ask the archiver. A window
    that reaches now, a day where a PV failed and a stopped search are
    never kept. "Clear archiver cache" (results menu, Log group)
    empties it.

TECHNICAL NOTES
  - SEARCH SPEED (11.12.2026). The empty-frame check is cheaper: a
    camera's TotalPower is read once per day and shared by every
    search (and with the Image Finder); the hour folders are listed
    side by side instead of one after another; a new search over days
    already searched lists nothing again (only the hour still being
    written is read anew). Frames that neither TotalPower nor the file
    size can judge are still looked at, so an empty frame is never
    offered.
  - Queries the CPVA archiver (HTTPS) per PV and per day; a daily
    CSV is used only as a fallback when a channel is missing, never
    to paper over a failed request (mixing the two sources used to
    make the waveplate alternate between two unrelated values).
  - A value is shown as the number itself, "n/a" (no sample in
    range) or "ERR" (the fetch failed and can be retried).
  - Step PVs such as the waveplate or a GDD order are archived only
    when they change, so they are resolved as "last value at or
    before this frame", not as the nearest sample. Which PVs those
    are is worked out from the archive itself - nothing has to be
    listed for a newly added setting.
  - Extra columns are matched within 30 s; the frame itself must sit
    within 30 s of the matched shot.
  - Every PV is reported exactly as the archiver has it. SBW4 used
    to be multiplied by the compressor transmission (0.749) behind
    the scenes, so the SBW4 number here did not match the SBW4
    number anywhere else; it no longer is. Nothing in this tab
    rewrites a reading - only Back Ref / PAP1 are shown in mJ, and
    the waveplate is snapped onto its own 1000-count grid.
  - Any archiver PV can be added, not only the presets — the search
    box is inside "Configure PVs". Type fragments to search the
    channel list, or type a channel name in full and press Enter.
    That also works when the channel list cannot be downloaded.
  - Right-click a PV row to rename it (a long channel name does not
    fit the panel or the picture), to copy its archiver channel
    name, or to remove it. The name is the shared one, so the Slider
    and the Image Finder print that PV under it too. The picked PVs
    and their names survive a restart.
  - Back Ref and PAP1 are displayed in mJ when < 1 J.
  - Clicking the Folder cell reveals the matched file in Explorer;
    double-clicking a row opens a window with every shot of that day
    inside the tolerance, and that day's graph beside it. There is
    nothing else in that window, and its title says which day and
    which camera it lists.
  - Clicking a shot in that list shows its image in the picture area
    of the main window — the same place the day's own picture appears,
    so the results stay visible. The value line under the picture is
    the same one. Every shot is looked up in the hour folder of its own
    time, so shots outside the hour of the day's best shot show up too.
    The archive's hour folders are in UTC (03.11.2026): a shot at
    Prague 00:30 is in the folder of the day before, and a shot right
    at an hour's edge — midnight included — is also looked for across
    the edge, in the neighbouring day's folder when that is where the
    next hour is. Of the three hours looked at, the frame NEAREST the
    shot wins (it used to be the first hour that had any frame within
    30 s). The neighbouring hours are read only when the shot is near
    their edge.
  - The window opens centred on the program, about two thirds its
    width and not quite half its height, with the graph taking the
    bigger half of it: the list is a few narrow columns, the graph is
    what the day is actually read from. Move it or resize it and it
    stays that way until you close the program. The divider between
    the list and the graph can be dragged. Esc or the window's own ✕
    closes it; it also closes itself when another day row is clicked
    or a new search is started.
  - The day's graph in that window uses the mouse buttons the way
    CSS Logger does (30.10.2026): the LEFT button picks the nearest
    shot; a RIGHT-button drag zooms the time axis into the stretch
    dragged over (an orange band shows it while dragging); a right
    click without moving steps back out one zoom. The time labels
    follow the zoom - whole hours on the full day, minutes (and
    seconds under ten minutes) when zoomed in. The toolbar's Back /
    Forward walk through these zooms as well, and opening another
    day starts unzoomed.
  - That time axis has the calendar marks of every time graph in
    Image Tools (03.11.2026): a dashed line at midnight, weekends
    tinted light red, and tick marks for hours, 15, 5 and single
    minutes — longer for the coarser ones — as far as they stand at
    least 9 pixels apart at the zoom on screen.
  - In every graph toolbar of Image Tools (and Pulser Monitor and
    Diagnostic) the button that is switched on - Pan or Zoom - has a
    light-blue background, the same as in CSS Logger; it used to look
    exactly like the buttons that were off.
  - Switching to another camera's tab keeps your place: the same day
    stays selected, the shot list stays open and the shot with the
    same time stays picked, so you see that exact moment through the
    other camera. If you switch while the search is still running and
    that camera has not reached your day yet, the day is selected the
    moment its row arrives.
  - The last column of the shot list is "Frame time": the time the
    PICTURE itself carries, in Prague time and in the same shape as
    the Prague Time column beside it, so you can read the two against
    each other and see how far the frame sits from the PV sample. It
    used to print the whole file name, camera and all, which is why
    that one column took half the window - and the camera is named in
    the title anyway. The full path is in the bubble.
  - Double-click a row - anywhere on it - to open the folder with
    that frame selected. A single click only picks the shot, so the
    list can be read through without an Explorer window per row.
  - The column fills itself the moment the window opens, without
    being clicked, starting at the row you are looking at and
    wrapping round to the top. While it runs the title counts the
    frames named so far. It used to be filled one row at a time, when
    a row was picked, because every row meant its own trip to the
    network drive; now each HOUR of the day is read once and every
    shot in it is answered from memory, so a whole day costs a few
    seconds instead of a trip per shot.
  - Next to the shot list is the day's own graph: every PV you
    searched by over the whole day, the target and its tolerance, a
    red dot on each shot in range and a black line on the shot you
    are looking at. Clicking in the graph picks the nearest shot, so
    you can see at a glance where in the day this frame sits.
  - The curve HOLDS its value until the next sample arrives, drawn as
    flat runs with a step at each sample - the same way CS Studio
    draws it, and the same way the PV Search window does. The archive
    says the value stayed where it was until something new was
    written, so sloping from one sample to the next drew values that
    were never measured; a gap of an hour came out as a diagonal
    across the whole graph.
  - Sending and saving live in "Save & Send" in the left panel. "Act
    on" chooses what they mean: the whole selected day(s), or only the
    shot picked in the shot list. The shot choice is available while
    the shot list is open.
  - Pixel normalization: same value / 65535 pipeline as the Slider —
    the camera's absolute full scale, so a colour means the same
    intensity in every result row.
  - Three rows — "Con:", "Bri:" and "Gam:" — the same block as in the
    Image Slider and the Image Finder: a slider, the number in use, a
    reset button and an Auto box on each. Ticking Auto takes that row
    over, greys out its slider and parks it on the value Auto used;
    unticking gives you your own value back. All three apply to the
    preview and to Save Images alike.
  - Con (Contrast, -384..+384, default 0): a gain around the frame's own
    black level; every 64 steps double it. Its Auto box sets that same
    slider for you — the gain that spreads the frame over its own
    p0.5..p99.5 window, with the dark background left where it is: dim
    frames become readable, result rows stop being comparable. Binary
    and False Colors are the NI viewer's palettes; leave Auto off to see
    them as NI shows them.
  - Bri (Brightness, -255..+255, default 0): an offset added to every
    pixel. Its Auto box sets that slider too — the offset that puts the
    frame's dark background at 0. It only shifts; spreading is the
    Contrast box's job, and ticking both gives the full stretch.
  - Gam (Gamma, 0.30-1.50, default 1.00): below 1.00 brightens the dark
    end and result rows STAY comparable, because the curve depends only
    on the pixel value. Auto is per frame (median to 45 % of the range)
    and therefore does not. The row stays usable whatever the other two
    Autos are doing.
  - Under the palette selector: the previewed frame's peak in raw
    counts, % of the camera's full scale, bit depth, which mapping was
    used, and any gamma, contrast or brightness on top of it — an
    adjustment that changes the picture is never left unnamed.


=================================================================
TAB 4 — ONE MOMENT
=================================================================

The other way round from every other tab in this program. They all
answer "one thing over time"; this one answers "everything at one
time". Pick a moment out of the graph and see what every camera saw
at that moment, with the machine values that go with it.

WHERE THE CONTROLS ARE

  Everything you set is in the panel down the LEFT-HAND side, the
  same place and the same look as in the Image Slider. The sections
  fold away by clicking their coloured headers:

    Source            time window, cameras, and Load
    PV channels       the value picker and the list of picked
                      values with their number at the moment
    The moment        which moment is picked, prev / next
    Range statistics  the numbers for a marked stretch
    Image / Display   how the frames look

  The order is the order of the work: the window and the cameras,
  then the values that are about to be read over them, then the
  moment picked out of the graph they draw.

  The graph is at the top right, the frames underneath it. The bar
  between them can be dragged to give either one more room. Progress
  and status are always at the bottom of the left panel, below every
  section, so a folded section can never hide the line that says why
  nothing is happening.

HOW IT IS USED

  1. "Time window" — the day and the From/To times. This is the
     Image Slider's own picker, the same calendar, so a window picked
     there is picked here the same way, multiple days included. Only
     the readings inside the window are read and drawn. There is no
     "Live mode" tick in this picker, because this tab does not
     follow new images — the Image Slider is the tab that does.
  2. "Camera" beside it — which cameras a moment should show. Again
     the Slider's own picker, saved camera sets included. It does not
     offer the arrangement board the Slider's does: this tab has no
     grid to arrange, and an arrangement picked here would overwrite
     the Slider's own.
  3. "Search / select PVs" — which machine values to draw. The
     Slider's own picker over the same shared list, with the same
     search, so a value added or named here is added or named
     everywhere, and a set picked in the Slider is already picked
     here.
  4. "Load" — every picked value is read from the archiver for that
     window and drawn. The status line says how many were drawn,
     which came back with no readings, and how many the archiver
     refused.

ONE GRAPH, NOT ONE PER VALUE

  Everything picked goes into a SINGLE graph. Values measured in the
  same unit share one scale and can be read against each other;
  values in different units each get a scale of their own — the
  second on the right-hand side, further ones stepped outwards. No
  value is stretched or shifted to fit another one, so every number
  on every scale is a number that was really archived.

  There is no second arrangement to choose between. One graph per
  value, one under the other, was offered for a while and never used
  — and the eye (below) already answers "this one is in the way".

  The eye next to a value in the list takes it OFF the graph without
  unpicking it: the value stays read and stays listed with its
  number, it is just not drawn. Nothing is re-read when you switch it
  back on.

A VALUE STAYS PUT UNTIL IT CHANGES

  The archive writes a value down when it MOVES, not on a clock. So
  the graph draws it as a staircase: a waveplate that went to 15000
  at nine o'clock is drawn at 15000 all the way to the next time it
  moved, and then steps to the new number at that instant. It is
  never drawn as a slope from one to the other — a slope would show
  you angles the machine never stood at.

  A setting that did not move at all inside your window is still
  drawn, as a flat line at the value it was already sitting at, and a
  setting whose last move was days ago is drawn from the left-hand
  edge of the window to the right-hand edge.

  Values measured every shot are treated differently on purpose: if
  the shots stop at noon, the line stops at noon. Drawing it flat
  until the evening would say the laser kept firing. The program
  works out which kind each value is from the value's own history —
  there is no list to maintain.

  The little dots on a line mark the times something was really
  written into the archive. A line with no dots on it has too many
  samples to mark them.

  The time axis is labelled on the clock: every minute, quarter of an
  hour, hour or three hours, whichever fits — never at some round
  number of seconds like 02:46:40.

A VALUE BUILT FROM A FORMULA

  A formula (a value you built yourself in the value picker, for
  example one energy divided by another) is drawn like any other
  value, and it means exactly what it means everywhere else in the
  program — the same piece of the program works it out for the graph
  here, for the live overlay in the Image Slider and for the table in
  the Image Finder.

  Three things worth knowing about it:

  - The values a formula is built FROM are read even if you did not
    tick them yourself. Without that a formula built on an unticked
    value would silently come out empty.
  - It is worked out at the moments its own inputs were really
    recorded, and each input keeps its last reading until it publishes
    a new one — which is what the archive itself means for a value
    that is only written when it changes. Where an input has nothing
    to give (before its first reading, or across a long hole), the
    LINE BREAKS instead of being drawn straight across the gap.
  - A formula with no unit gets a scale of its own, because a ratio
    around 1.5 and a motor position around 20000 are both "no unit"
    and sharing one scale would flatten the ratio onto the bottom of
    the graph.

  If a formula cannot be worked out at all, its row says "n/a" and
  hovering it says why — for example that one of its letters no
  longer points at a value that exists. It is never left blank.

WHAT THE TAB REMEMBERS

  The window, the cameras, the picked values and their eye state, all
  the display sliders and their Auto ticks, the palette, the frame
  size, and which panels were left open. It comes back the way you
  left it the next time you start the program.

  The saved moments are the one thing it does NOT keep. They are
  yours for as long as the program is open: while it runs, a saved
  moment can be clicked with nothing loaded at all — a time needs no
  graph behind it for the frames to be found — but closing the
  program empties the list. Yesterday's times mean nothing against
  today's window, and they would only push out the ones you are
  working on.

  Restoring reads NOTHING — not the archive, not the image share. The
  tab comes up set the way you left it and waits for you to press
  "Load".

THEN, ON THE GRAPH

  The LEFT button READS the graph, the RIGHT button ZOOMS it and SETS
  IT UP. They never do the same thing.

  LEFT CLICK a moment
    Every picked camera's frame comes up on the right, and the value
    list in the left panel shows what each value was at that moment.
    Hover a number to see how far that value's nearest reading is
    from the moment. "prev" / "next" step from shot to shot without
    saving anything; "Save" keeps the one you stop on.

  LEFT DRAG across a stretch
    "Range statistics" then lists, for every value, how many readings
    the stretch holds, the average, the spread (± std) and the
    smallest and largest value in it. Hover a row for the middle
    value, the peak-to-peak, the first and last reading and the trend
    across the stretch. The marked stretch is shaded on the graph and
    "Clear the range" removes it. A drag works anywhere on the graph.

  RIGHT DRAG across a stretch
    The time axis shows only that stretch. The marked range and the
    picked moment are left exactly as they were — zooming is looking,
    not choosing.

  RIGHT CLICK
    The settings for whatever you clicked on. Four menus, and which
    one you get depends on where the mouse was:

      on a CURVE (or on its row in the legend)
        that value's own menu: hide it on the graph, make clicks snap
        to it instead of to the topmost curve, give it a scale of its
        own, open the value picker to rename it or set its unit and
        limits, take it off the list, or copy its channel name.

      on a SCALE down either side
        that scale's menu: fit it to the data, fit it to the marked
        stretch only, set the top and bottom by hand, or draw it
        logarithmically. A scale set by hand stays set until you
        choose "Fit to the data" again.

      UNDER the graph, where the times are
        the time axis: zoom back out one step or show the whole
        window, type the From/To times, or pick a fixed tick spacing
        instead of the automatic one.

      anywhere ELSE on the graph
        the graph itself: zoom back out, clear the marked stretch,
        switch the grid or the legend off, copy the graph to the
        clipboard or save it as a picture.

  ZOOMING BACK OUT is a STEP at a time — one right drag back per
  step — with "Show the whole window" for all of it at once. It used
  to be a plain right click that jumped straight to the whole loaded
  window; for a pick spanning many days that meant a whole month in
  one go, which is not what somebody looking closely at ten minutes
  wants. The toolbar's back arrow and house button do the same job.

  Click and drag are told apart by how far the mouse moved: below
  about five pixels it is a click, above it a drag — so finishing a
  right drag never opens a menu. The zoom and pan buttons in the
  toolbar take priority: while one of them is active, the mouse
  belongs to the toolbar.

WHY A CLICK SNAPS

  A click lands wherever the mouse was, and a time between two
  readings has no shot behind it — the frames shown for it would be
  an arbitrary pick. So the moment used is the nearest real reading
  of the FIRST value drawn, which is the topmost one in the value
  list that is not hidden by its eye. That is also what "prev" and
  "next" step along.

  If you would rather it followed a different value — a per-shot
  energy while a slow motor position sits at the top of the list, for
  example — right-click that curve and tick "Clicks snap to this PV".
  The choice is remembered, and it falls back to the ordinary rule if
  that value stops being drawn.

THE SAVED MOMENTS

  Finding an interesting shot in a day of readings is the slow part
  of this tab, so a moment you went looking for is kept. What goes on
  the list under "The moment", newest at the top:

    - a moment you CLICK in the graph,
    - a moment you go back to off the list itself,
    - whatever is on screen when you press "Save".

  What does NOT: "prev" and "next". Stepping through a stretch of the
  day shot by shot used to put every step on the list, which pushed
  the moments somebody had actually gone looking for off the end of
  it. When a step lands on one worth keeping, press "Save" — it greys
  out as soon as that moment is on the list, so the button also says
  whether it is.

  Click a row and that moment comes back: the frames and the value
  list follow. "Forget" takes the selected row off the list, "Clear"
  empties it. Neither touches the frames on screen. The list holds
  the last 60 moments and survives a restart.

  Changing the value list does NOT clear it: a time keeps its meaning
  whatever is being plotted.

GOING BACK IS INSTANT

  A moment costs two things: finding which file each camera answers
  with, and reading and drawing that file. Both are kept in memory,
  so a moment looked at a second time — off the list, with the
  arrows, or by clicking the same place again — goes back up without
  the share being touched at all. The same holds for a display
  setting you go back to: the picture for it is already there.

  What is kept is capped in size (about 190 MB of pictures), oldest
  first, because it is the commit charge and not the RAM that runs
  out on these PCs. "This camera has nothing near this moment" is
  only remembered once the moment is more than ten minutes old — for
  a moment that recent the answer can still change, so the share is
  asked again.

A SAVED MOMENT KEEPS ITS FRAMES

  Pressing "Save" is a promise to come back, so its frames get more
  than the ordinary memory:

  - They are HELD. Nothing you look at afterwards can push them out,
    however many other moments go through the cache in between, so
    flipping between two saved moments stays instant all day.
  - They are FETCHED AHEAD. The moment you press Save, that moment's
    frames are quietly found and drawn in the background, so the
    first click on its row already has them. It runs on fewer threads
    than the wall you are waiting for, so it can never be in the way.
  - Moving a display slider re-draws them too, in the background, so
    going back is instant after that as well.

  Two limits: the newest twelve saved moments are held (not all
  sixty), and what they hold has a ceiling of its own on top of the
  ordinary one. Both exist because it is the commit charge that runs
  out on these PCs, and sixty moments times twenty cameras would not
  fit in it.

  This is MEMORY only — nothing is copied onto the disk. Closing the
  program empties the list of moments along with their frames.

  Nothing is fetched while the tab is only restoring itself. The
  background fetch starts after the first time you ask for frames
  yourself, so a tab you have pressed nothing in reads no share at
  all.

WHY THE FRAMES USED TO TAKE A MINUTE

  Finding twenty cameras' frames for one moment could take about a
  minute, where it used to take seconds. None of that was in drawing
  the pictures; it was in reading folders on the share, and a folder
  read over the network takes about 150 ms.

  The old way read the same folders over and over. Each camera looked
  through the hour folder for ITSELF, and when its own folder was not
  in that hour — cameras do not all record every hour; one day held
  92 cameras with only 27 of them in every hour — it asked about
  every one of the ~90 folders in that hour separately. Then it did
  the same for the neighbouring hours, and then the next camera
  started again from scratch. Nothing was kept for the next moment
  either.

  Now each folder is read ONCE and the answer serves every camera and
  every moment in that hour. On a test tree of 20 cameras with 70
  others alongside them, that is 25 folder reads instead of 1816 —
  under four seconds' worth on the share instead of over four
  minutes — and a second moment in the same hour reads nothing at
  all.

  The line under the frames now says how long the search took and how
  many folders it had to read, and how long the drawing took, so a
  slow one can be explained rather than guessed at. This tab also has
  its own worker threads now, so nothing another tab is doing can
  make the frames wait.

THE WAYS OUT TO THE IMAGE SLIDER AND THE WORKSHOP

  ("Send moment" and "Send + cameras" were removed on 03.11.2026.)

  In Actions sit the three ways out of this tab, in tab order:
  "➤ Image Slider", "➤ Shot Finder" and "➤ Workshop". The first two
  ask first what to send (see "SENDING BETWEEN THE TABS"):
    "➤ Image Slider"  "Cameras only" opens the picked cameras in a new
                      Slider tab, or the frames on the wall go over as
                      a set.
    "➤ Shot Finder"   "Cameras only", or the cameras together with the
                      time window picked here.
  "➤ Workshop" sends the pictures that are marked — or, with nothing
  marked, every picture of the tab on screen. Since 29.10.2026 the wall
  goes over at once from what it already holds, with the camera's own
  numbers; it used to run the search again and read every picture off
  the share a second (and in the Workshop a third) time.

SENDING BETWEEN THE TABS ("CAMERAS ONLY" OR THE RESULTS)

  Image Slider, Image Finder and Shot Finder can each send to the other
  two (since 11.11.2026). Every send button asks first:

    "Cameras only (N)"  the camera selection alone — the usual case:
                        "these cameras, now search them over there".
    the results         what that button sends besides: a moment, the
                        found images, or the cameras with this tab's
                        time window. Greyed out, with the reason under
                        it, when there is nothing to send yet.

  What "Cameras only" does on arrival:
    Image Finder   the cameras are ticked. No time window picked there
                   yet → the Time window opens and its OK loads them;
                   a window picked earlier → they load straight away.
    Shot Finder    the cameras become the selection and Load images
                   runs; it asks for whatever is still missing — the
                   Time window, the PV conditions.
    Image Slider   a NEW layout tab with those cameras. The sender's
                   time window is ignored: the tab opens its own Time
                   window and loads the cameras after OK.

THE WAY IN: SENT HERE FROM ANOTHER TAB

  The Image Slider and the Shot Finder both have a "➤ Image Finder"
  button: they slide
  through the shots around one instant, this tab puts that one
  instant side by side for every camera and every day.

  What crosses over is a MOMENT, never a file. This tab then:

    - picks the day of the moment in the Time window, with a quarter
      of an hour on either side of it, so a tab that was left on
      another day does not have to be reset by hand;
    - reads the camera list for that day and only THEN ticks the
      cameras that came with the moment — the folders of a day this
      tab has never looked at are not known before that;
    - looks the nearest frame up itself and puts it on the wall.

  Because it is the moment that travels, an instant scrubbed to
  between two pictures in the Slider, or a day in the Shot Finder
  whose picture was never loaded, are both things that can be sent.

  A camera that was not archiving on those days leaves the cameras
  picked HERE alone, and the log says so — the pick is never quietly
  emptied. With no camera picked at all, the camera picker opens and
  the wall follows the pick, the same rule PV Search works by.

  The Shot Finder sends one moment per day row, so the same shot of
  many days lands on one wall — which is what this tab is for. Over
  twelve moments it asks first: every moment costs a look in the
  archive per camera.

A STRETCH WITH NO READING IN IT

  Some values are written only when they CHANGE — a waveplate angle
  or a motor position can sit still for hours. Mark a stretch inside
  that silence and there is not one reading in it, but the value was
  perfectly well defined the whole time.

  So the statistics fall back to the last reading BEFORE the stretch
  and carry it forward: the average, smallest and largest columns all
  show that value (it never moved, so it is all three), the spread
  column says "held", the count says 0, and the whole row is amber so
  it can never be mistaken for an average of readings that are really
  there. Hover it for where that reading came from and how old it is.

  This also covers a value with no readings in the whole window: it
  is still listed, with whatever it was sitting at when the window
  opened. Only when the archive holds nothing at all that old are the
  dashes shown.

THE FRAMES

  Each frame is captioned with the camera and the frame's OWN time,
  and nothing else. Hover it for the rest: how far that time is from
  the moment you asked for, and which file it came from. A frame is
  stored only about every 35 seconds, so a few seconds' difference is
  normal.

  NO TIME LIMIT (14.12.2026). A camera with nothing within 30 seconds
  still gets a picture: its nearest frame at any distance (first out
  to 12 hours each side, then to a whole day each side). Such a tile
  says how far off it is after the time, e.g. "(+42 min 10 s)" or
  "(-2 h 05 min)", so it never passes for a frame OF that moment.
  Only a camera with no frame at all within a day says so on its own
  tile ("no frame of this camera within a day of this moment")
  instead of being dropped from the wall.

  Frames are found by the same rule as in the Shot Finder (the UTC
  hour folder the moment falls in plus its neighbours — around
  midnight in the neighbouring day's folder — the nearest frame of
  the three), so a frame found here within 30 seconds is the frame
  found there; the Shot Finder keeps its 30-second window.

  ERRORS ARE SAID, NOT HIDDEN (08.12.2026). A share folder that does
  not answer is reported as an error, never as "nothing archived",
  and is asked again next time. When the archiver fails for a marked
  region, its frame is the region's middle and the tile says
  "(archiver error)". A Load data that found nothing because of such a
  failure says "Share/archiver error" with the reason. Stop ends a
  camera scan or frame collect and keeps what already arrived.
  The palette, Con / Bri / Gam, the Auto boxes and the Mon–Sun days
  are remembered for the next start. The last cameras are NOT (since
  22.12.2026, here and in the Shot Finder): every start begins with no
  camera picked — a set used often belongs in a preset.
  The thin strip at the right edge of the left panel hides the panel
  (and brings it back), as in the Image Slider; the Image Finder and
  the Shot Finder each remember it in their own state file, separate
  from the Slider's.
  What changed is only how OFTEN the share is read for it — see "Why
  the frames used to take a minute" above.

HOW THE FRAMES LOOK  ("Image / Display")

  The same controls, with the same meanings, as in the Image Slider —
  they are in fact the Slider's own, so a frame here and the same
  frame there look alike:

    Con   contrast, a gain on the picture. 0 is the plain absolute
          scale. "Auto" stretches each frame on its own and
          overrides the slider.
    Bri   brightness, an offset added to every pixel. "Auto" levels
          each frame and overrides the slider.
    Gam   gamma of the display curve. 1.00 is the plain absolute
          scale, below 1 lifts the dark end (0.50 is the working
          point on these cameras). Unlike Auto contrast it costs
          nothing in comparability: one pixel value still always
          gives one brightness.
    Palette  the colours. A new tab opens on "Gradient", because
          these frames are read as beams and grey hides everything
          the dark end of the scale is doing; a palette picked by
          hand is remembered and wins over that. "Default" is the
          untouched file as it sits in the folder — while it is
          selected, Con and Bri do nothing and are greyed out.
    Size  how large the frames are drawn. Holding Ctrl and rolling
          the mouse wheel OVER THE FRAMES does the same thing, and
          moves this slider with it. Only the pictures grow: the
          window does not move and neither does the graph above.

  Changing any of them redraws the frames from the files already
  found, WITHOUT reading the share again, so the picture follows the
  slider instead of waiting on the network. A setting you go back to
  is instant: that picture is still in memory.

  "➤ Workshop" sends the frame on the plain absolute scale, never
  with these display settings baked in, because Workshop measures
  the picture it is given; the look goes along as the Workshop's own
  display settings instead (see "Sending to the Workshop" above).

  The line between the graph and the frames can be dragged: it is a
  grey bar with a grip in the middle of it, and it lights up under
  the mouse. Neither half can be dragged away to nothing.

WHAT IS NOT DONE THIS WAY, ON PURPOSE

  - The frames are laid out in a plain grid, not in the Image
    Slider's fitted arrangement.
  - A window with more than 200000 readings behind a formula is
    refused, with the reason written where the number would be,
    rather than being thinned out: a thinned formula next to
    full-rate values is a different curve, and one drawn without
    saying so would be worse than one not drawn.


=================================================================
TAB 5 — WORKSHOP
=================================================================

Look at, measure and mark up images handed over from the other tabs
("➤ Workshop"). You can also open a file with "Open file" or drop
one straight onto the picture.

THE ONE THING TO KNOW
  Everything in the Display group only changes how the picture
  LOOKS. It never changes the picture itself, so you can always put
  a slider back and get exactly what you started with. Only the
  Change picture group, Subtract and Difference (in Reference and
  combine) and the Crop tool change the picture, and each of those
  steps can be undone. Saving always
  writes a new file — the file the image came from is never
  overwritten, and the program refuses if you aim at it.

  When a filter does change the picture, it changes the sensor
  counts behind it in the same way, so what the Measure group
  reports always belongs to the picture you are looking at.

THE TOP ROW OF TOOLS
  ✋ Hand      drag to move the picture. This also works in any
               other tool with the middle mouse button, with Ctrl
               held down, or with the space bar held down.
  🔍 Magnify   left click zooms IN on the spot you clicked, right
               click zooms OUT. Drag a box and that box is enlarged
               to fill the whole window. The mouse wheel zooms
               wherever the pointer is, in every tool.
  ↖ Select     click something you have drawn, then move it or drag
               its handles. Delete removes it.
  🖌 ╱ ➜ ▭ ◯ ⬠ T   freehand, line, arrow, rectangle, ellipse,
               polygon and text. Hold Shift for a perfect circle or
               square. For the polygon, click each corner and finish
               with a right click or a double click. For text,
               click first and then type; Enter confirms.
  📏 Ruler     measures a length and writes it on the picture BOTH
               ways: "511.0 px = 2.3 mm". Hold Shift while drawing
               to keep it straight — across, down or at 45° — which
               also works when dragging one end of a finished one.
               (Straight to the picture, that is; a line parallel to
               a tilted beam is still to come.)
  ∠ Angle      click the end of one arm, then the corner, then the
               end of the other arm. The number next to the corner
               is the angle between them. Right click or Esc throws
               away a half-finished one.
  ▦ ◎ Region   a rectangle or an ellipse. The Measure group
               reports the numbers for that area, and the region
               itself carries them on the picture: minimum, maximum,
               mean and standard deviation, its size in pixels and
               in millimetres, how many pixels it holds, its area,
               the sum and the centre.
  〰 Profile   draw a line, then double-click it (or press "Plot
               profile") to see the values along it, with buttons
               to copy them or save them as CSV.
  ✚ Marker     reads out the value at one pixel.
  ⧉ Crop       drag the part you want to keep.
  💧 Pick      takes a colour out of the picture to draw with.
  ⌫ Delete     click a drawn item to remove it.

  Below the tools, on the first row: the drawing colour, then Line
  and Brush thickness as sliders. Each one shows its number and,
  beside it, a small sample of the stroke it will draw, in the
  colour that is set — so the weight can be seen before anything is
  drawn. Thin strokes are shown at their real thickness; from about
  14 upwards the sample no longer fits the little box, so the frame
  turns into an amber dashed one and the sample only shows that
  bigger is thicker. The number is always exact. While a thickness
  slider is being dragged, a large sample pops up above it and shows
  the stroke at its real thickness for the whole range, up to the
  widest brush; it disappears as soon as the slider is let go. Set
  with the arrow keys instead, it shows itself for a moment.

  Then comes the text size, with a sample of its own beside it: the
  letters "Aa" in the drawing colour, at the size the next piece of
  text will get. Up to about 20 they are at their real size; above
  that the box runs out of room, so the frame turns amber and dashed
  and the sample only shows that bigger is bigger. Every change of
  the number also pops a large sample up for a moment, and that one
  is at true size over the whole range, up to 200. Last on the row
  is the Fill box.

  The second row: the magnification as a slider with the percentage
  beside it and ＋ − Center and 1:1 next to that, then Undo / Redo /
  Clear drawing / Shortcuts, and "Original" alone at the far right of
  the row (03.11.2026 — next to Undo, one slip threw every change
  away). Center (Ctrl+0, or 0 on the picture) puts the whole picture
  in the middle of the window, as big as it fits. "Clear drawing"
  takes everything drawn and measured off this image and keeps the
  picture; it has its own drawing, not the bin of "Clear all", which
  takes every image out of the Workshop.
  "Original" goes back to the image as it arrived: its pixels, its
  measured values, its pixel size and its full scale (Bin and Resize
  change those, and putting back only the pixels left every length
  and every "% of full scale" wrong). Everything drawn and measured
  on it is erased too. It is one step — Undo brings it all back. It
  does nothing while the collage is on screen. The zoom slider is spaced
  by ratio, so the same amount of travel doubles the magnification
  anywhere along it — dragging feels the same at 5 % as at 3000 %.

THE BAR AT THE BOTTOM
  Where the pointer is, the value under it, the size of the picture
  and the magnification. When the original file could be read back,
  the value is the real sensor count and its share of full scale;
  otherwise it is the 0-255 display value and the Measure group
  says so.

RIGHT CLICK ON THE PICTURE
  A short menu of the things you want most often: undo and redo,
  measure the whole picture, the results table, the beam report, the
  value under the pointer (it can be copied, or turned into a
  marker), delete the selected item, copy, "Save with overlay",
  Save PNG, duplicate, Center and true size. It stays out of the way under Magnify and while
  you are clicking out a polygon or an angle, because there right
  click already means something else.

THE SIDE PANEL
  Since 18.11.2026: two groups always on top, six task pages under
  them. The old panel was seven groups and seventeen parts in one
  long scroll, and nobody could tell where to do what.
    Images     (always shown) the list, Open file, Paste, Duplicate,
               Remove, Clear all, Show in Image Slider. The table is as
               tall as its rows — three at the least, six at the most.
    Display    (always shown) palette, histogram, Contrast,
               Brightness, Gamma, Reset — how it looks, nothing else
  Under them six task buttons, three to a row, each with its own
  colour; the pressed one is filled with a wash of that colour and so
  is its page. One page at a time, as tall as it needs; the page used
  last opens next time. Each button's tooltip says what its page is
  for (that text used to be an italic line under every group title).
    Measure    Numbers; Scale (One pixel is, Set scale, Camera,
               Optics, scale bar)
    Beam       Beam (Background %, Beam report, Radial profile,
               Encircled energy, Mark the centre); Spatial contrast
    Change     Filters; Turn, mirror and resize
    Combine    Reference image (Subtract, Difference); Combine into a
               new image
    Collage    Images in the collage (Pick, Up / Down); Layout (incl.
               Auto-arrange); PV values under the tiles; New image
    Save       Picture files, Animation from every open image, Session
  Every page is split into framed parts, each with its caption at the
  top. Most buttons carry a drawn icon beside a short word; the full
  description is in the tooltip. Every control has a tooltip
  (testing/test_tooltips_everywhere.py keeps it that way).
  The tool row over the picture has a small caption over each group of
  tools: VIEW, DRAW, MEASURE, EDIT.

PIXEL SIZE PER CAMERA (Measure / Scale)
  Every camera has its own optics: Far field or Near field, Pixel, M
  and f — the table the Image Slider's Pointing "Optics" window edits,
  stored in the Slider's settings. The Workshop uses the same table:
  - A frame of a camera whose optics are SET arrives with its size:
    near field: one pixel = pixel ÷ M (the size at the experiment);
    far field: one pixel = the pixel on the chip, and the Scale line
    adds the angle θ = x · M / f in µrad.
  - A camera nobody has set optics for, and an image from the
    computer or the clipboard, keep the size typed in "One pixel is"
    (4.4 µm, the Basler pitch, to start with). The C310 numbers the
    Optics window starts on are not a fact about any other camera.
  - "Optics" opens the active image's camera. An edit there — or in
    the Image Slider — re-scales every open image of that camera at
    once, one Undo step each. A size measured with a ruler ("Set
    scale") is left alone.
  - "Camera" goes back to the camera's optics when they are set, to
    4.4 µm otherwise.
  - The Scale line names the source: "C03-039-PAM10NF optics: near
    field, 4.4 µm ÷ 1/66", "measured with a ruler", "camera pixel
    size" or "typed by hand".
  Buttons are greyed out whenever they cannot act: with no image
  open, and — for everything that changes the pixels — while a slow
  job is running in the background.

REMEMBERED FOR THE NEXT TIME (03.11.2026)
  The drawing colour, the line, brush and text size, Fill, "Keep
  several regions", the Beam "Background" %, the Spatial contrast
  settings (threshold, Auto, how many pixels to circle, circle radius
  and line), the Combine way (Average, Maximum…) and the animation's
  frame time and Repeat all come back the next time the Workshop is
  opened.

IMAGES
  Every received image is one row of the table, the newest at the
  top. The last column is the image's number: the images are numbered
  1, 2, 3 ... in the order they arrived, so the newest has the highest;
  a removed image's gap closes (Clear all starts again at 1). "Open file" takes several files at once; Remove and "Clear all"
  take images out.
  - A frame from the archive is named by its camera and the moment it
    was taken, e.g. "PAM10_NF  14:23:05.834" — the date is added when
    the open images span more than one day. The full file name is in
    the row's tooltip. A file from the computer keeps its file name.
  - Click a row: that image is on screen, and it is the one the tools
    and the numbers work on (the marked row). The first time, it
    shows whole; after that it comes back at the zoom you left it at.
  - The small coloured marks in the first column ("Use") say what the
    image is used for: C (blue) in the collage, Σ (orange) used by
    Combine, R (purple) the reference. Nothing is marked when images
    arrive.
  - They are chosen in the picker window (see below), opened where
    each job is: "Pick collage images" in Collage, "Pick reference"
    and "Pick images to combine" in Reference and combine.
  - With two or more images in the collage, a "Collage — N images"
    row appears at the top; click it to see the collage. A collage
    changed in the picker is shown straight away. The collage keeps
    its own zoom, apart from the images'.
  - With the collage on screen, Palette, Contrast, Brightness, Gamma
    and the histogram change every image in it at once (only the
    setting you touch). Drawing and the picture tools work on an
    image's row, not on the collage.
  - "Up" / "Down" move the marked image in the order — the order of
    the table is the order of the pictures in the collage.
  - The reference is one image at a time — what Subtract,
    Difference and Average minus Ref (all in Reference and combine)
    take away.

PICKER WINDOW (Pick collage images / Pick reference / Pick images to
combine)
  Every open image as a tile, side by side, in the order of the
  table, with its camera, time and number under it. It is one window
  for the three jobs, and each button opens it on its own job.
  The tiles on screen are drawn first and the window can be used at
  once, also with thousands of images.
  - The switch at the top chooses what you pick for: Collage,
    Combine or Reference. Each keeps its own picks while you switch;
    the line beside it counts them. The corner of a tile shows what
    else the image is used for.
  - Picking: click picks only that tile; Ctrl+click adds or takes away
    one; Shift+click picks the run from the last click; drag a box
    over several; Ctrl+A picks all. "Select all", "Deselect all" and
    "Invert" do the same with buttons.
  - Undo / Redo (Ctrl+Z / Ctrl+Y) step back and forth through the
    picks of the job on screen.
  - Reference: one tile only; clicking it again takes the reference
    away. "From file" brings a reference in from disk.
  - Size makes the tiles bigger or smaller. Palette colours every
    tile; "As in the Workshop" shows each image with its own display
    settings. "Auto contrast" stretches each tile over its own values
    so faint frames can be recognised; switched off, all tiles are on
    the same scale, so a brighter frame looks brighter.
  - OK uses the picks; Cancel (or Esc) changes nothing.
  - Duplicate makes a copy as a new image. With a region selected it
    copies only that part, which is how you cut a detail out without
    touching the original. The copy keeps the sensor counts and the
    scale, so it can still be measured.
  - Paste brings in whatever image is on the clipboard.
  - "Show in Image Slider" opens the folder this frame came from in
    the Slider. It only goes that way round: the Slider browses
    files on the share, so an edited picture is not something it can
    take back.

DISPLAY (never changes the picture)
  - Palette — the same set and the same names as the other tabs.
  - Histogram — shows where the values are. Drag the black line and
    the red line to choose which values are shown; double-click to
    reset. The Contrast "Auto" box puts them on the data for you
    (0.5 % … 99.5 %) and parks them there so you can see where they
    landed.
  - Contrast, Brightness and Gamma, each with a live number, a ↺
    back to neutral and an Auto box. Contrast spreads the values
    above the background, Brightness adds a constant to all of
    them, Gamma bends the scale so faint detail comes up without
    clipping the bright parts.
  - "Reset all display settings" puts everything back.
  - An image sent from the Image Finder arrives with the look it had
    there (palette, contrast, brightness, gamma) already set in these
    controls, so it can be moved back from here.

MEASURE
  Minimum, maximum, mean, standard deviation, sum, number of
  pixels, centre of mass and area — for the selected region, or for
  the whole picture with "Whole image". Double-click any number to
  copy it.
  The values are called "pixel intensity" — the camera's own, when
  the source file could be read; "8-bit intensity" when only the
  picture itself is there. The line above the numbers always says
  which of the two you are looking at.
  The region writes its own numbers beside itself on the picture.
  The middle line is its OUTSIDE measurement: a rectangle says
  "254 × 194 px", an ellipse says "axes 254 × 194 px" — the full
  axes, not the radii — and a circle says "⌀ 139 px", one number,
  because a circle only has one. The area below it is counted from
  the pixels really inside the shape, so an ellipse is π·a·b and
  not the box around it.
  - "Keep several regions" lets regions pile up instead of each new
    one replacing the last. The cells then show whichever region is
    selected, and the results table is where you read them all.
  - "Results table" lists every region, ruler, angle, marker and
    profile line on this picture in one table, with the whole
    picture on the first row for comparison. Copy puts it on the
    clipboard, "Save CSV" writes a file, and Refresh reads the
    numbers again after you have moved something.
  - "Histogram numbers" is the histogram as a table: 256 rows with
    the value range, how many pixels, the share and the running
    total — again with Copy and Save CSV.
  Scale: one box, "One pixel is …", says how much of the object a
  single pixel covers. It starts at 4.4 µm, the pixel size of the
  Basler cameras here, and it is always in force — there is no
  switching it on. Type a different number and everything re-reads
  at once; the number stays for the next image and the next time
  the program is opened. One edit is one Undo step (03.11.2026):
  several arrow or wheel steps in a row, within about a second of
  each other, are undone together, not one digit at a time.
  - Every length is reported BOTH ways: a ruler reads
    "511.0 px = 2.3 mm", the results table has a pixel column and a
    millimetre column next to each other, and the beam report gives
    each width in both. Nothing has to be switched over, so the
    wrong one cannot be written down.
  - 4.4 µm is the size AT THE SENSOR. With a lens or a magnifier in
    front, one pixel covers something else on the object — put that
    size in the box, or measure it: draw a ruler across something
    whose size you know, select it, press "Set scale" and type that
    size in millimetres. The pixel size is worked out from it, and
    the Scale line then says "measured with a ruler" instead of
    "camera pixel size", so you can always see which is in force.
    "Camera (4.4 µm)" puts it back.
  - 4.4 µm also assumes one stored pixel is one sensor pixel. Some
    cameras record with 2×2 binning — four sensor pixels joined into
    one, so that pixel covers 8.8 µm. OM1NF does this, OM1FF does
    not. On a binned frame, type the doubled value in; it is not read
    out of the picture yet.
  - "Add scale bar" then draws a bar of a length you choose into
    the picture, so a saved copy carries its own scale. It suggests
    a round number, sits on a dark plate so it stays readable over
    a bright spot, and can be dragged anywhere with Select. Change
    the scale later and the bar follows — it can never disagree with
    it. "Remove bar" takes it off.

BEAM (spot size and shape)
  Measured on the selected region, or on the whole picture. The
  "Background" box is the level taken as background before anything
  is measured — 5 % of the area by default. That subtraction is not
  optional cosmetics: a width is computed from distances squared, so
  a background of a few counts spread over the whole frame outweighs
  the spot itself and the width comes out roughly the size of the
  frame. Set 0 % to measure the values exactly as they are. A new
  value re-measures the Beam report, Radial profile and Encircled
  energy windows that are open at once (03.11.2026), so a window
  never shows numbers taken with another background, and the value
  is remembered.
  - "Beam report" — centre of mass, peak and where it is, the D4σ
    width across and down, the same on the long and short axis with
    the tilt of the long axis, the roundness (1.0 = round), and the
    FWHM and 1/e² widths read off the row and column through the
    centre. "not reached" means the values never come back down to
    that level inside the area you measured — make the region
    bigger. Copy and Save CSV as everywhere else.
  - "Radial profile" — the average value against the distance from
    the centre. Every direction is averaged together, so a faint
    halo that a single profile line cannot separate from noise shows
    up clearly.
  - "Encircled energy" — how much of the signal sits inside a
    circle, against the radius of that circle. The half and 86.5 %
    radii are marked; 86.5 % is what a perfect Gaussian has inside
    its 1/e² radius, so comparing the two tells you how much is in
    the wings. If the circle runs off the edge of the area measured
    the window says so.
  - "Mark the centre" drops a marker on the centre of mass.

SPATIAL CONTRAST (the last part of the Beam page)
  - The same measurement as in the Image Slider's Analysis group, on
    the active image: SC = Max / Mean over the beam, where the beam
    is every pixel above "Threshold" with the dark gaps inside it
    filled.
  - "Threshold", then "Auto" — a tick box as in Display: ticked, it
    sets the threshold from the picture itself (Otsu's method) for
    every image measured and locks the number box — then
    "Histogram", which opens the histogram to click or drag the
    threshold by hand.
  - The threshold follows the image (03.11.2026): it is kept as a
    share of the full scale, so on an 8-bit picture the box runs
    0–255 and on a frame with the camera's own counts 0 … its full
    scale, and the same setting means the same on both.
  - "Measure" (play icon) works it out; "Exclude" (pencil icon)
    paints areas to leave out. "Circle the brightest … pixels",
    "Circle radius" and "Line" draw circles round the brightest
    pixels on the picture.
  - The numbers are in the units the rest of the panel measures in —
    native counts when the source file has them. Editing the picture
    or picking another image takes the old result away; press
    "Measure" again. All these settings are remembered.

  The profile window (double-click a profile line) grew as well: it
  now prints FWHM, 1/e² width, D4σ, the centre of mass, the peak and
  the baseline, draws the half-maximum and 1/e² levels with both
  crossings marked, and has
  - "Average across the line" — average that many pixels either side
    of the line. On a noisy frame a one-pixel-wide profile is mostly
    noise; 9 pixels cuts that by about three without moving the
    peak, so the FWHM stops jumping about.
  - "Gaussian fit" — draws the fitted curve over the trace and gives
    its σ, its FWHM and r². A low r² is the answer to "is this spot
    really Gaussian": clipped or double-humped spots fit badly and
    say so.

CHANGE PICTURE (changes the picture, undoable)

 Filters
  - Median — replaces each pixel by the middle value of its
    neighbours. The filter for hot pixels and speckle: it removes
    the outlier without smearing an edge, which a blur cannot do.
  - Blur — Gaussian blur, for noise that is spread out rather than
    sitting in single pixels.
  - Sharpen — adds back what a blur would remove.
  - Edges — bright where the picture changes fastest.
  - Remove background — four kinds: a constant level (a percentile
    of the picture), a sloping plane, a curved surface (for
    vignetting or a glow), or a rolling ball of a size you give,
    which keeps everything smaller than the ball and treats
    everything larger as background. The same background is taken
    off the picture and off the counts, so the two stay in step.

 Turn, mirror and resize
  Rotate left / right / 180°, flip across or down, Resize. Anything
  you have drawn moves with the picture.
  - "Rotate by angle" turns by any angle you type. The picture
    grows so no corner is cut off, which means the corners it grows
    into are black — and they are real pixels, so keep a measuring
    region away from them.
  - "Straighten" turns the picture so that a line, arrow or ruler
    you drew along an edge becomes level. Draw it first, then press
    the button.
  - "Bin" joins blocks of pixels into one — 2 × 2, 4 × 4 and so on.
    "Average" keeps the scale and just trades resolution for less
    noise; "Sum" adds the counts up, which is what a camera does
    when it is binned on the chip, and the full scale moves with
    them so the readings stay honest.

REFERENCE AND COMBINE
 Reference image
  - "Pick reference" opens the picker window on the reference; the
    line above it names the reference in use.
  - "Subtract" (the active image minus the reference, negatives cut
    to zero) and "Difference" (how far apart the two are, either
    way) change the active image, and can be undone.

 Combine into a new image
  Makes a NEW image out of the ones already open — nothing existing
  is touched.
  - Which images: the ones picked with "Pick images to combine". The
    way (Average, Maximum…) and the Combine button sit side by side
    under it; the way you chose is remembered. Nothing is picked when
    images arrive. The line above the buttons always says which ones
    will be used (hover it for the whole list).
  - Average, Maximum, Sum or Minimum of the picked images, over the
    area they all cover. Average of ten shots divides the noise by
    about three; Maximum is the envelope, everywhere the beam has
    been; Sum is the total signal; Minimum is what is there on every
    single frame.
  - Average minus Ref: the picked images averaged and the reference
    image taken away — the shots without the background. Negatives
    are cut to zero. The reference itself is left out of the average
    even when it is picked.
  - If every image (and, for Average minus Ref, the reference) has the
    camera's own pixel intensity on the same scale, the result keeps
    it, so it can still be measured that way; if not it says so.
  - The Combine picks are saved in a session.

LONG WORK RUNS IN THE BACKGROUND
  Median, Blur, Sharpen, Edges, Remove background, Rotate by angle,
  Straighten and Combine are computed in the background. A bar at the
  bottom of the Workshop shows how far it is, with a Stop button; the
  window keeps working meanwhile (look around, zoom, switch images,
  measure). One computation runs at a time. Stop leaves the image as
  it was. If the image is changed (for example by Undo) while its
  filter is computing, the result is not applied and the status line
  says so. Images sent over from the other tabs come in the same way,
  with a second bar.

COLLAGE (several images side by side — everything in one group)
  Pick two or more images with "Pick collage images" and the
  "Collage" row at the top of the Images table shows them in one picture, in rows and columns — for example four
  frames as 2 x 2, left to right in the order of the table, then the
  next row. How that grid looks is set under "Layout":
  1. Columns: Auto keeps the grid as square as it can (4 images
     2 x 2, 5 images 3 x 2), or pick 1 to 8.
  2. Tiles: "Same size" fits every image into the same tile, so a
     small crop shows as big as a full frame; "1:1 pixels" keeps
     every image at its own size.
  3. Gap and Background: the space between the images and its colour
     (black or white). ("Background" was called "Ground".)
  4. "Name on tile": off, the camera (e.g. C03-039-PAM10NF, as the
     Image Finder writes it — not the whole file name), or camera +
     the moment the frame was taken; "Name position": above or below
     the picture. (Together they were "Name/Place".) The name is as
     big as the PV values under the picture.
  5. "Drawings and measurements": each image with what is drawn on
     it.
  Save PNG / TIFF / JPEG and Copy write the grid while it is shown.
  "Collage as a new image" (the last part of Collage) adds it to
  the Workshop as an image of its own
  and shows that one alone. The collage is not drawn on: drawing and
  editing are off while it is shown — click an image's row in Images
  to edit that image.

 Placing the tiles by hand (since 18.11.2026)
  The same board rules as the Image Slider's camera layout:
  - Drag a tile on the collage to move it; drag its edge or corner to
    resize it. A tile keeps its picture's shape — resizing never
    stretches it. Tiles may overlap; the last one moved is on top.
  - Edges catch (1.5 % of the sheet) on the other tiles' edges and on
    the sheet's edges and middle; a yellow dashed guide line shows
    what caught. Shake the mouse while dragging to move on freely.
  - The grid is in charge until the first real drag (a click is not a
    drag); then the sheet keeps the grid's size and every tile starts
    from its grid place. The tile under the mouse has a dashed outline.
  - "Auto-arrange" (Layout), or changing Columns, Tiles or Gap, gives
    the grid back.
  - What is shown is what "Collage as a new image", Save and Copy
    write. Save session keeps the arrangement.
  - Any tool: a left drag on a tile moves it. Ctrl+drag, Space+drag or
    the middle button still move the view.

 PV values under the tiles (part of Collage)
  "Show PV values" puts, under each collage tile, the PV values from
  the archive at the moment that frame was taken — the same line the
  Image Slider writes under a saved frame. The table lists the chosen
  PVs with their units: untick a row to leave that PV off the tiles
  without losing it from the list. "Choose PVs" opens the Image
  Slider's PV window to add or remove PVs. Only frames from the
  archive (sent from the Image Finder, Image Slider or Shot Finder)
  have a known moment; an image opened from the computer or pasted
  gets no PV line.

SAVE
  "Save with overlay" decides what lands in the file. Ticked, and
  everything drawn on the picture goes in with it: text, lines,
  arrows, freehand strokes, regions, the scale bar and the numbers
  the measuring tools wrote by themselves. Unticked, only the
  picture is written, with nothing drawn on it. The same switch is
  in the right-click menu on the picture, the bar at the bottom says
  which way each file was written, and the choice is remembered for
  next time.
  "Save as" PNG, TIFF or JPEG then writes the copy. (Never
  keep data as JPEG — it throws detail away.) "Save all" asks for a
  format and writes every image in the Workshop into one folder, and
  "Copy" puts the picture on the clipboard. All of them follow the
  same switch.
  - "Save the values as TIFF" is the other kind of TIFF and both
    are needed. This one writes what was MEASURED: the camera's own
    pixel intensity as a plain 16-bit file, no palette, no display
    settings, no drawing. That is the file to open in ImageJ or from a
    script. The ordinary "Save TIFF" writes what is on SCREEN,
    which is what a report or a presentation wants.
  - Animation from every open image: set the frame time, tick
    Repeat, then "Play" to look at it first and "Save animation"
    to write an animated GIF, PNG or WebP. Images of different sizes
    are centred on black rather than stretched, so what you are
    comparing is not changed on the way. Useful for showing a drift
    over a series of shots.
  - Session: "Save session" writes down everything drawn on every
    open image, the regions, the scale and the display settings, so
    the work is not lost when the Workshop closes. It stores where
    each picture came from, not the picture itself — that keeps the
    file tiny, and "Load session" re-opens them and puts the
    drawing back. An image that was handed over without a file
    behind it cannot come back, and the program says how many.

  Writing files runs in the background, so a folder full of images
  or a long animation no longer freezes the window.

KEYBOARD SHORTCUTS
  Press F1, or the "Shortcuts" button in the top row, for the whole
  list in a window. Every button that has a key also says so in its
  tooltip. The keys work only while the Workshop is the tab in
  front.

  Ctrl+Z            undo the last change
  Ctrl+Y            redo (Ctrl+Shift+Z does the same)
  Ctrl+Alt+Z        back to the image as it arrived
  Ctrl+Shift+D      remove every drawn and measured item

  Ctrl+O            open a file
  Ctrl+← / Ctrl+→   previous / next image
  Ctrl+D            duplicate (the selected region, if there is one)
  Ctrl+V            paste an image from the clipboard

  Ctrl+L / Ctrl+R   rotate left / right
  Ctrl+Shift+R      turn upside down
  Ctrl+H            mirror left to right
  Ctrl+Shift+H      mirror top to bottom
  Ctrl+E            resize
  Ctrl+Alt+R        rotate by any angle
  Ctrl+Shift+E      straighten along the selected line
  Ctrl+Alt+B        bin pixels
  Ctrl+M            subtract the reference image
  Ctrl+Shift+M      difference against the reference image

  Ctrl+Alt+M        median filter
  Ctrl+Alt+L        blur
  Ctrl+Alt+H        sharpen
  Ctrl+Alt+G        remove the background

  Ctrl+Alt+C        combine the images picked for Combine into a new one

  Ctrl+Shift+W      measure the whole picture
  Ctrl+P            plot the profile line
  Ctrl+T            results table
  Ctrl+J            histogram numbers
  Ctrl+B            beam report
  Ctrl+Shift+B      radial profile

  Ctrl+＋ / Ctrl+−  zoom in / out
  Ctrl+0 / Ctrl+1   fit in the window / true size

  Ctrl+S            save as PNG
  Ctrl+Shift+S      save as TIFF
  Ctrl+Alt+J        save as JPEG
  Ctrl+Alt+T        save the values as a 16-bit TIFF
  Ctrl+Shift+P      play the images
  Ctrl+Shift+A      save an animation
  Ctrl+Shift+C      copy to the clipboard

  With the picture itself clicked, single letters pick a tool:
  H hand, Z magnify, S select, B freehand, L line, A arrow,
  R rectangle, E ellipse, P polygon, T text, U ruler, G angle,
  Shift+R rectangle region, Shift+E ellipse region,
  Shift+P profile line, M marker, C crop, I pick a colour,
  D delete an item. While you are typing a text label the letters
  go into the text, not to the tools.

  Also on the picture: space bar and drag to move it, ＋ and − to
  zoom, 0 to fit, 1 for true size, the arrow keys to nudge the
  selected item (Shift for bigger steps), Delete to remove it and
  Esc to drop the selection.


=================================================================
FOR WHOEVER WORKS ON THE CODE
=================================================================

  STRUCTURE.md              what each module does and why
  image_tools_structure.md  line-by-line map of every file
  HANDOFF_02072026.md       older hand-over note, kept for context

  Readme Image Tools.txt    the short user description (the
                            Launcher's "ReadMe" button); this file
                            is what its "Details" button opens

  The testing folder holds the bench_*.py and test_*.py files:
  headless checks — they open no window and need no network. Run
  them before changing the viewer or the archiver client, from
  either folder (they find the sources themselves):

    python testing/test_day_split.py

    test_pv_stats_and_formula.py  the marked ranges' statistics, the
                             graph controls and a formula over time
    test_pv_own_axis_and_edit.py  "Own axis" applying to one value
                             only, and "Edit" pointing a row at
                             another channel
    test_sel_table_marks_camera.py  a click in the picked-cameras list
                             marks that camera (Day by day too)
    test_wall_regions.py     one row per camera, a column per day
    test_wall_rows_wide.py   four days fill the window, the rest
                             scroll sideways, and the saved file
                             holds every one of them
    test_wall_click_select.py  a click marks a picture and opens
                             nothing, and every click ADDS; a double
                             click opens it
    render_day_wall.py       renders five cameras over five days so
                             the Day-by-day wall can be LOOKED at
                             (needs a real screen, not offscreen)
    test_detail_view.py      the Detailed view tab and its arrows
    test_finder_load_responsive.py  Image Finder stays clickable while its
                             graph loads, values read side by side and in
                             pieces, a ticked value without a curve says
                             why, no condition row comes ticked
    test_day_wall_vertical.py  Day by day Vertical/Horizontal, Image size,
                             the Detailed view camera list, a vertical
                             row as tall as its own pictures
    test_size_slider_steps.py  every Image size step is one camera (Day
                             by day: one row and one column), the arrows
                             and a slider wheel notch are one step, the
                             slider is never inverted, Label size arrows
    test_wall_quick_resize.py  while Image size moves the tiles are quick
                             stand-ins (their last picture stretched, or a
                             coarse render); sharp again one second after
                             the last change; a saved sheet is always sharp
    test_guided_pickers.py   the guided start (Time window → PV Search /
                             Configure PVs → Cameras) and pickers opening
                             instead of "nothing selected" messages
    render_caption_size.py   renders the captions under the pictures at
                             two Label sizes, plus a saved view
    bench_day_wall_paint.py  how long the Day-by-day wall takes to draw
                             its tiles, thinned against every pixel
    test_condition_coarse_locator.py  PV condition reads only the minutes
                             that can pass (thinned min/max first, distrusted
                             when flat or short), two PVs where both can hold,
                             "≈ ± %" first-inside-band and closest fallback,
                             the "± %" box
    test_condition_window_and_day_list.py  PV condition keeps to the set time,
                             07-21 default, PV search day list keeps its scroll
    test_moments_and_regions.py  clicked moments AND marked regions
                             both searched, on every camera
    test_wall_export.py      the whole wall as one picture, rows below
                             the fold included
    test_finder_2026_11_09.py  Vertical Fit four across, a picture
                             narrower than its label wears a smaller
                             label, Images per row on the wall (both
                             layouts), memory budget
    test_finder_2026_11_10.py  smallest Image size shows the whole wall
                             (labels shrink, then hide), Images per row
                             keeps Image size, no false sideways bar,
                             the wheel goes on down at a line's end
    test_save_frames.py      Save: every frame on the wall, the four
                             splits (64 / 8 / 1 / 8 files), PNG, JPEG,
                             PDF one-or-each, PV strip, marks, rotation,
                             the Save window and its preview
    test_finder_2026_10_29.py  condition row ticks the condition search,
                             PV values for every frame + "older shot",
                             PV strip on the wall, Same action / Deselect,
                             Delete + Ctrl+Z, Quality, no Comparison
    test_finder_2026_11_03.py  Save compared pixel by pixel with the
                             screen (turn, palette, Auto per tab), the
                             Save window's Layout and Images per row,
                             the wall never wraps, the Detailed view's
                             mouse wheel (one camera), vertical rows
                             picture-first, Send to Workshop with turn
                             and look, nothing read twice, Prague
                             00:00-01:59 searched, PV graph marks
    test_marks_by_camera_and_shift.py  marks go onto the same camera
                             only (every wall, later frames too),
                             Shift circle/square equal in pixels, the
                             search clock and search_log.txt
    test_search_reads_only_what_it_needs.py  PV values read as a slice
                             round a few images, the empty check from the
                             PNG head, the condition image at the moment
    test_totalpower_check.py  the cheap TotalPower read (one thinned
                             overview, raw minutes round a frame, the
                             whole day when the overview looks wrong) and
                             Image Finder's beam check with the box on/off
    test_sf_find_image_midnight.py  the Shot Finder's frame look-up at
                             midnight and at an hour's edge
    test_sf_time_axis_marks.py  the day / weekend / tick marks of the
                             time graphs
    test_sf_pv_row.py        the Shot Finder's conditions table, a long
                             PV name included (needs a real screen)
    test_live_diff_no_flash.py  no grey "not final" histogram flash on a
                             new live shot with a reference set
    test_slider_workshop_subtraction.py  Image Slider ➤ Workshop with
                             Subtraction on sends the difference
    test_workshop_layout_prefs.py  the Workshop's fixed groups and task
                             pages, what it remembers, Original,
                             greying, the two hand-off additions
    test_workshop_camera_scale.py  the pixel size from each camera's
                             Optics, re-scaling on an edit, Undo
    test_collage_free_layout.py  collage tiles moved, resized, snapped
                             by hand; Auto-arrange; kept in a session
    test_tooltips_everywhere.py  every control in the Workshop and the
                             Image Slider panel has a tooltip
    render_workshop_panel.py  pictures of every task page, a collage
                             arranged by hand and the Optics window
    bench_day_wall_wheel.py  what one mouse-wheel step costs on an 8 x 8
                             Day-by-day wall
    probe_finder_pv_real.py  SBW4 / PTM1 at real moments off the archiver
    render_save_view_dialog.py  renders the Save window, the panel and a
                             wall with PV strips and marks
    test_pv_regions_persist.py  a marked region never disappears
    test_pv_alias_and_order.py  SBW4 under either name; cameras or
                             moments picked in either order
    test_day_split.py        the archiver refusing a whole day
    test_pv_resilience.py    the PV panel freezing
    test_scale_invariance.py the brightness scale (needs the lab)
    bench_live_rollover.py   live mode following the next hour
    bench_live_dot.py        the live indicator turning red
    bench_pv_wait.py         the PV panel waiting for the archiver
    bench_pv_live_multi.py   the same with several cameras
    bench_pv_dots_live.py    the PV dots in real live mode, logged
                             (reads the real share and archiver)
    test_pv_live_feed.py     live mode = newest values (a feed); off
                             the live edge = exact per-frame values
    test_shot_counter_sources.py  the shot counter's rules
    test_shot_counter_replay.py   the shot counter on a real half
                             hour of 13 cameras: every shot, nothing more
    test_shot_counter_hidden_tab.py  the shot counter counting while
                             its tab is out of sight
    render_tickbar_compact.py  the sliders and the time axis, LOOKED at
                             (needs a real screen, not offscreen)
    bench_master_sync.py     the sliders following the master
    test_hold_and_slave_free.py  a held frame arrow speeding up, and
                             a camera you moved yourself staying put
    bench_live_slave_refresh.py  every camera repainting live
    bench_live_pv_load.py    PV reads not starving the pictures
    test_live_leave_and_restore.py  any move through time leaves live
                             mode; the history reload keeps the moment
                             you are on and brings the other cameras
                             along
    bench_drag.py            dragging the slider
    bench_play.py            playback

  sort_by_camera.py is a separate little utility: it takes the
  per-shot folders the camera screenshot tool writes and re-files
  them into one folder per camera.

-----------------------------------------------------------------
