<!--
Copyright: (c) 2026, Richard Lynch
SPDX-License-Identifier: GPL-3.0-or-later
-->

# richard_lynch.common

Generic building blocks for Ansible estates: a small library for writing
HTTP-API modules, two controller-side lookups, a filter, and ten roles. Nothing
in this collection names a host, an address, a domain or a vault: everything
estate-specific comes from the caller's inventory.

## Install

Use ansible-core 2.19 or newer. In the estate, select the approved OpenArtifact
Galaxy v3 group as the only server. Use read-only access and keep credentials
out of the project. Run this command once the release is available there.

```sh
ansible-galaxy collection install richard_lynch.common:1.2.1
```

To pin the collection in `requirements.yml`, use

```yaml
collections:
  - name: richard_lynch.common
    version: "1.2.1"
```

To use public Ansible Galaxy instead, choose it explicitly as the only server.
Check that the version and all dependencies are available before running the
same command. Publication to Galaxy can lag behind an internal release.
Stop on a checksum mismatch.

### Recover from GitHub Releases

From the GitHub release tagged `v1.2.1`, download `richard_lynch-common-1.2.1.tar.gz`
and `SHA256SUMS` into an empty directory. Use the collection asset, never a source
archive. Compare the SHA-256 with your independently reviewed release pin.
The checksum file alone only checks the download.

For a complete offline install, put these dependency archives in the same directory.
Obtain the original packages from a trusted snapshot and verify every digest against
`ansible/collections.lock.json` from the reviewed release commit. The lock records
the versions used for testing. Other versions allowed by `galaxy.yml` may also work.
With an empty collection path, run

```sh
sha256sum --check --strict SHA256SUMS &&
ansible-galaxy collection install --offline -p ./collections \
  ./richard_lynch-common-1.2.1.tar.gz \
  ./community-general-13.5.2.tar.gz \
  ./community-library_inventory_filtering_v1-1.1.5.tar.gz &&
ansible-galaxy collection list -p ./collections
```

Check every installed name and version before using `./collections`.

## Contents

### Plugins

| Plugin                        | Type         | What it does                                                                                                                                         |
| ----------------------------- | ------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| `onepassword_cached`          | lookup       | `community.general.onepassword` with a local JSON cache (mode 0600), so each item is fetched from 1Password once; `missing=empty` for optional items |
| `reachable_host`              | lookup       | picks the first of a roaming host's DNS names that answers, probing the address from a direct DNS query rather than a possibly stale system resolver |
| `onepassword_refs`            | filter       | lists the `onepassword_cached` reads in a YAML text, for a preflight that checks every item exists before a run changes anything                     |
| `http_connection`             | doc fragment | the shared documentation for the connection options below                                                                                            |
| `module_utils` (package)      | module_utils | `COMMON_API_VERSION` and `require_common()`, the version contract dependent collections check                                                        |
| `module_utils.transport`      | module_utils | `Transport`, `FetchUrlTransport(module)`, `UrllibTransport`, `retry`, `call_api`, `wait_for`, `join_url`, `bearer`                                   |
| `module_utils.args`           | module_utils | `http_argument_spec()`, the argument spec matching `http_connection`                                                                                 |
| `module_utils.errors`         | module_utils | `ApiError` and its subclasses, `TransportError`, `interpret_status`                                                                                  |
| `module_utils.redact`         | module_utils | `redact()` and `learn_secret()` for everything a module returns or fails with                                                                        |
| `module_utils.desired_state`  | module_utils | the `Resource` protocol and `DesiredState(...).run()`: read, normalize, plan, check/diff, write, read back                                           |
| `plugin_utils.reachable_host` | plugin_utils | the pure decision logic behind the `reachable_host` lookup                                                                                           |

### Reading through 1Password Connect

Set `onepassword_connect_host` and either `onepassword_connect_token_file` (a file containing
only the token) or `onepassword_connect_token` to choose Connect. Supply the token variable from
a source that is not logged, such as an encrypted variable or a task with `no_log: true`. These
settings can also be lookup arguments and are never read from the environment. Every Connect read
requires a `vault`. A read that Connect fails or refuses is always an error and never falls back to the service
account; `missing=empty` returns an empty string only for a read that returns no value.
A setting that is given but empty is an error too, not a way to switch Connect off. Give the
variables literal values: a template inside a variable that feeds a lookup option may not be
rendered, so pass a templated value as a lookup argument instead.
Use `-e onepassword_connect_disabled=true` to switch this run back to the service account; the
lookup warns when it does so, and fails if `OP_CONNECT_HOST` or `OP_CONNECT_TOKEN` is exported,
because the `op` CLI would then still read through Connect. Do not export those two at all: the
lookup never reads them, but the `op` CLI does. The cache keeps Connect and
service-account reads apart.

A module in another collection builds on the base like this:

```python
from ansible_collections.richard_lynch.common.plugins.module_utils import require_common
from ansible_collections.richard_lynch.common.plugins.module_utils.args import http_argument_spec

require_common(">=1.0,<2")
```

and declares `richard_lynch.common: ">=1.0.0,<2.0.0"` in its own `galaxy.yml`.
`COMMON_API_VERSION` (currently `1.0`) is the module_utils API contract: its
MAJOR moves when a public symbol is removed or renamed, its MINOR when one is
added. A mismatched install fails naming both versions.

### Roles

Each role's interface is its `meta/argument_specs.yml`, and its README covers
behaviour and testing.

| Role                      | What it does                                                                                                  |
| ------------------------- | ------------------------------------------------------------------------------------------------------------- |
| `deployment_config`       | deploys a tree of config files (copy, or render `.j2`) and reports `deployment_config_changed` inline         |
| `secrets_manager`         | 1Password credential lifecycle (`get`/`ensure`/`generate`/`roll`/`remove`/`list`), backup-before-destroy      |
| `utils_file_download`     | downloads a file unless a fresh copy exists, with optional checksum verification                              |
| `utils_verify_connection` | waits until a newly created host has an address in the inventory and accepts a connection                     |
| `application_docker`      | installs Docker (version-pinned per distro) and owns `daemon.json` and a systemd drop-in                      |
| `config_networkd`         | owns a host's systemd-networkd config for one interface (DHCP or static, with extra addresses)                |
| `packages_apt`            | installs or removes a declared list of apt packages                                                           |
| `packages_pip`            | installs or removes a declared list of pip packages, optionally into a virtualenv                             |
| `setup_pip`               | prepares a Debian-family host for system pip (removes the PEP 668 marker of every system Python)              |
| `host_baseline`           | owns sshd's authentication posture and unattended-upgrades, generate-don't-apply, with a verified sshd reload |

```yaml
- name: Deploy an application's config
  ansible.builtin.include_role:
    name: richard_lynch.common.deployment_config
  vars:
    deployment_config_source: "{{ role_path }}/files"
    deployment_config_destination: /opt/example-app
```

### Requirements outside this collection

- `onepassword_cached` and `secrets_manager` need the 1Password CLI (`op`) on
  the controller. `secrets_manager` needs a service account with write access to
  the vaults in `secrets_manager_allowed_vaults`, which the caller declares in
  inventory together with `secrets_manager_vault` (neither has a default).
- `reachable_host` needs `dig` on the controller; its automatic resolver-cache
  flush is implemented for a macOS controller only.

## Development

```sh
make check                          # every check CI runs, in the devcontainer
make ansible-sanity ansible-test    # ansible-test on its own
make ansible-build                  # the tarball a release publishes: tracked files only, into ansible/dist
```

Each role's `meta/argument_specs.py` is the source of its `argument_specs.yml`
and generated `defaults/`; edit the Python, then regenerate with
`argspec x generate <role>` from
[ansible-devkit](https://github.com/Richard-Lynch/ansible-devkit). Molecule
scenarios live under `roles/<role>/molecule/default` and run with
`molecule test` from the role directory.

On a trusted checkout, `make check` uses OpenArtifact by default. The host
verifies original dependency archives against `ansible/collections.lock.json`
before the devcontainer installs them offline. Set `OPENARTIFACT_READ_VAULT` and
`OPENARTIFACT_READ_ITEM` to the approved 1Password vault and item title. Never supply registry credentials to a pull request.
CI uses a separate reader on the default branch for same-repository changes.
After changing locked versions, a writer runs `make ansible-refresh PR=123`
with the open PR number and reruns the check. See the
[shared reader instructions](docs/template/ansible.md#a-shared-private-reader).

To recover from a registry outage, put only the dependency archives listed
above in `logs/registry-github/` and run `ANSIBLE_LOCK_SOURCE=github make check`.
This verifies local files and makes no GitHub download. To verify the same
locked versions and digests from public Galaxy instead, run `ANSIBLE_LOCK_SOURCE=galaxy make check`.
Neither path is selected automatically. Return to the default with `make check`
after unsetting `ANSIBLE_LOCK_SOURCE`.

## Licence

GPL-3.0-or-later. See [LICENSE](LICENSE).

## module_utils

The module library (`transport`, `args`, `errors`, `redact`, `desired_state`; see the
`http_connection` doc fragment) and `confined_io`, confined file I/O for a root-run program that
touches a tree another uid can write. Every public symbol is covered by `tests/unit`.
