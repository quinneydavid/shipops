# ShipOps host image: dashboard, the gate (sshd with forced commands) and the scheduled jobs, one image.
#
#   DOCKERFILE=deploy/k8s/Dockerfile tools/build_image.sh . <registry>/shipops:<version>     (context = repo root)
#
# Everything ShipOps keeps lives under HOME=/data (one volume): settings (~/.config/shipops), registry
# (~/.local/share/shipops), SSH keys + config (~/.ssh), gate host key (~/.sshd). Same layout as a plain Linux host, so
# the code has no container special cases. Runs as uid 1000 (user shipops), works with a read-only root filesystem.
FROM debian:trixie-20261027-slim

ARG GH_VERSION=2.102.0
ARG GH_SHA256=bb766f710eef8ede859c18578c72c327597cd4c8a85b06001b1f3843c6019386
ARG KUBECTL_VERSION=1.37.1
ARG KUBECTL_SHA256=65691ff77eb6fa44c908b77a1082c9f092c3b9733b5cefabec0d1104890e21a8
ARG GITLEAKS_VERSION=8.30.1
ARG GITLEAKS_SHA256=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb
ARG KUBECONFORM_VERSION=0.7.0
ARG KUBECONFORM_SHA256=c31518ddd122663b3f3aa874cfe8178cb0988de944f29c74a0b9260920d115d3
ARG TRUFFLEHOG_VERSION=3.99.7
ARG TRUFFLEHOG_SHA256=bdbea0508e439b144f49de14e775908de5f902f3d14ea7ae8354bae72b0b72ef
ARG SHIPOPS_VERSION=dev

ENV DEBIAN_FRONTEND=noninteractive PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH=/opt/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    HOME=/data SHIPOPS_VERSION=${SHIPOPS_VERSION}

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl git openssh-client openssh-server openssl rsync \
      python3 python3-venv tini \
 && cd /tmp \
 && curl -fsSLo gh.tgz "https://github.com/cli/cli/releases/download/v${GH_VERSION}/gh_${GH_VERSION}_linux_amd64.tar.gz" \
 && echo "${GH_SHA256}  gh.tgz" | sha256sum -c - \
 && tar -xzf gh.tgz --strip-components=2 -C /usr/local/bin "gh_${GH_VERSION}_linux_amd64/bin/gh" \
 && curl -fsSLo /usr/local/bin/kubectl "https://dl.k8s.io/release/v${KUBECTL_VERSION}/bin/linux/amd64/kubectl" \
 && echo "${KUBECTL_SHA256}  /usr/local/bin/kubectl" | sha256sum -c - && chmod 0755 /usr/local/bin/kubectl \
 && curl -fsSLo gl.tgz "https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz" \
 && echo "${GITLEAKS_SHA256}  gl.tgz" | sha256sum -c - && tar -xzf gl.tgz -C /usr/local/bin gitleaks \
 && curl -fsSLo th.tgz "https://github.com/trufflesecurity/trufflehog/releases/download/v${TRUFFLEHOG_VERSION}/trufflehog_${TRUFFLEHOG_VERSION}_linux_amd64.tar.gz" \
 && echo "${TRUFFLEHOG_SHA256}  th.tgz" | sha256sum -c - && tar -xzf th.tgz -C /usr/local/bin trufflehog \
 && curl -fsSLo kc.tgz "https://github.com/yannh/kubeconform/releases/download/v${KUBECONFORM_VERSION}/kubeconform-linux-amd64.tar.gz" \
 && echo "${KUBECONFORM_SHA256}  kc.tgz" | sha256sum -c - && tar -xzf kc.tgz -C /usr/local/bin kubeconform && rm kc.tgz \
 && apt-get purge -y curl && apt-get autoremove -y \
 && rm -rf /var/lib/apt/lists/* /tmp/* /etc/ssh/ssh_host_* \
 && groupadd -g 1000 shipops && useradd -u 1000 -g 1000 -d /data -M -s /bin/sh shipops \
 && mkdir -p /run/sshd /data && chmod 0755 /run/sshd && chown 1000:1000 /data

COPY pyproject.toml README.md LICENSE /src/
COPY shipops /src/shipops
RUN python3 -m venv /opt/venv && pip install /src && rm -rf /src \
 && ln -s /opt/venv/bin/shipops /usr/local/bin/shipops \
 && gh --version && kubectl version --client && gitleaks version && kubeconform -v && trufflehog --version && shipops --help >/dev/null

COPY deploy/k8s/sshd_config /etc/shipops/sshd_config
COPY deploy/k8s/gate-sshd /usr/local/bin/shipops-gate-sshd

USER 1000:1000
WORKDIR /data
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["shipops", "dashboard", "--host", "0.0.0.0", "--port", "8740"]
