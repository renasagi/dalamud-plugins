# Release privacy

The public build workflow supports CritLuck, Party Initials, Client Language
Override and InfoBar. Private source is
temporarily present on a GitHub-hosted runner. Only the audited plugin ZIP is
uploaded. Builds are manually dispatched; publication is off by default. Runs
with publication disabled test and audit the package without uploading an artifact.
The SDK is pinned by `global.json` so hosted builds use the locally validated compiler.

## Logging and credentials

- `FORBIDDEN_IDENTIFIERS` is required. Separate values with commas, semicolons or
  newlines. Each value is masked before cloning, building or auditing.
- Clone credentials are scoped to the clone step. The temporary key is deleted in
  a `finally` block after success or failure, and `.git` is removed before building.
- The SSH host key is pinned to [GitHub's published Ed25519 key](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints). Actions are pinned
  to commit hashes, and checkout does not persist a GitHub token.
- Restore, build, test and clone output is discarded, including error output.
  Failures report a generic message. Reproduce failures privately for diagnostics;
  do not enable raw public build logs or upload the workspace.
- The build job has read-only repository permissions. A separate publishing job
  receives only the sanitized archive, audits it again, and checks that its bytes
  were already normalized before making a new release. Existing assets are never
  silently overwritten. The GitHub write token is provided only to the publish step.

## Package checks

The sanitizer requires an identifier policy and accepts exactly the plugin DLL,
manifest and dependency JSON. It checks UTF-8 and both UTF-16 byte orders and
alignments, decoded JSON strings and keys, assembly identity metadata, paths,
email addresses, credential markers, debug information, signing identities and
repository provenance. It rejects installation-specific manifest data.

DLL text and parsed string literals match complete identifiers, so a short name
inside an unrelated ordinary word does not reject a package. Filenames, symbol
metadata, assembly attributes and JSON retain substring checks. Path, email and
credential checks apply to all text regardless of identifier boundaries.

ZIP timestamps are set to `1980-01-01 00:00:00`. Comments, extra fields, creator OS
and file attributes are removed. The output path is created only after the final
audit passes. Errors never include input filenames, paths or exception details.

Run the regression checks with .NET 10 and Python:

```sh
python tests/check_release_privacy.py
```

For a manual release, set `SANITIZER_FORBIDDEN_TERMS` privately and run:

```sh
dotnet run --project tools/ReleaseSanitizer -c Release -- input.zip output.zip https://github.com/renasagi/dalamud-plugins
```

Use a new output path. Never place real identifiers in tracked scripts, test
fixtures, command examples, commit messages or diagnostic reports.

These checks reduce accidental disclosure; they are not a sandbox for hostile
source code or a proof of anonymity. The runner must be trusted while it handles
source and secrets. GitHub records activity times and the account triggering a
workflow. Archive scans cannot establish what appeared in unavailable old logs.
