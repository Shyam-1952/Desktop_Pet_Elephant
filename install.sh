#!/bin/bash
# Installs the dependencies needed to run desktop_pet.py on Ubuntu.
set -e

echo "Installing GTK3 + other dependencies..."
sudo apt update
sudo apt install -y python3-gi python3-gi-cairo gir1.2-gtk-3.0 \
                     libnotify-bin python3-cairo python3-pynput pulseaudio-utils

echo ""
echo "Done. Run the pet with:"
echo "    python3 desktop_pet.py"
echo ""
echo "(python3-opengl is no longer needed - this version doesn't use OpenGL.)"
