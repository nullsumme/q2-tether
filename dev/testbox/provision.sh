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
    ca-certificates build-essential
id dev >/dev/null 2>&1 || useradd -m -s /bin/bash dev
install -d -m 700 -o dev -g dev /home/dev/.ssh  # dev/test.sh logs in as dev with root's keys
install -m 600 -o dev -g dev /root/.ssh/authorized_keys /home/dev/.ssh/authorized_keys
# The Wi-Fi transfer suite runs on a tmpfs at /mnt/mmc, as on the Q2
mkdir -p /mnt/mmc
grep -q ' /mnt/mmc ' /etc/fstab || echo 'tmpfs /mnt/mmc tmpfs uid=dev,gid=dev,size=256m 0 0' >> /etc/fstab
mount /mnt/mmc 2>/dev/null || true
su - dev -c '
set -eu
python3 -m venv ~/venv
~/venv/bin/pip install -q --upgrade pip
# The versions CI pins; dev/test.sh adds the firmware requirements files at each run
~/venv/bin/pip install -q pytest-xdist==3.8.0 gcovr==8.4 mypy==2.4.1 clang-tidy==23.1.4 clang-format==23.1.5
[ -x ~/.cargo/bin/cargo ] || curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
'
echo "test box ready"
