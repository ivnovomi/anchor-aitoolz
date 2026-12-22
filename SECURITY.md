# Security policy

ANCHOR reads files that agents and people write, so we take input handling seriously: the YAML reader rejects anchors, aliases, tags, merge keys and oversized input, and every write is atomic.

## Reporting a vulnerability

Please **do not open a public issue**. Use GitHub's [private vulnerability reporting](https://github.com/ivnovomi/anchor-aitoolz/security/advisories/new) instead.

You will get an answer as soon as possible. ANCHOR is a small project in alpha, so please be patient.

## Supported versions

Only the latest release receives fixes while ANCHOR is below 1.0.
