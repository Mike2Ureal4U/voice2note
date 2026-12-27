# Security and privacy

Use the local web interface only on a trusted computer. Keep it bound to loopback.
Avoid untrusted links. Only import materials you intend to keep in the database
and configured vault. The app may export notes before you review them.

Keep credentials, OAuth tokens, project mappings, recordings, exported notes,
databases and machine-specific settings outside Git. Use the example files for
setup. Use a GitHub no-reply address for both author and committer.

Before pushing, run the following from the repository root.

    git status --short
    git diff --cached
    python tools/check_privacy.py HEAD

The checker inspects Git history for local files, personal commit addresses and
selected credential patterns. It cannot detect every sensitive string. Review
changes manually too. To enable the included hook for this checkout, first
check for existing hooks, then run the following command in Git for Windows.

    git config --local core.hooksPath .githooks

If a credential is published, revoke it at the provider before cleaning history.
Report security issues privately to the maintainer. Never paste keys, personal
notes or private repository logs into a public issue.
