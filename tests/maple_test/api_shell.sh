#!/bin/bash
# Runs one shell command of the api_agent arm away from this machine's files.
#
# Claude Code calls it as `api_shell.sh '<command>'` (CLAUDE_CODE_SHELL_PREFIX). The command
# runs as nobody, with the network but without the answer keys, this repository, other
# runs, other processes, or any token in the environment. Only the question's own working
# folder and its own /tmp are kept between commands. Linux only, and it needs root for the mounts.
set -eu
export API_WORK="$PWD" API_COMMAND="$1" API_CA="${SSL_CERT_FILE:-/etc/ssl/certs/ca-certificates.crt}"
exec unshare --mount --pid --fork --mount-proc -- bash -eu -c '
ca=$(cat "$API_CA")
mount --bind "$API_WORK" /mnt
mkdir -p /mnt/.tmp
chmod 1777 /mnt/.tmp
chown 65534:65534 /mnt
for hidden in /home /var/tmp; do mount -t tmpfs -o mode=1777 tmpfs "$hidden"; done
mount --bind /mnt/.tmp /tmp
mkdir -p "$API_WORK"
mount --bind /mnt "$API_WORK"
printf "%s\n" "$ca" > /mnt/.ca.pem
chmod 644 /mnt/.ca.pem
cd "$API_WORK"
exec setpriv --reuid 65534 --regid 65534 --clear-groups --no-new-privs env -i \
    PATH=/usr/local/bin:/usr/bin:/bin HOME=/mnt LANG=C.UTF-8 TMPDIR=/tmp \
    HTTPS_PROXY="${HTTPS_PROXY:-}" https_proxy="${HTTPS_PROXY:-}" \
    HTTP_PROXY="${HTTP_PROXY:-}" http_proxy="${HTTP_PROXY:-}" \
    NO_PROXY="${NO_PROXY:-}" no_proxy="${NO_PROXY:-}" \
    SSL_CERT_FILE=/mnt/.ca.pem CURL_CA_BUNDLE=/mnt/.ca.pem REQUESTS_CA_BUNDLE=/mnt/.ca.pem \
    bash -c "$API_COMMAND"
'
