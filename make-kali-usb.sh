#!/bin/bash
set -euo pipefail

ISO=/home/gg/Downloads/kali/kali-linux-2026.3-live-everything-amd64.iso
DEV=/dev/sdb

echo "=== $(date) START ==="

echo ">>> 1. Unmount existing Ventoy partitions"
umount "${DEV}1" 2>/dev/null || true
umount "${DEV}2" 2>/dev/null || true

echo ">>> 2. Wipe existing filesystem/partition signatures"
wipefs -a "$DEV"

echo ">>> 3. Writing Kali ISO to $DEV (this takes a while)"
dd if="$ISO" of="$DEV" bs=8M status=progress oflag=sync

echo ">>> 4. Re-reading partition table"
partprobe "$DEV" || true
sleep 2
fdisk -l "$DEV"

echo ">>> 5. Creating persistence partition in free space"
# ISO partitions end at sector 32901047; align start to 1 MiB -> 32903168
parted -s "$DEV" unit s mkpart primary ext4 32903168 100%
partprobe "$DEV" || true
sleep 2
fdisk -l "$DEV"

echo ">>> 6. Formatting as ext4 with label 'persistence'"
mkfs.ext4 -L persistence "${DEV}3"

echo ">>> 7. Writing persistence.conf"
mkdir -p /mnt/kali-persistence
mount "${DEV}3" /mnt/kali-persistence
printf '/ union\n' > /mnt/kali-persistence/persistence.conf
sync
umount /mnt/kali-persistence

echo ">>> 8. Verification"
echo "label: $(e2label "${DEV}3")"
mount "${DEV}3" /mnt/kali-persistence
echo "persistence.conf contents:"
cat /mnt/kali-persistence/persistence.conf
umount /mnt/kali-persistence
rmdir /mnt/kali-persistence

echo "=== $(date) DONE ==="
