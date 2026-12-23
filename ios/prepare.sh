#!/bin/bash
# Gathers what the iPhone app is built from: the shared code from the top of the repository, yt-dlp, and Python for iOS.
# Run it from a fresh checkout (app/ and app_packages/ must not be there yet).
set -e
cd "$(dirname "$0")"
mkdir app app_packages
cp ../*.py ../curator.html app/; cp -R ../certs app/certs
cp python/ios_main.py ../android/app/src/main/python/android_main.py app/
python3 -m pip install --quiet --no-deps --no-compile --target app_packages yt-dlp
if [ ! -d Python.xcframework ]; then
  curl -sSL -o python.tgz https://github.com/beeware/Python-Apple-support/releases/download/3.13-b20/Python-3.13-iOS-support.b20.tar.gz
  echo "817b564fc4cc89be39ae1b165c8e1840efcbbfa3dfdd4e66dc2937319ce229a5  python.tgz" | shasum -a 256 -c -
  tar xzf python.tgz --exclude 'Python.xcframework/lib/python3.13/test' Python.xcframework
fi
