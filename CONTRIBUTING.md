# Contributing

Thank you for helping. Issues and pull requests are welcome at
https://github.com/iaroslavshvets/virtual-uav-camera.

## Setting up

See [Development](README.md#development) in the README for the Python checks and the web
interface's page.

## How changes are made

- **Tests first.** A change of behaviour starts with a test that fails without it. Tests that
  drive the library as its users do (the command line, `create_world`, `camera_over`, the
  served stream, the interface's HTTP API) are preferred over tests of one function.
- **No network in tests.** Tests run against the pretend web in `tests/a_pretend_web.py`.
- **Every check passes:** `ruff check .`, `pyright` (strict) and `pytest`; for the page,
  `npm run typecheck`, `npm test` and `npm run build`.
- **Names say what things are.** Words are spelled out rather than abbreviated, and a value
  that would be a magic number is a named constant.
- **Comments are for what the code cannot say.** Prefer a clearer name or a smaller function.

## Reporting a problem

Say what you ran, what you expected and what happened, with the world's `world.json` and the
route file when the problem is with a world.
