"""The main menu: help, the page on using the dial, About and Quit."""

from gi.repository import Adw, Gio, Gtk

from config.identity import APP_ID, APP_NAME, APP_SUMMARY, ISSUES_URL, REPOSITORY_URL
from config_app.diagnostics_report import command_runner, program_version

HELP_URL = f"{REPOSITORY_URL}#readme"


def menu_button():
    menu = Gio.Menu()
    for label, action in (
        ("How to use the dial", "app.how-to"),
        ("Help on the web", "app.help"),
        (f"About {APP_NAME}", "app.about"),
        ("Quit", "window.close"),
    ):
        menu.append(label, action)
    return Gtk.MenuButton(icon_name="open-menu-symbolic", tooltip_text="Menu", menu_model=menu, primary=True)


def add_actions(app, how_to):
    """The actions of the menu and their keys. Quitting closes the window, so an
    editor with unsaved work can ask first."""
    for name, run in (("how-to", how_to), ("help", lambda: _show_help(app)), ("about", lambda: _show_about(app))):
        action = Gio.SimpleAction.new(name, None)
        action.connect("activate", lambda _action, _parameter, run=run: run())
        app.add_action(action)
    app.set_accels_for_action("app.help", ["F1"])
    app.set_accels_for_action("window.close", ["<Control>q", "<Control>w"])


def _show_help(app):
    Gtk.UriLauncher.new(HELP_URL).launch(app.get_active_window(), None, None)


def _show_about(app):
    Adw.AboutDialog(
        application_name=APP_NAME, application_icon=APP_ID, comments=APP_SUMMARY,
        version=program_version(command_runner()), website=REPOSITORY_URL, issue_url=ISSUES_URL,
        license_type=Gtk.License.GPL_2_0_ONLY, developer_name="Mariusz Pacek",
        developers=["Mariusz Pacek", "Lukáš Drahník (the original driver, asus-dialpad-driver)"],
        copyright="© Mariusz Pacek\n© Lukáš Drahník and the contributors of asus-dialpad-driver",
    ).present(app.get_active_window())
