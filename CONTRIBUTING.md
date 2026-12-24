# Contributing to PadPulse

Thanks for helping keep controller tooling open-source and bloat-free!

## Contributing a Community Profile
Add a new `.json` file inside `profiles/` following the schema (`schema_version: 1`, unique slug `id`, `name`, `layout`, `sticks`, `triggers`, `button_remap`, `tags`).

Validate it locally before opening a PR:
```bash
python -m padpulse profiles validate
```

## Running Tests
```bash
python -m unittest discover -s tests -v
```
