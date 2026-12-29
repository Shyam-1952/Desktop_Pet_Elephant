#!/bin/bash
# Installs the dependencies needed to run desktop_pet.py on Ubuntu.
set -e

echo "Installing GTK3 + core dependencies..."
sudo apt update
sudo apt install -y python3-gi python3-gi-cairo gir1.2-gtk-3.0 \
                     libnotify-bin python3-cairo python3-pynput pulseaudio-utils

echo ""
echo "Optional enhancements (recommended):"
echo "  System tray icon:    sudo apt install -y gir1.2-ayatanaappindicator3-0.1"
echo "  Wayland layer-shell: sudo apt install -y gir1.2-gtklayershell-0.1"
echo ""
echo "Done. Run the pet with:"
echo "    python3 desktop_pet.py"
