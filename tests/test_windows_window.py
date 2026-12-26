"""What the Windows window does beside web pages (desktop/windows_window.py; tests/test_desktop_sites.py has those): where it
opens, its zoom, theme, menu and saved files. Against stand-ins, since WinForms and WebView2 only exist on Windows."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "desktop"))
import sites  # noqa: E402
import windows_window  # noqa: E402
from syntropy_desktop import Prefs  # noqa: E402
from tray import WINDOWS_TITLES, WindowsTray, _labels  # noqa: E402

HOME = "http://localhost:8000"
SMALL = (0, 0, 1280, 752)                # 1280 by 800, less the taskbar
BIG = (0, 0, 2560, 1392)
LEFT_OF_IT = (-1920, 0, 1920, 1032)      # a second screen, on the left


def whole(rect, area):
    x, y, width, height = rect
    return area[0] <= x and area[1] <= y and x + width <= area[0] + area[2] and y + height <= area[1] + area[3]


# ----------------------------------------------------------------- where it opens
@pytest.mark.parametrize("area", [SMALL, BIG, (0, 0, 1366, 720), (0, 48, 1024, 720)])
@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5, 2.0])
def test_the_first_window_is_whole_and_centered(area, scale):
    x, y, width, height = rect = windows_window.placement(None, [area], scale)
    assert whole(rect, area)
    assert abs((x - area[0]) - (area[0] + area[2] - x - width)) <= 1 and abs((y - area[1]) - (area[1] + area[3] - y - height)) <= 1


def test_a_large_screen_gets_the_usual_size():
    assert windows_window.placement(None, [BIG], 1.0)[2:] == windows_window.SIZE


def saved(x, y, width, height):
    return {"x": x, "y": y, "width": width, "height": height, "maximized": False}


@pytest.mark.parametrize("at", [(200, 60, 1000, 640), (-1500, 100, 1100, 700), (2000, 300, 1200, 800)],
                         ids=["the main screen", "the second screen", "partly off the edge, as it was left"])
def test_it_opens_where_it_was_left(at):
    assert windows_window.placement(saved(*at), [BIG, LEFT_OF_IT], 1.0) == at


@pytest.mark.parametrize("at", [(-1500, 100, 1100, 700), (200, -900, 1000, 640), (200, 1390, 1000, 640), (2550, 60, 1000, 640)],
                         ids=["that screen is gone", "above", "below", "a sliver"])
def test_a_place_nobody_could_reach_is_given_up(at):
    rect = windows_window.placement(saved(*at), [BIG], 1.0)
    assert whole(rect, BIG) and rect == windows_window.placement(None, [BIG], 1.0)


@pytest.mark.parametrize("scale", [1.0, 1.5])
def test_a_place_from_a_larger_screen_or_smaller_scaling_is_made_to_fit(scale):
    # At 150%, the smallest window is wider than this one was: it ran off the edge of the screen, close button and all.
    assert whole(windows_window.placement(saved(200, 60, 1000, 640), [SMALL], scale), SMALL)
    assert whole(windows_window.placement(saved(100, 60, 2000, 1200), [SMALL], scale), SMALL)


@pytest.mark.parametrize("junk", ["left", [1, 2, 3, 4], {}, saved("a", 0, 1000, 640), saved(0, 0, 0, 0), saved(True, 0, 1000, 640),
                                  saved(0.5, 0, 1000, 640)])
def test_a_damaged_setting_is_ignored(junk):
    assert windows_window.placement(junk, [BIG], 1.0) == windows_window.placement(None, [BIG], 1.0)


class Form:
    def __init__(self, state="Normal"):
        self.WindowState = state
        self.Bounds = SimpleNamespace(X=10, Y=20, Width=1000, Height=640)
        self.RestoreBounds = SimpleNamespace(X=30, Y=40, Width=1100, Height=700)


@pytest.fixture
def win(tmp_path):
    w = windows_window.WindowsWindow(SimpleNamespace(uid="x"), sites.Location(lambda: HOME), lambda: HOME, lambda m: None, lambda: None,
                                     prefs=Prefs(tmp_path))
    w.kept = lambda: json.loads((tmp_path / "desktop.json").read_text()) if (tmp_path / "desktop.json").exists() else {}
    return w


def test_the_place_is_kept_and_a_maximized_window_keeps_the_size_under_it(win):
    win.keep_place(Form())
    assert win.kept()["window"] == {"x": 10, "y": 20, "width": 1000, "height": 640, "maximized": False}
    win.keep_place(Form("Maximized"))
    assert win.kept()["window"] == {"x": 30, "y": 40, "width": 1100, "height": 700, "maximized": True}
    win.keep_place(Form("Minimized"))       # quitting from the taskbar: what it was before still counts
    assert win.kept()["window"]["maximized"] is True


# ----------------------------------------------------------------- zoom, theme and menus
def test_zoom_is_kept_but_not_one_chosen_on_another_site(win):
    win.keep_zoom(SimpleNamespace(ZoomFactor=1.2500001))
    assert win.kept()["zoom"] == 1.25
    win.away = True
    win.keep_zoom(SimpleNamespace(ZoomFactor=2.0))
    win.away = False
    win.keep_zoom(SimpleNamespace(ZoomFactor=9.0))
    assert win.kept()["zoom"] == 1.25


@pytest.mark.parametrize("source,message,listened", [
    (HOME + "/#/settings", {"type": "theme", "theme": "dark"}, True),
    ("https://mychart.example.org/", {"type": "theme", "theme": "dark"}, False),
    ("about:blank", {"type": "theme", "theme": "dark"}, False),
    (HOME + "/", {"type": "problem-fresh", "theme": "dark"}, False),
    (HOME + "/", {"type": "theme", "theme": "<b>"}, False)])
def test_a_page_can_only_say_which_theme_it_shows(win, source, message, listened):
    win.form = lambda: SimpleNamespace(update_title_bar_theme=lambda: None)      # what's painted needs Windows
    win.page_said(source, message)
    assert win.dark is (True if listened else None)


def item(name, kind="Command"):
    return SimpleNamespace(Name=name, Kind=kind)


class Items(list):
    Count = property(len)

    def RemoveAt(self, index):  # noqa: N802
        del self[index]


@pytest.mark.parametrize("names,left", [
    ("emoji - undo redo - cut copy paste pasteAndMatchStyle selectAll - webCapture inspectElement",
     "undo redo - cut copy paste pasteAndMatchStyle selectAll"),
    ("openLinkInNewWindow saveLinkAs copyLinkLocation - share", "copyLinkLocation"), ("back forward reload - saveAs print", "")])
def test_the_menu_only_edits_and_copies(names, left):
    items = Items(item("other", "Separator") if n == "-" else item(n) for n in names.split())
    args = SimpleNamespace(MenuItems=items, Handled=False)
    windows_window.trim_menu(None, args)
    assert " ".join("-" if i.Kind == "Separator" else i.Name for i in items) == left
    assert args.Handled is (left == "")          # an empty menu isn't shown


# ----------------------------------------------------------------- choosing a folder (tests/e2e/test_windows_folder.py: the page's side)
@pytest.fixture
def folders(win, monkeypatch):
    """The window with a page that has a folder input, and a person who chooses `seen.folder` in the dialog."""
    seen = SimpleNamespace(calls=[], asked=0, folder="E:\\", page='{"result": {"type": "object", "objectId": "7"}}')

    def devtools(_core, method, params, done):
        seen.calls.append((method, json.loads(params)))
        done(seen.page if method == "Runtime.evaluate" else "{}")

    def ask():
        seen.asked += 1
        return seen.folder

    monkeypatch.setattr(windows_window, "devtools", devtools)
    win.keys, win.on_ui, win.ask_folder = SimpleNamespace(core=object()), lambda fn: fn(), ask
    return seen


def test_a_chosen_folder_goes_to_the_input_that_was_clicked(win, folders):
    # WebView2's own dialog ends with "Upload 30 files to this site? ... Do this only if you trust the site."
    win.page_said(HOME + "/#/scans", {"type": "choose-folder"})
    assert folders.asked == 1
    assert folders.calls == [("Runtime.evaluate", {"expression": "window.syntropyFolderInput"}),
                             ("DOM.setFileInputFiles", {"files": ["E:\\"], "objectId": "7"})]


def test_choosing_no_folder_does_nothing(win, folders):
    folders.folder = None
    win.page_said(HOME + "/#/scans", {"type": "choose-folder"})
    assert folders.asked == 1 and [method for method, _ in folders.calls] == ["Runtime.evaluate"]


def test_only_the_apps_page_with_an_input_asks_for_a_folder(win, folders):
    win.page_said("https://mychart.example.org/", {"type": "choose-folder"})
    win.away = True
    win.page_said(HOME + "/", {"type": "choose-folder"})
    assert folders.calls == []
    win.away = False
    folders.page = '{"result": {"type": "undefined"}}'       # its page has gone
    win.page_said(HOME + "/", {"type": "choose-folder"})
    assert folders.asked == 0


# ----------------------------------------------------------------- saving a file
class Event(list):
    def __iadd__(self, handler):
        self.append(handler)
        return self


def download(win, chosen, away=False):
    said, scripts = [], []
    operation = SimpleNamespace(State="InProgress", InterruptReason="FileNoSpace", StateChanged=Event())
    args = SimpleNamespace(ResultFilePath="C:\\Users\\x\\Downloads\\records.csv", DownloadOperation=operation, Cancel=False, Handled=False)
    form = SimpleNamespace(browser=SimpleNamespace(webview=SimpleNamespace(ExecuteScriptAsync=scripts.append)))
    win.away = away
    win.ask_where = lambda _form, name: said.append(name) or chosen
    win.say = lambda _form, title, _text: said.append(title)
    win.save_download(form, args)

    def ends(state):
        operation.State = state
        for handler in operation.StateChanged:
            handler(operation, None)

    return SimpleNamespace(args=args, said=said, scripts=scripts, ends=ends)


def test_a_saved_file_is_said_in_the_page_and_edges_list_stays_away(win):
    got = download(win, "D:\\It's \"mine\"\\größe.csv")
    assert got.said == ["records.csv"] and got.args.Handled and got.args.ResultFilePath.endswith("größe.csv")
    got.ends("Completed")
    assert len(got.scripts) == 1 and "syntropy-download" in got.scripts[0] and json.dumps("größe.csv") in got.scripts[0]


def test_a_download_that_fails_is_said_and_a_cancelled_one_isnt(win):
    got = download(win, "D:\\records.csv")
    got.ends("Interrupted")
    assert got.said[-1] == "records.csv wasn't saved" and got.scripts == []
    got = download(win, None)
    assert got.args.Cancel is True and got.said == ["records.csv"]


def test_another_sites_download_keeps_edges_own_list(win):
    got = download(win, "D:\\letter.pdf", away=True)
    got.ends("Completed")
    assert got.args.Handled is False and got.scripts == []


# ----------------------------------------------------------------- the icon near the clock
def test_the_tray_words_its_menu_as_windows_does():
    known = {action for state in ({"lan": True, "login": False, "away": False}, {"joined": "Home"}) for action, _, _ in _labels(state)}
    assert set(WINDOWS_TITLES) <= known
    assert all(title[1:] == title[1:].lower() for title in WINDOWS_TITLES.values())


def test_where_the_window_went_is_said_once_ever(tmp_path, monkeypatch):
    shown = []

    class Icon:
        def __init__(self, *_a, **_k): ...

        def notify(self, text, title):
            shown.append((title, text))

    menu = SimpleNamespace(SEPARATOR=None)
    monkeypatch.setitem(sys.modules, "pystray", SimpleNamespace(Icon=Icon, Menu=type("Menu", (), {"__init__": lambda self, *a: None, **vars(menu)}),
                                                                MenuItem=lambda *a, **k: None))
    for _start in range(2):
        tray = WindowsTray({}, lambda: {"lan": False, "login": False}, lambda: None, Prefs(tmp_path))
        tray.hidden_hint()
        tray.hidden_hint()
    assert len(shown) == 1 and "still running" in shown[0][0]
