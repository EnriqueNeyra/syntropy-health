# Changelog

All notable changes to Syntropy Health. The version is in `app/core/config.py` (`APP_VERSION`); releases are tagged
`vX.Y.Z`, which also builds the Mac and Windows apps.

## Unreleased

- **A page you've opened before is there at once, and stays still.** It starts with what it showed last, for up to half an hour, and changes in
  place if there's something new. It keeps where you were, what you'd opened on it and what you're typing, and waits while a dialog or a menu
  is open. Charts don't blink, saving a setting doesn't send you back to the top, and an open scan isn't started over.
- **A page always finishes loading, or says why it can't.** When the connection dropped or the server fell asleep, a page could wait for minutes
  with nothing to see. It now asks again on a new connection, says within twenty seconds when the server can't be reached, and comes back by
  itself once it can. A page that's already open stays as it was.
- **The app opens faster.** The Mac app takes about two seconds instead of nearly five, and the Windows app half as long as before. On a phone or
  another computer, the app's own files are kept after the first time (by a browser that trusts the server's certificate), and that first
  time downloads a third as much. Away from home it makes the most difference.
- **Pages no longer wait for what's being saved.** After a few minutes away, every part of a page waited for whatever was being saved at that
  moment, such as a phone's upload, and failed when that took more than 15 seconds. Signing in still waits its turn.
- **Overview doesn't wait for its slowest part.** One that's slow comes into its own place when it's ready, and one that can't be loaded says so
  there instead of taking the page with it.
- A lab result you've marked as wrong is no longer an alert, and says so on Overview.
- **Less waiting between taps on a phone or another computer.** A paired device's connection is kept for a minute and a half instead of a few
  seconds.
- **Locking always clears the screen in Firefox.** Once you'd been asked "Leave site?" while files were on their way and had stayed, it signed
  you out and left your records showing.
- **"What's changed" says what went up or down for people who weigh themselves now and then.** A weight or VO₂ max with few earlier values
  kept every measure's change from being shown.
- **What couldn't be loaded can be asked for again, wherever it happens:** Settings' panels, the alerts, a comparison in Trends, a scan or a
  record. Records and Timeline open what you tap as soon as the list is there.
- **The server takes about 40% less memory when it starts, and starts sooner.** What reads scans is loaded with the first scan, and the first
  page no longer waits while the readings from your phone are counted.
- On a phone or tablet, small text buttons are easier to tap, dates stay on one line in Prepare and in Ask's tables, and the bookmark beside a
  scan that isn't in 3D no longer sits on a line of its own.
- Every Copy button works in a browser that opened Syntropy Health at its home-network address, and Prepare's "today" is right in the evening.
- **A health system that won't let the app stay connected no longer turns the sign-in away.** The app asks again without that, and
  brings your records in once. This is what kept eClinicalWorks from connecting before 1.11.2, wherever else it may come up.
- **A long upload finishes on a slow server.** Thousands of readings at once, such as an import or another app's export, could take
  hours: once a step took too long, readings were stored one at a time, with the whole day worked out again after each.
- **Connecting again at 16 eClinicalWorks practices goes to the right one.** Another practice with the same name had taken their
  place in the directory since the start of December.
- Days are told by the server's time zone, not UTC, when a restored backup names a zone this computer doesn't know, and the log says so. A
  count of readings that fails is said there too, and isn't started again with every page.
- **Saving ends when the server is gone.** On a connection that had gone silent the button stayed busy for a minute or more. It now stops
  after about 20 seconds and says that it may not have been saved. An upload and an answer in Ask end too. A slow server is still waited for.
- **What couldn't be loaded says so in its own place, with Try again,** and the rest of the page is there: a measure's home readings and what it
  can be compared with, goals, the parts of Settings → AI. It's no longer shown as if there were nothing, or left out without a word.
- **A setting that couldn't be saved goes back to what it is.** The time zone, how often sources are checked and the age for signing in went
  on showing what you had chosen.
- **Sources opens without slowing the server down.** Each time, it had the whole list of health systems read, which took five seconds of a
  small computer's time.
- **Names have room in a window of any size.** Between a phone's width and a wide window, a source was called "La k…" and the access log ran
  one letter to a line. Workouts, moods and Trends' names are whole on a small phone.
- **Larger text on a phone cuts nothing short.** A number's name on Overview read "Resting …", Ask's title stood one letter to a line at the
  largest sizes, and the names under the tabs ran into each other.
- A page still waiting for a slow server says so after a few seconds, rather than only showing its gray boxes.
- **Choosing someone else takes the last person's page away at once.** On a slow connection their records stayed on screen for up to 0.7 seconds
  under the new name, in browsers and in the phone apps.
- **Trends, Ask and Settings open sooner away from home.** Each asked for one thing after another, up to four trips to the server and back. What a
  page needs is now asked for together, and a chart doesn't wait for goals or for what's marked on it.
- The number on the bell can be read in dark mode, a long test name isn't broken in the middle of a word, and a source's name has room on a
  small phone. The access log says who did something in words, and a visit summary is under Records in the menu.
- A blood count's unit is written as people write it (×10⁶/µL) wherever it's shown, and the bell follows at once when you mark a result as wrong.
- **Scans stay when a damaged database is set aside or replaced.** From the page the Mac or Windows app shows when it can't start, "Set It
  Aside and Start Fresh" moved the database and then deleted every scan's pictures at the next start; restoring an older copy there deleted
  those added since. They're now kept in the same folder as the database, and come back with it. So are those of a database someone
  replaces with another by hand, and what can't be moved at that moment is never deleted. A zip restored there brings its scans too, and one from another
  computer can be signed in to at once.
- Choosing a database that was set aside brings its last changes too, which were left out if the app had been stopped while it was in use. It
  opens after a backup from another computer has been restored there as well: this computer's key is kept beside the one that came with it.
- A zip backup restored from that page can be one that holds its own key. It said the key wasn't on this computer.
- **Nothing you've typed or chosen is lost on the way.** A check-in half filled in stays when you log something else, a date can be typed in Journal,
  Workouts and lab results, and a question half typed in Ask is there when you come back. "Add lab results" no longer closes by itself when something
  it can do without couldn't be loaded, and what you type in the next row while the last one is looked up stays, with the cursor where it was.
- **Back takes you where you were:** the same place in the list, with the search, the filters and the period you had chosen, in Records, Timeline,
  Journal, Workouts, Trends and Scans. So does Forward, and loading the page again.
- **What you press counts once, and shows that it's working.** On a slow server a lab result, a medicine or a check-in could be saved twice, and many buttons
  looked as if nothing had happened. Enter presses the main button in every dialog.
- **A record corrected or deleted from another page is up to date there too.** A deleted result stayed listed behind it, and opening it gave an error.
- **A model on another computer is the one you typed.** Changing its address and saving without checking it kept the old one and said it was connected.
- **A scan whose pictures can't be loaded has Try again,** says that it's opening or being deleted on a slow server, and asks before deleting a
  bookmark. A download that has stopped coming says so, and an archive you import tells you how it went on any page.
- **A result whose test you rename is saved under its new name only.** Saved straight after, it kept the code and unit of the test it was before,
  and went into that test's history. A row you leave out stays out, what you discard isn't saved after all, and in Safari the first press of Save counts.
- **A check-in goes onto what your phone saved meanwhile.** A Journal left open on a computer saved a second check-in for the day, or over the phone's. Left
  open past midnight, its card is the new day's. A note typed on the computer goes under one the phone saved since, and isn't doubled.
- **Nobody is sent to a sign-in they've walked away from.** Closing "Connect a health system" while a sign-in was being prepared, or choosing someone
  else on a phone, opened it all the same.
- A filter pressed straight after typing a search opens, and a chart that was out of sight isn't drawn for nothing.
- **A browser taken off the paired ones is asked for a new code.** It was asked for a password that couldn't let it in. That page, and the ones for a server
  that can't start or a question on the way back from a health system, look like the rest of the app.
- **A backup, or a file with everything, gets through on a slow computer.** Each was made whole before anything was sent, which could take longer than
  a browser waits. A backup is also made in half the time, and a file with everything stops being made once its download is cancelled.
- **A download that stops partway says so.** Half of a file with everything, or of a scan's original files, looked like a finished download. And what's
  still being downloaded can't be deleted until it's all in the file.
- **Changing your time zone answers in seconds.** The page waited while every day of every year was worked out again. That now goes on behind it,
  the newest days first.
- **"Today" is your day, not the computer's.** With the server in Docker, every evening in America counted as tomorrow: a prescription good through
  today had run out, and tonight's visit was no longer coming up.
- **Timeline doesn't stop early.** With medicines renewed every month, what's older than a page of renewals was left out without a word. With only
  workouts or check-ins chosen, it ended after the second page.
- A year in the filters is the one its records are listed under. Something from the evening of December 31 was counted in the next year, and choosing
  that showed nothing. A prescription renewed every year is offered under each of them, and Timeline's kinds include Workouts from the start.
- Units are written the way people write them, such as mIU/mL, µIU/mL and /HPF, in the records and in the tests to choose from when adding a result.
  One typed in that way joins the results your lab sent under the unit's code.
- A visit that two sources write in different time zones is shown once. A workout done while away is on the same day in Compare as in Training.
- **Phones and other computers can connect again by themselves** after a certificate that couldn't be renewed at first, and the name
  syntropyhealth.local comes back once the network is there. Both needed a restart.
- The server starts even when a file left from an upload can't be deleted, such as one a virus scanner has open.
- **What you save while a phone is sending its data goes in next.** On a slow computer it waited for several of the phone's uploads by turns, for
  up to eight seconds, and so did signing in and the first look at a person. Everything that's saved now goes in the order it was asked for, and an
  upload lets others in every half second.
- What's changed, Workouts, results and scans with many images open faster, a phone's upload doesn't slow down with every reading you've ever deleted, and
  nothing waits while the database takes stock of itself.
- A scan can be deleted, and a backup started, while a large one is brought in. A long lab report saved as one picture file no longer fills a small
  computer's memory. A change made on two devices at once no longer loses one of them.
- Search works the same everywhere: every word counts, in any order, and an x clears it. Where nothing is found, one button clears the filters.
- A page that was following an update, or a source being updated, goes on when the server is away for a moment.
- Splits are in minutes and seconds, and counts read "1,200 of 14,000". With less motion chosen, a spinner fades instead of standing still.
- Overview's numbers are one panel from the first moment. They used to come as separate boxes and slide together each time.
- A button keeps its color while it saves instead of flashing, and can be read under the pointer. The keyboard stays on it.
- A list of readings no longer opens with its date field selected, which brought up a phone's date picker.
- **Typing in a unit that was filled in for you replaces it.** The two were put one after the other. It's filled in as people write it (mIU/L), and whole.
  And when you choose another test in the same row, its unit comes with it: it kept the first test's.
- A check-in can be filled in before the rest of the Journal is there, and a period with nothing in it no longer says that nothing was ever logged.
- **In the phone apps, Trends' topics stay where they are.** The button that uploads a lab report is under them now; above, it moved them as it came and went.

## 1.11.2

- **eClinicalWorks (healow) practices connect again.** Choosing one came straight back with "invalid_scope" instead of its sign-in
  page, at every practice. healow turns away an app that asks to stay connected unless it's of a kind that Syntropy Health isn't, so
  that's no longer asked for. Nothing else changes: each sign-in there brings in your records once, as before.
- **A day of 10,000 steps or more stays on one line on a phone's Overview.** "Steps" went under the number, and its box came out taller
  than the one beside it.
- **The health-system directory is current again**, with 41 health systems and practices that are new.

## 1.11.1

- **In the iPhone app, pages look like the rest of the app.** Cards, headings, lists, buttons and fields have the phone's own shape,
  size and type, and a value ends where its card's text does.
- **Ask's title has room in the iPhone app.** Conversations and the choice of AI are in one menu beside New Chat.
- **In the iPhone app, forms slide up from the bottom of the screen**, as wide as the screen, and close at the top right.
- **The Journal says what its figures are.** Mood, energy and stress over the last 30 days are named as averages, the button to
  update a check-in waits until something has changed, and the choices keep their whole names with large text. In the iPhone app the last
  30 days appear once there's something in them, and the filter stays within the page.
- **Typing in the iPhone app's forms stays in view.** The field being typed in is always above the keyboard, moving to the next one
  brings it along, and closing a form with something typed asks first. A lab result can be typed as words, such as "Negative" or "<5".
- **More forms ask before what you typed is discarded:** a goal, the maximum heart rate, a scan's note, a conversation's name and
  the backup settings. The button that goes back to the form says "Keep editing".
- **Preparing for a visit says which journal entries it lists:** symptoms.
- **Someone who can only view a person's data isn't offered Add** in the iPhone app's Journal and Sources.
- **Preparing for a visit says "Choose a date"** where no date has been chosen.
- **In the iPhone app, Ask stays on the conversation** when a question is sent with the keyboard open.

## 1.11.0

- **Charts are calmer and easier to read.** The line goes straight from one reading to the next, the scale runs from a number below
  every reading to one above, and the average or goal is named under the chart rather than over its scale. In a lab chart, a filled
  dot is out of range, an open one is in range and a gray one came with no range. The scale of a score or a percentage stops at 100.
  Sleep stages have the colors they had until 1.9.6 again.
- **A lab test's results are one line when labs spell the unit differently.** Blood counts in "x1000/mcL" and "K/uL" are the same,
  but were charted apart, so a reference range could stop years before the results did. Past the last result that came with a
  range, the range goes on as a dashed one.
- **Connecting a health system is one window that stays the same size,** from searching to signing in, and going back keeps
  your search. Importing a file, asking by letter and entering an address are one line at its end.
- **A window opens at its own size,** rather than small and then growing once what's in it has loaded.
- **Sources uses the whole width** of a large window.
- **The list of workouts fits beside what's next to it.** In a window as wide as a laptop's, dates ran over five lines and names were
  cut short. In a card a quarter of the page wide on Overview, words are no longer broken into letters.
- **Sources offers what you can add today.** The Android app isn't listed until it's out.
- **Setting up a new server on a slow computer** no longer says the database is busy.
- **For people who run it from the source code:** the repository's top has fewer files. `./run.sh` is `scripts/run.sh`, and the
  `Dockerfile` is in `docker/`. `docker compose up -d` works as before.

## 1.10.1

- **Charts are in your accent color again.** 1.9.7 had made them all blue. A result out of range is still a diamond, and it's dark
  (white in dark mode) where the accent is red, orange or green, so it stands out from the line. Clicking a chart no longer puts
  a blue box around it.
- **Scans on a phone.** Two quick taps on a slice zoom in and out, and a panel over the scan closes when you pull it down by its
  top. The ends of the slice rail are easier to hold.
- **A lost connection is said in plain words** in a scan, rather than in the browser's or as if the picture were broken.
- **Restoring a backup keeps the file you chose** when the passphrase was wrong, so only the passphrase has to be typed again.
- **An Overview with nothing to show yet says so,** and offers to add a source.
- **On Windows, deleting a scan opened in 3D frees its space at once.** One of its files could stay behind for a while.

## 1.10.0

- **Ask checks with you before a server at home that can pass your questions on.** LiteLLM, Open WebUI, LocalAI and Jan can have a
  company's models behind them, and not every server says where its models run. Ask checks with you once, by the server's name and
  address, and says that nothing leaves your network only when the server has said that the model runs on it. Another server on the
  same computer is asked about by itself.
- **Overview is easier to take in.** Your numbers are one panel, and under it each part of your record is a heading and a short
  list instead of a box around boxes. A part with nothing in it takes no room. A result your lab marked critical comes first,
  and with only a wearable, last night does.
  - This is the order until you change it. An Overview you've arranged stays as it is, and everything is still in Edit, Add. New
    ones start with four numbers rather than six.
  - Moving a part moves only that one. Those with nothing in them that day went to the end, and stayed there once they had something.
  - Latest vitals always has the ones out of range, and says how many more are in Records.
- **Records reads by day.** The date and where the records came from are said once beside them, the visit comes before its
  notes and results, and results stand in a column with High or Low beside the ones out of range. Each kind of record is named
  in words. A vaccine is listed once with every day it was given. A day it was refused says "Not given" and isn't counted as a dose.
- **A single record starts with what matters:** the result and its date, its place in the range and how it has gone since the
  first one, then where it came from. A result written in words is shown in full. Codes and the original data are under one line
  at the end.
- **Trends looks like the Overview.** The numbers under a chart line up in columns, what's below it has the same headings and
  panels, and the period is beside the title. The value you point at is said above the lines rather than over them.
- **Scans is a new page, for your CTs, MRIs, X-rays and ultrasounds.** Add the zip a patient portal gives you, the folder of an
  imaging disc, or single files, here or in Sources. A figure shows where each scan is, and choosing a part shows its scans.
  - Scroll through the slices, zoom, change the brightness, and bookmark a slice with a note. A CT with thin slices turns in 3D, and
    a scan that can't says why.
  - The radiologist's report is beside the pictures when your records have it. If it's another report, choose it in Edit details.
  - AI sees someone's scans only once you let it, in Ask or in Settings. It's off until then. Ask then sends the picture on
    screen with your question, and says to whom.
  - Your files are kept exactly as they came, encrypted. You can download them again, and deleting a scan deletes them.
  - Backups have your scans in them, so they're larger, and scheduled backups say how much room they need. A backup with scans
    needs this version or later to restore: 1.9.7 and older refuse it.
  - For viewing, not diagnosis.
- **Back to Records is back to where you were,** with the rows you had loaded, also when the server is slow. A page that draws
  itself again with new data stays where you've scrolled to.
- **One Add button in Records** has lab results, a lab report, a medication or allergy, and a document. In the iPhone app it's in
  the title bar.
- **A visit says which of its panels have a result out of range** before you open them.
- **"See history" on a result opens its history.** In a browser and in the Mac and Windows apps it went straight back to the page
  the result was opened from.
- **Two results of one test from the same moment have the same latest one everywhere.** Overview could show one of them and Trends
  the other.
- **Results below zero have a real minus sign on every page,** and their range reads "−8 to −4" rather than "-8–-4". In a language
  with digits of its own, a result that changed no longer says "No change".
- **Weight, height and changes in temperature read the same on a chart as above it,** such as 5′ 10″ rather than 70 in.
- **With a phone's larger text sizes, Overview, Records and the timeline give names and values a line each** rather than cutting words
  in two or running off the side, and the note about sample data keeps its button under it. In the iPhone app that note no longer
  touches what's below it.
- **The timeline's entries line up as in Records,** with results in the same column.
- While you arrange Overview, a card you hold stays exactly under the pointer, and the outline of one you resize stays with it.
- Facts about a record, a workout, a journal entry or a source stand apart on their line rather than strung together with dots,
  and an imported file is "Imported chart.json" wherever it's named.
- **Install gets the version that's out now.** It took the one the daily check had found, even if a newer one had come out since.
  Settings also keeps Check now beside a version it has found, and says when it last looked. A download that waits for the window
  to close is dropped once another version is out.
- **An update that can't use your data puts the version from before back at once.** It showed that it can't start, and only went
  back after 25 minutes. On a Mac it isn't installed to begin with.
- A dialog's title takes a second line on a phone rather than being cut short.
- A source that couldn't be removed no longer goes on saying "Removing…" until you leave the page.
- If removing a source with its data is cut off, its days leave Trends too once that's finished. They stayed.
- **A restore that fails or is cut off no longer puts what was there before at risk.** On any computer:
  - Its key is kept at every step. On Windows, a restore stopped at the wrong moment could leave records that nothing opened.
  - The copy from before is never deleted while it's still needed, however often you try again. The next restore puts it back
    first.
  - What went wrong stays on the page until you close it, and in Alerts until it's dealt with. It was gone after a few seconds.
  - Nothing else reads or writes while the old records are put back, which could damage them.
  - Deleting a person, their data or a source with its data waits while that copy is needed, and says what to do first. It would
    have deleted the copy too.
  - A delete that's still going when you restore a backup stops there. It could carry on in what the backup brought back, and
    delete the copy from before. If the restore fails, the delete is finished once your records are back.
- **On Windows, restoring a backup waits for a file that another program has open for a moment,** such as an antivirus scanner.
  The restore stopped partway, and what it had changed wasn't all put back. If something ever can't be put back, the rest still
  is, and it says what's missing and where the copy from before is kept.
- **On a Mac, the window comes back the size you left it.** It was a little shorter each time you quit.
- **"How to uninstall" in Settings opens the steps.** It opened the project's page on GitHub.

## 1.9.7

- **On Windows 11, updates install.** Puts right v1.9.6: Install and restart closed the app and nothing opened again, since
  Windows ended the installing part before it began. Every version so far did this, so **on Windows, install this one by hand once:**
  [download it](https://health.syntropylabs.io/) and run it over the one you have, which keeps your records. The app you have now
  shows this version, but says it "has no app for this computer yet" instead of closing. After this one, updates work by
  themselves. If Windows ever stops one from starting, the app stays open and says so.
- **On Windows, a new version that closes as soon as it opens is undone within a minute,** also with the server from
  `syntropy-health service install` running. That counted as the app being open, so going back took 25 minutes.
- **When an update is undone, Alerts says where anything saved in between is kept.**
- **An update the disk has no room for says so.** On Windows the app stays open, where it closed and opened again unchanged.
- **Running the Windows setup program while the app is open works.** It stopped at "Setup was unable to automatically close all
  applications".
- **The Windows app's window fits the screen and opens where you left it,** maximized or not. It opened partly off a small
  laptop's screen, and at the usual size each time. It stays sharp on a second screen with another scaling, and when you change it.
- **Windows asks about its firewall when you let other devices connect,** and no longer on the first page, before you've set
  anything up. If the firewall keeps your phone out, Alerts says so and how to let it in. The app never changes the firewall itself.
- **The Windows app has the Mac app's shortcuts,** with Ctrl: 1 to 9 for the pages, N for a new chat, F to search and comma for
  Settings. Zoom is remembered, the title bar follows the app's light or dark theme, and a right-click in a text field has Cut,
  Copy and Paste.
- **Find in the Mac app (⌘F) goes to the open page's own search,** on Records and Timeline for one. It always went to the search
  at the top.
- **Saving a file from the Windows app asks where, then says it's saved,** without the browser's list of downloads over the page.
  A file you rename keeps its ending.
- **On a Linux server, the installer says when a firewall keeps your other devices out,** with the command that lets them in.
- **On a Linux server, `syntropy-health` without `sudo` says to use it.** `accounts`, `pair`, `key` and `backup` ended in a
  page of errors.
- **In Docker, `syntropy-health info` says which setting is missing** when it doesn't know the machine's address. It said other
  devices couldn't connect.
- **Trends has new charts.** Point at one, drag a finger along it or use the arrow keys, and the value and date at the top of
  the card follow. Dragging up or down on a phone still scrolls the page.
  - The line is smooth but never goes above or below what was measured, and it breaks where there are no readings. What's
    measured once a week, such as VO2 max, stays one line. Bars leave room for a day that's missing.
  - A result out of its range is a red diamond, and a limit such as "<5" is hollow, so neither depends on telling colors apart.
    The limits of the reference range are written on the axis.
  - For a year or longer, daily values are drawn as weekly or monthly averages, and the chart says so. The lowest and highest
    days are drawn behind a line. For bars, such as steps and sleep, they're given when you point at one and in the table.
  - A single lab result is shown as its place in the reference range.
- **The list in Trends draws how each test or measure has gone,** and puts High or Low beside a result that's out of range.
- **Sleep in Trends has your nights, bedtimes and stages in one style,** and the stages follow the night you point at.
- **In Compare, the day you point at in one chart is marked in the others.**
- **In a narrow window the list and the chart in Trends take turns,** as on a phone, rather than squeezing in side by side.
- "Show as table" is still under every chart, and thousands of days draw without a wait.
- **Each lab result is drawn against the reference range it came with.** Where a lab changed its range, the green changes with
  it. Before, the latest range was drawn over every date, so an older High result could sit inside it. If the latest result
  came without a range, the one shown says which result it's from.
- **Results are shown with the digits they were reported with.** 1180.75 was listed as 1181 and 123.45 as 123.5. Saved records
  aren't changed, and a search finds a result by either number. Limits and changes smaller than 0.001 have their digits too.
- In Compare, "The next day" and "The day before" give the second measure's own date.
- **Workouts writes pace and time in its charts as it does in its list,** 9:15 /mi rather than 9.25 min/mi, and swims by 100 yards
  or meters. The weekly average counts the weeks without a workout, and says how many weeks it covers.
- **In the iPhone app from version 2.3, files added in Sources go on being sent after you leave the page.** Earlier versions of
  the app still say to stay on it.
- **Alerts says you're all caught up only once it knows.** While it was still asking, or couldn't, it said so too.
- **The sidebar is yours to arrange.** Drag its sections into another order and hide the ones you don't use: right-click the
  sidebar, press the button that appears at its bottom, or go to Settings, General. It works from the keyboard too. Hidden
  sections still open from links and searches, and Reset puts everything back. It's kept with your account, so it's the same in
  every browser and in the Mac and Windows apps, and everyone in a household has their own.
- On a phone's browser, the bar at the bottom and More follow it, and More has the way to change it.
- In a short window the sidebar's sections scroll, rather than running into what's below them.
- **Send feedback from inside the app,** with no GitHub account: Settings → General → About. Your words go to Syntropy Labs with
  the version, how it's installed, the system and the browser, and nothing from your records. The
  [privacy page](https://health.syntropylabs.io/privacy/) says what happens to them. If it can't be sent it says so, and what
  you wrote stays. It replaces "Report a problem". The report on GitHub is still there, and opens by itself while Syntropy Labs
  isn't taking feedback this way. In the iPhone app, Send feedback offers an email instead, which you write and send in your own
  mail app.
- **Sources is easier to read.** What you've connected comes first, with its name, its mark and when it was last updated. A
  source with a problem is at the top, with the button that fixes it. What you could add is in a list of its own beside it.
- **One place takes any file.** Drop a patient portal download, an Apple Health export, a lab report or a document anywhere
  on Sources, several at once if you like. Records and exports are recognized; for a PDF or photo you're asked whether it's a
  lab report. One that can't be read doesn't hold up the rest: they go on while you use other pages, and Sources says which
  weren't added and why.
- **On a phone, Settings is a list of pages,** each with a way back, in place of the strip of buttons along the top. The same
  goes for Settings in the phone apps, without updating them.
- **Every Settings page has the same rows, buttons and headings.** What's rarely needed has moved out of the way: your own
  Oura, WHOOP or Google app and changing your password are dialogs, and inviting, sharing and removing people is in the menu
  beside each.
- **Put your devices in order by dragging them,** or with the arrow keys, in Settings, Wearables.
- **The access log is grouped by day** and says in words what was done.
- **Journal, Your people and the lists in dialogs** use the same controls and headings as the rest of the app.
- **A damaged zip is refused with the reason** however it was compressed. Some kinds only gave an error.
- **Connecting another AI service** no longer moves you to the key box while you're typing its address.

### Ask

- **Models on your own computer answer from more of your record.** Ollama gives a model room for very little on most computers and
  drops what doesn't fit without saying so, the start of your conversation first. Ask now has it make room for four times as much
  when there's the memory for it, whichever way you connected Ollama. A length you chose yourself stays, and so does what another
  app loaded the model with.
- **A model that runs out of room answers from what it has found,** or says it couldn't find it. It used to go on looking until Ask
  gave up.
- **A model with little room can still look things up,** with shorter instructions and fewer lookups. When something doesn't fit,
  Ask says so and what to do about it.
- **oMLX is found by itself,** and so is llama.cpp on the port it uses now.
- **Ollama Cloud's models count as leaving your network,** since your computer only passes your questions on to Ollama. Ask names
  Ollama, and asks you before the first question. Until now it said nothing left your network. It finds out from Ollama itself, so
  this holds whatever the model is called and whichever way you connected Ollama. When a server at home doesn't say, Ask asks you too.
- While a model is loading, or a server takes its time to say where it runs, Ask says so. A question you stop before its answer no
  longer looks like an error.
- Lists inside lists, and numbered lists with something in between, are shown as they were written.
- OpenAI's newest models can look things up, and OpenAI is asked not to keep your questions or its answers, whichever model you use.
- On a phone, a wide table in an answer scrolls instead of breaking its words apart.
- With your own Anthropic key, Ask starts with Claude Sonnet 5.6.

### Lookups, in Ask and in the AI apps you connect

- **Dates and times are in your own time zone everywhere,** so a late visit or lab result isn't given as the day after.
- **Averages, highs and lows are worked out for the AI,** for each month too, along with how many results were flagged. Smaller
  models got them wrong when they had to count for themselves.
- A medication's date is called the day it was prescribed, not the day you started taking it, and a reference range says which
  way it goes ("up to 99 mg/dL"). When the latest result came without a range, the one given says which older result it came with.
- Everyday names work: "steps", "sleep", "resting heart rate".

### Lab reports

- A long report read by a model on your own computer goes to it in parts that fit, so results at the end aren't left out.

## 1.9.6

- **Updates have to be signed.** From this version on, the Mac and Windows apps and `syntropy-health update` install a release
  only if its list of files carries the signature of Syntropy Health's release key.
- **28 practices in the search for a health system no longer say they're in "Test, NY" or another made-up town.** They're shown
  without one until their vendor's list has a real address for them.

### Releases and CI

- The weekly directory refresh passes over the one organization that ModMed's list names for some 300 unrelated practices. Its
  address would have put 24 of them in a town in Florida.
- When a practice is no longer published, its id goes to another of the same name only if both are known to be in the same place.
- That refresh opens its pull request as the project's GitHub App, with a token that lasts an hour, and no longer needs one of the
  maintainer's own.

## 1.9.5

- **What your phone or a connected source sends always goes into your own record,** also when someone else on the server
  already has readings, workouts or events with the same ids.
- **A sign-in to a health system or wearable finishes only while whoever started it manages that person.** If their access
  ended in the meantime, nothing is added and the page says to start again.
- **A phone paired for someone you look after can't rename, pin or download your conversations about them,** just as it
  couldn't read them.
- **The limit on password tries is stricter,** and one slow password check doesn't hold up anyone else's sign-in.
- **Setting up a server, and the names on its sign-in page, answer only to the server's own names:** `localhost`, its
  addresses, this computer's name at home or on Tailscale, `syntropyhealth.local`, `SYNTROPY_NETWORK_ADDRESS` and
  `SYNTROPY_ALLOWED_HOSTS`. Behind a reverse proxy on another address, named in `FORWARDED_ALLOW_IPS`, any home-network name
  still works. If you reach port 8000 by another name, also through a proxy on the same computer, set up at `localhost` or
  add the name to `SYNTROPY_ALLOWED_HOSTS`. A server run without a password answers a home-network name through a proxy on
  the same computer only once it's listed there.
- **From your phone, giving lasting access takes your password:** pairing another phone or computer, connecting an AI app,
  sharing someone's data, and changing an AI's address or key. Ending access doesn't, and nor does a browser you signed in to.
- **"Share my data" opens again.** Since 1.8.2 it, and "Access" beside each person you look after, showed an error where the
  choices belong.
- **You can invite someone from your phone.** It takes your password, and there was nowhere to type it. The same goes for
  developer mode, a platform's mode and client ID, the redirect URI, and your own Oura, WHOOP or Google app.
- **Installing the background server on a Mac or Windows** checks every package against the release's list before anything
  changes. If one doesn't match or can't be fetched, the version you have keeps running.
- **What you've removed stays removed after restoring a backup on the same server.** Phones, computers and AI apps you've taken
  off it can't connect again, whichever backup you restore and however often. On a new computer, or if the records here can't
  be read, nothing says what you had removed, so everything in the backup can connect. Before you restore, the check says how
  many devices and AI apps could connect that can't now. Remove the ones you don't want afterwards.
- **An owner's old password stops opening the encryption key when it's changed** on a Mac or Windows PC, even if the server was
  too busy just then to save the new one for it. The next sign-in finishes the job, and until then Settings says so.
- **Checking a backup no longer leaves its encryption key on the disk while you decide whether to restore it,** where a Time
  Machine or synced copy of the data folder could have picked it up.
- **A file made to use up the computer's memory is refused** when it's opened as a backup or imported as a person's archive.
  Backups and archives made by every version so far are well inside the limits.
- **Behind a reverse proxy, port 8000 answers the proxy and not other devices that claim to be one.** `FORWARDED_ALLOW_IPS`
  has to have the proxy's address as the server sees it, or its network (such as `172.18.0.0/16`). A container's name there,
  or an address that has changed since, no longer works: the page that turns the proxy away says so, and the server's log says
  which address it saw.
- **On a Linux server, root leaves your data to the service's own account.** Updating, going back after an update that didn't
  start, backing up and restoring with `sudo` now handle your records, key and backups as that account. Going back works on
  a full disk too.
- **Claude Desktop on another computer** is set up with an exact version of `mcp-remote`, the program it connects through.
  In a setup you already have, change `mcp-remote` to `mcp-remote@0.19.0` in `claude_desktop_config.json`.
- **A health system whose sign-in service points Syntropy to another address gets nothing sent there.** The sign-in stops with
  a message naming both addresses. A source already connected keeps its saved sign-in and tries again.
- **Ask stops Claude Code and Codex CLI if either uses a tool of its own,** such as a web search or a command, as it already did
  with Antigravity CLI. Those tools are switched off when Ask starts either; this catches one that runs anyway.
- **The number cards on Overview still open after you've removed a card.** They stopped until the page was opened again.

### Imports and archives

- **If you've ever used Settings → Your data → Import an archive, check these figures.** Versions 1.7.0 to 1.9.4 brought in a
  percentage of 1% or less 100 times too large: a blood alcohol of 0.04% as 4%, an AFib history of 0.5% as 50%. Look at Blood
  alcohol, AFib history, Walking asymmetry and Perfusion index in Trends, for the person the archive was imported into. Updating
  doesn't change what's already here, but archives now come in right, and a new one from the same server corrects it. If you
  only have the old one, add a person in Settings and import it there to see the right figures. You can also remove a wrong
  reading in Trends, but that's for good: importing again won't bring back the right one.
- **An older archive no longer puts back an older figure for the same reading or workout,** such as a workout's distance. The
  newer one stays, a later archive still updates an older one, and the import says how many it updated and how many it left out.
  A night or heart rate you've deleted on an Android phone since the archive was made stays deleted.
- **An archive says where each reading was taken and which are left out of your charts.** Steps from a trip landed on another
  day, and readings that can't be right started to count. Archives made from now on carry both, and earlier versions can
  still import them.
- **A damaged zip can't bring in wrong figures.** One wrong bit in an archive or an Apple Health export could turn a weight of
  67.6 into 27.6, and importing a good copy didn't correct it. A damaged part is now left out whole and named, and the rest
  comes in. Copy the file again and import it to get what was missing.
- **Documents in an archive stay with their records.** Some PDFs didn't come in, though nothing was wrong with them, and an
  earlier report's PDF could end up with the corrected report. Archives you already have work too. Where one doesn't say which of
  two records a PDF belongs to, it comes in as a document by itself.
- **One odd name or character no longer stops an import or a portal's sync.** A name with a part withheld is the rest of it,
  half an emoji cut off by a length limit shows as �, and an emoji in an RTF note is kept.
- **An import says what it couldn't read.** Lines of a FHIR file, health records in an Apple Health export and any part of an
  archive were passed over without a word, or stopped the import. They're counted and named, and the rest is saved.
- **Only pictures are opened as pictures.** A picture of a lab report or document is opened as a JPEG, PNG, HEIC, WebP, TIFF,
  GIF, BMP or AVIF and nothing else, whatever its name says. PDFs work as before.
- **Small import repairs.** A record with no real date no longer stops an Apple Health import, a route point that's nowhere no
  longer breaks its workout's page, and a scan with more than 30 pages says how many were read.

### Releases and CI

- A new issue on GitHub is read, checked against the code and answered as soon as it's posted, and fixed as a pull request
  where it can be, by a workflow that treats every word of it as hostile. Claude does the reading, and the maintainer merges
  those fixes. Private details someone pastes by mistake are taken down, the obvious ones before Claude reads the issue, but
  the old text stays in the issue's history on GitHub until it's deleted there.
- A release is on trial for a day before the apps, installers and Docker's `:latest` are offered it. In that time its
  published files, the Mac and Windows apps among them, take over the last release's data, and it can be held back, during
  the day or afterwards.
- Every pull request is tried as an upgrade: the last release is filled with two people's made-up records, the new code
  takes them over, what each of them has and sees is compared, and the old version is put back.
- A release makes itself from what's been merged, at most once a day.
- The script that makes the release signing key doesn't show it. The key goes straight into GitHub and into one file for a
  password manager, and a second one isn't made while there's a first.
- A release is published with all its files at once: it's a draft until GitHub has every one as it was built, and a request
  that fails on the way is made again. Once it's out, nothing in the release workflow changes its files, so the repository's
  releases can be made immutable.
- A released Docker image is built from nothing in its own run, and what's published is what was tried there. The weekly runs
  that try brand-new versions of everything can no longer write to the cache that other builds use.
- The Docker image is published only from main, or for a release's tag on a commit that's on main, as the apps already were.
- The list of what's stuck names other people's issues and pull requests by number and writer, without their words. A
  dependency update that doesn't pass waits for its next version, and is the maintainer's after a week.
- A new version of an action or of Docker's base image is merged five days after it was first proposed, as new packages
  already had to be five days old.
- A fix made for an issue is read by what its code uses rather than by how that's written, so a new name for something
  doesn't get it past the checks.
- The daily limits on answering comments also count the ones that were deleted since.
- When Claude can't answer for an issue, the run says with which error number.

## 1.9.4

- **Practices that left eClinicalWorks are no longer offered.** Its list keeps them, marked "Cancelled": 1,160 of them came
  up in the search for a health system, and nobody could sign in there.
- **The Android app says "Coming soon"** in Sources instead of offering to pair a phone with an app that isn't on Google Play
  yet. Pairing one is still there in developer mode.
- **Report a problem,** in Settings → General → About. It opens a new issue on GitHub with the version, how Syntropy Health is
  installed and the system filled in, shows you exactly that before it goes, and says where the log is. Nothing from your
  records, your server's address or the log is sent.
- **Look around with sample data,** in the last steps of setting up a new server. It adds a made-up person, "Sample person",
  with records from two clinics and a wearable. Every page says it's sample data, nothing real can be added to it, and one
  button on every page removes all of it. AI apps you've connected don't see it.
- **Alerts mention it when no backup has ever been made.** Once, to the server's owner, a day after the first records arrive.
  Dismissing it is the end of it.
- **Someone you can only view shows no buttons that would be refused.** "Set goal", "Change" for the max heart rate and the
  prompts to check in are hidden with the rest.
- **The list of health systems is up to date** as of December 21, with 69 more practices and health systems.

## 1.9.3

### Lab reports

- Five values a report works out from others have their standard codes: calcium corrected for albumin, FIB-4, HOMA-IR,
  the triglyceride/HDL ratio and calculated osmolality. A calculated osmolality is no longer filed with a measured one.
  Results already saved under these names join those tests' histories.

### Releases and CI

- A release waits for CI on its commit on main instead of running all of it again, so it needs half the Mac and
  Windows machines, and it still refuses an old sign-in check.
- CI needs one Mac fewer per run (the Mac installer check runs in the Mac test job), a test that fails is run again
  on its own and shows as a warning if it then passes, and jobs GitHub never gives a machine are retried three times,
  releases included.

## 1.9.2

- **Lab reports are filed under the standard test.** A report's "Lymphs", "EoS", "LDL Chol Calc (NIH)" or "Carbon Dioxide,
  Total" now lands in the same history as the same test from any other lab or portal, with what the report printed shown
  under it. The list of tests went from 67 to 139 (a full blood count with its differential, urinalysis, hormones,
  vitamins, metals), "Neutrophils" is the percent or the count by its unit, and the same test coded two ways is one
  history. A result nothing matches says it's a custom test.
- **Several photos or files are one report.** Choose them together or add pages afterwards; every page is kept with the
  results.
- **Many more report layouts are read.** Reports that print the value over the month it's from (Mito Health), portal
  printouts with the value on its own line, the range before the result, British spellings and units, a comma for the
  decimal point, titers and blood groups. A photo's row whose result couldn't be read is kept, empty and marked, instead
  of dropped.
- **The first photo after an update no longer takes a minute or two.** The Mac's text reader is made ready when the app
  starts, and a page is read about a third faster.
- **A report that doesn't say its day isn't saved under today.** The date is left for you to fill in.
- **Choosing a test, and zooming the page.** The list under the Test box is the app's own and knows the short names labs
  use; the page has zoom out, zoom in and back to fit, and pinch or Ctrl-scroll.
- **Any connected AI reads a report.** "Read with" now works with Claude Code, Codex CLI and Antigravity CLI as well as
  an API key or a local model, for photos, scans, PDFs and several files at once. The AI gets each page's text as read
  on this computer, plus a picture of each scanned page where it can take one, and never the file; an AI app gets no
  tools while it reads, your records included. A text-only model reads what this computer made of a photo. Long
  reports are read in parts, so they come back whole. Each row still points at its line on the page, a result the AI
  and this computer read differently is marked with both, and pages you add are read the same way as the rest.
- A code an AI gives for a test is kept only if it's one the app knows. A urinalysis' "Glucose: Negative" isn't filed
  under blood glucose. Total vitamin D is filed as the total and not as D3.
- **Garmin connects directly.** Make a Personal API key in Garmin Connect and paste it under **Sources**: steps,
  sleep with its stages and score, overnight HRV, resting heart rate, Body Battery, stress, VO2 max, weight and
  activities come in a few times a day. That's more than Garmin shares with Apple Health or Health Connect. A key lasts
  30 days to a year; when it runs out, Garmin asks to be reconnected, with a new one.
- **A portal connected here and its copy in Apple Health no longer compete.** An Apple Health export's health records
  now come in as one source per hospital or practice ("Kaiser Permanente (Apple Health)"), instead of all under "Apple
  Health Records". Where a portal is also connected directly, its live connection says what's current: a medicine it
  stopped or a problem it resolved no longer stays active because an older Apple Health copy still listed it. The copy
  still fills in anything the portal doesn't send. Exports imported before are folded into the new sources at the next
  import.
- **The same reading from two sources shows once.** Blood pressure from a portal using FHIR DSTU2 (as Apple Health often
  does) and from one using R4 had different codes, and showed twice; so did a visit with no visit number, and a result one
  lab coded differently from another (TSH, ALT, weight and others). Records already here are matched up in the
  background. Blood pressure was filed under a code that doesn't exist (85354-6); it's now the right one, 85354-9.

## 1.9.1

- **An owner can't lock themselves out of someone they look after.** Turning your own access to a person down to View, when
  nobody else managed them, left no one able to change or remove them. The server's owner now still can.

## 1.9.0

- **Timeline and Records can be filtered properly.** Type, date, source, clinician, place, result, status and, within one
  type, its kind (note type, visit type): several at once, each choice showing how many it would leave. They're made
  from what's on record, so any provider's chart gets the filters it has the information for. The search shows where in
  a record your words were found, Records can be sorted, and what's chosen stays in the page's address. On a phone
  it's one Filters sheet.
- **Notes, visit summaries and reports read like documents.** Headings, paragraphs, lists and tables come through from
  web-page notes, C-CDA documents and plain text, instead of one block of text with the spacing lost. Notes already
  here are read again in the background; ones a portal sent as web pages are fetched again at the next sync.
- **A report sent as a "lab result" is no longer spilled into the Timeline.** Some portals send a whole report, such as a
  sleep study, as one result titled "REPORT". It now shows once, under the report's name, and opens as its text.
- **Moving cards on the Overview is smooth.** The card itself moves, whole, and its chart isn't drawn again (it was a copy
  cut off and faded at the bottom). The others slide to where they'll end up, and an outline shows where yours lands.
  Escape puts it back.
- **Trends' topics are one clean switch,** and choosing another no longer moves the page.
- **The screen no longer flashes green or red when a notification goes away.**
- **AI apps on this computer show at once in Settings → AI.** Claude Code and Antigravity CLI were asked one question after
  another each time, close to 3 seconds. They're now asked together, and what was found last time shows straight away.
- **Apple Health exports from iPhones in any language import.** The Health app names the file inside its zip in the
  phone's language (`导出.xml` in Chinese), and only `export.xml` was looked for. A zip with clinical records in it
  imported those and left the readings out without a word; if a file holds only clinical records, the import now says so.
- **Phones get this computer's home address while a VPN or proxy is on.** Pairing and `syntropyhealth.local` gave the
  VPN's own address, which a phone can't reach. With a Tailscale exit node on, `syntropyhealth.local` wasn't announced.

## 1.8.2

- **Much less text on every page.** Pages no longer open with a sentence saying what the page is, settings no longer
  explain themselves in a paragraph under each row, and dialogs say what they do in a line or two. More than half of the
  app's longer explanations are gone or shortened: Settings, Sources, AI, backups, onboarding, Ask, Trends, Workouts
  and the dialogs behind them.
- **Explanations worth keeping sit behind an "i".** Point at it, tab to it or tap it to read what a setting means
  (what encryption does and doesn't protect, what a lost key costs, how device priority works). Escape closes it.
- **Kept as they were, only shorter:** the warning before anything is deleted or replaced, what goes to an AI and
  where, and that Syntropy Health doesn't give medical advice.
- **Settings → Security shows encryption as two rows**, your records and the key, each with its state and one action,
  in place of a block of text.
- **A phone reporting deleted readings no longer stops everything else from saving.** Finding each deleted reading went
  through every reading the person has, 9 seconds apiece with 1.4 million of them, and nothing else could be written
  until all were done: saves failed with "database is locked" and the app sat at full CPU. It now finds them directly.
- **Uploads and deletions that reach over years are stored a stretch of days at a time,** so other saves get their turn
  in between.
- **When a save gives up waiting for the database, the log says what it was waiting for:** how long, which write had it
  and for how long, or that it wasn't one of the app's own writes.

## 1.8.1

- **Codex CLI is held to your records more tightly.** Ask already ran it with no shell and no web search. It now also
  turns off the rest of what Codex gives a model by itself: opening an image file, helper agents, the apps and plugins
  connected to your ChatGPT account, a browser and the screen. What's left is the read-only lookups of your records.
- **On Windows, Ask won't run an Antigravity CLI older than 1.5.8.** Before that version Antigravity CLI on Windows
  skipped the check Ask uses to refuse its own tools (web search, shell, files), without saying so. Ask stopped the
  answer as soon as one of them finished, but by then it had run. Ask now asks you to update it (`agy update`) instead.
- **Codex CLI and Antigravity CLI are tested as the real programs on Windows, Mac and Linux.** Each is installed and run
  by Ask against a stand-in model that reaches for a shell command, a web search and a file before one of your lookups:
  the first three have to be refused and the last answered, with nothing of the question left behind. It runs weekly
  with the latest version of each, so a change in either tool shows up there first.
- **Add any document: a dentist's records, an eye exam, X-rays, a letter.** Dentists, eye doctors and many small
  practices have no portal to connect, so their records had no way in. **Add a document** on Records, or "Any other
  document" under Sources, keeps a PDF, photo or scan as it is (up to 32 MB), under the name, date, kind and sender you
  give it. Its text is read on your own computer, so search, Ask and the visit summary find what it says; a scan or
  photo needs the same reader lab reports use. Nothing is taken out of it as results: a lab report still goes through
  **Add lab results**, so its values join your trends. Documents you add can be deleted, and their file goes with them.
- **"Upload a lab report" on Trends opens the dialog.** The button was shown beside the lab results but did nothing
  when clicked; the one on Records worked.
- **Settings → AI is laid out in two parts.** "Ask" shows the AI that answers your questions and the ones connected,
  and one "Add an AI" button opens the three ways to add another, each saying what it costs and where your questions go:
  a model on your own computer, an AI plan you already have, or your own API key. "Other AI apps" (Claude Desktop, Cursor
  and others reading your records) is its own part below, no longer mixed in with them.
- **Antigravity CLI replaces Gemini CLI**, which Google retired for personal plans. Ask runs it limited to the read-only
  lookups of your records (its own web search, shell, files and helpers are refused), offers the models your account
  lists, and removes each question from Antigravity's saved conversations after the answer. If Gemini CLI was your
  default, choose an AI again.
- **Claude Code's model list includes Fable**, and the model menu shows an AI app's models by their own names.
- **The pairing QR code is no longer cut off.** With a long pairing link the code was drawn larger than its box, so its
  right and bottom edges were missing and a phone couldn't scan it.
- **A database that has been in use for a while gets encrypted.** Checking the encrypted copy compared row numbers in
  SQLite's own bookkeeping tables, which stop matching once the app has refreshed its statistics, so encrypting an
  existing database failed at every start and left it as it was. Those tables are now compared by what they hold;
  your own tables' rows still have to match exactly.
- **The bell in the Android app opens your alerts.** It opened Overview in the sheet instead, so alerts couldn't be read
  there and stayed marked as new. Fixed for the Android app already installed, and in the app's next version.

## 1.8.0

### Only paired devices reach your server

- **Other devices come in only through an encrypted door, and only once paired.** The computer the server runs on keeps
  `http://localhost:8000`, which now listens there and nowhere else. Phones and other computers connect over HTTPS on
  port 8443, with a key the server makes itself, and anything that isn't paired gets nothing past pairing: no pages, no
  sign-in screen. A laptop running the server on public Wi-Fi offers nothing to the people around it.
  See [who can reach your server](.github/NETWORK-MODEL.md).
- **Pairing proves the server.** The pairing screen shows a QR code that carries the server's key; a typed code makes
  the server prove it made the code before the phone sends it. Pairing codes are 12 characters. Phones paired before this
  version pair again once, with the next versions of the iPhone and Android apps.
- **Pair another computer from Settings → Security.** The Mac and Windows apps join a household server by pairing, and
  whoever uses them still signs in. The owner can let browsers on other devices pair too (off by default: a browser
  can't check the server's key, and shows a certificate warning).
- **A server with no screen is set up from another computer** with its setup code, shown by `syntropy-health info`.
- **Turning network access on or off no longer restarts the server.**
- **Docker publishes port 8000 to this machine only, and 8443 to the network.** Set `SYNTROPY_NETWORK_ADDRESS` to the
  address phones should use. **If your own compose file or `docker run` publishes `8000:8000`, change it to
  `127.0.0.1:8000:8000` and add `8443:8443`:** the server now turns away plain HTTP from anything but the machine
  running Docker, whatever the port mapping says. A reverse proxy needs `FORWARDED_ALLOW_IPS` set to its address.
- **`syntropy-health pair`** makes a code for another computer on a server with no screen, and
  `syntropy-health key new-door` starts over when the server's key for other devices can't be read.
- **Invitations and the setup code are 16 characters.** Wrong codes make one address wait without holding up anyone
  else, and the door closes connections that send nothing.
- The test that walks every route as someone who shouldn't get in had been checking only 4 of them since a FastAPI
  update. It checks all of them again.

### Fixes

- **Saving no longer waits behind the database's housekeeping while something is being read.** Emptying the database's
  log held every save for as long as it was willing to wait for an open read to finish: two seconds, and ten after a
  rewrite. It now waits a moment at a time and lets saves through in between.

## 1.7.3

- **Uninstalling on Windows no longer reports a failure when it worked.** The uninstaller stopped its own first step along
  with everything else running from the app's folder, so Windows and tools such as winget were told it failed (exit code
  -1) after the app had been removed.
- **Going back to the previous version after an update that won't start no longer fails on Windows when something holds
  the database for a moment.** An antivirus scanner or the search indexer could have the file open just after the server
  stopped, and Windows refused to move it. Putting the earlier database back now waits a few seconds for it.

## 1.7.2

Fixes from a review of the whole project. The first start after upgrading works out everyone's daily figures again and
reads stored records once more, so days and flags that were wrong are corrected.

### Phones and accounts

- **Paired phones check they're talking to their own server before they send their token.** A server now has an id
  (`server_id`) and answers `POST /api/devices/prove`, so the iPhone and Android apps (from their next versions) can
  tell it apart from another machine at the same address.
- **From a phone's Syntropy tab, what can't be undone or reaches everyone's records takes your password.** That covers
  removing someone, deleting data, scheduled backups, restoring, network access, installing updates, inviting someone,
  and changing where sign-ins and wearable refreshes go. Password guesses from a phone count toward the same limits as
  signing in. Browsers and the Mac and Windows apps are unchanged.
- A phone paired for a child no longer changes the parent's units, accent, terms or first-run steps.
- One malformed deletion from a phone no longer fails its whole batch.
- A large or compressed upload is read only from a paired phone or someone signed in, and a compressed one can't grow
  more than a hundredfold.
- **Behind a reverse proxy, set `FORWARDED_ALLOW_IPS` to the proxy's address, not `"*"`.** With `"*"`, forwarded
  addresses are no longer believed. Any one password stops after 20 wrong guesses in 5 minutes from anywhere but the
  server's own computer.
- Someone who leaves or is removed can no longer use their old password to bring back the encryption key.
- Another website can't send password guesses to the unlock page by pointing its own name at this computer.

### Your data and figures

- A day's total from Health Auto Export, sent again after you change time zones, replaces the first instead of doubling
  the day. Days already doubled are corrected after the upgrade.
- Water, food and other entries logged in two apps now add up for the day.
- A reading you remove stays removed when an Apple Health export or an export automation brings it back.
- Changing the source order in Settings works out merged ("Combined") days again.
- Sleep edited on an Android phone updates its stages and leaves no old ones behind.
- Export automations set to weeks, months or years no longer put a whole period's total on one day. Use hours or days.
- Sleep from an Apple Health export lands on the right morning when it was slept in another time zone. Import the
  export again to correct nights already imported.
- Goal progress counts every day of the week, so a day with nothing recorded counts as not met and breaks the streak.
- A blood pressure keeps the flags its source gave its systolic and diastolic, and is flagged as the worse of them.
  Blood pressures imported earlier from a C-CDA file stay unflagged.
- Records on pages a sync couldn't read are kept: a later page that fails no longer counts as the end of the results.
- Medications a health system names only by reference are read during the sync and shown by name.
- An eGFR given both for Black patients and for everyone else (as labs did until 2021) shows as two histories, not a
  change between them.
- A report's full text is no longer lost when stored records are read again. Reports re-read by 1.7.x lost it: a live
  connection fetches it again, but a file import can't.
- Date filters put a time given without a time zone on the day it says.
- Disconnecting a health system asks it to end the access it granted.

### Backups and upgrades

- **If you reinstalled after deleting your data folder or purging it, your backups may have left out the encryption key.**
  The first start of this version finds the key and records it, and backups include it again. Make a fresh backup
  after upgrading.
- `syntropy-health restore` won't run while the Mac or Windows app has the database open, and waits if the Keychain is
  locked instead of going ahead.
- Unlocking with your password after an update is no longer undone 25 minutes later.
- Scheduled backups no longer delete backups you made yourself in the same folder.
- Deleting everything (the apps' erase, or `install.sh --uninstall --purge`) removes every encryption key the data folder
  has had, and only those.
- The copies kept from before upgrades stay in the order they were made after they're encrypted.

### Ask and AI apps

- Reading a lab report with an AI no longer pauses the server, and an outside AI reads one only with the agreement of
  the person it's about.
- Gemini CLI keeps no transcript of questions asked in Ask, and old ones are cleared. Claude Code no longer sends the
  owner's own CLAUDE.md with everyone's questions.
- OpenAI-compatible AIs get the same answer-length limit as Anthropic, and one question sends a hosted AI at most about
  65,000 tokens of records.
- A password written into a model server's address is refused; one saved earlier is hidden from everyone.
- Only the owner can make the server look for agent apps again, and the MCP server an agent uses refuses to start
  unless it's limited to one person.
- Connecting an AI app gives access to one person's records by default. The "everyone" choice now says it includes
  people added later.

### On screen

- After switching person, the alerts bell shows only that person's alerts, never the last person's.
- Warnings from importing a FHIR or C-CDA file are shown, and an Apple Health import's progress stays on screen while
  sources sync.
- With a screen reader, Ask reads each answer once when it's finished, instead of re-reading it as it's written.
- Long titles without spaces wrap on phones instead of making the Timeline scroll sideways.
- A visit question that can't be saved stays in its box to try again.
- In **Sources → Phones & watches**, Get the app opens the iPhone app on the App Store, now that it's out.

### Robustness

- Range text padded with thousands of spaces, and lab-report images with many pages or huge sizes, no longer stall the
  server or exhaust its memory.

### Releases and CI

- A release only goes out from a tag on a commit that's on main, and its wheel is built with a pinned, hash-checked
  setuptools.
- The weekly directory refresh installs from the lock, and only a separate job that runs nothing from the repository
  holds the token that opens its pull request.
- The Docker refresh publishes the packaging it tested and never moves `:latest` back to an older release.
- The CLA check needs a signature from whoever opened the pull request.
- The 52 browser tests of Ask run in CI, and a test no longer starts failing on 15 September 2027.

## 1.7.1

A large release: records import and sync more completely, backups and upgrades are safer, and accounts, the phone
connection and AI access are tighter. Lines under each heading are what changed for someone upgrading from 1.6.0.
1.7.0 was tagged but stopped before it was published, so this is the first release with these changes.

- **Upload a lab report, on paper or as a PDF, from Sources, Records or Trends.** Drop in a PDF, a scan or a phone photo (HEIC too)
  and it's read on your computer, with nothing to install: the Mac and Windows apps use the reader built into the system, and the Docker
  image includes Tesseract. Each page is shown beside the rows it was read into, on a phone above them; choosing a row points out its
  line on the page, rows that were hard to read are marked, and results already on file for that test and day are pointed out and left
  out unless you say otherwise. Reports with results side by side in two columns are read in full. The original is kept once with the
  results, opens from any of them, and goes in exports and backups. Saving takes you to what you added. Sending a report to an AI stays
  optional and asks first, as before.

**The disclaimer is clearer about what it is.** Syntropy Health isn't medical advice, and that's now also stated in
`NOTICE` as additional terms under section 7 of the license. The first-run checkbox is an acknowledgment, not a condition
of the license, and the Terms on the website cover the website and sign-in relay.

### Your records are encrypted on disk

- **The database can be encrypted now**, with SQLCipher (AES-256), and so can its log, the copies kept before an upgrade or a
  restore, and files on their way into an import. A new install is encrypted from the start. Records already here wait until
  you choose *Encrypt my records* in Settings → Security, so you can make a backup first, and the next start does it. The Mac
  and Windows apps show progress: it took about 40 seconds for a 3 GB database on a recent Mac, including reading it back to check it. It's
  safe to interrupt, and if there isn't room for a second copy, or an AI app has the database open, it carries on
  unencrypted, says why in Settings → Security, and tries again at the next start.
- **The key is kept apart from the data where the system allows:** the Keychain on a Mac, Windows' protected storage on a
  PC. On Linux and Docker it stays in `secret.key` beside the data unless you set `SYNTROPY_KEY_FILE` or
  `SYNTROPY_SECRET_KEY`, and then encryption protects little: use full-disk encryption there. Settings → Security says which
  applies to you.
- **Moving to a new computer now takes a backup.** A copy of the data folder alone won't open elsewhere on a Mac or Windows PC.
  An encrypted backup holds the key, so its passphrase is all you need, whichever computer it's restored on.
- **Losing the key can lose your records for good.** The password of an owner of the server can bring it back, as can any backup
  made with this version (`restore FILE --key-only`) or a copy from `syntropy-health key export`. `syntropy-health key new`
  says plainly that it can't help a database it can't open. Keep a backup somewhere else.
- **Going back to an earlier version:** an update that fails goes back by itself, with your data, for the first ten minutes.
  After that, an earlier version can't read the database: `syntropy-health database decrypt FILE` makes a copy it can.
- **Old copies aren't reached.** Time Machine and other backups made before this update keep the unencrypted database until they
  expire or you delete them, and deleted files can survive on a disk. That's why FileVault or BitLocker still matters.
- **Everything in the data folder is private to the account running the server**, including what earlier versions left readable, and
  on Windows a data folder outside your profile gets an access list saying so.
- [What this protects, and what it can't](.github/SECURITY-MODEL.md), including a stolen laptop, a second account on the
  computer, a Docker host, and malware.

### People on one server

Everyone on a server shares one encrypted database. Passwords and sharing rules keep people apart, not encryption, and whoever
runs the server can read everything. Every route and AI tool was checked for reaching across people, and these are closed:

- **An invitation code stops working once whoever made it no longer looks after that person.** Redeeming one takes the person
  over and shuts out their carers, and someone removed could still have used a code they'd kept.
- **A phone paired for someone else no longer reads, or adds to, the conversations of the account that paired it**, or shows what
  that account asked an AI. It can't agree to an AI service or change preferences for that account, or export the person's data.
- **Making a backup from a phone's screens takes the password.** A backup holds everyone, and those screens open with the phone's
  token. A browser that signed in isn't asked again.
- **A sign-in at a health portal started before someone's access ended can't finish.**
- **Someone who can only view a person no longer sees in the access log who else has access to them.**

### How it feels to use

- **Trends charts are cleaner and easier to read.** The pointer only has to be near a value: mouse, finger and arrow keys
  all snap to the closest one, with its details beside it rather than over it. Axes follow the calendar. Medications and
  diagnoses are off until you turn them on, and sit in a row above the plot instead of across it. A new range or test keeps
  the chart on screen until the next one is ready.
- **Arrange the Overview by hand.** In Edit, pick a card up from anywhere, or drag any corner to snap it through the
  grid's widths and heights. Everything around it moves out of the way as it goes. Done saves at once. No card is
  shorter than the smallest height a corner gives it, and a number tile is exactly one row tall.
- **iPhone Duo.** In the iPhone app, dialogs keep to one side of the fold while the phone is partly open, and still fit
  above the keyboard after it opens or closes.
- **Nothing jumps.** Journal's new-entry dialog keeps one size between kinds, first-run steps and other dialogs ease to
  their new size, filters keep what's on screen until the new answer arrives, and pages are laid out before they appear.
- **Overview's small charts are coloured again, with round dots.**
- **Swiping no longer drags the whole Mac window.** ⌘[ and ⌘] go back and forward.
- **Search shows records as you type,** and the arrow keys and Enter choose one.
- **Removing a source says so straight away,** rather than looking as if nothing happened while a phone's years of samples are deleted.

### Records and portals
- Records' counts by kind change as soon as something is added or deleted, rather than on the next visit.
- On a phone's browser, Back closes Ask's list of conversations rather than leaving Ask.
- **Dialogs on a phone.** With a keyboard up they fit the space above it, so their title, buttons and the field being typed in stay in view, in the
  apps and in a phone's browser. In the apps the page goes out of focus behind them, and a screen that was left in light mode no longer flashes white on
  its way back to dark.
- **Ask works on Android.** With an AI connected it was a blank screen: Android's web view measured the screen's height as 0. A page that fills
  the screen now takes its height from the window, so this holds for Android apps already installed. Ask gives the conversation the room there is
  while a phone's keyboard is up. Android's Back closes a dialog, menu or panel before it leaves the page.
- **Ranges a lab writes in words are read.** "> OR = 30", "Normal: 30-100" and a lab's bands like "Deficient: <20; Sufficient: 30-100",
  which is how vitamin D often arrives, were kept as text, so the result had no range on its chart and was never compared with it. They're
  read now, including results already stored, and the record still shows what the lab wrote. Where a range can't be read, Trends shows the lab's
  words, and where none came, it says so. Out-of-range points stand out from a test's line: they're larger, and the line is no longer red too.

- **Documents are dated by the visit they document.** A portal's Encounter Summary carries the day it was generated, so a
  first download put years of visits on one day on the Timeline. Records already stored are corrected without another sync.
- **Tidier names from imports and reports.** A lab read from a PDF or photo is saved under the name the dialog shows
  ("Glucose", not "GLUCOSE"), and the visit summary names the clinic that keeps an imported file where the file says.
- **Health systems are easier to find.** Search works by whatever you call the place: the name on your bill, the portal
  you sign in to, your town, a short name like OHSU or MGH, or a misspelling. Saint and St, Mount and Mt, state names
  and apostrophes all match. The best match comes first, places you can connect ahead of the rest, and long lists can be
  narrowed by state. A hospital that belongs to a larger system finds the system and says why. The count above the
  search box says how many places you can connect today and how many more are listed but not available yet.
- **Six more EHR vendors are listed:** TruBridge and MEDHOST hospitals, and Greenway, ModMed, NextGen and Practice
  Fusion practices. Registration with them is under way, so they're marked *Not available yet* and suggest importing a
  record file; each one connects as soon as its client ID is built in.
- **The directory is cleaner and about 39,500 health systems strong.** Test systems, vendors' internal servers,
  placeholders and retired practices are gone, duplicates are merged, and a damaged directory file costs only that
  vendor's listings, with a note in Alerts. Sources shows the real size instead of "20,000+".
- **The VA and Indian Health Service are no longer listed.** Syntropy Health isn't pursuing their registration for now.
- **A records request letter.** If your clinic isn't listed or can't connect yet, Syntropy Health can write a letter
  for you to print and sign. Nothing typed into it is saved or sent.
- **Import C-CDA, CCD and XDM files.** Health summaries downloaded from a patient portal (`.xml` or an XDM zip) become
  ordinary records: allergies, medications, problems, results, vitals, immunizations, procedures and visits. Anything
  that can't be read in detail stays readable under Clinical notes, and the original is kept to download. Older Apple
  Health Records (DSTU2) files and bundles with only full URLs now import too. A file holding two people is refused, and
  an import says what it couldn't read.
- **Importing again is safe.** The same file twice says it was already imported, a newer file from the same place
  updates the earlier import, and two hospitals using the same record id both keep their results. Each Apple Health
  export updates one source.
- **Records can't be wiped by a bad answer.** A hospital answering with nothing, or with an error dressed up as an
  answer, no longer erases your records. A record only leaves when two complete answers agree, and it goes to *Removed
  by the source* under Sources, where you can put it back for a year.
- **Syncs are steadier and complete.** A short outage no longer asks you to sign in again; Syntropy tries again by
  itself. Long histories arrive whole instead of stopping at 2,500 per kind of record, a big chart carries on from where
  it stopped, and one failed page keeps what already came in. Exam, imaging, procedure, activity, therapy, social needs
  and functional status results are brought in where a hospital offers them. Choose *What came in* from a source's menu
  to see how each kind of record fared.
- **Reconnecting to someone else's chart changes nothing.** Syntropy says whose chart it was and offers to add it as a
  separate source. A twin's or sibling's chart asks what to do instead of replacing the first child's records. Visits
  that share an account number stay separate records.
- **Custom FHIR servers** added by anyone but the owner must use https on the public internet. An older custom source on
  a private address needs the owner to sign in to it again.
- **Lab results read true.** Large values no longer lose digits (a CK of 1250 no longer shows as 125), and results stay
  in the unit the lab reported next to the lab's own range. A result like "<0.5" stays a limit everywhere and is only
  flagged when the whole limit is out of range. Charts never mix units, and different spellings of one unit stay on one
  chart. Titers, urine ranges and other results that aren't a single number are kept. A urinalysis result titled just
  "Glucose" no longer joins your blood results.
- **Reference ranges fit the person.** A range for another sex or age, or a critical range, is no longer used as the
  normal range, and with several equal candidates no flag is computed. A test's history joins its different codes.
  Flagged results more than 18 months old are marked as older and left out of the bell.
- **Medications and problems follow one rule.** Older orders, holds and plans are listed as *May be out of date* with
  the reason, drafts and proposals under *Planned*, and strengths of one drug sit side by side. Possible diagnoses and
  ones with no stated status are shown under their own names. A medication, problem or allergy that one source marks
  inactive stays shown while another says active, with a note saying who said what.
- **Smaller record fixes.** Refused vaccines read as not given, upcoming visits show as upcoming, dates known only to the
  month or year are shown that way, amended notes and final reports update on the next sync, RTF and non-UTF-8 notes
  read properly, and records already stored are corrected once in the background after updating.
- **No more raw record IDs in place of names.** A clinician, location or organization named only by reference is left
  out instead of shown as an ID.
- **Correct your record.** Mark a medication as not taken or taken differently, mark any entry as wrong or not you, or
  add a note. What the source says is never changed; the visit summary, Ask, AI apps and exports show both, with yours
  labelled patient-reported. You can also add medications, supplements and allergies no source lists.
- **Documents are kept.** PDFs and images attached to notes and reports are kept with the record to open or download,
  and text in a PDF can be searched and read by Ask. Records of a kind with no special view, such as family history or
  referrals, are kept under *Other records*. A health summary that rules out only drug or food allergies says exactly
  that rather than "No known allergies".
- **Filter and search.** Records can be filtered by source, report type, note type, author and date, and a search finds
  several words in any order across note text, report text and clinicians. A visit links to its notes and results, and a
  result shows the one before it and links to its history.
- A file for someone born on a different day than the birth date held for this person is called out when it's imported, on Overview and on the visit summary, which no longer prints that patient's name beside this person's birth date.
- Records and Timeline can be narrowed to entries with a document or to your corrections, and Timeline can show other records.
- A medication or allergy name made only of spaces is stopped on the page.

### The visit summary and Overview

- **Ranges are stated honestly.** The visit summary and Overview count results as in range, out of range or not
  assessed instead of calling a result in range when no range exists, and simple written ranges like 70-99 are
  compared, including on results already stored. A lab's own flag, such as critical, is shown worded as what the lab
  reported.
- **A fuller summary.** It shows source and date on its rows and each result's previous value, says how much it left
  out, and adds home blood pressure and glucose, past surgery, imaging, smoking status and logged symptoms. Procedures
  not marked completed are listed separately with their status. Choose which sections it includes (remembered for each
  person), print it with cleaner page breaks, and on a phone the tables stack so dates stay visible.
- **Prepare for a visit** lists what's on record since a visit or date and keeps your own questions, which print on the
  summary. It covers allergies, vaccines, vital signs, reports, upcoming visits and every other kind of record.
- **New since you last looked** lists new visits, diagnoses, medications, notes and results with dates; a source's first
  import is one line. Your people shows everyone you can see, with what's new, what's out of range and how their sources
  are.
- **Sources say how current they are.** The Overview, alerts, Sources and visit summary state how old each source is and
  which kinds of records it couldn't fetch. After connecting, a panel says what came in and where to go next.
- **Overview starts with your medical record:** out-of-range results, medications, conditions and allergies come before
  wearable numbers. An Overview you've already arranged stays as it is. Timeline has year headings that stay on screen,
  Records is broken up by month, and a record that gives only a year sits under that year.
- Charts have a period control, home readings appear on the clinic blood pressure chart, and medications and diagnoses can
  be marked on any chart. Ages under 2 show in months, every vaccine is listed, and symptoms and doses you've logged can be compared with any
  measure, by days with and without them.
- Prepare for a visit now includes other records and documents kept with a record, and shows your own words beside an entry.
- An entry you marked as wrong or not you no longer counts as new, and in Prepare for a visit it is listed apart from the facts.
- The visit summary shows what you said about an entry on every table of entries, and has a section you can include for entries you corrected.
- A visit summary printed from a phone prints as a table.

### Insights and trends

- **What's changed states facts and connects nothing.** Notes that set sleep against mood or symptoms, hard training
  against HRV, or a measure against a medication's start are gone, and so is the Journal's Patterns list. Compare still
  puts any two things side by side, with the numbers and no verdict, for you to judge.
- **What's changed is quieter and more careful.** A change only appears when the numbers support it. Slow, sustained
  changes, such as weight moving steadily over two months, show again. Lab notes give the right direction, ignore tiny
  changes, describe slow drift over years, and mention when a result moves closer to its range or comes back in range.
  Old lab results stay on the out-of-range list marked with their age but no longer lead *What's changed*.
- **A new watch or ring isn't a change in you.** Syntropy Health says the device changed and compares each device only
  with itself. Adding your phone to your watch's steps doesn't count as a new device.
- **Trends shows your usual range** and marks when your device changed. On long ranges the big number is labeled as
  the latest day, and blood pressure with only one number shows a dash instead of an invented pair. Compare shows the
  numbers on the days that have both, with no verdict.
- **Training load** waits for four weeks of history before comparing, one glitched heart rate can't change your zones, a
  week off no longer makes a regular exerciser look new to training, and you can set your own maximum heart rate.
- Medications are marked on charts at their first order on record, not each renewal, and only say *Started* when the
  record says you took them. Hiding an insight hides it on your other devices. Blood oxygen in text sent to AI apps
  reads 96.5%, not 9650%.
- A lab trend shows one lab's range, never one lab's low limit with another lab's high limit.
- With no range on record, What's changed says a result was flagged by the lab rather than calling it outside a range.

### Ask and AI apps

- **Conversations have a panel of their own.** It sits beside the chat and folds away (⌘B or Ctrl+B), or slides over on a
  narrow window, with Pinned first, then Today, Yesterday and on back by month. Search looks through titles and what was
  said (⌘K or Ctrl+K). Rename, pin, export as Markdown or delete from each one's ⋯ or by right-clicking; a name you chose
  stays through later answers, and a pinned conversation is never the one the limit removes. In the phone app, Rename and
  Pin are in its Conversations menu.
- **More you can do with an answer.** Copy any answer, code block or table, regenerate the last answer, edit your last
  question and send it again, and jump back to the latest message after scrolling up. You can read another conversation
  while one is being answered, and what you were typing stays with its conversation.
- **Ask checks where your question is going.** If the AI changed in another window, nothing is sent and you can try
  again, and each answer names the AI that wrote it. Agreeing to send data outside your network is per company (or per
  server for an address you typed), asks again for a new one, and can be taken back in Settings → AI. A model that can't
  look things up is sent a summary of the record, so Ask asks you first and says when that's happening.
- **Answers are clearer about themselves.** One that was cut short says so and offers Continue; one the AI declined is
  removed with a plain message; answers that used no lookups say they weren't checked against the record. Errors keep
  your question and offer Try again. Ask no longer fails from the 13th question in a chat with Claude. Answers ending in
  a table keep their last row.
- **Claude Code says how to sign in again.** When its sign-in has run out, Ask and Settings name the command to run,
  `claude auth login`, and note that being signed in to the Claude app doesn't sign in the `claude` command.
- **Better with small local models.** They get fewer lookups and shorter results so your question isn't pushed out, and
  Settings explains how to give them more room. Servers that don't report a model's room get full lookups.
- **Everyone's access is separate.** Someone who isn't the server's owner chooses an AI for their own questions only;
  when the owner turns the assistant off, it's off for everyone. Each lookup Ask makes appears in the access log, and
  what was searched for shows only to the account that asked. The person's details no longer appear on Claude Code's
  command line, Gemini CLI won't run without its read-only policy, a saved key only goes to the address it was saved for,
  and changing a custom server's address without typing a key forgets the saved key.
- **MCP and AI apps read only who they should.** An AI app can only read the people its account can see, including when
  it looks up a record by id, and loses access when sharing ends. One that can read several people must say whose records
  it wants, and every result names the person. The access log shows whose records an app read, whether the lookup
  worked, and (to that member only) what was searched for.
- **Tokens and connections.** AI app tokens can stop working after 30, 90 or 365 days and are limited to 120 lookups a
  minute; existing tokens keep working until revoked. Requests from a web page on another site are refused, and without
  a password `/mcp` answers only to local names (add others to `SYNTROPY_ALLOWED_HOSTS`). The Claude Desktop setup reads
  one person's records by default, and `syntropy-health mcp --profile NAME` does the same from the command line.
- **Better results for AI apps.** Long answers come in parts instead of cut off, with older data reachable by date or by
  asking for the next part; long notes and lab text can be read to the end. Search finds a word inside a longer one
  ("diabetes" finds Prediabetes). Tools say when a metric, date or name is wrong and what would work. The Anthropic
  default is now Claude Sonnet 5.5. Text inside records is flagged to the AI as information, never instructions.
- The access log says Ask looked something up to answer a question.
- The question before using an outside AI says it sees your name and birth date too.

### Wearables and phone data

- **Later data corrects earlier data.** A later sync or phone upload now corrects a day's steps, revised sleep and
  readiness scores, WHOOP strain and edited workouts. After updating, cloud wearables re-fetch stored history a stretch
  per sync to fix older days. Totals re-sent by a Health export automation replace the last value instead of adding to it.
- **Units are right.** Glucose in mmol/L, weight in pounds, distances in miles or yards, height and waist in inches,
  water in fluid ounces and energy in kJ now show correct values, and stored rows are corrected.
- **Impossible readings are set aside.** A heart rate of 5000 or a date in 2105 is kept but left out of charts and
  averages. Trends says how many were left out and why, lists them, and lets you remove any for good, including from
  each measure's *Readings* button.
- **Sleep is cleaner.** Naps are separate from the night and appear as their own figure, a night that arrives in two
  parts lands on one day, and a doze in the evening or a long daytime sleep doesn't count as last night. WHOOP recovery,
  HRV, strain and energy land on the morning of the sleep they belong to. Each person can have a home time zone.
- **Daily numbers add up.** Daily heart rate isn't dominated by one workout, daily totals and detailed readings from one
  source don't add together, steps across midnight are shared between days, and totals sent an hour at a time all count.
- **Apple Health exports import fully.** Every kind of measurement the iPhone app sends comes in, the broken files iOS 16
  wrote are handled, a file that stops early keeps what was read, and the import says what it skipped. An export and the
  iPhone app no longer double-count distance or energy.
- **A refused sign-in shows.** If Oura, WHOOP or Google refuses access, Sources says so and the missing days are fetched
  once access is back. A Google project in Testing gets a plain explanation when its sign-in ends. A connected wearable
  can bring in older history from its menu.
- **Simulated wearables follow your time zone**, and simulated figures no longer fill gaps once a real device reports.
- One odd item or impossible date from a phone no longer fails a whole upload, and a nearly full disk raises an alert.

### Accessibility and design

- **Works from the keyboard and with screen readers.** Records, timeline events and list rows open with Enter, dialogs
  keep focus, menus follow the arrow keys, there's a skip link, and moving to a new section is announced. Charts describe
  their values in words and can be shown as a table; limit results keep their < or >.
- **Easier to read.** Muted and status text meet WCAG AA contrast in both themes, links in text are underlined, and
  health systems listed in capitals read normally. Red is used less, small trend lines are grey, and Sources has one
  main button.
- **Fewer surprises.** A dialog with something typed in it no longer closes on a stray click, an expired session shows
  the usual sign-in and keeps your check-in, a failed search says so with Try again, and double-clicking Save doesn't add
  a person twice. Switching sections no longer flickers. On phones, Back closes a record or panel instead of leaving the
  page. Dates with no time no longer show an invented 12:00 PM.
- **Plainer words.** Setup and Sources say "phone" rather than "iPhone" and link to the Android app; the empty Overview
  and Sources start with medical records and say your data is saved on the computer running Syntropy Health. Records
  show High and Low badges rather than "critical_low", and the access log names sources, people and AI apps.
- "Try simulated data" appears only in developer mode and asks first; Overview, Trends, Ask and Workouts say "Includes
  simulated data" until it's removed.

### Accounts and security

- **Phones pair to a person.** A phone paired by someone else no longer opens or feeds your record once you join, or
  when the person who paired it loses access; pair it again with your own sign-in. A phone paired for someone opens only
  that person and can't download a backup, create AI app access, change the password or share their data.
- **Owners and members.** The owner can hand the server to someone else or add another owner (Settings → People or
  `syntropy-health accounts make-owner NAME`), sees everyone who signs in without their health data, and can remove them.
  Anyone can delete their own account and data with their password. *Change access* now says exactly what it allows.
- **Forgotten passwords.** *Forgot your password?* shows the command that sets a new one on the computer running the
  server. People with the same name can each sign in, and `syntropy-health accounts` prints ids.
- **Sign-in is sturdier.** Passwords are stored with stronger settings and upgrade at the next sign-in, very common
  passwords are refused, wrong guesses only use up tries for that address, and browsers sign in again after six months.
  Settings → Security signs out one browser or all the others. Changing your password asks for it twice.
- **A new server can't be claimed from afar.** A server with no password yet no longer shows names or birth dates to the
  network. The first password is chosen nearby, or with a one-time setup code printed in the server's log, which also lets
  you set up a remote or Docker server from elsewhere. Behind a reverse proxy, a visitor can't pass as nearby by naming
  the proxy's address.
- **Sign-in links ask first.** Signing in to a health system, Oura or WHOOP stops and asks before sending anything to an
  address that isn't this computer or your own network, including Tailscale names ending in .ts.net. Addresses on your
  network stop on a page naming the address. Own domains and short names like `http://nas:8000` now finish a sign-in;
  behind a reverse proxy, pass on `X-Forwarded-Proto` and `X-Forwarded-Host`.
- **Wearable sign-ins are separate.** Setting up Google Health no longer breaks Oura and WHOOP; each has its own redirect
  address under Settings → Wearables, and Google refresh tokens only go to Google. If you keep your own Oura or WHOOP
  secret on your own relay, name it under *Your own relay* (https only). An Oura or WHOOP outage no longer asks you to
  reconnect.
- **Safer uploads.** Very large requests are refused before they're read, uploads need you to be signed in, and booby-
  trapped Apple Health files are refused or their oversized parts left out, with a message.
- **Cleaner logs and conversations.** Removing someone is logged with who did it, the access log shows backups and
  command-line password resets, AI conversations are deleted when their author is removed or loses access, and members
  no longer see folder paths from the owner's computer. The test simulator and API route map answer only in developer
  mode.
- **Syntropy Labs' registrations come with its releases only.** The Mac and Windows apps, the installers and the Docker
  image carry a key the sign-in relay and callback page check; a copy built from source, such as a fork, uses its own
  registrations and says how. The relay keeps serving releases from before the key for now.
- People who can only view no longer see controls they aren't allowed to use.
- Invited people are told their records are on the computer that runs Syntropy Health, not on their own device.
- Deleting a person also clears their words from the search index, so they don't travel in later backups.
- An archive that would unpack to more than the computer's memory can hold is refused.
- Test names, doctors' names and note types stay out of the server's log, as search terms already did.

### Backups, restoring and upgrades

- **One encrypted backup.** From Settings or `syntropy-health backup`, one file protected by a passphrase you choose
  holds everything, including the encryption key, so saved sign-ins come back on a new computer. Leaving it unencrypted
  takes an explicit choice and shows a warning. Pointing `backup` at an empty or wrong data folder is refused.
- **Restore with a safety net.** Restore from Settings, the first-run screen or `syntropy-health restore FILE`
  (`--check` tests a file and changes nothing; `--key-only` takes just the key). Nothing changes until you say so, and
  what it replaces is kept beside the data. Older backup zips still restore.
- **Scheduled backups** run daily or weekly to a folder you choose, keep the last few, and Alerts says when they fail or
  stop.
- **New exports.** Everything for one person in one file that another Syntropy Health can import, and an International
  Patient Summary (a FHIR document). FHIR exports keep medication names, codes and note text, say which source each
  record came from, and stay valid with hand-typed labs. CSV exports gain the missing columns, and the records CSV adds
  value as reported, comparator and reference as reported.
- **Deleting means deleting.** Deleted data is overwritten in the database file and cleared from the log soon after, new
  backups don't carry it, and deleting a person, their data or a source also deletes the pre-upgrade copies. Backups you
  already made still contain it, and the dialogs say so. *Delete all data* asks you to type DELETE.
- **Upgrades keep a copy.** Before upgrading its database, Syntropy Health keeps a copy in a pre-upgrade folder beside it
  and won't upgrade if it can't. Data from a newer version, a damaged database or an unusable data folder gets a plain
  explanation instead of a crash. A lost or wrong encryption key is explained as the key, not the password; a new one is
  only made with `syntropy-health key new`.
- **Health checks.** The database is checked for damage at start-up and daily, with a note in Alerts, and a damaged file
  isn't backed up. `/health` really checks the database can be read and written. If the data folder is moved or its drive
  unplugged, Syntropy says so instead of creating an empty database.
- **Steadier and faster.** The server keeps answering during long writes, phone uploads survive a power cut once
  acknowledged, and a first phone backfill no longer leaves gigabytes of extra disk in use. The Overview's numbers, Trends
  and insights are kept until the data behind them changes (63 ms to 2 ms with 1.9 million samples).
- On Linux, `sudo syntropy-health backup /a/folder` works and the file belongs to you.

### Installing and updating

- **Updates are checked before they install.** The install scripts and `syntropy-health update` check downloads
  against the release's published checksums, and the Mac app's signature is checked too. The Mac and Windows apps keep a
  copy of themselves until the new version has started; if it doesn't, they go back, restore your database, tell you,
  and don't retry that release for a day. `syntropy-health update` waits for the server to come back before saying it
  worked, and on the Linux service puts the previous version back if it didn't. Installers and `update` no longer fall
  back to installing source code when they can't find a release.
- **Windows updates work again.** The app couldn't read its own signature, so it refused every new version. Updates no
  longer turn Open at Login back on, the installer requires Windows 10 or later, and the background server no longer
  stops after 72 hours or when a laptop is unplugged.
- **Docker has the command.** `docker exec -it syntropy-health syntropy-health backup /data/backups` and `docker exec -it
  syntropy-health syntropy-health accounts reset-password NAME` work, and files they write stay usable by the server. The
  container no longer crash-loops on files restored as root, `docker-compose.yml` works on older Compose versions, and
  the image is rebuilt weekly with security fixes (`docker compose pull`). Make the data folder first with `mkdir data`.
- **Release files are verifiable.** Every release fixes the exact versions of its dependencies, release files carry a
  signed attestation (`gh attestation verify FILE -R EnriqueNeyra/syntropy-health`), and Pillow and pypdf moved past
  versions with published vulnerabilities.
- **Installers are safer to re-run.** If the connection drops mid-download nothing runs. Running an installer again keeps
  the server's port and address. `service stop` on a Mac really stops the server, `info` and `service status` no longer
  say "not installed" while the Linux service runs, and uninstalling removes only what the installer added.
- **Uninstalling asks about your data.** The Windows uninstaller asks (keeping it is the default); on a Mac, *Syntropy
  Health → Uninstall Syntropy Health…* quits, removes the login item and moves the app to the Trash. The README lists
  how to remove every kind of install.
- **The apps explain themselves.** If the app can't start it says why in the window; for a damaged database you can
  restore a backup, set the file aside and start fresh, or open the data folder, and nothing is deleted. If the usual port
  is busy it uses another until the next start. The first start after an update shows it's working. A full disk is
  named instead of the app closing silently.
- **Another site in the app's window** can't start programs, reach the app or pass itself off as the app, and always
  shows its name and a way back. The Mac app's way back from a sign-in works, and exports ask where to save.
- **Connecting to a health system no longer jumps.** On a Mac the sign-in opens in a sheet over the window, which stays on
  Syntropy Health, with the site's name, a Cancel button and nothing flashing white; when it's done the sheet closes and
  the page shows the result. In a browser and in the Windows and phone apps, a short message says where you're going
  first, and the page fades in when you come back.
- A Mac can join a household server by its Tailscale name. Reading photos of lab reports says what the apps need and
  works as soon as Tesseract is installed. Logs rotate instead of growing forever, and the server keeps running when its
  log can't be written. `syntropy-health --help` no longer shows "==SUPPRESS==".

## 1.6.0

- **The iPhone app feels like an iPhone app.** Pages tell the app what to draw natively, when the app says it can:
  title-bar buttons and menus, a message field above the keyboard, menus as action sheets, haptics. The app builds its
  tabs and More from the sections the server lists, so a new section reaches the app without an app update, and
  apps and servers of different versions keep working together.
- **Ask in the iPhone app is a native chat.** The conversation scrolls with the screen instead of inside a box, the
  message field sits above the keyboard and grows as you type, and the model, past conversations and New chat are
  title-bar menus.
- **The model menu opens at once.** Ask fetches it as the page loads, and the server reuses what it found (models on
  your network, AI apps signed in on this computer) while it looks again in the background.
- **Trends in the iPhone app no longer gets stuck on a chart.** Refreshing the Trends tab (or a change on another
  screen) showed the selected test's chart in place of the list, with no way back.
- In the iPhone app: no pinch or double-tap zoom, and no zoom on a focused field; a dragged Overview card stays under
  your finger; Sources is laid out like iOS settings; a workout opens as its own screen; dialogs end above the tab bar;
  Journal, Records and the visit summary have their main action in the title bar. Date fields fit their form on
  iPhone and iPad.

## 1.5.0

- **The Windows app opens.** It handed its window a PNG icon, which Windows' window toolkit can only read as an
  .ico: creating the window failed and nothing appeared, from the installer or the Start menu. Without the Microsoft
  Edge WebView2 Runtime it now opens in your browser (and says where to get the runtime), and a start-up problem shows
  a message instead of exiting silently. The release build now opens the Windows app and checks its window.
- **The Mac app leaves the Dock when its window is closed.** It keeps running in the menu bar, as before, but its Dock
  icon stayed too. It's now in the Dock (and ⌘-Tab) only while the window is open, and opened at login it starts in the
  menu bar alone.
- **Wearable syncs fill the gap after failures.** An Oura, WHOOP or Google Health sync started from the last attempt,
  so after more than three days of failed syncs (an expired sign-in, reconnected later) the days in between were never
  fetched. It starts from the last sync that worked; an Oura endpoint that errors fails the sync instead of counting
  as an empty success.
- **No more missing lab results in the Timeline.** A page that ended partway through a lab panel skipped the rest of
  it.
- **A long workout no longer stops the iPhone's workouts syncing.** A route of more than 100,000 points (a day-long
  hike) was refused, and the phone sent the same page again on every sync. Routes and heart rate are thinned to 20,000
  points, and over-long text is cut to fit.
- **The server stays responsive during big jobs.** Health-system and wearable syncs, FHIR file imports, changing the
  time zone, and deleting a person or a source's data no longer hold up every other request while they run.
- Dialogs close when you go to another page (one could stay over the next page); the goal dialog shows its choice;
  Overview's number tiles line up when one shows a goal; Records, Timeline and the health-system search show the
  answer to what was typed last; Workouts' weekly volume is charted in hours; Settings → Security names browsers, and
  the access log reads as words and names who connected a health system or wearable.
- Profiles: a birth date can be cleared, and names, dates and colors are checked when changed. The FHIR export's file
  name works for any name. A health system's access token is never sent to an attachment on another host.
- **Android phones send their health data too.** The new Syntropy Health Android app reads Health Connect (Fitbit,
  Pixel Watch, Samsung Health, Oura and other apps that write to it) and sends it to this server like the iPhone app
  sends Apple Health, with nothing in between. Pair it from **Sources → Phones & watches**; it shows as
  **Health Connect · *phone name***. Fitbit data from a phone is ranked with Oura and WHOOP for sleep and overnight
  vitals, and Samsung Health with the watches. Without Google's paid yearly security review, this is how Fitbit and
  Pixel Watch data reaches a server that doesn't bring its own Google Cloud app.
- **An iPhone paired again for someone else sends them its data.** Samples, workouts and journal entries keep
  HealthKit's own ids, which were unique across the whole server, so a phone first paired to the wrong person and then
  to the right one had everything counted as duplicates: the second person got nothing. They're now stored for each
  person, and still only once per person.
- **The iPhone app's companion mode feels more like the rest of iOS.** A chart picked in Trends opens as its own screen
  with the chart's name as its title and the app's back button, instead of replacing the list with an extra back link;
  the Visit summary drops its own back link too. Records' search runs across the screen with its filters in one row
  that scrolls sideways, like Journal's and Timeline's. Rows and buttons no longer stay highlighted after a tap on a
  touch screen. Screens that redraw in the background no longer lose a chart's line, a page that can't reach the
  server shows the app's own "can't reach your server" screen, an accent chosen on one screen recolors the others, and
  an account that joins from the iPhone goes straight to its data rather than a first-run welcome on every tab. In the
  app, Settings no longer offers a theme (it follows the iPhone's) and pairing no longer offers a link back into the
  app itself.
- The usual bedtime in the irregular-bedtime insight is shown in your own clock (8:57 PM rather than 20:57), and
  Settings → AI says "Choose an AI for Ask" when one is found on the computer but none is chosen yet, instead of "No AI
  connected yet" above it.
- **Workout humidity is a percentage again.** The iPhone app sent humidity from Apple's Workout app in hundredths of a
  percent (65% arrived as 6500); the server now reads both, and workouts already stored are corrected.
- **eClinicalWorks (healow) connections are one-time imports, and say so.** healow gives refresh tokens only to
  confidential apps, so access from a sign-in ends within minutes. A connection whose access has ended now shows as
  **Imported** with an **Update** button that signs in again, instead of a "Reconnect needed" warning that came back
  after every sign-in. Scheduled syncs leave it alone, a reminder to update arrives once a month and can be dismissed
  until the next one, and choosing an eClinicalWorks practice explains this before you sign in. Any other connection
  that can't renew its access (such as an Epic one whose registration failed) is treated the same way.

## 1.4.0

- **Oracle Health and eClinicalWorks (healow) health systems connect for real.** Syntropy Health's client IDs for both
  are built in, so choosing one takes you to its own sign-in, with nothing to set up. On October 3, 1,311 of Oracle
  Health's 1,319 organizations and 95% of a sample of 300 eClinicalWorks practices reached their sign-in; most of the
  rest are eClinicalWorks practices that don't offer patients online access. Whether eClinicalWorks keeps a connection
  syncing after the first sign-in (with a refresh token) isn't confirmed yet; if it doesn't, a later sync asks you to
  reconnect.
- The weekly sign-in check covers Oracle Health and eClinicalWorks too, so their health systems whose sign-in is broken
  are marked before you try, like Epic's.
- **athenahealth practices connect for real.** Syntropy Health's production client ID is built in, so choosing
  athenahealth takes you to its patient sign-in with nothing to set up.
- **athenahealth connections keep syncing.** Renewing access now sends the scope athenahealth requires, so a connection
  stays live past its first hour (athenahealth's refresh token lasts 90 days from its last use, and each sync renews
  it). The sign-in no longer asks for insurance coverage, which athenahealth refused outright, and medications are
  imported: athenahealth only answers a medication search that names the order's intent.

## 1.3.0

- **Health systems whose sign-in isn't working say so before you try.** A weekly check opens every Epic health
  system's sign-in, the way a browser would, and records the ones that fail. Choosing one now explains what's wrong
  (its sign-in page is broken, its server isn't answering, or it hasn't finished setting up Syntropy Health), offers to
  import a record file, and still lets you try. When another listing of the same health system works, it's suggested:
  UPMC's broken listing points to **UPMC Patient Portal**. Listings that work come first in search.
- **Kaiser Permanente connects again** in every region. Kaiser's sign-in page for all regions but Washington has been
  failing with "Page Not Found", while the same page spelled in lowercase works, so sign-in now goes there. This is a
  temporary workaround: it switches itself off once Kaiser fixes the page.
- **Kaiser's later pages of clinical notes are imported.** Kaiser writes its server name in capitals in the links to
  the next page (FHIR.KP.ORG), and a sync stopped there as if the link led to another server, marking it partial.
- **The health-system directory is current again**, from Epic's, Oracle Health's and eClinicalWorks's lists of
  October 3: 3 Epic health systems and 509 eClinicalWorks practices are new, and SGMC's address changed. A weekly job
  keeps it current from now on.
- Refreshing the directory no longer swaps two health systems that share a name (Memorial Health in Ohio and in Georgia),
  which would have shown a saved connection under the other one.

## 1.2.1

- **A way back from a health system's sign-in in the Mac app.** While the window shows another site, it has an
  ordinary title bar naming the site and a **‹ Syntropy Health** button that returns to the app (also Go → Back to
  Syntropy Health, ⇧⌘H). Before, the page filled the window with no way back but swiping or ⌘[.

## 1.2.0

- **Health systems connect for real.** Choosing Kaiser Permanente, or any Epic health system, takes you to its own
  MyChart sign-in. Before, a sandbox mode or client ID left in Settings sent it to Epic's test server instead.
- **Developer mode** (Settings → Developer) is now one switch. Off, every platform connects for real with its production
  client ID. On, each platform uses the mode you choose: the simulator, the vendor's sandbox, or production. Each platform
  has a separate sandbox and production client ID, and a client ID saved before this version moves to the mode it was
  saved for. In the environment, `EPIC_CLIENT_ID` and the like are production IDs; sandbox IDs go in
  `EPIC_SANDBOX_CLIENT_ID` and the like. **Verify** checks a production ID against a real health system's sign-in.
- **Health system search** shows full names instead of cutting them off. Health systems that can't be connected yet
  (vendors Syntropy Health isn't registered with) are marked, listed after those that can, and suggest importing a
  record file instead. Popular shows only ones that connect, and the SMART test server appears in developer mode only.
- Releases carry each app once, under its fixed name (`Syntropy-Health-mac-arm64.dmg`,
  `Syntropy-Health-windows-x64-setup.exe`), instead of a second copy with the version in its name.

## 1.1.2

- **Updates download again in the Mac app.** It couldn't verify GitHub's certificate, so installing an update failed.
  The app also reaches a Syntropy Health server at an `https://` address when joining one. Updating to 1.1.2 itself
  needs [downloading it](https://github.com/EnriqueNeyra/syntropy-health/releases/latest) once; later updates
  install themselves.
- Releasing is a pull request: merging a change to `APP_VERSION` tags it and publishes the release, with the changelog
  as its notes. Pull requests need one CI check, **CI passed**, which covers every job, and the tests also run on the
  newest Python.

## 1.1.1

- **Epic (MyChart) connects for real.** Syntropy Health is registered with Epic, so choosing an Epic health system
  takes you to its MyChart sign-in, with no client ID to set up. Health systems receive the app from Epic over time;
  until yours has it, signing in there won't work yet. Settings → Developer still switches Epic to
  Simulated or Sandbox.

## 1.1.0

### Insights across your sources
- The Overview opens with **What's changed**: a number drifting from your own normal (resting heart rate, HRV, sleep,
  steps, weight…), how your sleep lines up with the mood, energy and stress you check in with, symptoms against the
  night before, training-load jumps and HRV after hard days, lab results moving further out of range, measurements
  before and after a medication started, and goals kept. Each says what lined up, with its numbers, never a diagnosis.
- **Compare** under every Trends chart: any two measures day by day (wearables, check-ins, workouts), the same day, the
  day before or the next, with a scatter plot and a plain-language summary.
- Trends charts mark when medications started and conditions were diagnosed, including lab charts.
- **Goals** for any daily measure (at least or at most): a line on the chart, days met, streaks, a Goals card and
  progress on the Overview's number tiles.
- Trends goes back as far as your data (All), in weekly or monthly averages for long spans.

### Sleep and training
- **Sleep, night by night**: stages for each night, bedtime and wake time and how much they vary, the latest night
  stage by stage, and how your nights divide up against typical ranges.
- **Workouts**: training load this week against your usual (heart-rate-weighted), heart-rate zones, weekly volume,
  pace and heart rate over time and best efforts for each kind of workout, an icon per kind, and pace, zones and
  splits in each workout.

### Journal, Timeline and Ask
- The Journal shows patterns with your sleep and training, and offers your current medications when you log a dose.
- The Timeline includes symptoms, doses, notes and device alerts (ECGs, notifications) alongside records, with filters
  for workouts and check-ins.
- Ask keeps past conversations (**History**) on the server, per person and account, so they follow you between the
  computer and the iPhone app. The conversation kept in this browser before becomes the first one.
- AI apps get new tools: `get_insights`, `compare_measures`, `get_sleep_nights`, `get_training_summary`, `get_goals`.
- On phones, Journal is in the tab bar; Records moved under More.

### Updates and installing
- **Update notices**: once a day Syntropy Health asks GitHub whether a newer release is out (nothing about you or your
  records is sent) and tells the server's owner in Alerts and **Settings → General → Updates**, with how to update this
  installation. Checks can be turned off there, or for good with `SYNTROPY_UPDATE_CHECK=false`.
- The Mac and Windows apps **install updates themselves**: from Settings, from **Check for Updates…** in the app and
  menu bar or tray menus, or automatically while the window is closed with **Install updates automatically** on. The
  download is checked against the release's SHA-256 checksums (and, once the apps are signed, the developer's
  signature) before it's installed, and the app opens again the way it was.
- The Linux installer adds a daily timer that installs new releases when automatic updates are on.
- Installers and `syntropy-health update` install the **latest release** instead of the newest code on `main`.
- A **Docker image** for amd64 and arm64 (Raspberry Pi, ARM NAS boxes) at `ghcr.io/enriqueneyra/syntropy-health`:
  `docker compose pull` updates it, and no clone of the repository is needed.
- Releases include the Python wheel and `SHA256SUMS`, and a release's tag has to match the version in the code.

### Project
- A shorter README, with detailed install and configuration moved to [the setup guides](https://health.syntropylabs.io/setup/), a
  code of conduct, and richer package metadata.
- Release files and the Docker image carry signed build provenance (`gh attestation verify`, see
  [SECURITY.md](.github/SECURITY.md)), and the relay's `/health` names the commit it's running.
- Python 3.12 or newer is required. Dependencies are listed once, in `pyproject.toml`: `pip install -e ".[desktop]"`
  for the desktop app, `pip install --group dev` for tests and linting, and `./run.sh lint`.
- When a sign-in server can't be reached or an update fails unexpectedly, Settings shows a plain sentence; the details
  go to the log.

### Removed
- The upgrade for databases from the prototype that came before 1.0.
- The relay's older hand-off that put tokens in the address's query string.

### Ask
- Answers stream in as they're written, from API keys (Anthropic and OpenAI-compatible services, including models on
  your own computer) and from Claude Code and Gemini CLI. Text appears word by word with a caret, at a pace that keeps
  up with the model; tables appear a row at a time and bold or code never flashes raw symbols. Codex CLI answers arrive
  whole and are revealed the same way.
- **Stop** ends an answer mid-way (and the AI app running it on this computer); what was written so far is kept.
- Messages and lookups ease in; the conversation follows the answer unless you've scrolled up to read.
- The conversation fills the window and scrolls on its own: no second scrollbar for the page, in the browser and in
  the Mac app. A saved conversation opens at its latest message.

### Motion and finishing touches
- Switching sections cross-fades the window while the new page slides in; tabs and filters within a page cross-fade.
- Light and dark cross-fade instead of snapping, and changing the theme or accent no longer redraws the page or jumps
  back to the top. The system switching between light and dark fades too.
- Dialogs, drawers, menus and toasts ease in and out (toasts can be clicked away); buttons and chips respond to a
  press; keyboard focus moves into a dialog and returns to where it was when it closes.
- Charts draw themselves in the first time they appear: lines trace across, bars grow, sparklines wipe in. Redraws with
  fresh data don't replay it.
- Scrollbars are thin and follow the theme where the browser allows it.
- Everything above is turned off for people who ask their system for reduced motion.

### Fixed
- Settings → General → Time zone showed the first zone in the list (Africa/Abidjan) on a server running on UTC, and
  saving the page would have switched to it. UTC is now listed first, and the zone in use always appears.
- Lab results keep the precision the lab reported: a series reads 5.9, 6.0, 6.1 % rather than 5.9, 6, 6.1 %, and the
  reference range matches (4.0–5.6 %).
- The last date on daily bar charts no longer overlaps the one before it.
- The sleep chart's average and tooltips read in hours and minutes (avg 7h 13m) like the rest of the page, and a
  duration can no longer round to "7h 60m".
- Lab insights keep the lab's precision ("up from 6.0 %", not "6 %").
- The Overview's vitals card link reads "Vital trends" instead of "Vital trends 8".
- The visit summary capitalizes allergy criticality and insurance status.
- The step dots on first-run setup line up with the wordmark.
- Signing in again after locking no longer starts a second copy of the background alert checks.

### Improved
- When the server can't be reached (it's off, asleep, or you're on another network), pages say so in words and offer
  **Try again**, instead of "Failed to fetch". The start screen retries on its own when the network comes back, and a
  page whose code didn't load after an update offers **Reload**.
- Unexpected server errors answer with a sentence the app can show and are logged with their details, rather than a bare
  "Internal Server Error".
- `/` and `/health` answer `HEAD` requests, for uptime monitors (Uptime Kuma, Healthchecks and the like).

### Security
- The Content-Security-Policy now covers every address that shows the app, not only `/` (other addresses fall back to
  the same page), and the OAuth hand-off page at `/callback` gets its own strict policy allowing only its script, by
  hash.
- `Permissions-Policy` turns off the camera, microphone, location, payment and other browser features the app never
  uses; `Cross-Origin-Opener-Policy: same-origin` isolates its window.

### Project
- [SECURITY.md](.github/SECURITY.md): how to report a vulnerability privately, and what's in scope.
- Issue forms for bugs and ideas (with a reminder never to post health data), a pull request checklist, and Dependabot
  for Python packages and GitHub Actions.
- CI lints the Python code with Ruff (settings in `pyproject.toml`).

## 1.0.0

The first release: a self-hosted personal health record.

- **Health systems** through SMART on FHIR patient access (Epic, Oracle Health, eClinicalWorks and any FHIR R4 server),
  with PKCE, paged download, normalization to one set of units and de-duplication across institutions. A built-in EHR
  simulator with synthetic patients runs the whole pipeline until vendor registrations are in place.
- **Wearables**: Oura, WHOOP and Google Health (Fitbit, Pixel Watch), through a relay that completes the sign-in and
  keeps nothing; Apple Health through the iPhone app or an export file. Daily roll-ups choose one device per day.
- **Pages**: a customizable Overview, Ask, Trends (labs, vitals, heart, sleep, activity, body), Workouts, Journal,
  Timeline, Records, Sources, a printable visit summary and Settings.
- **Lab reports** from PDFs and photos of paper reports, read on this computer with Tesseract.
- **Households**: each person signs in with their own password and shares with others to view or edit.
- **AI**: models on your own computer, your own API key, Claude Code or Codex already signed in, or any MCP app, all
  read-only and logged.
- **Export**: FHIR R4 bundles, CSV, and full database backups.
- **Installs**: Mac and Windows apps, a Linux home-server installer (systemd), Docker, and `uv`/`pipx`.
