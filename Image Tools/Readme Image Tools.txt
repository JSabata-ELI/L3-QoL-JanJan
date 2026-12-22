Image Tools — Short information
Created by Jan Moucka, ELI Laser

Bugs / suggestions: jan.moucka@eli-laser.eu
-----------------------------------------------------------------
Detailed version: ReadMe_Image Tools_Full.txt  ("Details" button)
-----------------------------------------------------------------

WHAT IT IS

  Everything to do with the camera images, in one window with five
  tabs. Find them, watch them, search them by machine value, and
  measure and mark them up.

      Image Finder   one camera across many days, side by side, to
                     see what changed
      Image Slider   play a sequence like a film, one camera or
                     several side by side, recorded or live
      Shot Finder    find the shots where a value was what you want
      Workshop       look at one image properly: measure it, mark
                     it, export it

  The tabs hand images to each other. Each of the first three has a
  row of "send this on" buttons for the other tabs — Image Finder,
  Image Slider, Shot Finder and Workshop, minus the tab you are
  already in.

  Between Image Slider, Image Finder and Shot Finder every send button
  first asks WHAT to send:
    "Cameras only"   just the picked cameras. The other tab takes them
                     as its own selection and searches them: it asks
                     for a time window if it has none, otherwise it
                     loads straight away. The Image Slider opens them
                     in a new tab and asks for its own time window.
    the results      a moment, the found images, or the cameras with
                     this tab's time window — greyed out, with the
                     reason, when there is nothing yet.
  From the Shot Finder the found images are EVERY matching shot of the
  selected days (or the shots picked in the open day); with nothing
  selected it asks whether to send everything.

  What crosses over to the Image Finder is the MOMENT, not the file:
  it picks the day itself, looks the frames up itself, and puts that
  one instant side by side for every camera it was given. So you can
  send a shot the Shot Finder found, or the moment the Image Slider
  is parked on — even one you scrubbed to between two pictures.
  A camera with no picture near that moment shows its nearest one
  (up to a day away), and the tile says how far off it is, e.g.
  "(+42 min 10 s)".

  "One Moment" is gone: it is part of the Image Finder now. Picking a
  moment out of a graph and seeing every camera at that moment is
  done there, under "PV Search" — and you can pick as many moments as
  you like, on as many days as you like, in one go.

  The buttons that ask what to look at — "Time window", "Cameras"
  (or "Camera"), "PV Search" and "Configure PVs" — are faint red
  until something is picked in them and turn light green once it
  is. The day a tab opens on is only a default: "Time window" stays
  red until you have pressed OK in its calendar.

  On the Image Finder and Shot Finder tabs these windows open one
  after another the first time you open the tab, starting with
  "Time window". Cancel stops that. A button that needs a day or
  cameras opens the right window instead of an error message.

  On a small screen the whole window (panels, buttons, text, sliders,
  camera name bars) is drawn smaller, down to 80 %, so the cameras
  keep their room. This happens by itself at start, from the size of
  the main screen; a full-HD screen or larger gets the normal size.
  With monitors of different Windows scaling attached (e.g. a laptop
  at 150 % plus monitors at 100 %) the window keeps its normal size,
  so tooltips do not pop up on the wrong monitor.


THE FOUR TABS

  COMPARE DAYS
    Click "Time window" to pick the days in the calendar and
    "Cameras" to choose the cameras — the two buttons sit side by
    side, as in the Image Slider — and the days come up next to each
    other, so a change shows itself. Press OK in the calendar when
    you have finished picking; that is what sends it off to look. The camera picker keeps presets,
    the same ones the Image Slider offers. Every start begins with no
    camera picked (the last session's cameras are not brought back —
    use a preset for a set you use often); the same goes for the Shot
    Finder.
    The thin strip at the right edge of the left panel hides the panel
    for more room for the pictures; click it again to bring it back.
    The Shot Finder has the same strip. Each tab remembers it on its
    own (hiding it here does not hide it in the Image Slider). Every camera picker lists
    every camera that exists; one with no images in the picked time
    is light red and cannot be picked. Every day is drawn on the SAME scale, and one set
    of brightness and contrast controls applies to all of them —
    otherwise the comparison would lie.

    CLICKING A PICTURE MARKS IT. Nothing pops up. Once a picture is
    marked, brightness, contrast, gamma, the colour scheme, turning
    and the drawn marks all apply to THAT picture only; with nothing
    marked they apply to everything, which is what keeps the days
    comparable. EVERY CLICK ADDS: click picture after picture and all
    of them stay marked, and click a marked one again to let just that
    one go. SHIFT+CLICK marks a whole CAMERA — every day of it at
    once — and adds it to what was already marked. A picture on its
    own settings says so under it, so nobody mistakes it for one of
    the comparable ones.

    To look at one closely: DOUBLE-CLICK it, or right-click it and
    choose "View", which opens a window much bigger than the picture
    itself. There is also a "Detailed view" tab at the end of the row
    of tabs — it holds EVERY picture of the search, every camera, one
    at a time; the arrows under it (or the left and right arrow keys,
    or the mouse wheel) step through them. It opens on the camera of the tab you came
    from (on the marked picture, if one is marked). The arrows
    stay on ONE camera: four cameras over ten days count 1 / 10. The
    camera name and the time are above the picture; click the camera
    name to pick another camera from a list — it opens that camera's
    picture of the same day, and the arrows then step through its
    days.

    "Day by day" has two layouts, chosen with "Day by day layout:
    Horizontal / Vertical" right above the pictures, shown while the
    Day by day tab is open (the choice is remembered). The picture
    under the mouse is drawn at full sharpness once the mouse rests
    on it.
    VERTICAL: one column per camera, the newest day at the top and the
    older days below it — scroll down for them. Four cameras fill
    the window; more are reached by scrolling sideways or with a
    smaller "Image size". The smallest "Image size" shows the whole
    wall at once: once a picture is narrower than its label, the
    label text gets smaller with it, and when it would be too small
    to read the date and PV lines are hidden (point at a picture for
    them). The camera
    names stay at the top while you scroll, and a grey band names each
    day. Each picture is as big as its column allows — the window
    scrolls rather than shrinking the pictures — and the text under it
    is just the pick number and the time (the band already names the
    day).
    HORIZONTAL: each camera has a line of its own, its days side by
    side. Four days fill the window and the rest is to the right. With
    one or two cameras the lines sit in the middle of the window.
    "Images per row" (in Image / Display, under "Label size", and the
    same box again right of Horizontal / Vertical) breaks a long line:
    type 5 and the days go in blocks of five — the first five days of
    every camera (camera 1, camera 2, camera 3), then the next five
    days of every camera, and so on (in Vertical, "Images per column":
    the next days stand to the right). Empty = no break. Changing it keeps the "Image size".
    Remembered, and the Save window starts with it.
    The mouse wheel steps a day sideways; at the end of a line it goes
    on to the next line (from its first day), so it never gets stuck.
    "Image size" makes the pictures bigger or smaller (the same as
    Ctrl + mouse wheel); "Fit" puts them back. Every step is one camera:
    on a camera tab one picture more or fewer in a row (the pictures
    always fill the whole width of the window); in Day by day one row
    AND one column more or fewer. The arrows either side of the slider
    take one step a click (hold to repeat), as does one notch of the
    mouse wheel on the slider.
    "Label size" sets how big the text under each picture is (time,
    day, camera), and the camera names and day bands of the Day by day
    view with it. The program remembers it. The text sits directly
    under its picture. In Day by day (Horizontal) the camera's name is
    at the left end of that same line and stays there when you scroll
    sideways.
    Comments: right-click a picture → "Comment" to write your own words
    under it (with several pictures marked, under every marked one).
    "Comment style" (same right-click menu) sets one look for all comments — font, size, Bold,
    Italic, colour, alignment. Comments go into Save, the clipboard and
    GIFs; they last for the session.

    Marking a picture does not switch anything off: the mouse-over
    details and double-click still work on marked pictures.

    Every click ADDS to what is marked, so you can click picture after
    picture and all of them stay marked. Click a marked one again to
    let just that one go. Esc, or right-click and "Unmark every
    image", lets everything go.

    The cameras you picked are listed under the Workshop button.
    Click one and all its pictures on the wall get marked — nothing
    pops up. Click another and it is added; click a marked one again
    to take it back off. Double-click a camera to take it out of the
    search.

    "Deselect" lets every marked picture and camera go at once.

    Marks: draw as many crosses, boxes and circles on a picture as you
    like. Click a mark to pick it, Delete removes it, Ctrl+Z steps
    back. With nothing marked, a mark goes onto every picture of the
    SAME camera (same name, e.g. PFM13NF) — on every day and every
    tab, also on pictures loaded later. With pictures or cameras
    marked, it goes only onto the marked pictures of that camera.
    Other cameras never get it. Hold Shift while drawing for a
    true circle or square. Marks can also be drawn in the Detailed
    view; each camera keeps its own there.

    The search window shows "Elapsed m:ss". When a search ends, the
    Log says where the time went (archiver, share listings, image
    reads), and the same text is added to
    %APPDATA%\ELI_ImageTools\search_log.txt — send that file when a
    search is slow. Shot Finder does the same.

    "PVs" in PV Values picks the machine values; with "PVs on
    images" ticked they sit in a white strip under every picture.
    A picture between two bursts shows the last shot before it,
    marked "(older shot)". The values are read while the search is
    still looking for the pictures, and fill in day by day; a bar
    over the pictures says "Reading PV values 34 / 79 images" until
    they are all in.

    "Save" saves EVERY picture on the wall, also the ones scrolled out
    of sight. Choose how to split them: camera by camera and day by
    day (one image in each), camera by camera with all days
    together, everything together, or day by day with all cameras
    together — as PDF, PNG or JPEG. The counts name the format
    ("79 PNGs", "10 pages in one PDF"). The PV values go in a white
    box under each picture, in big type that breaks onto two lines
    rather than shrinking. "Layout" says how one sheet is arranged —
    "Cameras in rows" or "Cameras in columns", starting on the layout
    the wall is in — and "Images per row" breaks a long line: type 5
    and the days go in blocks of five, the cameras kept together:
    days 1–5 of camera 1, camera 2, camera 3, then days 6–10 of each,
    and so on ("Images per column" in Cameras in columns; empty = no
    break). A preview shows each one before it is
    written, and "Copy to clipboard" copies the one shown. Every
    picture is saved exactly as you see it in the tab you are on —
    turned, coloured and brightened as there — and the notes under it
    such as "(adjusted)" go into the saved label too.

    "➤ Workshop" sends the marked pictures — or, with nothing marked,
    every picture of the tab you are on — straight from memory, at
    once, with the camera's own numbers. A turned picture arrives
    turned, and its palette, contrast, brightness and gamma arrive as
    the Workshop's own display settings (so they can be undone there).

    The "Log" group, the last group of the panel, holds the running
    commentary; click its title to fold it away.

    Many cameras feel slow? "Quality" (next to Fit) set to Fast.

    "Load camera folder" opens the picked cameras' archive folders.

    "Make a GIF" makes an animated GIF of the tab you are on — the
    marked pictures, or all of them — in time order; on Day by day it
    asks which camera first. The GIF then plays right there, in place
    of the pictures: the picture big, its camera and time, and a
    strip of all the frames with the current one outlined — exactly
    what the file will look like. Under each small frame is only what
    tells it apart: the time when all are from one day, the day when
    each day has one, otherwise the day over the time; the text gets
    smaller to fit rather than being cut off. Under it: back / Play-Pause /
    forward, Frame time (ms), Loop and "Save GIF", which asks where
    to save. Click a frame in the strip to jump to it; click the
    big picture to pause / play. The button now reads "Close
    the GIF"; click it to get the pictures back.

    A picture with nothing on it is never offered. Each camera's own
    TotalPower reading at the picture's moment says whether the camera
    saw a beam; where that reading cannot tell, the picture itself is
    looked at. An empty picture is passed over for the next shot. The
    Shot Finder does the same: when the best shot's picture is empty,
    that camera's row shows the next shot of the band, with its own
    time and values. The same happens when a shot has no picture at
    all: the search goes on through every shot of the band, spread
    over the whole day, until one has a picture. Only when none has,
    the row says so ("image is empty", or "no image for any of the
    N shots in range"). The rows are listed in date order.
    For a camera whose TotalPower cannot tell, the Shot Finder goes by
    the image file size: a frame with a beam is bigger than the frames
    written while the laser is off (about 1 kB more is enough). Among
    the shots that meet the conditions, the biggest image is tried first.
    TotalPower is a PV of each camera in the archiver: it follows how
    much the camera sees in its picture — high with a beam, at its
    background level without one.
    "Check the beam with TotalPower" (above Load data, ticked by
    default) switches the TotalPower reading on or off; off, only the
    file size and the picture itself are looked at — faster, but a
    noisy camera can then pass as lit.

    Widening a search (3 weeks → 5 weeks, same settings) only searches
    the new days; the rest come from memory. A picture already on the
    wall from the same search over the same hours is kept, not
    searched again. Right-click a picture →
    "Search this day again (same settings)" to search that day afresh.
    After a PV Search with a condition, right-click a picture →
    "Search next (this camera)" for the next shot of that day that
    meets the condition and gives that camera a different image (an
    empty image is skipped); the other cameras stay as they are.

    You can also pick a day and an hour and see what was recorded,
    with the shot energy and any machine values you asked for, and
    send anything on to Workshop or the Image Slider.

    "PV Search" is the other way in, and it is where One Moment went.
    Mark as many days as you like in its calendar and plot a machine
    value over them — one day at a time, or all the marked days next
    to each other. Its time axis marks midnight with a dashed line,
    tints weekends light red and has tick marks for hours down to
    minutes, as far as they fit. Then either:

      CLICK the graph — press and let go without moving. That moment
      is picked, and every further click picks ANOTHER one, on this
      day or on any other marked day, so you build the set up as you
      go. Ctrl+Z takes the last one back. You get every picked camera
      at every picked moment.

      DRAG over a stretch. Move the mouse at all while the button is
      down and you get a stretch of time, however narrow it looks.
      Every stretch gets its own picture from every camera, taken
      from the peak of the value inside it. Want more than one? Set
      "Images" on the stretch's row in the table under the graph:
      with 5 the stretch is cut into 5 equal parts and you get the
      picture from the middle of each (on a real shot of the primary
      value), so 5 pictures per camera, evenly spread.

      Zoomed in on the graph (right drag, or the magnifier)? Clicking
      or dragging keeps the zoom; right click zooms back out.

    You can do BOTH at once and both are searched: four clicks and
    four drags give you eight pictures from every camera. While the
    pictures are being looked for, a small "Finding images" window
    counts them (it can be cancelled); it closes when the wall fills. The button
    under the day list says how many there are altogether ("Search 8
    selections"), and on the wall every picture simply wears its own
    number — the numbering runs through moments and stretches alike,
    so no two picks ever share a number.

    The table under the graph lists everything you have picked —
    moments and stretches together, in time order, with their
    numbers — and, on the same row, what each plotted value did
    inside a marked stretch: how many samples, the mean, the spread
    and the two extremes. The ✕ at the end of a row throws that one
    away; Ctrl+Z brings it back. THE NUMBERS DO NOT MOVE when you
    delete one: if you had 1 2 3 4 and throw 3 away, what is left is
    still 1 2 4, so the number you were talking about is still the
    same picture. Press "Renumber" when you want them counted again
    from one.

    Or say it as a number: "the first moment SBW4 was above 13 J"
    gives you that one moment on all the cameras at once, and it
    checks the cameras were actually recording something before it
    answers. It finds the FIRST such moment on EACH picked day, so
    twelve days give up to twelve pictures per camera; days where it
    never happened are listed. It only looks inside the time you set:
    inside the regions you marked on the graph, or, with none marked,
    inside each day's Time window (07:00 to 21:00 unless you changed
    it).

    Or "close to a value": pick "≈" and set the "± %" box under it.
    "SBW4 ≈ 15 ± 1 %" takes the first shot between 14.85 and 15.15 J;
    a day with no shot that close gets its closest shot, and the
    picture's caption says how far off it is.

    The cameras do not have to be picked first — press Search and it
    asks for them, then goes.

  IMAGE SLIDER
    The one used most. Choose a period and one or more cameras, and
    then scrub through the frames with the slider or play them back.
    In live mode it follows the archive as new shots arrive, and a
    new picture appears as soon as the file is finished being
    written rather than about a second later. Every camera in the
    grid does, including the ones whose file happens to land while
    the selected camera's own picture is still being read.
    Any move back in time (slider, mouse wheel, arrow keys, frame
    arrows, a saved timestamp) turns live mode off, and the view stays
    where you put it while the older pictures are read back in.
    The time scale under the slider marks the start of each day with
    the longest line, then hours, 15 minutes, 5 minutes and single
    minutes with ever shorter ones — only the sizes whose marks stand
    clearly apart. Weekends are tinted light red and midnight is a
    dashed line. The same marks are there when only a few frames are
    loaded and each frame has its own tick.

    LAYOUT TABS
    The row of small tabs at the top of the Image Slider holds several
    set-ups at once — "Ghost tile" in one, "Laser running" in another —
    each with its own cameras, arrangement, time window and live mode.
    "+" adds a tab (named Panel 1, Panel 2, …), × closes one,
    double-click a tab's name to rename it. Right-click a tab for
    more: Duplicate (a copy with the same cameras and time window),
    Rename, Move left / right, Close, Close other tabs. The tab you
    are on is light blue with a thick blue rim.

    Only the tab you are looking at does any work. The others sleep:
    nothing is read from the share, nothing is drawn, no machine values
    are fetched. Click back and it carries on where you left it, with
    nothing reloaded — a live tab jumps straight to the newest pictures
    that arrived while it slept, a recorded one is still on the same
    picture. Going to another of the five main tabs puts the Image
    Slider to sleep the same way.

    The tabs are remembered when Image Tools closes: names, cameras,
    arrangement and time window. A live tab comes back live, on the
    current hour. A recorded one comes back on the same period and the
    same picture.

    Anything sent here from the Image Finder, the Shot Finder or the
    Workshop opens in a NEW tab, so the set-ups you already have are
    not touched.

    The ◀ ▶ arrows move one image per click; hold one down and it
    speeds up — two images a second, then three, four, five, eight
    after five seconds and ten after eight. With several cameras, the
    master camera is the one the others follow — move any other
    camera's slider and it stays on the moment you left it.

    Keys (when no text box has the keyboard): Space play / pause,
    Home / End first / last frame, PgUp / PgDn 10 frames, A / B Set
    From / Set To, Ctrl+Z undoes the last change to the marks on the
    picture. The Speed box has, besides the % speeds, fixed 1 / 2 / 5 /
    10 / 30 fr/s. Play speed,
    label size, the last cameras and the window's place are remembered.
    PLAYBACK FIRST PREPARES small pictures of the frames it will show
    (a bar under the Play buttons: "Preparing playback 130 / 400
    images"; Stop cancels) and then plays them from memory at the speed
    asked for, by the clock: if the computer cannot draw every frame in
    time it skips frames instead of slowing down. A range too long to
    hold in memory plays every few images (the status line says so).
    While playing, the Auto values are held, so the picture does not
    flicker; they are worked out again when you stop.

    THE AUTO BOXES (Contrast, Brightness, Gamma) each set their own
    slider, alone or together. Auto contrast: the brightest part of the
    beam goes to white, the black level stays. Auto brightness: moves
    the beam towards mid-grey without lifting the background above
    near-black (on an already bright frame it darkens). Auto gamma:
    bends the scale so the beam itself sits at mid-grey — judged on the
    beam, not on the dark background around it. Contrast + Brightness
    together: full stretch, darkest to black and brightest to white.
    A red "Incomplete — share error" in the status line means some
    archive folders could not be read, so frames may be missing.
    Saving a range can be stopped; what was written stays.

    Every setting — brightness, contrast, palette, zoom — applies to
    the cameras that were SELECTED WHEN YOU MOVED THE CONTROL, or to
    all of them if none is selected. Picking a camera afterwards
    never copies anything onto it.

    A panel of machine values sits beside the picture. When you look
    back into the archive it shows the values belonging to the frame
    you are looking at, matched to that frame exactly.

    IN LIVE MODE THE VALUES ARE NOT MATCHED TO THE PICTURE. Following
    the newest frame, the panel shows the newest value the archive
    holds, refreshed about once a second — it may belong to a shot a
    second or two earlier or later than the picture on screen. (The
    camera stores about three frames a second and the archive answers
    in one to several seconds, so frame-by-frame matching could never
    keep up.) Step back a frame, move the slider or turn Live mode off,
    and every value is matched to its own frame exactly again. A
    picture saved with its values always gets that frame's own values.
    In live mode a red dot means the archive has not answered for
    20 s (hover it to see since when).

    Every row of the panel over the picture starts with a dot, left of
    the PV name — the PVs' heartbeat:
      blinking green = the PV is being read (also while a new value is
                       on its way),
      red            = the PV cannot be read (error, unknown PV, or no
                       answer for 15 s),
      grey           = no value: nothing archived near this frame,
      orange         = the number belongs to an earlier shot than the
                       picture.
    The PV table shows the same dot (without blinking). The archive
    writes a value only when it CHANGES, so a frame with nothing written
    near it reads the last value written before it, with a green dot —
    that is its value. Hover the value in the PV table for the details
    (how much earlier, and why).

    LIMITS AND TRIPS — LIVE MODE ONLY
    Any of those values can be given a limit. Open "Select PV
    channels" and fill in Min, Max or both next to the value — a
    back reflection you want kept under 0.3, say. An empty box means
    that value is not watched.

    This watches the shots as they come in. It is NOT a search of the
    archive: picking a whole day and scrubbing through it will not
    tell you whether the back reflection was ever over 0.3 that day,
    and nothing flashes or gets recorded while you are browsing.
    Only frames you actually look at are ever read, so there would be
    nothing to search anyway.

    When a value goes past its limit it flashes red over the picture,
    and a line appears at the top of the Info panel saying WHEN it
    happened: "14:32:07  Back reflection 0.42 J — above 0.30". The
    flashing stops by itself as soon as the next shot comes in, so it
    never sits there shouting about a moment that has passed. The
    line stays.

    Press "See" next to that line and the picture goes back to that
    shot: every camera at that moment, and the machine values read
    again for it. Live mode switches off so it stays on screen — and
    because the watching is live-mode only, nothing flashes once you
    are there; the line itself says which value it was and what it
    read. "Clear trips" empties the list.

    Leaving live mode stops the flashing straight away. The lines
    stay: they are the record of what happened while it was live, and
    going back to look at one is exactly what takes you out of live
    mode.

    A camera that stops delivering — an image that cannot be read, a
    folder that cannot be listed — leaves the same kind of line, so a
    gap in the record can be gone back to as well. It is one line per
    problem, not one per shot, with a count on it if it went on.

    "Overlay settings" chooses what the warning looks like: just the
    value flashing, or the whole panel flashing red after it. The
    panel flash keeps going until you have looked at every trip or
    pressed "Clear trips", so nothing can pass unnoticed while you
    are looking away.

    The same window sets how the panel of values over the picture
    looks: its font, its colours, and how big the panel itself is.
    "Panel size" is in pixels and reads "auto" at 0, which is the
    panel exactly as big as its values; type a width or a height and
    it stays that size whatever the numbers do. All of it is
    remembered for the next time.

    SHOT COUNTER. The last row of the PV table counts shots in live
    mode, and the panel over the picture shows it too. Each shot counts
    once, when the camera on screen, another open camera at the same
    rate, or a laser energy reading saw it — so a picture missing from
    the archive does not make it skip a shot. In low power, when the
    energy meters show no pulse, the open cameras' pictures are counted
    instead. Changing the camera keeps
    the number; it only goes up with a new shot. After X seconds
    without a shot the count starts again from zero — the old number
    stays on screen until the next shot, which reads 1. Double-click
    the row to set X (10 s to start with).

    The PV panel always stays above the cameras, also in focus view
    (F11) and watcher view (Ctrl+F11). In focus view every camera
    window is cut to its picture, so no grey band is left around it;
    the picture keeps its size.

    The thin grey strip with the arrow, just right of the left panel,
    hides the panel to give the cameras its room; click it again to
    bring the panel back. The program remembers which way you left it.

    Picking a new Time window for the same cameras keeps every camera
    where it was on screen.

    Double-click one camera to see just that camera over the whole
    monitor (black around it, still live). Esc or another double-click
    puts it back.

    The eye at the top of the PV table's eye column hides every PV on
    the picture with one click; the next click brings back the ones
    that were shown. Double-click it to show them all.

    With several cameras open, the program sizes their windows so
    that even the smallest picture comes out as large as the screen
    allows, and then, among the arrangements that are as good as that,
    picks the one showing the most picture altogether. Any room left
    over is an even grey margin around the picture.

    Press "Camera" and you see that arrangement straight away, under
    the list of picked cameras, in a Layout picture that is a true
    scale model of the camera area: each window and each picture has
    the proportions it will really have, name bar included. Each
    camera's name is written across its own picture, always at a size
    you can read.

    You can also say how important each camera is. Click a camera in
    the Layout picture and five buttons come alive above it —
    Smallest, Small, Medium, Large, Largest. A Largest camera is asked
    for sixteen times the picture area of a Smallest one, and the
    program then arranges them that way while still filling the whole
    area. The choice is written under the camera's name so you can read
    it without clicking, and it is remembered for that camera from then
    on, in every set you open it in. New cameras start at Medium.

    Wide differences cost empty space: a small camera gets a small
    window and its picture cannot fill a window of another shape, so
    grey room is left around it. Out of all the arrangements that come
    out at the sizes you asked for, the program picks the one showing
    the most picture.
    With more than twelve cameras open the sizes are ignored
    altogether and every camera is treated the same.

    "Prefer" above the Layout picture decides what comes first:
      List order — the cameras go in rows, left to right and top to
                   bottom, in the order of the "Selected cameras" list.
      Coverage   — the cameras go wherever they show the most picture,
                   so cameras of different shapes may come out shuffled.
    The choice is remembered for every camera set.

    A camera's name bar sits directly on top of its picture; bar and
    picture are centred in the window together.
    After a fast drag of the slider, a camera that is not showing the
    exact picture the slider points at asks for it again by itself
    (after 1.5 s, then less and less often), so no stretch stays empty.

    To arrange them yourself, drag a camera by its name bar to move it
    and by its border to resize it — in the Layout picture, or on the
    live pictures while they keep playing. Right-click a name bar and
    choose "Auto-arrange cameras", or press "Auto-arrange" in the
    Layout picture, to hand the arrangement back to the program.

    Your arrangement can be saved: open "Camera", type a name and
    press Save next to the list of saved sets. The preset then holds
    the cameras, where each one sits AND how big each one is set to
    be, so it comes back exactly as you left it.

    MARKS ON THE PICTURE. Switch on Draw for a cross, a circle or a
    box and draw as many of them as you need — every click adds
    another one. Click a mark to pick it out and press Delete to take
    it away; Ctrl+click makes a new mark on top of one that is already
    there instead of picking that one up. You only ever click the
    shape you have switched on, so the others are never in the way.
    With several cameras marked, every mark lands on all of them at
    the same place in each picture, and Delete takes it off all of
    them. With no camera marked, nothing appears until you click a
    picture, and the mark then goes on that one camera only, where
    you clicked.

    A picked mark has a round knob with a turning arrow above it:
    drag the knob to turn the mark (hold Shift for steps of 15°).
    "Overlay settings" has a section for crosses, circles and squares.
    "Apply to" at the top of each says what the settings below are
    for: all of them on all cameras, the selected cameras only, or
    one mark by its number ("Cross 2") — colour, thickness, size,
    width and height (in picture pixels) and angle. There are no upper
    limits. "All marks angle" turns every mark at once. Each shape can also have an
    outline: a thin rim (black unless you choose otherwise) along
    both sides of the line, so it stays visible on a bright beam
    and on a dark background alike. The look is remembered.

    Reference frames: the camera program draws reference marks on its
    screen — rectangles, circles, crosses, white or coloured (yellow,
    green, …) — that are not part of the stored picture, so the program
    draws them back on. Right-click a camera's picture and press
    "Reference frames" in the Image settings window (or right-click the
    name bar -> "Reference frames"): tick which marks to show, "Add by hand", or
    "Read from camera window" to copy the marks from the camera
    program open on THIS computer (if it is not open here, you are
    told so and nothing is added). The read shows every mark it found,
    numbered, each with a tick box — untick any that is not a mark and
    press "Add the ticked marks"; each keeps its shape and colour.
    Every new mark is added as a new row — nothing is overwritten;
    rename and delete are there too. "Shape" (Rectangle / Circle /
    Cross) can be changed for any mark; a cross also has "Centre X /
    Centre Y", where its two arms meet. Each read also keeps the
    photographed camera window (the last 20) in
    %APPDATA%\ELI_ImageTools\ref_reads, to check a read afterwards.
    Text written on the camera picture (camera name, time, read-outs)
    is not taken for a mark, even a large "O" or "+".

    Own camera name: right-click the camera's name bar -> "Rename
    camera", or use the "Camera name" box at the top of the Reference
    frames window. The name bar then shows your
    name; hover over it to see the camera's folder name. Leave the box
    empty to go back to the folder name. The names are kept for THIS
    station on the scratch share (Software\Image Tools\shared\
    <computer name>), and on this computer while the share cannot be
    reached.
    PCW3_NF keeps its measured square as "Measured by hand". The
    diodes have their measuring grid behind the same button
    ("Reference grid"), and right-click-drag still zooms everywhere.

    Image settings window: a plain right-click on a picture opens a
    small window with the picture settings — Con / Bri / Gam, Rot,
    Palette, Subtraction, Cross / Circle / Square, Reset zoom, Reset
    all — so they can be changed without leaving full screen. They are
    the same controls as in the left panel; a change shows at once in
    both and on the pictures. Move the window anywhere; it stays on top
    and reopens where you left it. × or Esc closes it. With no camera
    selected it changes the camera you right-clicked (selected while
    the window is open); with cameras selected it changes the selected
    ones. The title bar says which. A MIDDLE click puts the camera you
    clicked back to the whole frame, that one camera only. The marks
    belong to the picture, not to the screen: zoom in and they stay
    on the same spot of the beam, growing with it, and keep their
    shape (a circle stays round); zoom out and they are back exactly
    as drawn.

    THE COUNTER at the top of INFO. With one camera: the frame on
    screen / frames loaded. With several: "12 / 340 merged · 1020 in
    total" — the shot on screen / shots (frames of the cameras taken
    at the same moment count as ONE shot, even when the cameras stamp
    it up to a second or two apart), then every frame of every camera.

    Units typed as mm^2 or cm^-1 are shown as mm² and cm⁻¹
    everywhere; the Unit box keeps what you typed.

    SAVING. "Save Image" writes the frame on screen. When something
    is burned in — the marks, or the PV values with "Save with
    overlay" ticked — you get TWO files: the untouched original and
    <name>_annotated.png beside it. With several cameras, "Save
    Layout" writes all of them into ONE picture, looking as on the
    screen: the tiles with their frames, camera names, times and
    marks. Tick "PV overlay" next to it to include the PV values
    panel. After every save the message has "Open" next to "OK";
    when several files were saved, pick the one to open from the
    list above the buttons ("Open folder" shows the folder).
    With Set From and Set To both set, "➤ Workshop" sends every frame
    between them, and says how many on the button. Without them it
    sends the frame on screen of each selected camera (every camera
    when none is selected).
    "Rot:" under Gamma turns the picture (slider, or 90° / 180° /
    270°); the camera's frame stays, so at 45° the corners are cut
    off. Tick "Whole" (right of the Rot slider) and the turned
    picture is shrunk so all of it stays in the frame — nothing cut
    off at any angle. Saved and sent images are turned the same way.
    "Reset all" (right of "Label size") puts the selected cameras back
    to the raw image: Default palette, contrast / brightness / gamma
    neutral with Auto off, no rotation, no zoom, no reference, no
    marks. With no camera selected it asks first and then resets every
    camera, and also switches Subtraction off (Diff threshold and
    Offset back to 0).
    With Subtraction on, "➤ Workshop" sends the DIFFERENCE, as on the
    screen: the name ends in "− ref" and the numbers are how far each
    pixel is from the reference, in the camera's own counts. Offset is
    left out (it only helps the eye) and the Workshop sets the colours.
    With several cameras and Subtraction on, a From–To stretch is sent
    one camera at a time — select the camera first.

    POINTING ANALYSIS measures where the beam centre is on every frame
    and plots how far it is from the MEDIAN of all shots, which sits
    at 0, 0. Frames with no beam on them (only the background, or a
    faint glow) are left out. Deleting points moves the median (Undo
    puts it back). The status line says how many were left out and how
    many were saturated. A progress bar shows how far the run has got
    (its tooltip counts the frames analysed so far).
    "Leave out frames with no beam" (off by default) checks every frame
    for a beam first, the way the Image Finder does: TotalPower, then
    the file size, then the pixels. Frames with NO beam go and the rest
    is joined; weak beams stay. It costs extra time (one archiver
    reading per frame); the status line says how many were left out.
    Choose px (sensor pixels), mm or µrad (angle at the experiment,
    Y up) under "Unit". The "Optics" button opens a window where each
    camera is set as Far field or Near field, with Pixel, M and f.
    Far field (the chip sits in the focus of a lens, like the C310):
    mm = px · pixel is the shift ON THE CHIP, and θ = x · M / f the
    angle. Near field (the chip sees an image of the beam): mm = px ·
    pixel / M is the real shift at the experiment; µrad is greyed out.
    Set per camera and remembered (a new camera starts at the C310
    values: far field, 4.5 µm, 1/66, 300 mm = 0.0045 mm and 0.227 µrad
    per pixel; "C310 defaults" puts them back). "Method" picks Peak
    core (this program's own: only the spot above Thr % of its peak
    is weighed, zero = the median shot) or Full-frame centroid — the
    MATLAB script exactly (whole frame, pixels above Thr counts at their
    full value, zero = the mean shot; same numbers as the script's file
    on the C310 run of 3 Sep 2026). "View" picks X–Y by time (with a
    time colour bar), X-Y drift (the X and Y deviation against the shot
    number, each graph with its shot axis, pale = every shot, dark
    line = the trend, a running median that shows a slow drift through
    the shot-to-shot noise; drag the round knob of the shot slider
    between them to walk through the shots — the frame opens and both
    points are ringed; a black line on the slider marks a pause in the
    shooting) or 3D (X, Y and shot number; drag to turn).
    Time is coloured as a rainbow, dark blue (first) to dark red
    (last) — also on the shot slider of X-Y drift: its colour is the
    time of each shot, not its energy. The colour bar beside the beam
    path, X–Y by time and 3D shows real times at round clock times —
    14:00, 14:15, 14:30 — with a longer mark on every full hour (the
    day too over several days); drag the round knob on it to walk
    through the shots — the exact time is
    shown beside it and the frame opens. Every switch redraws without
    measuring again. Click a point — on the cloud or on the beam path
    — to open that frame; the frame on screen is ringed in red. The
    wheel zooms either plot,
    double-click shows all of it again. "Close graph" only hides the
    graph — "Open graph" brings it back as you left it — until you
    open other cameras.

    SPATIAL CONTRAST has two cut-offs. "Dark cutoff" in the side panel
    cuts DARK pixels from below (at or below it = background); "Auto"
    sets it from the picture. Bright pixels (hot or saturated spots)
    are taken out in "✏ Exclude": "⚡ Hide bright pixels" marks every
    pixel at or above the "Bright cutoff" (% of the camera's own range)
    and adds them to what you painted. Reopening Exclude shows what is
    already excluded on that frame.

    The square "Cal" button finds the beam's rectangle on the frame on
    screen (on the camera's raw numbers, not the coloured picture) and
    replaces the previous Cal box instead of adding another. A frame
    with no beam gets no box — the status line says why.

  SHOT FINDER
    Give a value and a tolerance — an energy, a waveplate angle —
    and it finds every shot in a date range that matches, across
    several conditions at once. The results can be opened, previewed
    or sent on to the Image Finder, the Image Slider or Workshop.
    The "Acts on:" line at the top of SAVE & SEND says what the send
    buttons and Save work with: the ranges picked in the open day
    window, or else the selected day rows (every day when none is
    selected).

    RANGES: open a day (double-click it) and drag with the left mouse
    button over its curve — each drag adds a numbered, shaded range
    (a plain click still shows the nearest shot). "From here" /
    "To here", "Whole day" and "This shot" under the curve make ranges
    too. The ranges add up, also over several days, and the RANGES
    table lists them with their shots, PV mean / min / max and
    "Images": All, Best, Spread n or Every n. Undo (Ctrl+Z), Renumber,
    Clear all. "➤ Workshop (47)" then sends exactly those images. From
    the day table "➤ Workshop" opens a window: the selected days or
    every day, and the best shot of each day or every shot in range.
    A histogram bar's list has its own "➤ Workshop" — every shot of
    the bar, or the rows picked there.

    "💾 Save images" opens a Save window like the Image Finder's: how
    many images of each range, "As on screen" or "Original files",
    one file each / per range / all in one, PNG, JPEG, PDF or a GIF
    per range — with a live preview and Copy to clipboard.

    IMAGE / DISPLAY has a "Rot:" row like the Image Slider (angle,
    Whole, 90° / 180° / 270°); each camera keeps its own angle.

    "Stop" beside the search bar ends a search and keeps the rows
    found so far. Right-click the results for Copy / Save as CSV
    (Ctrl+C copies too) and for "Pin for compare": pinned shots are
    set side by side in a Compare panel under the results. The save
    folder, time window, rotations and Save choices are remembered (the cameras are
    not — every start begins with none picked); answers for
    past days are kept on this computer so a repeat search is quick
    ("Clear archiver cache" empties that).

    Two buttons say what is searched: "Time window" for the days and
    hours and "Cameras" for the cameras. Both pickers are the ones
    the Image Slider uses — one calendar with the times to the
    minute, and the camera list with its saved sets — so the days
    need not follow one another, and a set of cameras saved in one
    tab is offered in the other. The times open on 07:00 to 21:00,
    the shift rather than the whole calendar day.

    Under "PVs" one button, "Configure PVs", opens the same picker
    the Image Slider uses, so a PV you add or rename in one tab is
    the same PV in the other. Every PV whose eye is open gets a row in
    the table under the button — tick · Condition · Values · ✕ · PV:
    tick the row to search by it, pick in "Condition" how the band is
    given, and type its numbers under "Values"; leave it unticked to
    only see its value in the results. The box offers:
      ± value    a target and a tolerance around it
      ± %        a target and a percentage of it
      ↔ Range    from one value to another, both ends included
      ≥ above    this value or more
      ≤ below    this value or less
    Every condition is one line, also a range with a long channel
    name. The PV name comes last and is always shown whole; when the
    table is wider than the panel it scrolls sideways (the scroll bar
    under it), and the controls of every row stay in view. A box turns
    amber when its band lets almost everything through, or when
    "from" is above "to". The number boxes are as wide as the value in
    them and grow when you type a longer one. The mouse wheel changes
    a box only after you have clicked it and while the pointer is on
    it; otherwise the wheel scrolls the panel.

    Tick "Shot histogram" under the picture to see how many of the
    found shots of the picked day came at which value of the first
    searched PV. "bar width" sets one bar to 0.05, 0.1, 0.2, 0.5 or 1
    (in the unit of the PV); the dashed lines are the ends of the band.
    Each bar has its shot count written on it. Tick "Log scale" when
    one bar is in the thousands and others hold a shot or two: the
    shot axis then goes 1, 10, 100, 1000 and a one-shot bar stays
    visible (an empty bar still shows nothing). The
    list beside it always counts per whole unit - "10 J" counts the
    shots from 9.5 up to (not including) 10.5 J - and ends with the
    total. Select several days and their shots are counted together.
    Point at a bar and it turns orange, with its range and number of
    shots written above the graph. Click it and a small window lists
    those shots (day, time, value); click a shot there - or walk the
    list with the arrow keys - and only its image appears in the
    preview on the right; the day's shot list does not open.

    In the day's shot list (double-click a day row) the curve zooms
    with the right mouse button, as in CSS Logger: drag across a
    stretch of time to look closer, click without moving to step
    back out. The left button still picks a shot. A toolbar button
    that is switched on (Pan, Zoom) has a light-blue background. Its
    time axis has the same marks as everywhere in Image Tools: a
    dashed line at midnight, weekends light red, and tick marks for
    hours, 15, 5 and single minutes as far as they fit the zoom.

    Then two buttons: "Load data" reads only the numbers and says
    how many shots fall inside the band - no pictures, so it is
    quick even over a month - and "Load images" fetches the picture
    of every day as well. Pressing "Load data" first costs nothing:
    "Load images" then only looks for the pictures, the rows already
    on screen stay where they are, and the "Image" column beside the
    date fills in - a green tick where the picture is there, a red
    cross where it is not, a grey dash where nobody has looked yet.

    A day where nothing fell inside the tolerance is skipped: no
    picture is looked for on it. Those days used to be the slowest
    of the whole search, and the table had already said there was
    nothing there. The row stays in the list, yellow, and says
    "image not searched" instead of pretending a picture was
    looked for and not found. Widen the band to search them.

    The "Folder" column shows the whole path of the picture's
    folder on one line. When the window is too narrow for it, the
    table scrolls sideways instead of cutting the path.

    Every column fits its text on its own. Drag the edge of a
    column in the heading to make it narrower or wider; it then
    keeps that width, and text that no longer fits is shortened
    with "…". Double-click the edge to let it fit its text again.
    The same works in the list of shots of one day.

    Double-click a day in the results and a window opens with every
    matching shot of that day, and a graph beside it showing the
    searched value over the whole day and where in it the shot you
    are looking at sits. The graph gets the bigger half of the
    window, and its curve holds each value until the next one
    arrives, the way CS Studio draws it. The window holds nothing
    else - the picture stays in the picture area of the main window -
    and it can be moved aside or made big. Switching to another
    camera's tab keeps that place.

    The last column of that list is the time the picture itself
    carries, and it fills in by itself as the window opens. Double-
    click a row to open the folder with that frame selected.

    While a search runs, the bar under the two buttons says how far
    it has got and the line under it what is being read right now, so
    one slow day no longer looks like a program that has stopped.
    How long is left is measured - the archiver read and the picture
    hunt are timed separately and added up - and each search
    remembers the two speeds for the next one.
    Changing the picked days shows the same bar while the cameras of
    those days are being looked up.

  WORKSHOP
    One image at a time, properly. Zoom and pan, non-destructive
    brightness / contrast / gamma / palette, a histogram, drawing
    tools (freehand, lines, arrows, boxes, ellipses, polygons,
    text), a ruler and an angle tool with a real scale, measuring
    regions with a results table, profiles across the beam with
    width and fit, beam size and roundness, filters, rotation and
    cropping, image arithmetic, and export as picture, data file or
    animation.

    THE RULE THAT MATTERS: everything in the Display group only
    changes how the picture LOOKS, never the picture itself. Only
    Change picture, Subtract / Difference and the Crop tool change
    it, and every one of those can be undone. Saving always writes a
    NEW file — the file the image came from is never overwritten.

    The side panel: "Images" and "Display" are always at the top,
    because every job uses them. Under them are six task buttons —
    Measure, Beam, Change, Combine, Collage, Save — and the page of the
    one you pressed; one page at a time, so there is no long list to
    scroll through. The page you used last opens next time. Point at a
    task button and it says what its page is for. Buttons are greyed
    out when there is no image for them, or while a slow job is
    running.

      Measure   numbers from a region or the whole picture, and the
                pixel size (Scale)
      Beam      spot size and shape, and the Spatial Contrast
      Change    filters, turning, mirroring, resizing, binning
      Combine   the reference image, Subtract / Difference, and new
                images made from several open ones
      Collage   which images, Up / Down, layout, names, PV values
      Save      picture files, animation, session

    The tool row over the picture is grouped the same way, with a small
    caption over each group: VIEW, DRAW, MEASURE, EDIT.

    PIXEL SIZE PER CAMERA. Every camera has its own optics — near or
    far field, pixel, M and f — the same numbers as "Optics" in the
    Image Slider's Pointing analysis (one table for both: typed once,
    used in both places). A frame from a camera whose optics are set
    arrives with that camera's size: near field = pixel ÷ M, the size
    at the experiment; far field = the pixel on the chip, and the
    Scale line also gives the angle in µrad. The Scale line says where
    the number comes from ("C03-039-PAM10NF optics: near field, 4.4 µm
    ÷ 1/66", "measured with a ruler", "typed by hand"). "Optics" in
    Measure / Scale opens the active image's camera; an edit there
    re-scales every open image of that camera at once (one Undo each).
    A size measured with a ruler is never overwritten. A camera with
    no optics set, or an image from the computer, keeps the size typed
    in "One pixel is". "Camera" goes back to the camera's optics.

    The Images table names archive frames by camera and time
    ("PAM10_NF  14:23:05.834"). Which images go into the collage, which
    are combined and which one is the reference is chosen where that
    job is: "Pick collage images" in Collage, "Pick reference" and
    "Pick images to combine" in Reference and combine. Each opens the
    same window showing every image side by side, and you pick with
    click, Ctrl+click, Shift+click or a dragged box, with Select all,
    Deselect all, Invert and Undo. Nothing is picked when images
    arrive.

    COLLAGE holds everything of the collage: which images, Up / Down
    (the order of the tiles), Columns, Tiles, Gap, Background, Name on
    tile, Name position, the PV values under the tiles and "Collage as
    a new image".

    The tiles start on the grid. To place them yourself, drag a tile
    on the collage to move it, or its edge or corner to make it bigger
    or smaller — the picture keeps its shape, nothing is stretched.
    Edges catch on the other tiles' edges and on the middle and edges
    of the sheet, with a yellow guide line; shake the mouse while
    dragging to move on without that. "Collage as a new image" and the
    saved collage are exactly what is on screen. "Auto-arrange", or
    changing Columns, Tiles or Gap, puts the grid back. Save session
    keeps the arrangement. Ctrl+drag or the middle button still moves
    the view.

    Ten images from the Image Finder on one sheet: the Image Finder's
    own "Save" already makes sheets (layout, images per row, PV values,
    PNG or PDF). The Workshop collage is for when you want to place
    them yourself, or draw on the result.

    COMBINE INTO A NEW IMAGE uses the images picked for Combine — the
    line above the button says which ones. Average of several shots
    lowers the noise, Maximum shows everywhere the beam has been.
    "Average minus Ref" averages them and takes the reference image
    away.

    "Original", alone at the right end of the zoom row, goes back to
    the image as it arrived — its pixels, pixel size and full scale —
    and erases everything drawn on it. Undo brings it all back.

    Remembered for next time: the drawing colour, line, brush and
    text size, Fill, "Keep several regions", Background %, the Spatial
    contrast settings, the Combine way and the animation settings.
    Changing Background % re-measures an open Beam window at once.

    Slow work — a median filter, a combine, many images coming in —
    runs in the background with a progress bar and a Stop button at
    the bottom; the window keeps working meanwhile.

    "Save with overlay" in the Save group, and in the right-click
    menu on the picture, decides whether everything you drew goes
    into the file with it — text, lines, strokes, regions, the scale
    bar and the numbers the measuring tools wrote themselves. Untick
    it and only the picture is written.


ABOUT BRIGHTNESS — THE ONE THING WORTH READING

  The stored images are 16-bit, but the archive does NOT store them
  on a fixed scale. It multiplies the sensor counts by a factor
  taken from each frame's OWN brightest pixel. So dividing a stored
  value by the maximum gives a number that changes from frame to
  frame even when the camera saw exactly the same thing — and a
  camera sitting near the boundary flickered between dark orange and
  green every few seconds at unchanged shot energy.

  So the program does not do that. It works out the real sensor
  counts and shows every frame of a camera against the largest range
  that camera has ever needed, learned and remembered. Two frames of
  the same camera are then directly comparable, and so are two
  cameras. A frame that reads as a few percent of full scale is a
  weak frame, not a broken display.


GENERAL

  - The images come from one network path, the same one from the lab
    and from the office. Nothing to choose: the Shot Finder used to
    show a Lab / Office switch whose two entries were the same path.
  - Everything slow runs in the background. The red "Stop All"
    button in the status bar stops all of it.
  - A very busy day holds more samples than the archive will answer
    for in one request. The program notices and asks for the day in
    halves until each piece fits — slower, never incomplete.
  - Supported formats: PNG, TIFF, JPG, BMP.

-----------------------------------------------------------------
