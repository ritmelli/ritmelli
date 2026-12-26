# Usage: CASES="..." bash proof/linux_measure.sh [folder of the side]
names() { dpkg-query -W -f '${Package}\n' | sort; }
names > ~/before.txt
[ -e ~/.asoundrc ] && { echo "INVALID: this machine has a ~/.asoundrc of its own"; exit 1; }
python3 -c 'import ctypes.util,sys; sys.exit(ctypes.util.find_library("portaudio") is None)' || {
  sudo -n apt-get install -y -q libportaudio2 > ~/apt.log 2>&1 || { sudo -n apt-get update -q > /dev/null 2>&1; sudo -n apt-get install -y -q libportaudio2 > ~/apt.log 2>&1 || tail -3 ~/apt.log; }
}
printf 'pcm.!default { type null }\nctl.!default { type null }\n' > ~/.asoundrc
PYTHONPATH=src timeout 600 uv run python proof/handles_measure.py $1 > ~/measure.log 2>&1
code=$?
grep -vE "^ALSA|^Cannot|^jack|^microphone " ~/measure.log | tail -60
echo "measure exited with $code"
rm -f ~/.asoundrc
names > ~/after.txt
new=$(comm -13 ~/before.txt ~/after.txt)
[ -n "$new" ] && sudo -n apt-get purge -y -q $new > /dev/null 2>&1
names | cmp -s - ~/before.txt && [ ! -e ~/.asoundrc ] && echo "the machine is back as it was"
rm -f ~/before.txt ~/after.txt ~/apt.log ~/measure.log
