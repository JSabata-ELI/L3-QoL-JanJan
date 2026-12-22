Diagnostic — Short information
Created by Jan Moucka, ELI Laser

Bugs / suggestions: jan.moucka@eli-laser.eu
-----------------------------------------------------------------
Detailed version: ReadMe_Diagnostic_Full.txt  ("Details" button)
-----------------------------------------------------------------

WHAT IT DOES

  Watches the machine values that matter, shows them as a table and
  a graph, compares them against limits, and tells somebody when one
  goes wrong — by Teams message, e-mail or Webex chat. You can also
  ask it questions from the Webex chat and it answers with numbers
  and graphs.

  The PV Monitor tab is the whole program; the Trips tab lists every
  time a value left OK (with filters, statistics per PV, a chart per
  day and CSV export); the Log tab shows its run log.

  How often a warning is repeated while it lasts: every hour by
  default; each PV can have its own ("Repeat message" in Edit PV —
  e.g. once a day, once a week, never). The "back to OK" message is
  sent as before.


THE IMPORTANT DISTINCTION: READING VERSUS ALERTING

  Values are read from the moment the program opens, always. The
  table, the values, the times and the graph are live whether or not
  anything is armed.

  "Start monitoring" arms only the alerting: comparing against
  limits, sending messages, and the watchdog. While it is off, the
  state cell still shows the real severity but is painted dark red
  with a pause mark, and the status bar says "stopped (reading
  only)". The number is true; nobody is watching it.


HOW IT DECIDES SOMETHING IS WRONG

  Plain limits — a warning level and an alarm level, high and low.
  No dead bands and no hysteresis, deliberately. Instead:

    a reading must break the limit several times in a row before it
      counts (so one bad sample is not an alarm),
    it must stay broken for a settling period,
    while it stays broken you get reminders, and the reminders come
      faster or slower depending on which way the value is heading.

  Recovery is announced too.


DIFFERENT LIMITS FOR DIFFERENT OPERATION

  A value can be perfectly fine at one shot rate and badly wrong at
  another, so a PV may carry several sets of limits with a rule
  saying when each applies — "high power on and 0.2 Hz", "high power
  on and 3.3 Hz". The set in force is picked automatically from the
  values of the PVs the rule names; the "Depends on" column shows
  which one won and lets you pin one by hand. A PV that is written
  only when it changes (high power key, chiller pump on/off) counts
  with its last value until a new one arrives.

  The limits window refuses four limits that are out of order — a
  warning above its alarm could never fire.

  The moment such a rule changes hands, the value is still where the
  old limits left it. A chiller switched on in the morning is the
  plainest case: its water is at 20 degrees, the limits that apply
  while it runs ask for eleven and a half, and it takes ten minutes
  of perfectly correct cooling to get there. So after every change
  of the limits in force, alerting for that PV is held for "Hold
  after a rule change (min)" in Settings — 20 minutes by default.
  The State cell keeps telling the truth about where the value sits,
  and the "Alarm status" cell says "new limits → HH:MM" so it is
  clear why nothing is being raised.

  It is a delay, not an amnesty: a value that is still outside the
  new band when the wait is over alerts then, in the ordinary way.

  There are four other kinds of fault it can find:

    no data at all      every value stops answering — one message
                        when it happens, one when it comes back.
    bad data            a reading outside the range that sensor
                        could physically produce. Shown differently
                        from missing data, because it means the
                        sensor is wrong rather than absent.
                        The limits are in Settings: one for
                        pressures, one for everything else.
    not updating        the archive answers, but has no newer
                        reading to give — the number on screen is
                        hours old. This one is worth understanding —
                        see below.
    not refreshed       this program itself stopped reading. Nothing
                        on screen is wrong, it is simply old — see
                        below.


"NOT UPDATING"

  The quietest way a value can fail: it still looks reasonable, it
  still sits inside its limits, and it is hours old. Nothing else
  notices.

  So each reading is also asked one question: is a NEW reading
  arriving? The answer is the timestamp of the newest stored sample.
  While new samples keep landing, the value is live — whatever
  number it carries.

  A number that simply does not move is NOT a fault. The check used
  to treat it as one, and it was wrong: the chillers are regulated so
  well that they report the very same tenth of a degree for two hours
  at a time, with a fresh reading every second, and the program was
  announcing a healthy chiller as "not updating" and then announcing
  its "recovery" once the tenth drifted. That half of the check is
  gone.

  A value that really is not being refreshed is shown as "not
  updating" on a dark teal background, and that outranks warning and
  alarm, because a limit verdict on an old reading means nothing.
  PVs that are archived only now and then on purpose can be excused
  individually.


"RISING FAST" — THE CHILLER EARLY WARNING

  The limits are set where the laser is in real trouble, and the
  limit alerts wait several minutes before they speak. For a chiller
  that has lost its cooling that is far too late: on 4 Nov 2026 the
  DA3 chiller left its 11.6 °C set point at about 12:25 and climbed
  about 1.4 °C every 5 minutes, and the first message came at 25 °C,
  almost an hour later. On a normal day it drifts about 0.02 °C in
  5 minutes.

  So each chiller is also compared with its own set point (TempSP).
  One message goes out at once when the temperature is:

    1 °C or more above the set point, AND
    has risen 0.3 °C or more in the last 5 minutes.

  On the 4 Nov readings that message comes at about 12:29, at
  12.7 °C. When the climb is over (5 minutes without a fast rise),
  one short "Rise stopped" message follows. Nothing repeats.

  It stays silent:
    - for a fall, however fast — only a rise means lost cooling;
    - when the set point is changed — the temperature then moves
      TOWARD the set point, never above it;
    - for the evening shutdown — it always starts with the set point
      at 15 °C, and while the set point is at 15 °C (or higher) this
      warning says nothing;
    - for the morning switch-on — the temperature falls, overshoots,
      bounces back up and settles. Nothing is said while the
      temperature is still lower than it was in the last 15 minutes,
      nor for 6 minutes after the set point is changed.

  Which PV holds the set point is "Set point PV" in Edit PV (the six
  chillers have their TempSP filled in; empty = off). The three
  numbers and the on/off switch are in Settings.


"NOT REFRESHED"

  The one above is about a value being dead. This one is about the
  program being stuck: a reading that goes out and never comes back
  leaves everything on screen exactly as it was, and nothing about a
  screen full of last-known values says they are last-known. Asked
  from a phone, it would happily keep answering "ok" for hours.

  So the program watches its own pulse. If nothing has been read for
  longer than "Mark as not refreshed after (min)" in Settings (3.5
  minutes by default, and never less than the time the program needs
  to give up on a stuck reading and try a fresh one) — then:

    the status bar leads with NOT REFRESHED and the time of the last
      reading that worked,
    a red band appears above the graph, because a curve that simply
      stops looks exactly like a steady value,
    every State cell reads "not refreshed" instead of "ok", and
    every answer the bot gives until it clears opens with one short
      line saying the values are old and when they were last read.

  For the first half hour nothing is sent to the chat room about it.
  Almost every stall the program can see is one it cures by itself
  seconds later, so announcing those — and the "recovered" message a
  breath behind — only ever woke somebody for nothing. The marking is
  the point there: it is what stops an out-of-date value being
  reported as "ok".

  A stall that lasts longer than "Say it in the chat after (min)" in
  Settings (30 minutes by default) is a different matter: it is not
  curing itself, nobody watching a phone would know the numbers are
  frozen, and no limit is being watched meanwhile. That one gets one
  message, and one more when reading starts again. Set the figure to
  0 to keep it on screen only.

  The chat's own graphs are checked the same way: if the newest point
  falls short of the end of the window, the picture is stamped
  "NOT CURRENT" and the message repeats it in words. A graph of a
  past window — "yesterday 7-18" — is never stamped, since a curve
  ending where the window ends is what was asked for.

  The marking cannot be switched off. Everything else the program
  says is only worth as much as this.


THE GRAPH

  The recent history of the values you selected. Each curve is the
  average, with a light shadow behind it from the lowest to the highest
  reading, so a noisy value reads as a clean line plus how much it
  jumps. Pointing at the graph gives the average and, in brackets, the
  lowest ... highest at that moment. Beside it, a list of
  the drawn curves: hover one and that curve is drawn thick while the
  others fade, so a single trace can be picked out of an overlay
  without reading colours. If you prefer a legend inside the plot,
  the right-click menu offers one, and the two are alternatives.

  Several graphs side by side: right-click the graph, Graphs ->
  "One graph per unit". Each unit (C, psi, Torr, ...) then
  gets a graph of its own; under the same menu, each unit can be put
  into another graph ("Pressure [psi] in" -> Graph 2), for example psi
  and Torr together and temperature alone. Zooming in time moves all
  the graphs together. The list of curves on the left stays one list.
  With a single PV selected there is always one graph.

  Your own graphs: right-click the graph, Graphs -> "Choose graphs and
  PVs". A small Graphs window opens: set "Number of graphs" (1-8) and,
  in the table, the Graph number for each PV. The graph changes at
  once; Close when done. Two PVs with the same unit can go into
  different graphs; different units in one graph get their own axes on
  the right. A graph with no PV is drawn empty with a note. The window
  lists the PVs that are switched on for the graph (Show column).

  Number boxes take a decimal comma or a decimal point: 22,5 and 22.5
  both mean 22.5 (a comma never means thousands).

  Grid lines are switched per unit: right-click -> Grid lines, one
  entry per unit, or right-click a value axis -> "Grid lines for this
  axis". Lines of a right-hand axis are dotted.

  IT DRAWS EVERY READING THE ARCHIVE HAS, not one point per reading
  pass. That matters for values that jump and come straight back: the
  Utility Chiller drops to 10 C for well under a second, and the graph
  used to draw 19.2 C at that moment, because 19.2 is the average of
  the readings around it. The graph now shows the 10, as the lower
  edge of the shadow.
  The limits still work on the average, exactly as before, so a dip
  that short is something you see on the graph - it does not send a
  message. That is on purpose: a value that is back to normal within
  seven minutes has never been worth waking anybody for.

  WHEN IT WAS BAD. A thin coloured strip along the bottom of each graph
  shows when the drawn PVs were in warning (orange), in alarm (red) or
  not updating (teal). It is kept in memory from the moment the program
  opened, so a fresh start shows no strip for the time before.

  THE TIME WINDOW: right-click the graph -> "Set time window". The same
  calendar as in Image Tools opens: pick the day or days and the hours.
  The row "Last:" at the top has 1 h, 8 h, 24 h and 7 days for the
  usual cases. The graph keeps running while the calendar is open.

  The time axis reads across, never slanted: hours and minutes under
  each tick, and the date under the first tick, the last one and the
  first tick of every new day.

  COPY OR SAVE THE GRAPH: right-click the graph ->
    "Copy graph image"        to paste into an e-mail or a report,
    "Save graph as PNG"       a sharp picture, to the Desktop by default,
    "Save shown data as CSV"  every value drawn in the visible window
                              (time; PV; value), opens in Excel.


FINDING A PV IN THE TABLE

  Above the table: type part of a name into "Filter" and only the
  matching rows stay. "Warning / Alarm only" and "Not updating only"
  narrow it further; the count beside them says how many rows are
  shown. A group heading stays as long as one of its PVs is shown.
  Clear the box (the small x) to see everything again.

  A selected row keeps the colour of its State cell, with a blue frame
  around it, so an alarm row does not turn plain blue when clicked.


THE WEBEX BOT

  In the room set up for it, the bot answers one-line commands:
  the state of everything, only what is alarming, the configured
  list, and a graph of any values over any period. It can also arm
  and disarm alerting, per value or as a whole, and MOVE A WARNING
  OR ALARM LIMIT - so a chiller sitting a tenth of a degree outside
  its band overnight no longer means walking to the PC.

  Everything about who gets told what can be run from the chat:
  add, remove and rename values, edit their rules, mute one value
  for a while (/snooze), say "I know" so the reminders stop (/ack),
  mute one channel (/channels email off 4h), set regular quiet
  hours (/quiet), change how often reminders come (/pacing), send a
  test message (/test), and read back what was sent, what was held
  back and who changed what (/history). /settings shows all of it
  in one message, and /undo takes back any change made from the
  chat, one step at a time.

  ONE THING NOBODY GUESSES: in a room with more than two people,
  Webex shows a bot only the messages that @mention it. A command
  typed without the tag never reaches the program at all — which from
  the room looks exactly like a dead bot.

      @Diagnostics /status
      @Diagnostics /plot Chiller 1; yesterday 7-18
      @Diagnostics /plot Chiller 1; 1.1. 9:00 - 1.9. 12:00

  In a one-to-one chat with the bot the tag is not needed. Type
  /help in the room for the whole list, and

      @Diagnostics /help plot

  for one command in full - examples, and what to watch out for.
  There is such a page for status, alarms, list, plot, time, change,
  undo, add, remove, rename, rule, snooze, ack, history, test,
  channels, quiet, pacing, settings, graph, stop, enable, cancel,
  window, yaxis, datawatchdog, run, food and mention.

  The list itself is deliberately one line per command - what it
  takes, and the one thing that catches people out. Everything
  longer than that, including the whole of ordering lunch, sits on
  those pages, because /help is read on a phone at the machine.

  CHANGING A LIMIT goes like a conversation:

      @Diagnostics /change DA1

  answers with that value's limits, numbered - the ordinary four,
  then four more for each rule the value has (one per shot rate, for
  instance), with the rule in force right now marked and the current
  reading above them. Then:

      @Diagnostics 6 15

  sets limit 6 to fifteen. "limit 6 hodnota 15" and "warn high 25"
  say the same thing, "6 15, 7 17" moves two at once, and the whole
  thing fits on one line as /change DA1 warn high 25. In a room the
  answer has to carry the tag as well, or Webex never delivers it;
  /change 6 15 is the form that always gets through. The program
  refuses a number that would cross another limit - which the window
  on the PC does not - and /undo puts the last change back.

  ADDING A VALUE: /add with any part of its archive name. One match
  is added at once; several come back numbered, and the answer is
  the number. A new value is read and drawn straight away, but sends
  nothing until it has limits (/change) and is switched on (/enable).
  /remove asks first - answer "ano" - and /undo brings the value back
  with its limits and rules.

  KEEPING QUIET:
      @Diagnostics /snooze DA1; 2h        nothing about DA1 for 2 h
      @Diagnostics /ack                   I know - stop the reminders
      @Diagnostics /channels email off 4h no alert e-mails for 4 h
      @Diagnostics /quiet add email; mon-fri; 22:00-06:00; warnings
  A snooze that runs out while the value is still bad sends one
  alert then, so nothing hides behind it. An acknowledgement lasts
  only while the state stays the same: getting worse, or recovering,
  is announced as usual. The quiet rule above means weeknights
  without warning e-mails, while an alarm still goes out; the same
  rules are in Settings, under Notification channels, with a switch
  that suspends them all. Replies to commands are never held back.

  A GRAPH OVER MONTHS is drawn as the average of each point on the
  picture with a shaded band from the lowest to the highest reading
  behind it, so a peak that lasted two seconds is still visible. Half
  a year of two chillers is 26 million readings; it comes back in
  about four minutes, and the reply says up front how long it expects
  to take. If that would still be too much, the program reads an
  evenly spread part of the period instead and stamps the picture
  SAMPLED - 24 % of the window read, so a gap is never passed off as
  a calm stretch. Add "; detail" to read every single reading.

  Be warned that the band is real but tiny: on a chiller over 90 days
  each point covers 2.4 hours, in which the temperature moves about
  0.4 degrees, so the band is 1 % of the picture's height. It shows
  where it matters - the lone vertical spikes on such a graph are the
  band's edges, not the average. And SAMPLED only appears past 600
  requests to the archive: one PV over 90 days is read whole, four
  chillers over 90 days are sampled to 83 %.

  HOW SHARP THE PICTURE IS is set in Settings, "Picture resolution
  (dpi)" - 600 by default, which is 4800 x 2400 points and about
  300 kB. One graph can be asked for differently:

      @Diagnostics /plot Chiller 1; 12h; 1200dpi

  Anything from 50 to 1200 works, and the reply says which was used.
  Only the number of points changes; the writing and the lines keep
  the same proportions.

  IT WILL NOT TAKE THE COMPUTER DOWN ANY MORE. On 2.9.2026 a graph
  over 180 days filled the whole memory of the machine and the
  desktop froze. The program now refuses an answer from the archive
  that is too big to hold, asks for a shorter stretch instead, and
  keeps an eye on its own memory while it reads. If it ever runs
  short anyway, it stops reading, draws what it has, and says
  STOPPED EARLY on the picture - rather than freezing the PC.

  ASKED FOR THE WRONG PERIOD? Send /cancel. A graph of a whole year
  takes minutes to collect, and /cancel drops it on the spot so you
  can ask for the right one instead of sitting the old one out.
  Nothing is sent for a cancelled graph. (/stop is a different
  thing - it switches alerting off.)

  AN ALERT THAT DID NOT GO OUT is tried again by itself - after 1, 5
  and 15 minutes - and only to the channel that failed, so nobody
  gets it twice. /failed lists what is still waiting and what was
  given up on, and when the next try is.

  MORNING SUMMARY. Settings -> "Morning summary" -> "Send every day
  at" (on, 7:00 by default; untick it to stop). One message comes each
  morning: what is still outside its limits, active snoozes and quiet
  rules, and anything that failed to send. The night's alerts are not
  listed - /history shows them. /digest
  sends the same summary at any time.

  IS ANYBODY THERE? /ping is answered by the always-on Lab Assistant
  (called "Diagnostic Webex listener" until Dec 2026), so it works
  with Diagnostic closed too: how long Lab Assistant has been up,
  whether Diagnostic is running and tracking (or starting, or not
  running), the Pulser night scan, the memory line, and whether its
  Webex polls work.

  PULSER NIGHT SCAN. /pulser is also Lab Assistant's: every night it
  scans the Pulser Monitor days not yet scanned and posts a summary.
  /pulser shows the last result; /pulser on|off, /pulser notify
  on|off, /pulser now. See ReadMe_Lab Assistant.


THE CANTEEN MENU

  Ask the bot /food and it answers with today's menu; /food week
  gives the whole week, and /food tomorrow, /food friday or
  /food 27.8. a single day.

  A room can have the canteen switched off: untick its "/food" box
  in Settings -> Webex rooms. There /food only says it is not
  available, /help leaves food out and no lunch reminder is posted.

  From 14:30 a plain /food shows the NEXT serving day instead of
  today - by then today's lunch is over and the useful question is
  what there is tomorrow. On a Friday afternoon that is Monday: it
  skips days the canteen has nothing on. The heading always names
  the day it is showing, and /food today still means today.

  The meals are grouped by course - soups first, then main courses -
  and numbered inside each group. What you have ordered that day is
  marked in the list:

      1) Rajcatova s cizrnou - 30 Kc
      2) [v] Cibulacka s krutony - 30 Kc

  So /food alone already answers "and what am I having". The mark
  goes by the meal's own number in the portal, not by its name, so a
  dish that turns up on two days is never marked on the wrong one.

  The canteen writes the Czech and English name into one field, and
  not always both. So by default you get the Czech name with the
  English one underneath it, and:

      /food; cz        Czech names only
      /food; en        English names only

  Where only one language exists, that one is shown either way - a
  blank line where lunch should be would be worse. It combines with
  everything: /food week; en, /food friday; cz.


SIGNING UP FOR LUNCH, AND OFF IT

      /food order friday 1 pin:bakoli
      /food order friday soup 2 main 1 pin:severu
      /food cancel friday pin:tumida
      /food order friday          shows Friday's list, orders nothing
      /food orders                what you have ordered from today on

  The numbers are the ones printed under each course, so read the
  menu first and then pick from it. A number on its own means the
  main course.

  The words may come in any order and in either language, so all of
  these are the same thing:

      /food cancel friday pin:bakoli
      /food friday cancel pin:bakoli
      /food patek zrusit pin:bakoli

  One thing has to be set up first, in Settings -> Canteen menu:
  press the button at "Ordering codes" and you get 100 words. Until
  then no order is accepted, and the menu still reads normally.

  The code is the protection, and by default the only one - it does
  not matter which account the order arrives from, so you can order
  from a shared mailbox as easily as from your own. That is safe
  because a code works once and only ever appears in the chat inside
  the very message that uses it up: there is no moment when somebody
  could read one and still use it.

  If you do want ordering tied to particular senders, fill their
  addresses into "Restrict ordering to". Empty means anybody with a
  valid code.

  ALREADY ORDERED

  A day you have already booked is simply re-ordered, one course at
  a time. Say only the course you want to move and the other one
  stays as it is:

      booked:  soup 1 + main 2
      /food order friday soup 2 pin:yourcode
      now:     soup 2 + main 2

  The number 0 is how a course comes off:

      /food order friday soup 0 pin:yourcode    soup off, main kept

  To drop the whole day: /food cancel friday pin:yourcode

  The word change means exactly the same as order, so both work.

  Asking for exactly what you already have changes nothing and uses
  no code:

      Friday 11.09. - that is already what you have ordered:
      - Main courses: Sekana s bramborovou kasi - 147 Kc

      Nothing has been changed and no code was used.

  LUNCH NOT ORDERED - the morning reminder

  On working days from 08:00 the bot checks today's order. If today
  has a menu, ordering is still open and you have nothing ordered,
  it posts one message that mentions you:

      🍽 @Jan you have no lunch ordered for today (Monday 5 Oct).
      Ordering usually closes at 10:00 — send /food to see the menu.

  Nothing is sent on days without a menu, once ordering has closed,
  or when you have already ordered. One message a day at most.
  Settings -> Canteen menu -> Lunch not ordered sets the hour or
  switches it off; Mention is the address (empty = Work account).

  Away, or not eating there? Skip the reminder:

      /food skip          not today
      /food skip 5        today and the next 4 days
      /food skip off      the reminder is back on

  The reply says the last day without a reminder.

  ONE-TIME CODES - why it works this way

  A chat keeps every message for ever. A fixed password typed into a
  chat would therefore stay readable to anyone who can see it, and
  after the first use it would protect nothing. So the codes are
  one-time: each one works once and is then struck off the list, and
  the code left behind in the chat is already spent and useless.

  The button gives you 100 of them at once, shown that one time only.
  Copy them out or save them to a file and keep them where you will
  have them when you want lunch - a note on your phone. Only
  fingerprints are stored, so they cannot be shown to you again and
  cannot be recovered from the settings file.

  A day that turns out to be closed, or a meal number that does not
  exist, costs you no code - a code is used up only when the portal
  is really being asked to change something. From ten codes down,
  every reply reminds you how many are left. Making a new list
  replaces the old one.

  Making a new list, or losing the list, never touches the orders you
  have already placed.

  Looking is not changing: /food order friday with no meal named just
  prints Friday's list, and asks for nothing - /food friday shows the
  same thing to anybody anyway.

  Ordering always asks the portal first, so it knows whether the day
  is still open. The canteen closes a day around 10:00 that morning,
  but sometimes earlier - so nothing is worked out from the clock. If
  the day has closed you are told so, and if the portal refuses for
  some other reason you get its own words back.

  Afterwards the reply names the meal it actually ordered, read back
  out of the portal - not the one it meant to order. If those two
  ever differ, you find out immediately.

  The menu comes from the OKbase portal, which needs a sign-in, so
  fill in Settings -> Canteen menu once. If OKbase asks you for a
  user name and password of its own, put those there and you are
  done for good.

  IF YOU SIGN IN THROUGH MICROSOFT (single sign-on, with a
  confirmation in the authenticator), no program can get past that
  prompt - that is what it is for. So it borrows the sign-in you
  have already done in the browser instead, and there are two
  buttons in Settings -> Canteen menu for exactly that.

  SIGN IN WITH EDGE - the easy one. Fill in WORK ACCOUNT first (the
  address the canteen knows you by), then press the button. A
  browser window opens and does the rest by itself: it gets past
  OKbase's own sign-in page and answers Microsoft's "Pick an
  account" with the address you gave. About five seconds, no
  clicks. The window closes itself as soon as it is done and the
  sign-in is taken from it. Nothing to copy, no F12.

  Two work accounts on one PC is why WORK ACCOUNT matters:
  Microsoft always asks which one, and only one of them is the
  account the canteen portal knows. Leave it empty and the window
  stops on that question and waits for you. Anything else it asks -
  a password, a confirmation in the authenticator - you answer in
  that window; it is brought to the front so it cannot hide behind
  the Settings window.

  It is a window of its own, so your everyday Edge is not touched,
  not closed and not restarted. The first time you may have to pick
  your account; after that the window remembers it.

  PASTE SIGN-IN FROM CLIPBOARD - for when the first one cannot be
  used. In the browser, signed in to OKbase: F12 -> "Network" (if
  that tab is not there, click "+" and pick it) -> open Stravovani
  -> Objednavka jidel so the list fills up -> right-click the row
  called  nacti-vse  -> Copy -> "Copy as cURL". Then press the
  button. A plain "Cookie" line works too.

  Either way it tells you what it found - the cookie names and how
  long they are, never the sign-in itself - and then reads the menu
  so you can see straight away that it worked.

  "Read the menu now" checks it again at any time.

  The same thing from a shell, for when the program will not start
  at all (run it in the Diagnostic folder):

      python okbase_capture.py --edge     open a browser window
      python okbase_capture.py            from what you copied
      python okbase_menu.py --check       is my sign-in still good?

  THAT LAST ONE ANSWERS THE QUESTION THAT KEEPS COMING UP. After
  rebuilding Diagnostic you do NOT have to sign in again - the
  sign-in is kept for your Windows account, not inside the program,
  so every version reads the same one. If you are not sure, ask
  --check instead of guessing.

  You sign in once, not every morning. Two things see to it:

    - The program says hello to OKbase every ten minutes, so the
      sign-in does not lapse from not being used. The always-on
      listener does the same while this program is closed.
    - If it lapses anyway, the program asks OKbase for a new one and
      gets it, because the sign-in also carries your company
      sign-on - not just the one session. No authenticator, nothing
      for you to do.
    - The company sign-on itself runs out after about a day. Then the
      next /food (or /food order) signs in again by itself, in a
      browser window kept off the screen, and answers with the fresh
      menu - the reply says "I signed in again by myself". Only if
      Microsoft wants your password or authenticator does the reply
      ask you to press Sign in with Edge in Settings.

  THE BOT NEVER WRITES ABOUT THE MENU BY ITSELF. Lunch is not worth
  a message in a room meant for laser alarms, so nothing is
  announced when the sign-in lapses. You are told where you are
  already looking: /status ends with one quiet line about it, and
  every /food answer says why the menu cannot get any newer.

  AND IT ONLY SAYS THAT WHEN IT MEANS IT. A portal that simply did
  not answer - the network hiccupped, the site was busy - used to be
  reported as "the sign-in has expired", which sent you off to sign
  in again for nothing. Now the two are told apart: an unreachable
  portal says so, in its own words, and asks you to do nothing.

  Ask /food status any time and it tells you what it has saved, what
  it is doing at that moment, and whether the sign-in still works.

  Every /food reads OKbase on the spot, so the answer takes a second
  or two and shows what the portal holds right now - the menu is
  still being edited during the morning, and the day can close for
  orders at any time. /food refresh is the same read, answered with
  today.

  If the portal does not answer, you get the last saved copy instead
  and the reply says so - when it was read, and why it could not get
  newer. Old food is never passed off as today's.

  The menu is also read once a day on its own and saved, which is
  why the bot can answer /food even with the program closed.


LEFT RUNNING FOR WEEKS

  The program is meant to stay open, so it reports its own memory
  use. The right-hand end of the status bar shows two figures:

    mem   how much memory Windows has promised this program, and in
          brackets how much of that is really in RAM.
    PC    how much of the whole computer's memory promise has been
          used up, out of the total it can promise (RAM plus page
          file).

  The second figure is the one that ends a long uptime. When it
  reaches its limit the computer cannot start anything new — new
  programs fail, windows come up empty — even though Task Manager
  still shows free RAM. A warning mark appears in the status bar past
  90 %, and the answer is to close what is not needed or restart the
  computer.

  The Log tab writes both figures every half hour, together with how
  much this program has grown since it was opened. That is how you
  tell a program that simply needs its memory (the figure settles)
  from one that is losing it (the figure keeps climbing). Those lines
  are also proof it is still running through a quiet day.

  ONLY ONE COPY RUNS. A second start on the same PC shows "Diagnostic
  is already open on this PC." and closes; two copies used to send
  every alert twice.

  IF IT DIES. When the program was tracking and then disappears
  without closing normally (a crash, killed in Task Manager, the PC
  restarted), the always-on Lab Assistant posts one message to the
  room saying so, with "/run" to start it again. One message per
  stop, not a reminder every minute. Closing the window the normal
  way sends nothing - that was meant.

  Writing its own files (the settings, the /history file, the log)
  happens in the background, so a slow network share no longer
  freezes the window. On close it waits up to 5 seconds for them.


WHAT IS SHARED AND WHAT IS NOT

  The list of watched values, their limits and the monitoring
  settings live in one file on the scratch share, so every copy of
  the program agrees and nothing has to be set up twice.

  The notification accounts are baked into the build, so a fresh
  copy alerts through the same accounts with no setup.

  Only the share location and your personal graph preferences are
  kept on your own computer.

  A computer that cannot reach the share still starts, with the last
  known list, and will not publish — so it cannot overwrite
  everybody's settings with a stale copy.

-----------------------------------------------------------------
