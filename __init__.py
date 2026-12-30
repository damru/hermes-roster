"""Hermes Roster as a Hermes plugin: the `hermes roster` commands and, in the gateway, the autopilot. The tab is the other half (`desktop/plugin.js`, `dashboard/plugin_api.py`)."""
import argparse

from hermes_sdk import CliArgument, CliResult, Plugin

from .src.hermes_roster import app, autopilot, roster, store

plugin = Plugin()


def _argument(action):
    """The Hermes declaration of an argparse action. Values stay text and defaults stay unset: argparse converts them and fills them in when the command runs."""
    option = bool(action.option_strings)
    flag = isinstance(action, argparse._StoreTrueAction)
    return CliArgument(action.option_strings[0] if option else action.dest, action.help or '', flag=flag,
                       choices=tuple(action.choices or ()), optional=action.nargs == '?', repeat=isinstance(action, argparse._AppendAction))


def _argv(actions, args):
    """The command line that gives argparse the values `args` that Hermes parsed."""
    out = []
    for action in actions:
        value = args[action.dest]
        if value is None or value is False: continue
        if not action.option_strings: out.append(value)
        elif value is True: out.append(action.option_strings[0])
        else: out += [f'{action.option_strings[0]}={v}' for v in (value if isinstance(value, tuple) else (value,))]
    return out


def _declare(name, description, command):
    actions = [a for a in command._actions if not isinstance(a, argparse._HelpAction)]

    @plugin.cli_command(f'roster {name}', description, arguments=tuple(map(_argument, actions)))
    def run(ctx, args):
        try: return CliResult('', roster.main([name, *_argv(actions, args)]))
        except SystemExit as e: return CliResult('', e.code or 0)


_commands = next(a for a in roster.parser()._actions if isinstance(a, argparse._SubParsersAction))
for _help in _commands._choices_actions: _declare(_help.dest, _help.help, _commands.choices[_help.dest])


@plugin.setup
def setup(ctx):
    """In the gateway, starts the thread that runs the autopilot passes; it does nothing until the user switches the autopilot on."""
    if ctx.services.process_role in ('gateway', 'serve'):
        weights = store.default_weights()
        ctx.on_cleanup(autopilot.start(autopilot.state_path(weights), weights, app))
