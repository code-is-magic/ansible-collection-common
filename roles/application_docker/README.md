<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# application_docker

Installs Docker and owns its daemon configuration:

- installs Docker **pinned per distro**, the Compose plugin and `python3-requests` (Debian and
  Ubuntu use different version strings, so each family gets its own pin; see
  `defaults/main.yml` for why);
- writes `/etc/docker/daemon.json` with **bounded container logs** (json-file,
  50m x 3) merged with any `application_docker_daemon_config`, validated as JSON
  before it is installed;
- writes a systemd **drop-in** (never a replacement unit) keeping `dockerd` on
  the unix socket.

## Inputs

See `meta/argument_specs.py`; defaults in `defaults/main.yml`. Commonly set:

| Option                                          | Meaning                                                         |
| ----------------------------------------------- | --------------------------------------------------------------- |
| `application_docker_pin`                        | `false` takes whatever the distro's Docker repo serves          |
| `application_docker_version_debian` / `_ubuntu` | the per-distro pins                                             |
| `application_docker_log_opts`                   | json-file rotation (`max-size`, `max-file`)                     |
| `application_docker_daemon_config`              | extra `daemon.json` keys                                        |
| `docker_expose_tcp`                             | **leave false** — `true` adds an unauthenticated TCP API socket |

## Requirements

Only `ansible.builtin` and a Debian-family host with apt are needed. The supported
releases are Debian bookworm and Ubuntu noble. Variables belonging to the former
`geerlingguy.docker` dependency are no longer read.

## Safety notes

- A daemon.json Docker cannot parse stops `dockerd` from starting, so the file
  is validated first.
- Log options apply to containers **created after** the restart; recreate
  existing ones.
- Moving a pin downward can wipe Docker's image store. Change a pin
  deliberately.

## Testing

`molecule test` (render tier) renders both templates from the role and evaluates
the role's own package-pin expression for Debian, Ubuntu and pin-off. It does
not install Docker.

With `MOLECULE_APPLICATION_DOCKER_THROWAWAY=yes`, on a machine that carries the file
`/etc/molecule-application-docker-throwaway`, the same scenario also has an
install tier: it **installs Docker on the machine molecule runs on**, runs the
role a second time, which must change nothing, and then checks the pins, the
Compose plugin, `import requests`, the daemon's settings and a container that
runs. The workflow `molecule-application-docker` runs it in a throwaway
container (`molecule/default/Dockerfile`) on Ubuntu 24.04 and Debian 12, after
`molecule check` has previewed the role on the machine that has nothing yet.
Never set the variable on a machine you keep; without the file the scenario
refuses it. The `migrate` jobs seed a machine with the role as it was in 1.2.1 and
`geerlingguy.docker` 7.9.0, then run this role: nothing may change and Docker
must not restart. Seeded without `python3-requests`, exactly that package is
added, still without a restart.
