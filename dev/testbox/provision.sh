#!/bin/sh
# Sets up the x86-64 test box (a Proxmox LXC, Ubuntu 24.04 as CI's ubuntu-24.04) for dev/test.sh: the
# packages firmware.yml installs, a venv with the firmware's Python requirements and the tools CI pins, and
# Rust for companion/core. Run as root on the box once, and again after the requirements change:
#   ssh root@q2-test 'sh -s' < dev/testbox/provision.sh
set -eu
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends gcc-multilib clang lld llvm unzip ffmpeg lame libavcodec-dev \
    libavutil-dev libmad0-dev libssl-dev pkg-config busybox-static python3-venv python3-dev git rsync curl \
    ca-certificates build-essential zlib1g-dev libffi-dev libbz2-dev liblzma-dev libsqlite3-dev libreadline-dev \
    uuid-dev libasound2-dev
# test/fw maps stock's code at 0x400000-0xc00000, where Ubuntu's (and uv's) non-PIE pythons live: build one from
# python.org's source, which Ubuntu's gcc links PIE by default, as actions/setup-python's are
PY=3.12.16
if ! /opt/python3.12/bin/python3.12 -V 2>/dev/null | grep -q "$PY"; then
    cd /tmp && curl -sSfO "https://www.python.org/ftp/python/$PY/Python-$PY.tgz" && tar xzf "Python-$PY.tgz"
    cd "Python-$PY" && ./configure -q --prefix=/opt/python3.12 && make -s -j"$(nproc)" && make -s altinstall
    cd /tmp && rm -rf "Python-$PY" "Python-$PY.tgz"
fi
id dev >/dev/null 2>&1 || useradd -m -s /bin/bash dev
install -d -m 700 -o dev -g dev /home/dev/.ssh  # dev/test.sh logs in as dev with root's keys
install -m 600 -o dev -g dev /root/.ssh/authorized_keys /home/dev/.ssh/authorized_keys
# The Wi-Fi transfer suite runs on a tmpfs at /mnt/mmc, as on the Q2, mounted only for it (dev/test.sh full):
# a mounted /mnt/mmc is an inserted card to test/remote.py
mkdir -p /mnt/mmc
sed -i '\| /mnt/mmc |d' /etc/fstab
umount /mnt/mmc 2>/dev/null || true
echo 'dev ALL=(root) NOPASSWD: /usr/bin/mount -t tmpfs -o uid=1000\,gid=1000 tmpfs /mnt/mmc, /usr/bin/umount /mnt/mmc' \
    >/etc/sudoers.d/q2-mmc
chmod 440 /etc/sudoers.d/q2-mmc
su - dev -c '
set -eu
rm -rf ~/.local/share/uv ~/.local/bin/uv ~/.local/bin/uvx
[ "$(readlink -f ~/venv/bin/python3)" = /opt/python3.12/bin/python3.12 ] || { rm -rf ~/venv; /opt/python3.12/bin/python3.12 -m venv ~/venv; }
~/venv/bin/pip install -q --upgrade pip
# The versions CI pins; dev/test.sh adds the firmware requirements files at each run
~/venv/bin/pip install -q pytest-xdist==3.8.0 gcovr==8.4 mypy==2.4.1 clang-tidy==23.1.4 clang-format==23.1.5
[ -x ~/.cargo/bin/cargo ] || curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
'
echo "test box ready"
