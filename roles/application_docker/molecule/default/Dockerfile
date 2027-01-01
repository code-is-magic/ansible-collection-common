# SPDX-License-Identifier: GPL-3.0-or-later
ARG BASE=ubuntu:24.04
FROM ${BASE}
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    systemd systemd-sysv python3 python3-apt python3-venv ca-certificates sudo iproute2 \
    && rm -rf /var/lib/apt/lists/*
# The second half of the install tier's switch: the scenario installs Docker only on a machine that
# carries this file, whatever the environment says.
RUN touch /etc/molecule-application-docker-throwaway
STOPSIGNAL SIGRTMIN+3
CMD ["/sbin/init"]
