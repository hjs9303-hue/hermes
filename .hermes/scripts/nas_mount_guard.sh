#!/bin/bash
for mp in /mnt/nas_10tb /mnt/nas_4tb /mnt/nas_backup; do
  if ! mountpoint -q "$mp" || ! timeout 5 ls "$mp" >/dev/null 2>&1; then
    sudo -n mount -a 2>/dev/null || true
    break
  fi
done
