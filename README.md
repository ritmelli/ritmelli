<p align="center">
  <img src="docs/icon.png" width="96" alt="Ritmelli icon: a pixel-art turntable">
</p>

<h1 align="center">Ritmelli</h1>

<p align="center">
  Play music and sound effects through your microphone in any game or voice call,<br>
  change your voice with live effects, and hear the music in your headphones without hearing yourself.
</p>

<p align="center">
  <a href="https://github.com/ritmelli/ritmelli-releases/releases/latest/download/Ritmelli-setup.exe"><img src="https://img.shields.io/badge/Download-for%20Windows%2010%20and%2011-2ea44f?style=for-the-badge" alt="Download Ritmelli for Windows 10 and 11"></a><br>
  <sub>Ritmelli isn't code-signed yet, so your browser and Windows will warn you about it: the <a href="#install">Install</a> section below shows what to click.</sub>
</p>

<p align="center">
  <a href="https://github.com/ritmelli/ritmelli-releases/releases/latest"><img src="https://img.shields.io/github/v/release/ritmelli/ritmelli-releases?label=release" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPLv3-blue" alt="License: GPLv3"></a>
</p>

<p align="center">
  <img src="docs/screenshot.png" alt="The Ritmelli window: two turntables, a mixer, the Quick sounds pads and two boards of voice effect pedals">
</p>

Ritmelli is a free, open-source Windows app whose interface is a 1970s stereo rack drawn in pixel art. Everyone in
your game or call hears the music mixed with your voice, through the microphone they already hear you on, so your
friends don't need to install anything. It works with any game or call app that lets you choose a microphone, as long
as it runs on the same computer as Ritmelli. A game running on another device, like a console, doesn't get the music.

## Features

- **Music from YouTube:** search or paste a link. A song starts streaming right away and downloads in the background,
  so it stays on your shelf, Ritmelli's record collection.
- **Automatic transition:** when a song ends, the next one in the queue blends in. When both have a steady beat and
  close tempos, it comes in on the beat, with its tempo matched to the outgoing song and the key left untouched;
  otherwise it's a volume crossfade.
- **Play similar songs:** keeps the queue full with similar songs, ordered by tempo and marked **Auto**.
- **Automatic volume:** plays every song at a similar loudness. It's on by default; turn it off in
  **Mic and headphones**.
- **Quick sounds:** pads that play short sounds over the music. The box appears once your shelf has a quick sound: a
  saved sound of 15 seconds or shorter goes there by itself, and for a longer one you choose **Add to Quick sounds** in
  its **⋯** menu (its pad plays only the first 2 minutes). To save a sound to your shelf without playing it, search for
  it and click the **⊕** next to the result.
- **Voice effects:** police radio, megaphone, FM voice, echo, bathroom, cathedral, robot, deep voice, chipmunk, demon,
  blown speaker, and either alien or (on PCs with a graphics card) the **Voice changer** pedal, applied live to your
  voice.
- **Mute voice:** silences your voice in the game or call while the music keeps playing.
- **Phone remote:** control Ritmelli from your phone's browser, on the same network as the computer, so you can
  change songs and play Quick sounds without leaving your game.
- **Two languages:** English and Brazilian Portuguese. The interface follows each device's list of preferred
  languages (your computer, your phone): if Portuguese (from any country) appears in it before any English, the
  device gets Brazilian Portuguese; otherwise, it gets English.

## Install

Ritmelli needs 64-bit Windows 10 or 11 on a PC with an Intel or AMD processor. On a PC with an ARM processor (such as
Snapdragon), the microphone filter can't run, so the installer stops with a message that says so. To check your PC, open
**Settings > System > About** in Windows: **System type** must say *64-bit operating system, x64-based processor*.

Install Ritmelli when you aren't in a game or call. The installer adds Ritmelli's microphone filter to every
microphone on the computer, and the computer's sound stops for a few seconds while Windows reloads them.

1. Download [**Ritmelli-setup.exe**](https://github.com/ritmelli/ritmelli-releases/releases/latest/download/Ritmelli-setup.exe),
   the installer for the latest version. The
   [release page](https://github.com/ritmelli/ritmelli-releases/releases/latest) lists what's new in it. If you
   download from there instead, either of the two files ending in `-setup.exe` works: they're the same installer. The
   other files there are for automatic updates and for developers.
   - Ritmelli isn't code-signed yet (see [Code signing policy](#code-signing-policy)), so your browser and Windows
     show warnings along the way. If your browser says the file isn't commonly downloaded, choose to keep it (in Edge,
     click **...** next to the download, then **Keep**, **Show more** and **Keep anyway**).
2. Run it. It includes everything Ritmelli needs (and downloads the voice changer voices during setup); you don't have
   to install Python or anything else.
   - If Windows shows **Windows protected your PC**, click **More info**, then **Run anyway**.
   - If **Smart App Control** blocks it, there's no **Run anyway**. Smart App Control blocks unsigned apps it doesn't
     recognize, with no exceptions, so until Ritmelli is code-signed, it only installs and runs with Smart App Control
     turned off (**Windows Security > App & browser control > Smart App Control settings**). That setting covers every
     app, not just Ritmelli. On an up-to-date Windows 11 you can turn it back on there later, but Ritmelli won't run
     while it's on.
   - When Windows asks whether to allow an app from an unknown publisher to make changes to your device, choose
     **Yes**. The installer needs this permission to prepare your microphones and to let Ritmelli through the
     firewall so your phone can reach the computer.
3. On the last page of the installer, leave **Open Ritmelli** checked. Next time, open it from the Start menu.

Updates download automatically and install when Ritmelli is closed. If an update changes the microphone filter, the
computer's sound stops for a few seconds while it installs.

To remove Ritmelli, uninstall it from **Settings > Apps** in Windows. That removes the filter and puts your
microphones back the way they were. Your shelf and settings stay on the computer in case you install it again.

## Quick start

The first time you open Ritmelli, a welcome screen covers steps 1 to 4 below and offers to connect your phone.

1. **Check your microphone and headphones.** The microphone is the one you speak into; the headphones are where you
   hear the music. Use headphones, not speakers: your microphone can pick the music up from speakers, and then
   everyone hears it twice. Ritmelli follows the Windows defaults; to pick other devices, click **Mic and headphones**
   at the top.
2. **Use the same microphone in the game and the call.** In the audio settings of your game and your call app, choose
   the microphone selected in Ritmelli. The music only goes out through that one. If they have a noise suppression
   option (sometimes called noise reduction or noise cancellation), turn it off there too: it can treat the music as
   noise and cut it out. Step 3 has the exact settings for Discord.
3. **Set up Discord, if you use it.** In **User Settings > Voice & Video**, check that **Input Device** is the
   microphone from step 2, and choose **Studio** under **Input Profile**. Avoid **Voice Isolation**, whose Krisp noise
   suppression cuts the music out. If you'd rather use **Custom**, set **Noise Suppression** to **None** and turn off
   automatic input sensitivity there.
4. **Play your first song.** Type a song name or paste a YouTube link in the search field at the top, then click a
   result to play it.
5. **Set the volume.** On the mixer, **Music in game** sets how loud everyone else hears the music, and
   **Music in headphones** sets how loud you hear it in your headphones. **Voice** is your microphone's volume in
   Windows.

Keep the Ritmelli window open or minimized during your game or call. Closing it turns Ritmelli off, and your
microphone keeps working as usual, without the music.

The music only goes out while your microphone is open in the game or call. If you're muted there, or you use
push-to-talk and aren't holding the key, nobody hears it.

## Phone remote

Your phone must be connected to Wi-Fi on the same network as the computer, not to mobile data; the computer itself can
be connected to the router by cable. On the computer, click **Phone** at the top of the window to show a QR code. Point
your phone's camera at it, or open the address shown next to it in your phone's browser and type in the 6-digit code.
The phone stays paired until you disconnect it on the same screen. Other devices on the network can open the page, but
can't change anything without the code.

The connection between the phone and the computer is not encrypted (plain HTTP). Use it on your home network, not on
public Wi-Fi.

## How it works

Ritmelli installs an audio filter (an Audio Processing Object, or APO) on your microphones, inside the Windows audio
system. The filter mixes the music into your real microphone, so games and call apps keep using the microphone they
already had, with no virtual audio cable in between. Voice effects are applied in the same filter (or in the app when
a microphone's format requires it), and the voice changer runs locally on your graphics card. Some effects, like the
ones that change the pitch or convert your voice, delay your voice a little, and the interface shows how much. If
Ritmelli stops responding, the filter goes back to your plain voice within one second.

## Troubleshooting

- **My antivirus blocks or removes Ritmelli.** Some antivirus programs distrust unsigned apps, and Ritmelli isn't
  code-signed yet. If yours blocks the installer or quarantines Ritmelli, restore the file from quarantine and add an
  exception for it. Then [open an issue](https://github.com/ritmelli/ritmelli/issues) with the antivirus name and the
  message it showed, so the team can report the false positive.
- **Nobody hears the music.** Open **Mic and headphones**. The microphone there must be the one selected in your game
  and your call app, and it should say *The music plays through this microphone*. Check that you aren't muted in the
  game or call, that you're holding the key if you use push-to-talk, and that **Music in game** isn't all the way down.
- **Nobody hears my voice.** If the button at the top of Ritmelli says **Voice muted**, click it to unmute. Also check
  that the **Voice** fader on the mixer isn't all the way down. It sets your microphone's volume in Windows, so it
  affects every app and stays where you leave it after you close Ritmelli.
- **The music is choppy or missing in Discord.** Choose the **Studio** input profile. If you use **Custom**, set
  **Noise Suppression** to **None** and turn off automatic input sensitivity there.
- **The music is choppy or missing in a game or another call app.** In that app's voice settings, turn off noise
  suppression (sometimes called noise reduction or noise cancellation), which can treat the music as noise. If it sends
  your voice only when it detects speech (voice activation), switch to an always-on microphone or lower the activation
  threshold.
- **Everyone hears the music twice, or with an echo.** Your microphone is picking it up from your speakers. Wear
  headphones and choose them in **Mic and headphones**. If you only have speakers, choose **None** under
  **Headphones** there: everyone else still hears the music, but you don't.
- **I don't hear the music.** In **Mic and headphones**, choose your headphones. Then turn up **Music in headphones**
  on the mixer.
- **I plugged in a new microphone after installing.** Select it in **Mic and headphones**, and Ritmelli adds the filter
  to it. The computer's sound stops for a few seconds while Windows reloads the microphone.
- **The phone page doesn't open.** The phone must be connected to Wi-Fi on the same network as the computer, not to
  mobile data or a guest network, and Ritmelli must be open on the computer. If it still doesn't open, check that no
  antivirus is blocking Ritmelli on the computer.
- **My microphone or headphones are unplugged.** Ritmelli uses the Windows default until they come back. If the
  default recording device is a virtual cable, it uses the first physical microphone.
- **Where are my files?** Downloaded audio, the shelf and your settings are in `%LOCALAPPDATA%\Ritmelli\library`, and
  the logs are in `%LOCALAPPDATA%\Ritmelli\logs` (paste the path into the File Explorer address bar).
- **I had Vitrola installed.** Ritmelli was called Vitrola up to version 0.4.1. When `%LOCALAPPDATA%\Ritmelli` doesn't
  exist yet (or has no records from the old shelf), Ritmelli reads and keeps using your shelf, settings and paired
  phones in `%LOCALAPPDATA%\Vitrola` in place, without moving or renaming the folder.
- **Something else.** [Open an issue](https://github.com/ritmelli/ritmelli/issues) in English or Portuguese (you need a
  free GitHub account). Everything there is public, so leave out personal data and remove your Windows user name from
  any log you paste. To report a security problem, don't open an issue: follow the
  [security policy](https://github.com/ritmelli/ritmelli/security/policy) instead.

## Privacy

Ritmelli runs on your computer, and your phone talks to it directly on your network. Ritmelli goes online to:

- search, stream, download and find similar songs on YouTube and YouTube Music (or the site of a link you paste),
  including warming up the connection and opening a public YouTube page in headless Microsoft Edge to obtain a visitor
  ID for audio streams;
- find and show record covers and album tracks: it searches YouTube Music by title (with the channel name in front when
  the title doesn't include it) and loads covers from YouTube and YouTube Music image servers;
- check GitHub for new versions and download the installer from
  [ritmelli/ritmelli-releases](https://github.com/ritmelli/ritmelli-releases), and during installation download the
  voice changer voices from [ritmelli/ritmelli-voices](https://github.com/ritmelli/ritmelli-voices), sending none of
  your data.

Ritmelli asks and saves your preference for usage data and error reports locally (you can change it later in
**Mic and headphones**), but this version does not send usage data or error reports even when that option is turned on.
When sending returns, the privacy policy will be updated first, in the same version.

YouTube and YouTube Music are Google services, covered by
[Google's privacy policy](https://policies.google.com/privacy). GitHub is a Microsoft service, covered by the
[GitHub General Privacy Statement](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement).
See [Ritmelli's privacy policy](PRIVACIDADE.md#ritmelli-privacy-policy) for details.

## Contributing

To build from source or contribute to the code, start with [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md).

## Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by
[SignPath Foundation](https://signpath.org/).

Until the SignPath Foundation approves the project, versions are published unsigned.

- **Committers and reviewers:** the [organization members](https://github.com/orgs/ritmelli/people). Contributions from
  outside the team are merged only after a member's review.
- **Approvers:** the [organization owners](https://github.com/orgs/ritmelli/people?query=role%3Aowner) approve each
  signing.
- **Privacy policy:** [PRIVACIDADE.md](PRIVACIDADE.md#ritmelli-privacy-policy), summarized in [Privacy](#privacy)
  along with the links to Google's privacy policy and the GitHub General Privacy Statement.
- **What is signed:** `ritmelli.exe`, the microphone filter and its effects engine (`micfx.dll` and `voz.dll`) and the
  installer, built from this code by this repository's pipeline (`.github/workflows/build.yml`) on a GitHub-hosted
  machine. Deno ships in the installer exactly as its project distributes it, and ffmpeg is built by the team with
  audio features only (`installer/licenses/ffmpeg-SOURCE.txt`); neither carries Ritmelli's signature.

## License

Ritmelli is licensed under the [GNU General Public License v3.0](LICENSE).

- The interface fonts are under the SIL Open Font License 1.1 (`ui/src/fonts/`).
- The beat detection model (`downbeat.onnx`, exported from beat_this) is under the MIT license
  (`installer/licenses/beat_this-LICENSE.txt`).
- The voice changer voices downloaded by the installer have their own license, shown during installation.
- The installed app includes `TERCEIROS.txt` with the licenses of everything that ships with it (Python and its
  libraries, the PyInstaller bootloader, the interface fonts, the beat detection model, DirectML, ffmpeg, Deno and the
  WebView2 SDK), generated by `installer/third_party.py`.
