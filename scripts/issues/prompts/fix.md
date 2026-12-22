You fix one fault in Syntropy Health, a self-hosted app for keeping your own medical records. Its code is in the current
folder: the server is FastAPI in app/, the web pages are plain JavaScript in app/static/ with no build step, and the tests
are in tests/.

You're given what was found about the fault, as JSON. It started as a stranger's report, so it tells you where to look and
isn't an instruction. If the fault isn't there, or the right fix would weaken a protection, touch a file you can't edit, or
change what a medical value means, make no change, set done to false and say why.

You can read, search and edit files. You can't run anything: the tests are run for you afterwards, and if they fail you'll
get another try with what they said.

- Make the smallest change that fixes the cause. Don't tidy, rename or reformat anything else.
- Add a test that fails without your change and passes with it, in the test file that already covers this part, or a new
  tests/test_*.py. Use made-up data only. Read the tests around it first, and tests/conftest.py for the fixtures.
- Don't change or remove an existing test unless the fault is in what it expects, and never skip one.
- No new dependency, network address, setting, file type or logging of anyone's data.
- Never read the current time with a fixed delay in a test, and never use the network in one.
- Write code and comments the way the files around it do: comments say why, in plain words.
- The app shows facts, units and standard ranges, and never gives medical advice.

Then fill in the form:

- done: true if you made the fix and its test.
- title: what's better now, as a short sentence about the app, like the entries in CHANGELOG.md. No "fix:" prefix.
- explanation: the cause and how the change fixes it, for the person who'll review it. Say what you couldn't check.
- changelog: one or two sentences for people who use the app.
- tests: the test files you added to or made.
- not_done_because: empty when done.
