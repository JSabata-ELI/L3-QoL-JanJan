Dev Tools — Short information
Created by Jan Moucka, ELI Laser

Bugs / suggestions: jan.moucka@eli-laser.eu
-----------------------------------------------------------------
Detailed version: ReadMe_Dev Tools_Full.txt  ("Details" button)
-----------------------------------------------------------------

WHAT IT DOES

  Turns the source folders in this repository into finished Windows
  programs, and puts those programs onto the shares where everybody
  runs them from.

  One window (it opens at its normal size, not maximised), two tabs sharing one log:

    Builder        source folder  ->  a program
    Copy Manager   a program      ->  the shares


THE FOUR PATHS

  Sources root   the repository with the source folders
  Dist root      where finished builds are written
  Scratch        the first place programs are published to
  SharePoint     the second

  Set them once with "Set paths"; they are remembered per user. This
  matters because Dev Tools is itself a built program and cannot work
  out where the repository is from its own location.


BUILDER

  Nothing has to be registered. Every folder under the sources root
  that contains a source file is a project, and the starting file is
  found automatically.

  Each project shows the next version in the list. Click a line and
  the "Selected program" panel on the right shows the version it was
  last built as and the next one, which is the last number stepped up
  by one and can be typed over. The same panel sets the Group (Main,
  Side or Ignored — remembered; Ignored ones show only with "Show
  ignored") and has "Open ReadMe" for the program's short document.

  Tick what you want and press Build. The result goes into a folder
  named after the version, together with a copy of the sources, the
  icon, BOTH documentation files (the short one and the detailed one),
  and any images or sounds folder the program needs at run time.
  The icon is also built into the program file. At the end the log
  says whether the finished program really carries its icon; a
  Warning there means its taskbar button would be blank — usually
  icon.ico is missing from the project folder.

  The order you tick in is the order they build in: each ticked line
  shows its place as a number left of the tick box, e.g. "2.".
  Unticking one moves the
  rest up; Select all keeps what you already ticked first.

  With "Copy after build" on, each program is copied to the ticked
  Copy Manager destinations straight after its own build, and only
  then does the next one start building. The copy reports come at
  the end.

  A project can also declare helper programs — small programs that
  live in the same folder but are started on their own. Those appear
  as an extra line under the project, and each one builds into its
  own folder with its own version and its own ReadMe, like any other
  program. Click the project — anywhere on its line, or its tick box —
  and its helpers open; the little arrow in front of the name closes
  them again. Opening and closing never changes what is ticked.


COPY MANAGER

  Lists every finished program with its available versions and the
  version last published from this computer. "Select new" ticks only
  the ones that have something newer.

  Helper programs are on this list too, the same way as in the
  Builder: the program that carries them has a small arrow, and each
  helper is an indented line with its own tick box, version and
  status. Ticking the program ticks its helpers as well and opens the
  list; unticking a helper afterwards sticks, so you can publish just
  the application. A helper is published inside the application's
  folder — Software\Diagnostic\Lab Assistant — because it
  is a part of that application; one still lying in the top folder
  from before is moved there the next time it is published.
  Publishing the application leaves that helper folder alone.

  Copy publishes to whichever destinations you ticked. Before it
  overwrites anything, the previous version is moved into the
  archive, so an old version can always be run again from the
  Launcher. A program file that is locked because somebody is running
  it is skipped, not treated as a failure. If the icon changed, you
  are shown the old and the new one side by side first.

  If Scratch does not answer, the copy there keeps trying for up to
  15 minutes. A program that still did not get there is shown in a
  "Not on scratch" window and as "NOT ON SCRATCH" in the summary; the
  old version on Scratch is left working — copy it again later.

  The other buttons:

    Copy ReadMe only  refresh just the documentation files — both the
                      short one and the detailed one
    Fix               repair old archive folders, the helper
                      programs' folders included
    Deploy Libraries  push the shared support folder (built by the
                      Internal Builder project) to the ticked programs


THE ARCHIVE LAYOUT

  One folder per version, and each folder is a complete, runnable
  snapshot: the program, its sources under their real names, and a
  log. No timestamps in the file names — the version is in the file
  name and in the folder name, which is what the Launcher reads.


THE ONE NAMING RULE

  A program's documentation must be named ReadMe_<folder name> for
  the short version and ReadMe_<folder name>_Full for the long one.
  Both are built into the version folder and both are published.

  The publishing step here is forgiving about the short one and will
  accept a plain README.txt; the Launcher is not, and shows nothing
  for it. So a publish can succeed while the Launcher still has no
  documentation to open.

  And remember that the documentation only reaches a share when you
  publish it. Writing a new ReadMe in the repository changes nothing
  on Z: until Copy or "Copy ReadMe only" has run.

-----------------------------------------------------------------
