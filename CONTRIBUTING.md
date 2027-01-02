# Contributing to M.O.N.D.A.Y.

Thanks for helping improve M.O.N.D.A.Y. Contributions can include bug fixes,
tests, documentation, accessibility improvements, and carefully scoped
features.

## Before you start

1. Search [existing issues](https://github.com/sambhav-007/M.O.N.D.A.Y/issues)
   before filing a duplicate.
2. For a substantial feature, open an issue first with the use case and proposed
   behavior so the scope can be discussed.
3. Keep changes focused. Do not include unrelated formatting or cleanup.

## Development setup

The project supports Python 3.11 and newer. The current install and offline
test run were verified with Python 3.14.

```powershell
git clone https://github.com/sambhav-007/M.O.N.D.A.Y.git
cd M.O.N.D.A.Y
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Enable the repository's secret-guard hook once per clone:

```powershell
git config core.hooksPath .githooks
```

## Tests

Run the offline suite before opening a pull request:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -q
```

Network-dependent tests are opt-in. Do not make ordinary tests depend on live
third-party services; mock or record external responses. Tests should not
perform real desktop actions, send messages, change system settings, or access
personal data.

Tests marked `real_audio` use Windows SAPI and local recognizer models. Run them
separately when those local engines are available:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -q -m real_audio
```

For documentation-only changes, check links and run:

```powershell
git diff --check
```

## Implementation guidelines

- Follow the existing patterns and keep agent results truthful. Do not report an
  action as successful unless it actually completed.
- Preserve explicit approval requirements for gated actions. Do not add a
  client-controlled approval bypass.
- Keep secrets out of source, tests, logs, screenshots, and pull request
  descriptions. Put local credentials in `.env`; never commit that file.
- Update directly related documentation and add focused tests for behavior
  changes.
- For UI changes, include a screenshot or a short description of the visual
  result in the pull request.

## Pull requests

Include:

- A concise summary of the problem and change.
- The test commands run and their results.
- Any limitations, configuration requirements, or user-visible changes.
- Screenshots for visible UI changes, with private data removed.

Keep pull requests small enough to review, and respond to feedback in the
discussion thread.

## Licensing

The M.O.N.D.A.Y. open-core software is licensed under the **Apache License, Version 2.0** (see [LICENSE](LICENSE) and [NOTICE](NOTICE)). By submitting a pull request, you agree that your contributions are licensed under Apache 2.0. Brand marks and commercial-tier extensions remain separate as described in `NOTICE`.
