<!-- Thank you for your contribution! -->
## Changes

Fixes #. <!-- Provide issue number if exists -->

<!-- Please give a short brief about these changes. -->

## Checklist

If this is a user-facing code change, like a bugfix or a new feature, please ensure that
you've fulfilled the following conditions (where applicable):

- [ ] You've added tests (in `tests/`) added which would fail without your patch
- [ ] You've updated the documentation (in `docs/`, in case of behavior changes or new
features)
- [ ] You've added a news fragment (in `newsfragments/`).

If this is a trivial change, like a typo fix or a code reformatting, then you can ignore
these instructions.

### Adding a news fragment

Instead of editing the changelog, add a file named `<number>.<type>.rst` to
`newsfragments/`, where `<number>` is the issue number (or the PR number, if there's no
issue) and `<type>` is one of `feature`, `bugfix`, `doc`, `removal` or `misc`.
If, say, your patch fixes issue #999, add `newsfragments/999.bugfix.rst` containing:

`Fixed big bad boo-boo in the pytest plugin.`

See `newsfragments/README.rst` for details.
