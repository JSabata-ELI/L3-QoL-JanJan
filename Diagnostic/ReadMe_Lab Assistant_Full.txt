Lab Assistant — Detailed information
(formerly "Diagnostic Webex listener", renamed 10 Dec 2026)
Created by Jan Moucka, ELI Laser

Bugs / suggestions: jan.moucka@eli-laser.eu
Verified against source: 2026-10-15  (remote_launcher.py, 808 lines)
  Program folder: 5.4 MB in 226 files (without testing/, build output and caches)
-----------------------------------------------------------------
Short version: ReadMe_Lab Assistant.txt ("ReadMe" button)
Code map:      STRUCTURE.md  (in the Diagnostic folder)
-----------------------------------------------------------------

A single always-on program whose first job is to start Diagnostic on
command from the Webex chat, and which every night has Pulser Monitor
scan the previous day (section 11). It is built from remote_launcher.py, which
lives in the Diagnostic source folder, but it is built, versioned and
deployed as a program of its own, because it has to be able to run when
Diagnostic is not.


1. WHY IT IS SEPARATE

  Diagnostic answers chat commands itself, but only while it is open —
  that listener is part of the application window. The one command that
  matters when nobody is at the PC is "open the application", and that
  cannot be answered by the application. Hence a second, tiny program.

  It deliberately does not import the graphical libraries (no PySide6,
  no matplotlib). It borrows only the Webex part of Diagnostic, so it
  stays small enough to leave running all day.

  It is an .exe and not a .py on purpose: as a script it would only
  start on a PC that has Python with the requests library installed.


2. CONFIGURATION — THERE IS NONE OF ITS OWN

  Everything comes from Diagnostic's own settings, so there is only one
  bot identity to look after:

    Bot token, spaces        PV Monitor -> Settings -> Notifications
                             -> Webex  (stored in monitor_config.json)
    Which space it listens in the space with "Listen for commands"
                             ticked — the first one, if several are
    Canteen in that space    its "/food" box; unticked means /food
                             answers "not available in this room" and
                             no lunch reminder is posted
    Who may command it       the "command allowlist" of e-mail
                              addresses; empty means everyone in the
                              space
    How often it looks        the command poll interval, in seconds
                              (minimum 1, default 5)

  Channels baked into a build win over the local file, so a freshly
  copied build works on a PC where Settings has never been opened.

  Without a bot token and a listening space it prints one line saying
  what is missing and exits. Nothing is retried, because nothing can
  be: there is no channel to complain on.


3. THE COMMANDS

  /run                (also accepted: /rundiagnostic — the old name)
  /food [when]        (also accepted: /menu, /lunch)
  /food order ...     order lunch, with a one-time code (section 5)
  /food cancel ...    cancel lunch, with a one-time code (section 5)
  /food skip [N|off]  no lunch reminder today / for N days / back on
  /ping               is Lab Assistant alive, and what Diagnostic is doing
  /pulser [...]       the pulser night scan (section 11)

  /ping is ALWAYS answered here, Diagnostic open or not (ping_text):
  Lab Assistant's uptime, Diagnostic "running and tracking", "running,
  not tracking", "starting" or "not running", the memory line
  (memstats.short_line), the last Webex poll error if there is
  one, and the pulser night scan line (pulser_night.ping_line). The app itself never answers /ping, so there is one reply.

  /food skip goes the same way as /food: while Diagnostic is open it
  answers, otherwise this program does. Both call
  okbase_menu.answer_food_skip, which saves okbase_remind_skip_until
  (the last day without a reminder, ISO date; "" = none) into the
  per-user okbase.json. reminder_skipped() reads it from disk on each
  check, so a skip sent to either program holds in both. "/food skip"
  = today, "/food skip 5" = today + the next 4 days, "/food skip off"
  clears it. N is capped at SKIP_DAYS_MAX.

  Only the first word has to be the command, so "/run please" or
  "/run." still work.

  IN A SPACE WITH OTHER PEOPLE THE BOT MUST BE TAGGED:

      @Diagnostics /run

  Webex hands a bot only the messages that mention it and answers 403
  for the rest, so an untagged command never reaches this program.
  The mention is part of the text Webex delivers ("Diagnostics /run"),
  and it is stripped off before the command is matched.

  Messages the bot itself wrote, and messages from before it started,
  are ignored: on the first successful poll it takes the newest message
  as its starting point, so a backlog is never answered twice.


4. WHAT /run DOES, IN ORDER

  1. If Diagnostic already runs, it says so and stops there — with a
     note if the program is open but not tracking. While the open app
     has its own chat commands on (webex_commands_enabled), the app
     answers /run itself and this program says nothing (run_reply
     returns ""), so the room never gets two answers.

     A /run that arrives while this program's own launch is still
     loading (launch_in_progress: the launched process is kept, with a
     deadline of READY_TIMEOUT_S) answers "already starting" and
     starts nothing — two quick /runs used to start two copies.

     Whether an app is "running" is the PID in the run-status file AND
     that process's start time (process_start_time), so a PID that
     Windows has handed to another program since does not count.

  2. It picks the NEWEST version folder under C:\Dev\dist\Diagnostic
     (compared as numbers, so v1.0.10 correctly beats v1.0.9 — as text
     it would not) and starts the .exe in it. A version
     folder only counts when it really holds an .exe, so a half-built
     folder cannot shadow the working version below it.

  3. If there is no build, it starts the source next to itself with
     pythonw — main.py in the source folder, or the version-named copy
     of it inside a build folder. This needs Python on the PC; when
     there is none, the answer says exactly that.

  4. That one launch is asked to arm monitoring by itself, so /run
     gives a program that is actually tracking without the Settings
     checkbox having to be left on for every manual start too.

  5. It then waits for the program to report that it is tracking, and
     only then answers "Done". The waiting runs on its own thread, so
     the bot keeps answering while a cold start takes its minute.


5. WHAT /food DOES

  Every /food signs in to OKbase with the sign-in saved in Diagnostic
  and reads the menu there and then, so the answer is current — the
  menu is still being edited during the morning. Only when that read
  fails (portal down, sign-in expired, or a sign-in that does not
  decrypt on this Windows account) does it answer from the copy
  Diagnostic saved earlier, and it adds the reason underneath. Either
  way the answer arrives with Diagnostic closed — that is the point.

  When the portal refuses the saved sign-in (the company sign-on runs
  out after about a day), /food and /food order first sign in again
  by themselves — the same walk as Sign in with Edge, in a window
  placed off the screen that never takes the keyboard — save the new
  sign-in and read once more. 5–20 s, no clicks. If Microsoft wants a
  person (password, authenticator), it gives up after about 20 s and
  the reply says to press Sign in with Edge in Diagnostic's Settings.
  At most one try every 5 minutes, never while a sign-in window is
  already open.

      /food                today (after 14:30, the next serving day)
      /food week           this week; also "next week"
      /food tomorrow       also "yesterday", or a weekday: /food friday
      /food 27.8.          a date; also 2026-08-27
      /food orders         what you have ordered from today on
      /food refresh        the same live read, answered with today
      /food status         how many days are known and when they were
                           read. Answered honestly: this program cannot
                           report the sign-in state, so it says to ask
                           again with Diagnostic open.

  WHILE DIAGNOSTIC IS OPEN THIS PROGRAM SAYS NOTHING ABOUT /food and
  lets Diagnostic answer. Both replying would double every menu.

  If the listening space has its "/food" box unticked (Diagnostic,
  Settings -> Webex rooms), every /food is answered only with
  "/food is not available in this room".

  The saved copy is looked for in the shared folder next to the shared
  PV list, and in %APPDATA%\Diagnostic. The newer of the two wins.

  Every answer says when the menu was read. A copy older than about a
  day, or one that does not cover the day asked about, says so in the
  answer — it never shows another day's food instead.

  The live read works only where the saved sign-in decrypts, which
  means the same Windows account that typed it into Diagnostic's
  Settings.

  ORDERING AND CANCELLING LUNCH

      /food order friday 1 pin:bakoli          main course 1
      /food order friday soup 2 main 1 pin:severu
      /food cancel friday pin:tumida           the whole day off
      /food order friday                       shows Friday's list,
                                               orders nothing

  These work exactly as in Diagnostic, and with Diagnostic closed, so
  nobody has to start the application just to order lunch:

  - Who may ask: anybody allowed to command the bot (the command
    allowlist). If Diagnostic's Settings -> Canteen menu -> "Restrict
    ordering to" lists addresses, only those senders; empty (the
    default) means anybody with a valid code.
  - Every order or cancellation needs one of the one-time ordering
    codes made in Diagnostic (Settings -> Canteen menu -> Ordering
    codes), written as pin:<code>. No codes left means no order is
    accepted at all.
  - The menu is read live first, so the number you type is matched
    against the list OKbase has right now, not an old copy.
  - The code is used up only at the moment the change is saved. A day
    that turns out to be closed, or a meal that is already ordered,
    costs no code.
  - After a successful change, when 10 or fewer codes are left, the
    reply adds a line saying how many — make a new list in
    Settings -> Canteen menu. The menu is then read again, so the
    saved copy agrees with what was just done.
  - /food order with no meal named changes nothing and needs no code.

  THIS PROGRAM ALSO KEEPS THE SIGN-IN ALIVE. While Diagnostic is
  closed, it says hello to OKbase every ten minutes and reads the
  menu once a day. That is what stops the borrowed browser sign-in
  from expiring overnight - a web sign-in dies of not being used,
  and this is the process that is always up. It stands down whenever
  Diagnostic is open, so the two never do it at the same time or
  both write to the settings file. A renewed session is saved back
  automatically.

  Its console says what happened: every menu read, and the sign-in
  only when its state CHANGES ("stopped working" / "works again") -
  a line every ten minutes would bury everything else.

  AND IT SENDS THE MORNING LUNCH REMINDER. While Diagnostic is
  closed, on working days (Monday to Friday) from the hour set in
  Diagnostic's Settings -> Canteen menu -> "Lunch not ordered"
  (08:00 by default), the first of those ten-minute turns reads this
  week live from OKbase and looks at today:

    no menu today (holiday)        nothing is sent
    ordering already closed        nothing is sent
    lunch already ordered          nothing is sent
    open and nothing ordered       one message in the listening space:

      🍽 @Jan you have no lunch ordered for today (Monday 5 Oct).
      Ordering usually closes at 10:00 — send /food to see the menu.

  The person mentioned is the "Mention" address in those settings,
  or the Work account when that is empty. The reminder check goes
  before the daily menu read, because it is the one with a deadline;
  the menu read simply waits for the next turn.

  Once today is decided, the date is written into
  %APPDATA%\Diagnostic\okbase.json — the same file Diagnostic reads.
  So there is at most one message a day, even if Diagnostic is opened
  later that morning and takes the job over (or the listener is
  restarted). A read that fails decides nothing: no message, and the
  next turn tries again. The console gets one line per decision
  ("lunch check for today: ...").

  Nothing is checked when the canteen menu is switched off in
  Diagnostic, when "Lunch not ordered" is unticked, or when the
  listening space has its "/food" box unticked.


6. THE ANSWERS AND WHAT THEY MEAN

  ▶️ Starting Diagnostic — <what>     the launch was accepted; <what>
                                     names the version, or "source"
  ✅ Done — runs and tracks           confirmed from the program itself
  ℹ️ Already runs                     nothing was started
  ℹ️ Already runs, but not tracking   send @Diagnostics /start (or press
                                      Start monitoring in the app)
  ⛔ Not allowed                      the sender is not on the allowlist
  ⛔ (on /food order or cancel)       no or wrong ordering code, or the
                                      sender is not in "Restrict
                                      ordering to" — the reason is in
                                      the message
  ❌ Could not be started             no build, no Python, or the launch
                                     itself failed — the reason is in
                                     the message
  ❌ Ended right after starting       it started and died; the exit code
                                     is in the message
  ⚠️ Runs, but monitoring did not
     switch itself on                 send @Diagnostics /start, or use
                                      the Start monitoring button
  ⚠️ Runs, but does not report its
     state                            that build is older than this
                                      feature — rebuild Diagnostic
  ❌ Did not come up in 240 s          the ceiling on hoping; the program
                                      may still appear later

  The last two are told apart by whether the launched program is still
  alive. Without that, an old build that simply never reports would look
  exactly like one that crashed, and somebody would go hunting for a
  crash that never happened.

  ⏳ Already starting                 a /run during this program's own
                                     launch; nothing more is started

  WHEN DIAGNOSTIC DIES (check_stopped, every poll turn)

  Diagnostic removes its run-status file on a normal close. A file that
  still says "tracking" while its process is gone therefore means it did
  NOT close normally: a crash, a kill, a PC restart. The listener then
  posts one line to the room (stopped_message) naming when that copy
  was started and offering /run. It writes stop_reported=<pid> into the same
  file once the post went through, so a restarted listener does not say
  it again; a new Diagnostic writes a fresh file and the next stop is
  reported again. Nothing is posted during this program's own launch.

  THE LUNCH REMINDER is marked as sent only after the post returned
  True. It used to be marked first, so a Webex hiccup at 08:00 lost the
  day's reminder for good.

  /food RUNS ON ITS OWN THREAD. A /food that has to sign in again can
  take up to a minute and a half in Edge; on the poll loop that held
  every /run sent meanwhile. One /food at a time; a second one while
  the first is busy gets "Still working on the previous /food".


7. RUNNING IT

  It is a console program. The window is the only sign that it is
  alive, and closing the window is how you stop it — that is why it is
  not windowless. Leave it minimised.

  Autostart at logon:

      "Lab Assistant vX.Y.Z.exe" --install-startup
      "Lab Assistant vX.Y.Z.exe" --uninstall-startup

  This puts a shortcut "Lab Assistant" into the current user's Startup
  folder (started minimised), which needs no administrator rights —
  that is the reason it is a shortcut and not a scheduled task or a
  service. Nothing is installed unless asked. --install-startup also
  removes the old "Diagnostic Webex listener" shortcut if there is one.

  Everything it prints goes to its window only. There is no log file:
  what matters is said in the chat.

  One exception worth reading: a memory line, printed once at start and
  once an hour, for example

      [lab_assistant] Memory: this app 24 MB committed (31 MB in
      RAM), +2 MB since start. Whole PC 27.2 GB of 30.6 GB committed
      (89%), RAM 14.7 GB of 15.7 GB. Running for 148 h.

  "Committed" is the memory Windows has promised, which is what runs
  out on a PC left up for weeks: the whole-PC figure has a hard limit
  (RAM plus page file) and once it is reached nothing new can start,
  even with free RAM showing in Task Manager. Two things to read from
  the line — whether the whole-PC figure is near its limit (close
  things or restart the PC), and whether this program's own figure
  keeps climbing hour after hour (that would be a leak in it; tell me).
  Diagnostic itself shows the same figures in its status bar and writes
  them into its Log tab every half hour.


8. WHERE IT LOOKS FOR ITS FILES

  Next to the .exe — not in the temporary folder Windows unpacks a
  single-file build into. That distinction matters: monitor_config.json
  is read from the .exe's own folder, so a PC that is configured
  properly is not reported as unconfigured.

  Files it wants beside it:

    monitor_config.json    the Webex settings, if they are not baked in
    notify_provision.dat   the baked-in channels, copied in by the build

  Diagnostic writes a small status file that says whether it is running
  and whether it is tracking. That file is how this program knows the
  difference, whichever way the application was started.


9. WHEN SOMETHING IS WRONG

  Nothing happens on a command
    The bot was probably not tagged. In a group space write
    "@Diagnostics /run". Also check that the window is still open.

  The window closes right after starting
    The Webex bot is not configured for listening: bot mode and a
    space with "Listen for commands" ticked, in Diagnostic's Settings.

  "Not allowed"
    Add the e-mail address to the command allowlist in Diagnostic's
    Webex settings.

  It starts an old version
    It always takes the highest version folder under
    C:\Dev\dist\Diagnostic. Build the new version, or remove the folder
    that should not win.

  It answers, but nothing opens
    There is no build and no Python on the PC. Deploy a build of
    Diagnostic to C:\Dev\dist\Diagnostic.


10. BUILDING AND DEPLOYING IT

  Dev Tools -> Builder: the Diagnostic row has an arrow in front of it;
  click the program and Lab Assistant appears underneath with its own
  tick box, its own next version, and its own ReadMe and Details
  buttons.

  It builds into its own folder, dist\Lab Assistant\vX.Y.Z, as a single
  .exe with its own icon (lab_assistant.ico in the Diagnostic folder),
  and it carries its own copies of what it reads at run time and of
  these two documents. Ticking Diagnostic ticks Lab Assistant too,
  which is the usual case: a release where the two match. Untick it
  afterwards to rebuild only the application.

  Older builds under the old name (dist\Diagnostic Webex listener) are
  left where they are.


11. THE PULSER NIGHT SCAN (10 Dec 2026, pulser_night.py)

  Every pass of the poll loop calls NightJob.upkeep. Between 02:00 and
  05:00, when the night scan is on and this night has not been done
  yet, it starts Pulser Monitor on a background thread:

      <newest C:\Dev\dist\Pulser Monitor\vX>\Pulser Monitor vX.exe
          --night-scan

  with no window, below-normal priority, never taking the keyboard
  focus. Lab Assistant run from source starts the source
  ..\Pulser Monitor\main.py instead. Pulser Monitor then scans the
  days of the last 7 that its library does not hold (normally only
  yesterday), oldest first, the same way as its Scan button, and
  starts no new day after 06:00.

  Only a build of v1.0.3 or newer is started (MIN_NIGHT_BUILD): an
  older one ignores --night-scan and just opens its window, which then
  waits until somebody closes it (15 Dec 2026: v1.0.2 sat open from
  02:00 to 09:06 and nothing was scanned). With only an older build
  the night posts "could not start: ... needs v1.0.3 or newer" once.
  As a second guard, a started program that has not written the night
  log within 5 minutes (LOG_WAIT_S) is stopped and reported at once.

  The night counts as done only once the scan has ended, so a PC that
  restarts mid-scan tries again the same night (if still before
  05:00) or the next one. Pulser Monitor's own window may stay open:
  the two take turns at writing the library (one named mutex), and the
  window reads the night's days back into its calendar. Only a second
  night scan is refused; that run is tried again 15 minutes later.
  Nothing runs right after Lab Assistant starts in the daytime.

  The PC must be on and logged in; locked is fine.

  Switches and results, shared with Pulser Monitor, in
  %APPDATA%\PulserMonitor\night\:

    state.json      on/off, Webex summary on/off, last night done
    last_run.json   the result: status, days, per array frames,
                    full-power time, stops, blinks, dead pulsers
    last_log.txt    the scan's own log

  The same switches are in Pulser Monitor, left panel, "Night scan".

  Commands (answered here even while Diagnostic is open — the app
  itself ignores them):

    /pulser                   state, last result, help
    /pulser on | off          the night scan
    /pulser notify on | off   the Webex summary
    /pulser now 2026-12-09 [2026-12-10 ...]
                              scan those days right now; without a date
                              it is refused in the daytime

  The summary goes only to the room named TEST in Diagnostic's list of
  Webex rooms ("PV alerts, diagnostics -TESTING"), wherever "Listen for
  commands" is ticked; the alert room gets PV alerts only. Another
  room: Settings, Webex, "Pulser night scan goes to" (saved as
  "pulser_night_room", baked into the build with the other Webex
  settings). A name no room has: the listen room.

  Per array the summary gives the time at full power, trips, blinks
  and dead pulsers. A trip is a stop a pulser caused (pulser trip,
  dead pulser, restart attempt). Stops with no pulser to blame are left
  out: a 2-3 minute stop of all four arrays in the same second comes
  nearly every day (Dec 2026) and is not a diode fault. The end-of-day
  switch-off was never counted.

  Nothing happens at night
    Check /pulser (on? last result?), that Lab Assistant's window is
    open, and that a Pulser Monitor
    build exists in C:\Dev\dist\Pulser Monitor. last_log.txt says what
    the scan did.
